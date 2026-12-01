"""SurplyLive: starts everything and shows the control window.

The window is a web page (the ui/ folder) shown in a real Mac window by pywebview.
Without pywebview (or with SURPLYLIVE_BROWSER=1) it opens in your web browser instead.
"""
import os
import sys
import time
import traceback
import webbrowser
from pathlib import Path

# The app asks macOS for camera permission itself (OpenCV cannot from a background thread).
os.environ.setdefault("OPENCV_AVFOUNDATION_SKIP_AUTH", "1")

HERE = Path(__file__).resolve().parent
TITLE = "SurplyLive"


def mac_name_before_window():
    """Show 'SurplyLive' instead of 'Python' in the menu bar when started from Terminal."""
    if sys.platform != "darwin":
        return
    try:
        from Foundation import NSBundle
        info = NSBundle.mainBundle().infoDictionary()
        info["CFBundleName"] = TITLE
        info["CFBundleDisplayName"] = TITLE
    except Exception:  # noqa: BLE001 - purely cosmetic
        pass


def mac_icon():
    """Use the SurplyLive icon in the Dock (matters when started from Terminal)."""
    try:
        from AppKit import NSApplication, NSImage
        image = NSImage.alloc().initWithContentsOfFile_(str(HERE / "assets" / "app-icon.png"))
        if image is not None:
            NSApplication.sharedApplication().setApplicationIconImage_(image)
    except Exception:  # noqa: BLE001 - purely cosmetic
        pass


def show_error(message):
    """A message window, since there may be no Terminal to read."""
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(TITLE, f"{TITLE} could not start.\n\n{message}\n\n"
                             "More details are in surplylive.log in the SurplyLive folder.")
        root.destroy()
    except Exception:  # noqa: BLE001
        pass


def run_window(webview, controller):
    controller.webview = webview
    main = webview.create_window(TITLE, controller.url, width=1500, height=920, min_size=(1040, 700),
                                 background_color="#0A0F16", text_select=False)

    def close_the_rest():               # closing the main window closes the chat window too
        for window in list(webview.windows):
            if window is not main:
                try:
                    window.destroy()
                except Exception:  # noqa: BLE001
                    pass

    main.events.closed += close_the_rest

    def after_start():
        if sys.platform == "darwin":
            try:
                from PyObjCTools import AppHelper
                AppHelper.callAfter(mac_icon)
            except Exception:  # noqa: BLE001
                pass

    webview.start(after_start)          # returns when the window is closed (or Cmd+Q)


def run_in_browser(controller):
    print(f"{TITLE} is running. Control window: {controller.url}")
    print("Close this window or press Control+C to stop.")
    webbrowser.open(controller.url)
    while True:
        time.sleep(1)


def main():
    controller = None
    try:
        mac_name_before_window()
        from controller import Controller
        controller = Controller()
        controller.ask_camera_permission()
        try:
            import webview
        except ImportError:
            webview = None
        if webview is None or os.environ.get("SURPLYLIVE_BROWSER"):
            run_in_browser(controller)
        else:
            run_window(webview, controller)
    except KeyboardInterrupt:
        pass
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        if isinstance(exc, SystemExit) and not isinstance(exc.code, str):
            raise
        traceback.print_exc()
        show_error(exc.code if isinstance(exc, SystemExit) else f"{type(exc).__name__}: {exc}")
        sys.exit(1)
    finally:
        if controller is not None:
            controller.shutdown()


if __name__ == "__main__":
    main()
