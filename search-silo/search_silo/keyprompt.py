"""Ask for credentials in a native window, outside the browser, and hand them to the parent process.

    python -m search_silo.keyprompt '<title>' '<json list of [name, label, is_secret]>'

Prints one JSON object on stdout ({} when cancelled). The parent captures stdout; nothing is logged."""
from __future__ import annotations

import json
import sys


def _window(title: str, fields: list[list]) -> dict[str, str]:
    import tkinter as tk

    result: dict[str, str] = {}
    root = tk.Tk()
    root.title("Search Silo")
    root.attributes("-topmost", True)
    root.resizable(False, False)
    frame = tk.Frame(root, padx=22, pady=18)
    frame.pack()
    tk.Label(frame, text=title, font=("Segoe UI", 12, "bold"), anchor="w").pack(fill="x")
    tk.Label(frame, text="Saved on this computer only.", anchor="w").pack(fill="x", pady=(2, 10))
    entries = {}
    for name, label, secret in fields:
        tk.Label(frame, text=label, anchor="w").pack(fill="x")
        entry = tk.Entry(frame, width=48, show="\u2022" if secret else "")
        entry.pack(fill="x", pady=(2, 10), ipady=4)
        entries[name] = entry

    def save(_event=None):
        for name, entry in entries.items():
            if entry.get().strip():
                result[name] = entry.get().strip()
        root.destroy()

    bar = tk.Frame(frame)
    bar.pack(fill="x")
    tk.Button(bar, text="Save", width=12, command=save).pack(side="right")
    tk.Button(bar, text="Cancel", width=12, command=root.destroy).pack(side="right", padx=8)
    root.bind("<Return>", save)
    root.bind("<Escape>", lambda _e: root.destroy())
    root.after(100, lambda: (root.lift(), root.focus_force(), next(iter(entries.values())).focus_set()))
    root.mainloop()
    return result


def main() -> int:
    title, fields = sys.argv[1], json.loads(sys.argv[2])
    try:
        values = _window(title, fields)
    except Exception as exc:       # no display or no tkinter
        print(json.dumps({"error": type(exc).__name__}, allow_nan=False))
        return 1
    print(json.dumps({"values": values}, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
