"""Plays music on the Mac (for the pre-show), on one or more sound outputs, with smooth fades.

Outputs come from config.yaml, e.g.
    outputs:
      - device: default        # your speakers or headphones
        volume: 0.4
      - device: BlackHole      # into the meeting, after the one-time audio setup
        volume: 0.8
"""
import threading

HERE_NOTE = "Sound helper missing: run setup_mac.command once."


class _Output:
    """One output: loops the music and follows a volume that glides (fade in / fade out)."""

    def __init__(self, sd, data, rate, device, volume, fade_in):
        self.data, self.pos = data, 0
        self.gain, self.volume = 0.0, float(volume)
        self.step = self.volume / max(1, int(fade_in * rate))
        self.target = self.volume
        self.done = threading.Event()
        self.level = 0.0
        info = sd.query_devices(device, "output")
        channels = max(1, min(2, int(info["max_output_channels"])))
        self.stream = sd.OutputStream(samplerate=rate, channels=channels, device=device, dtype="float32",
                                      callback=self._fill, finished_callback=self.done.set, blocksize=1024)
        self.stream.start()

    def _fill(self, outdata, frames, _time, _status):
        import numpy as np
        n, chans = frames, outdata.shape[1]
        idx = (self.pos + np.arange(n)) % len(self.data)
        block = self.data[idx]
        block = block[:, :chans] if block.shape[1] >= chans else np.repeat(block[:, :1], chans, axis=1)
        # volume glides towards the target, sample by sample
        gains = self.gain + np.clip(np.arange(1, n + 1) * self.step, 0, None) * np.sign(self.target - self.gain)
        gains = np.clip(gains, min(self.gain, self.target), max(self.gain, self.target))
        self.gain = float(gains[-1])
        outdata[:] = block * gains[:, None]
        self.level = float(np.sqrt(np.mean(np.square(outdata))))   # loudness, for the music bars
        self.pos = (self.pos + n) % len(self.data)
        if self.target == 0 and self.gain <= 0.0001:
            import sounddevice as sd
            raise sd.CallbackStop

    def fade_out(self, seconds, rate):
        self.step = max(self.gain, 0.0001) / max(1, int(seconds * rate))
        self.target = 0.0

    def close(self):
        try:
            self.stream.stop()
            self.stream.close()
        except Exception:  # noqa: BLE001
            pass


class MusicPlayer:
    def __init__(self):
        self.outputs, self.rate = [], 44100
        self.status = ""
        self._lock = threading.Lock()
        self._cache = {}                 # path -> (samples, rate), read ahead of time

    def preload(self, path):
        """Load the sound helpers and read the music file in the background (at app start),
        so starting the music later never makes the picture hiccup."""
        threading.Thread(target=self._read, args=(str(path),), daemon=True).start()

    def _read(self, path):
        if path in self._cache:
            return self._cache[path]
        try:
            import sounddevice  # noqa: F401 - loading it now saves time later
            import soundfile
        except (ImportError, OSError):
            self.status = HERE_NOTE
            return None
        try:
            self._cache[path] = soundfile.read(path, dtype="float32", always_2d=True)
        except Exception as exc:  # noqa: BLE001
            self.status = f"Could not open the music file {path}: {exc}"
            return None
        return self._cache[path]

    def play(self, path, outputs, fade_in=1.5):
        """Start (or restart) the music on every configured output."""
        self.stop(0.3)
        threading.Thread(target=self._start, args=(str(path), outputs, fade_in), daemon=True).start()

    def _start(self, path, outputs, fade_in):
        loaded = self._read(path)
        if loaded is None:
            print(self.status, flush=True)
            return
        try:
            import sounddevice as sd
        except (ImportError, OSError):
            self.status = HERE_NOTE
            return
        data, rate = loaded
        started, problems = [], []
        for out in outputs or [{"device": "default", "volume": 0.4}]:
            name = str(out.get("device", "default")).strip()
            device = None if name.lower() in ("", "default") else self._find(sd, name)
            if name.lower() not in ("", "default") and device is None:
                problems.append(f"sound output '{name}' not found")
                continue
            try:
                started.append(_Output(sd, data, rate, device, out.get("volume", 0.5), fade_in))
            except Exception as exc:  # noqa: BLE001
                problems.append(f"'{name}': {exc}")
        with self._lock:
            self.outputs, self.rate = started, rate
        self.status = "; ".join(problems)
        if problems:
            print("Music: " + self.status, flush=True)

    @staticmethod
    def _find(sd, name):
        for i, dev in enumerate(sd.query_devices()):
            if dev["max_output_channels"] > 0 and name.lower() in dev["name"].lower():
                return i
        return None

    def level(self) -> float:
        """How loud the music is right now (0 = silent), for the music bars on screen."""
        with self._lock:
            outputs = list(self.outputs)
        return max((o.level for o in outputs), default=0.0)

    def stop(self, fade_out=2.0):
        with self._lock:
            outputs, self.outputs = self.outputs, []
        for out in outputs:
            out.fade_out(fade_out, self.rate)
        if outputs:
            threading.Thread(target=self._close_later, args=(outputs, fade_out), daemon=True).start()

    @staticmethod
    def _close_later(outputs, seconds):
        for out in outputs:
            out.done.wait(seconds + 1.0)
            out.close()
