"""Starts Presenter Cam when Python runs as the main program of "Presenter Cam.app".

The Mac app (made by make_app_mac.command) contains a copy of Python's own program, so
that macOS sees one real app called Presenter Cam (its own name, icon and camera
permission). That program finds this file through PYTHONPATH and starts the app here.
"""
import os
import sys

_DIR = os.environ.get("PRESENTER_CAM_DIR")
if _DIR and not getattr(sys, "_presenter_cam_started", False):
    sys._presenter_cam_started = True
    try:
        os.chdir(_DIR)
        log = open(os.path.join(_DIR, "presenter-cam.log"), "a", buffering=1, encoding="utf-8")
        sys.stdout = sys.stderr = log
        import time
        print(f"=== {time.ctime()} (Presenter Cam app) ===")
        import site
        venv_lib = os.path.join(_DIR, ".venv", "lib")
        for name in sorted(os.listdir(venv_lib)):
            packages = os.path.join(venv_lib, name, "site-packages")
            if os.path.isdir(packages):
                site.addsitedir(packages)
        sys.path.insert(0, _DIR)
        sys.argv = [os.path.join(_DIR, "launch.py")]
        import launch
        launch.main()
    except SystemExit:
        pass
    except BaseException:  # noqa: BLE001
        import traceback
        traceback.print_exc()
    finally:
        try:
            sys.stdout.flush()
        finally:
            os._exit(0)
