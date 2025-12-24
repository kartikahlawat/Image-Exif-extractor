
import os
import re
import json
import traceback
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

# Optional drag & drop
try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    DND_AVAILABLE = True
except Exception:
    DND_AVAILABLE = False

UNDO_LOG_FILENAME = "rename_log.json"

def extract_and_convert_date(filename):

    name = filename

    # 1) contiguous YYYYMMDD
    m = re.search(r'(?<!\d)(20\d{2}|19\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)', name)
    if m:
        return m.group(1) + m.group(2) + m.group(3)

    # 2) contiguous 8-digit that looks like DDMMYYYY (common in your examples)
    m = re.search(r'(?<!\d)(\d{2})(\d{2})(\d{4})(?!\d)', name)
    if m:
        dd, mm, yyyy = m.groups()
        # basic sanity check for month/day
        if 1 <= int(mm) <= 12 and 1 <= int(dd) <= 31:
            return f"{yyyy}{mm}{dd}"

    # 3) separated formats like DD-MM-YYYY or DD_MM_YYYY or DD.MM.YYYY
    m = re.search(r'(\d{2})[.\-_\s](\d{2})[.\-_\s](\d{4})', name)
    if m:
        a, b, c = m.groups()
        # decide if it's DD-MM-YYYY or YYYY-MM-DD by checking c length 4
        # We assume a=DD, b=MM, c=YYYY for filenames like 07-02-2023
        dd, mm, yyyy = a, b, c
        if 1 <= int(mm) <= 12 and 1 <= int(dd) <= 31:
            return f"{yyyy}{mm}{dd}"
        # If it looks like YYYY-MM-DD (a is year)
        if 1000 <= int(a) <= 2999 and 1 <= int(b) <= 12 and 1 <= int(c) <= 31:
            return f"{a}{b:0>2}{c:0>2}"

    # 4) look for patterns where an 8-digit date has separators like "2608-2022" (rare): not handled specifically
    # If nothing matched, return None
    return None


def scan_folder(folder: Path, recursive: bool):
    if recursive:
        return [p for p in folder.rglob('*') if p.is_file()]
    else:
        return [p for p in folder.iterdir() if p.is_file()]

class BulkRenamerGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Bulk Date Renamer (fixed extraction)")
        self.folder_path = tk.StringVar()
        self.recursive = tk.BooleanVar(value=False)
        self.files = []
        self.current_folder = None
        self._build_ui()

    def _build_ui(self):
        frm = ttk.Frame(self.root, padding=10)
        frm.pack(fill='both', expand=True)

        top_row = ttk.Frame(frm)
        top_row.pack(fill='x', pady=(0,8))

        ttk.Label(top_row, text="Folder:").pack(side='left')
        self.folder_entry = ttk.Entry(top_row, textvariable=self.folder_path, width=60)
        self.folder_entry.pack(side='left', padx=(5,5), expand=True, fill='x')

        btn_browse = ttk.Button(top_row, text="Select Folder", command=self.browse_folder)
        btn_browse.pack(side='left', padx=(5,0))

        if DND_AVAILABLE:
            self.folder_entry.drop_target_register(DND_FILES)
            self.folder_entry.dnd_bind('<<Drop>>', self._on_drop)

        options_row = ttk.Frame(frm)
        options_row.pack(fill='x', pady=(6,6))
        ttk.Checkbutton(options_row, text="Recursive", variable=self.recursive).pack(side='left')
        ttk.Button(options_row, text="Scan / Preview", command=self.scan_and_preview).pack(side='left', padx=(10,0))

        self.tree = ttk.Treeview(frm, columns=("old", "new"), show='headings', selectmode='extended', height=15)
        self.tree.heading("old", text="Current filename")
        self.tree.heading("new", text="Proposed new filename")
        self.tree.column("old", width=380)
        self.tree.column("new", width=220)
        self.tree.pack(fill='both', expand=True)

        vsb = ttk.Scrollbar(self.tree.master, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.place(relx=1.0, rely=0, anchor='ne', relheight=1.0)

        bottom = ttk.Frame(frm)
        bottom.pack(fill='x', pady=(8,0))
        ttk.Button(bottom, text="Rename Selected", command=self.rename_selected).pack(side='left')
        ttk.Button(bottom, text="Undo Last", command=self.undo_last).pack(side='left', padx=(6,0))
        ttk.Button(bottom, text="Refresh", command=self.scan_and_preview).pack(side='right')
        ttk.Button(bottom, text="Exit", command=self.root.destroy).pack(side='right', padx=(6,0))

        self.info_label = ttk.Label(frm, text="Load a folder and click Scan / Preview.", foreground="blue")
        self.info_label.pack(fill='x', pady=(6,0))

        self.tree.bind("<Double-1>", self._on_double_click)

    def _on_drop(self, event):
        data = event.data
        paths = self.root.tk.splitlist(data)
        if paths:
            p = paths[0]
            self.folder_path.set(p)
            self.scan_and_preview()

    def browse_folder(self):
        folder = filedialog.askdirectory()
        if folder:
            self.folder_path.set(folder)
            self.scan_and_preview()

    def scan_and_preview(self):
        folder = self.folder_path.get().strip()
        if not folder:
            messagebox.showinfo("Select folder", "Please select a folder first.")
            return
        folder_p = Path(folder)
        if not folder_p.exists() or not folder_p.is_dir():
            messagebox.showerror("Invalid folder", f"Folder does not exist:\n{folder}")
            return

        self.current_folder = folder_p
        try:
            files = scan_folder(folder_p, self.recursive.get())
        except Exception as e:
            messagebox.showerror("Scan error", f"Could not list files:\n{e}")
            return

        data = []
        seen_newnames = {}
        for p in sorted(files):
            new_date = extract_and_convert_date(p.name)
            if new_date:
                new_name = f"{new_date}{p.suffix}"
            else:
                new_name = None

            conflict = False
            if new_name:
                target = folder_p / new_name
                if target.exists() and target.resolve() != p.resolve():
                    conflict = True
                    i = 1
                    candidate = folder_p / f"{new_date}_{i}{p.suffix}"
                    while candidate.exists() or candidate.name in seen_newnames:
                        i += 1
                        candidate = folder_p / f"{new_date}_{i}{p.suffix}"
                    new_name = candidate.name

            if new_name and new_name in seen_newnames:
                i = 1
                base = new_name.rsplit('.',1)[0]
                ext = p.suffix
                candidate = f"{base}_{i}{ext}"
                while candidate in seen_newnames or (folder_p / candidate).exists():
                    i += 1
                    candidate = f"{base}_{i}{ext}"
                new_name = candidate

            if new_name:
                seen_newnames[new_name] = True

            data.append({'path': p, 'old': p.name, 'new': new_name, 'selected': True, 'conflict': conflict})

        self.files = data
        self._refresh_tree()
        self.info_label.config(text=f"Scanned {len(self.files)} files. Double-click a row to toggle selection.")

    def _refresh_tree(self):
        for r in self.tree.get_children():
            self.tree.delete(r)
        for i, item in enumerate(self.files):
            new_display = item['new'] or "(no date found — skipped)"
            tags = ()
            if not item['new']:
                tags = ('nodate',)
            elif item.get('conflict'):
                tags = ('conflict',)
            sel_mark = "☑ " if item['selected'] else "☐ "
            self.tree.insert('', 'end', iid=str(i), values=(sel_mark + item['old'], new_display), tags=tags)
        self.tree.tag_configure('nodate', foreground='gray')
        self.tree.tag_configure('conflict', foreground='orange')

    def _on_double_click(self, event):
        item = self.tree.identify_row(event.y)
        if not item:
            return
        idx = int(item)
        self.files[idx]['selected'] = not self.files[idx]['selected']
        self._refresh_tree()

    def rename_selected(self):
        if not self.current_folder:
            messagebox.showinfo("No folder", "Please select/scan a folder first.")
            return
        to_rename = [f for f in self.files if f['selected'] and f['new']]
        if not to_rename:
            messagebox.showinfo("Nothing selected", "No files selected for renaming (or no date found).")
            return

        preview_lines = "\n".join([f"{f['old']}  →  {f['new']}" for f in to_rename[:200]])
        if len(to_rename) > 200:
            preview_lines += f"\n... and {len(to_rename)-200} more"
        resp = messagebox.askyesno("Confirm rename", f"Preview (first 200):\n\n{preview_lines}\n\nProceed with renaming the selected files?")
        if not resp:
            return

        folder = self.current_folder
        performed = []
        errors = []
        for item in to_rename:
            src = item['path']
            dst = folder / item['new']
            try:
                if dst.exists() and dst.resolve() != src.resolve():
                    i = 1
                    base = dst.stem
                    ext = dst.suffix
                    candidate = folder / f"{base}_{i}{ext}"
                    while candidate.exists():
                        i += 1
                        candidate = folder / f"{base}_{i}{ext}"
                    dst = candidate
                src.rename(dst)
                performed.append({'old': str(src.name), 'new': str(dst.name)})
            except Exception as e:
                errors.append((str(src.name), str(e)))
                traceback.print_exc()

        if performed:
            log_path = folder / UNDO_LOG_FILENAME
            record = {'performed': performed}
            try:
                with open(log_path, 'w', encoding='utf-8') as f:
                    json.dump(record, f, indent=2)
            except Exception as e:
                messagebox.showwarning("Log write failed", f"Renamed files but could not write undo log:\n{e}")

        summary = f"Renamed {len(performed)} files."
        if errors:
            summary += f"\n{len(errors)} errors occurred."
        messagebox.showinfo("Done", summary)
        self.scan_and_preview()

    def undo_last(self):
        if not self.current_folder:
            messagebox.showinfo("No folder", "Please select/scan a folder first.")
            return
        log_path = self.current_folder / UNDO_LOG_FILENAME
        if not log_path.exists():
            messagebox.showinfo("No undo log", f"No undo log found at: {log_path}")
            return
        try:
            with open(log_path, 'r', encoding='utf-8') as f:
                record = json.load(f)
        except Exception as e:
            messagebox.showerror("Read error", f"Could not read undo log:\n{e}")
            return

        performed = record.get('performed', [])
        if not performed:
            messagebox.showinfo("Nothing to undo", "Undo log is empty.")
            return

        errors = []
        undone = 0
        for entry in reversed(performed):
            old = self.current_folder / entry['old']
            new = self.current_folder / entry['new']
            try:
                if new.exists() and not old.exists():
                    new.replace(old)
                    undone += 1
                else:
                    errors.append((entry, "target missing or original exists"))
            except Exception as e:
                errors.append((entry, str(e)))

        if not errors:
            try:
                log_path.unlink()
            except Exception:
                pass

        msg = f"Undone {undone} rename(s)."
        if errors:
            msg += f"\n{len(errors)} entries failed to undo."
        messagebox.showinfo("Undo result", msg)
        self.scan_and_preview()

def main():
    if DND_AVAILABLE:
        root = TkinterDnD.Tk()
    else:
        root = tk.Tk()
    app = BulkRenamerGUI(root)
    root.geometry("760x520")
    root.mainloop()

if __name__ == "__main__":
    main()
