"""Starts Presenter Cam, and shows a message if it cannot even get going
(for example when a helper is missing). Used by the Mac app."""
import sys
import traceback


def main():
    try:
        import app
    except Exception as exc:  # noqa: BLE001 - show it: there is no Terminal window
        traceback.print_exc()
        text = str(exc).strip().splitlines()
        reason = f"{type(exc).__name__}: {text[-1] if text else ''}"
        try:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("Presenter Cam", "Presenter Cam could not start.\n\n" + reason[:400] +
                                 "\n\nMore details are in presenter-cam.log in the presenter-cam folder.")
            root.destroy()
        except Exception:  # noqa: BLE001
            pass
        sys.exit(1)
    app.main()


if __name__ == "__main__":
    main()
