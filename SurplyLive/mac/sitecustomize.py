"""Starts SurplyLive when Python runs as the main program of "SurplyLive.app".

The Mac app (made by make_app_mac.command) contains a copy of Python's own program, so
that macOS sees one real app called SurplyLive (its own name, icon and camera
permission). That program finds this file through PYTHONPATH and starts the app here.
"""
import os
import sys

_DIR = os.environ.get("SURPLYLIVE_DIR") or os.environ.get("PRESENTER_CAM_DIR")  # old name too
if _DIR and not getattr(sys, "_surplylive_started", False):
    sys._surplylive_started = True
    try:
        os.chdir(_DIR)
        log = open(os.path.join(_DIR, "surplylive.log"), "a", buffering=1, encoding="utf-8")
        sys.stdout = sys.stderr = log
        import time
        print(f"=== {time.ctime()} (SurplyLive app) ===")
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
