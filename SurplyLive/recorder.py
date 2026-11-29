"""Recording: saves exactly what SurplyLive sends to the meeting (your camera with all effects)
plus your microphone, as an MP4 file in the recordings folder.

The frames and the sound are handed over to a background thread that encodes and writes them,
so recording does not slow down the picture. Uses PyAV (FFmpeg) for H.264 video and AAC sound.
"""
import queue
import threading
import time
from datetime import datetime
from fractions import Fraction

import numpy as np

from settings import HERE

RATE = 48000             # sound samples per second
AAC_FRAME = 1024         # the AAC encoder takes the sound in blocks of this many samples


def mic_allowed_in_app() -> bool:
    """Inside SurplyLive.app, macOS closes the app if it asks for the microphone without an
    explanation in the app's Info.plist (older app builds). Check that first."""
    import sys
    if sys.platform != "darwin":
        return True
    try:
        from Foundation import NSBundle
        bundle = NSBundle.mainBundle()
        ident = str(bundle.bundleIdentifier() or "").lower()
        if "surplylive" not in ident:
            return True                      # started from Terminal: Terminal asks for the microphone
        return bool(bundle.objectForInfoDictionaryKey_("NSMicrophoneUsageDescription"))
    except Exception:  # noqa: BLE001
        return True


def mic_permission() -> str:
    """'granted', 'denied' or 'ask' (macOS has not asked yet). Always 'granted' off the Mac."""
    import sys
    if sys.platform != "darwin":
        return "granted"
    try:
        import AVFoundation
        status = AVFoundation.AVCaptureDevice.authorizationStatusForMediaType_(AVFoundation.AVMediaTypeAudio)
        return {0: "ask", 3: "granted"}.get(int(status), "denied")
    except Exception:  # noqa: BLE001
        return "granted"                     # cannot check: just try


_ask_handler = None


def ask_mic_permission():
    """Let macOS show its 'allow microphone' question (on the main thread, as macOS wants)."""
    global _ask_handler
    try:
        import AVFoundation
        _ask_handler = lambda granted: None  # noqa: E731 - we read the status again later

        def ask():
            AVFoundation.AVCaptureDevice.requestAccessForMediaType_completionHandler_(
                AVFoundation.AVMediaTypeAudio, _ask_handler)
        try:
            from PyObjCTools import AppHelper
            AppHelper.callAfter(ask)
        except Exception:  # noqa: BLE001
            ask()
    except Exception:  # noqa: BLE001
        pass


def mic_name(device=None) -> str:
    try:
        import sounddevice as sd
        info = sd.query_devices(device if device else None, "input")
        return str(info.get("name", "")) if isinstance(info, dict) else ""
    except Exception:  # noqa: BLE001
        return ""


class Recorder:
    def __init__(self, width, height, fps, cfg=None):
        self.cfg = cfg or {}
        self.width, self.height, self.fps = width, height, fps
        self.folder = HERE / str(self.cfg.get("folder", "recordings"))
        self.path = None
        self.started = None              # wall clock time when recording began
        self.error = None
        self.notice = None                # e.g. "Recorded without sound: ..."
        self._q = queue.Queue(maxsize=90)
        self._thread = None
        self._mic = None
        self._t0 = None                   # engine time of the first frame
        self._last_pts = -1
        self._dropped = 0
        self._aq = queue.Queue()          # sound: its own queue, so busy video never pushes it out
        self.level = 0.0                  # how loud the microphone is now (0..1), for the meter
        self._loudest = 0.0
        self.mic = ""                     # name of the microphone in use

    @property
    def recording(self):
        return self._thread is not None

    # ---- start and stop -----------------------------------------------------------------
    def start(self):
        if self.recording:
            return True
        try:
            import av  # noqa: F401
        except ImportError:
            self.error = "Recording needs a helper: run update_mac.command (or setup_mac.command) once."
            return False
        self.folder.mkdir(exist_ok=True)
        name = datetime.now().strftime("SurplyLive %Y-%m-%d %H.%M.%S.mp4")
        self.path = self.folder / name
        self.error = self.notice = None
        self._t0, self._last_pts, self._dropped = None, -1, 0
        self._q = queue.Queue(maxsize=45)
        self._aq = queue.Queue()
        self.level, self._loudest, self.mic = 0.0, 0.0, ""
        try:
            self._open()
        except Exception as exc:  # noqa: BLE001
            self.error = f"Could not start recording ({exc})."
            return False
        self._start_mic()
        self.started = time.time()
        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()
        return True

    def stop(self):
        """Finish the file. Returns its path (or None)."""
        if not self.recording:
            return None
        if self._mic is not None:
            try:
                self._mic.stop()
                self._mic.close()
            except Exception:  # noqa: BLE001
                pass
            self._mic = None
        self._q.put(None)                 # "that was everything"
        self._thread.join(timeout=30)
        self._thread = None
        self.started = None
        return self.path

    def elapsed(self):
        return 0.0 if self.started is None else time.time() - self.started

    def check_sound(self):
        """Called every second or so: notice a microphone that only gives silence."""
        if self.recording and self._mic is not None and self.elapsed() > 4 and self._loudest < 0.0005 and not self.notice:
            perm = mic_permission()
            if perm != "granted":
                self.notice = ("No sound: macOS does not allow SurplyLive to use the microphone. System Settings > "
                               "Privacy & Security > Microphone: switch on SurplyLive, then restart it.")
            else:
                self.notice = (f"No sound from the microphone \"{self.mic or 'default'}\". Is it muted, or is another "
                               "microphone your Mac's default? Choose one in Settings > Recording > Microphone.")
        self.level *= 0.6

    # ---- feeding --------------------------------------------------------------------------
    def add_frame(self, frame, t):
        """A finished picture (RGB) at engine time t. Called by the video thread."""
        if not self.recording:
            return
        try:
            self._q.put_nowait(("v", frame.copy(), t))
        except queue.Full:
            self._dropped += 1            # the computer is too busy: skip a frame, keep the sound

    def _start_mic(self):
        device = self.cfg.get("microphone") or None
        if self.cfg.get("sound", True) is False:
            self.notice = "Recording without sound (switched off in Settings)."
            return
        if not mic_allowed_in_app():
            self.notice = ("Recording without sound: double-click make_app_mac.command once to update the "
                           "SurplyLive app, so macOS can ask for the microphone.")
            return
        perm = mic_permission()
        if perm == "denied":
            self.notice = ("Recording without sound: macOS does not allow SurplyLive to use the microphone. "
                           "System Settings > Privacy & Security > Microphone: switch on SurplyLive, then restart it.")
            return
        if perm == "ask":
            ask_mic_permission()          # macOS shows its question; sound starts once you click OK
        self.mic = mic_name(device)
        try:
            import sounddevice as sd

            def callback(indata, _frames, _time, _status):
                block = indata[:, 0].copy()
                peak = float(np.abs(block).max()) if block.size else 0.0
                self._loudest = max(self._loudest, peak)
                self.level = max(self.level, min(1.0, peak * 3))
                self._aq.put(block)

            self._mic = sd.InputStream(samplerate=RATE, channels=1, dtype="float32", device=device,
                                       blocksize=AAC_FRAME, callback=callback)
            self._mic.start()
        except Exception as exc:  # noqa: BLE001 - record the picture anyway
            self._mic = None
            self.notice = (f"Recording without sound: the microphone could not be opened ({exc}). "
                           "Check System Settings > Privacy & Security > Microphone.")

    # ---- writing (background thread) --------------------------------------------------------
    def _open(self):
        import av
        self._container = av.open(str(self.path), mode="w")
        stream = None
        for codec, options in (("h264_videotoolbox", {"realtime": "1", "allow_sw": "1"}),
                               ("libx264", {"preset": "veryfast", "crf": "20", "tune": "film"}),
                               ("mpeg4", {"qscale": "3"})):
            try:
                stream = self._container.add_stream(codec, rate=self.fps, options=options)
                break
            except Exception:  # noqa: BLE001 - try the next encoder
                continue
        if stream is None:
            raise RuntimeError("no video encoder available")
        stream.width, stream.height = self.width, self.height
        stream.pix_fmt = "yuv420p"
        stream.bit_rate = int(self.cfg.get("video_bitrate", 6_000_000))
        stream.time_base = Fraction(1, 1000)
        stream.codec_context.time_base = Fraction(1, 1000)
        self._video = stream
        self._audio = self._container.add_stream("aac", rate=RATE)
        self._audio.bit_rate = 128_000
        try:
            self._audio.layout = "mono"
        except Exception:  # noqa: BLE001
            pass
        self._audio_pts = 0
        self._audio_buf = np.zeros(0, np.float32)

    def _work(self):
        import av
        try:
            while True:
                try:
                    item = self._q.get(timeout=0.05)
                except queue.Empty:
                    item = ("idle", None, None)
                while True:                       # all the sound that came in meanwhile
                    try:
                        self._write_audio(self._aq.get_nowait(), av)
                    except queue.Empty:
                        break
                if item is None:
                    break
                kind, data, t = item
                if kind == "idle":
                    continue
                if kind == "v":
                    if self._t0 is None:
                        self._t0 = t
                    pts = int(round((t - self._t0) * 1000))
                    if pts <= self._last_pts:
                        continue
                    self._last_pts = pts
                    vf = av.VideoFrame.from_ndarray(data, format="rgb24").reformat(format="yuv420p")
                    vf.pts, vf.time_base = pts, Fraction(1, 1000)
                    for packet in self._video.encode(vf):
                        self._container.mux(packet)
                else:
                    self._write_audio(data, av)
            for packet in self._video.encode():
                self._container.mux(packet)
            if self._audio_buf.size:
                self._write_audio(np.zeros(AAC_FRAME - self._audio_buf.size % AAC_FRAME, np.float32), av)
            for packet in self._audio.encode():
                self._container.mux(packet)
        except Exception as exc:  # noqa: BLE001
            self.error = f"Recording stopped: {exc}"
        finally:
            try:
                self._container.close()
            except Exception:  # noqa: BLE001
                pass

    def _write_audio(self, samples, av):
        self._audio_buf = np.concatenate([self._audio_buf, samples.astype(np.float32)])
        while self._audio_buf.size >= AAC_FRAME:
            block, self._audio_buf = self._audio_buf[:AAC_FRAME], self._audio_buf[AAC_FRAME:]
            af = av.AudioFrame.from_ndarray(block.reshape(1, -1), format="fltp", layout="mono")
            af.sample_rate = RATE
            af.pts, af.time_base = self._audio_pts, Fraction(1, RATE)
            self._audio_pts += AAC_FRAME
            for packet in self._audio.encode(af):
                self._container.mux(packet)
