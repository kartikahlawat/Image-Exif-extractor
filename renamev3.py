import re
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

UNDO_LOG = "rename_log.json"


# ================= DATE EXTRACTION (FIXED & ROBUST) =================
def extract_and_convert_date(filename):
    """
    Converts detected date to YYYYMMDD.
    Supported formats:
    - DDYYYYMM   (15202307 → 20230715)
    - YYYYMMDD
    - DD-MM-YYYY / DD_MM_YYYY / DD.MM.YYYY
    - DDMMYYYY
    """

    name = filename

    # 1) DDYYYYMM  (YOUR MAIN CASE)
    m = re.search(r'(?<!\d)(\d{2})(20\d{2})(\d{2})(?!\d)', name)
    if m:
        dd, yyyy, mm = m.groups()
        if 1 <= int(dd) <= 31 and 1 <= int(mm) <= 12:
            return f"{yyyy}{mm}{dd}"

    # 2) YYYYMMDD
    m = re.search(r'(?<!\d)(20\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)', name)
    if m:
        yyyy, mm, dd = m.groups()
        return f"{yyyy}{mm}{dd}"

    # 3) DD-MM-YYYY / DD_MM_YYYY / DD.MM.YYYY
    m = re.search(r'(\d{2})[.\-_](\d{2})[.\-_](\d{4})', name)
    if m:
        dd, mm, yyyy = m.groups()
        if 1 <= int(dd) <= 31 and 1 <= int(mm) <= 12:
            return f"{yyyy}{mm}{dd}"

    # 4) DDMMYYYY
    m = re.search(r'(?<!\d)(\d{2})(\d{2})(\d{4})(?!\d)', name)
    if m:
        dd, mm, yyyy = m.groups()
        if 1 <= int(dd) <= 31 and 1 <= int(mm) <= 12:
            return f"{yyyy}{mm}{dd}"

    return None


# ================= GUI APPLICATION =================
class BulkRenamerGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Bulk Date Renamer (Final)")
        self.folder = None
        self.files = []
        self.recursive = tk.BooleanVar(value=False)
        self._build_ui()

    def _build_ui(self):
        frame = ttk.Frame(self.root, padding=10)
        frame.pack(fill="both", expand=True)

        # Folder selection
        top = ttk.Frame(frame)
        top.pack(fill="x")
        ttk.Button(top, text="Select Folder", command=self.select_folder).pack(side="left")
        ttk.Checkbutton(top, text="Recursive", variable=self.recursive).pack(side="left", padx=10)

        # Preview table
        self.tree = ttk.Treeview(frame, columns=("old", "new"), show="headings", height=16)
        self.tree.heading("old", text="Original filename")
        self.tree.heading("new", text="New filename (YYYYMMDD)")
        self.tree.column("old", width=420)
        self.tree.column("new", width=220)
        self.tree.pack(fill="both", expand=True, pady=8)

        # Buttons
        bottom = ttk.Frame(frame)
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Rename Selected", command=self.rename).pack(side="left")
        ttk.Button(bottom, text="Undo Last", command=self.undo).pack(side="left", padx=6)
        ttk.Button(bottom, text="Exit", command=self.root.quit).pack(side="right")

        self.tree.bind("<Double-1>", self.toggle_select)

    # ---------------- Core Logic ----------------
    def select_folder(self):
        path = filedialog.askdirectory()
        if path:
            self.folder = Path(path)
            self.scan()

    def scan(self):
        self.files.clear()
        self.tree.delete(*self.tree.get_children())

        paths = self.folder.rglob("*") if self.recursive.get() else self.folder.iterdir()
        seen = set()

        for p in sorted(paths):
            if not p.is_file():
                continue

            date = extract_and_convert_date(p.name)
            if not date:
                continue

            new_name = f"{date}{p.suffix}"
            if new_name in seen:
                i = 1
                while f"{date}_{i}{p.suffix}" in seen:
                    i += 1
                new_name = f"{date}_{i}{p.suffix}"

            seen.add(new_name)
            self.files.append({"path": p, "new": new_name, "selected": True})
            self.tree.insert("", "end", values=("☑ " + p.name, new_name))

    def toggle_select(self, event):
        item = self.tree.identify_row(event.y)
        if not item:
            return
        idx = self.tree.index(item)
        self.files[idx]["selected"] = not self.files[idx]["selected"]
        mark = "☑ " if self.files[idx]["selected"] else "☐ "
        self.tree.item(item, values=(mark + self.files[idx]["path"].name, self.files[idx]["new"]))

    def rename(self):
        log = []
        for f in self.files:
            if not f["selected"]:
                continue
            src = f["path"]
            dst = src.with_name(f["new"])
            if dst.exists():
                continue
            src.rename(dst)
            log.append({"old": src.name, "new": dst.name})

        if log:
            with open(self.folder / UNDO_LOG, "w", encoding="utf-8") as fp:
                json.dump(log, fp, indent=2)

        messagebox.showinfo("Done", f"Renamed {len(log)} files.")
        self.scan()

    def undo(self):
        log_path = self.folder / UNDO_LOG
        if not log_path.exists():
            messagebox.showinfo("Undo", "No undo log found.")
            return

        with open(log_path, "r", encoding="utf-8") as fp:
            log = json.load(fp)

        for entry in reversed(log):
            new = self.folder / entry["new"]
            old = self.folder / entry["old"]
            if new.exists() and not old.exists():
                new.rename(old)

        log_path.unlink()
        messagebox.showinfo("Undo", "Undo completed.")
        self.scan()


# ================= RUN =================
if __name__ == "__main__":
    root = tk.Tk()
    root.geometry("780x520")
    BulkRenamerGUI(root)
    root.mainloop()
