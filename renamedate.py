#!/usr/bin/env python3
"""
bulk_renamer_gui.py

Features:
- GUI (Tkinter) to preview and rename multiple files in a folder
- Extracts DDMMYYYY (8-digit) date from filenames and converts to YYYYMMDD
- Preview mode (no changes) and Rename (apply changes)
- Undo last rename (uses rename_log.json stored in target folder)
- Recursive option
- Optional drag-and-drop if tkinterdnd2 is installed (fallback to folder picker)

How to run:
  python bulk_renamer_gui.py
"""
import os
import re
import json
import traceback
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

# Try to import tkinterdnd2 for drag-and-drop support. If not available, continue without it.
try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    DND_AVAILABLE = True
except Exception:
    DND_AVAILABLE = False

UNDO_LOG_FILENAME = "rename_log.json"


def extract_and_convert_date(filename):
    """Return 'YYYYMMDD' if pattern ddmmyyyy found, otherwise None."""
    m = re.search(r'(\d{2})(\d{2})(\d{4})', filename)
    if not m:
        return None
    dd, mm, yyyy = m.groups()
    return f"{yyyy}{mm}{dd}"


def scan_folder(folder: Path, recursive: bool):
    """Return list of Path objects (files) inside folder (non-hidden)."""
    if recursive:
        return [p for p in folder.rglob('*') if p.is_file()]
    else:
        return [p for p in folder.iterdir() if p.is_file()]


class BulkRenamerGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Bulk Date Renamer")
        if DND_AVAILABLE:
            # If using tkinterdnd2, root is already a TkinterDnD.Tk instance
            pass

        self.folder_path = tk.StringVar()
        self.recursive = tk.BooleanVar(value=False)

        self.files = []  # list of dicts: {'path': Path, 'new_name': str or None, 'selected': Bool}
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
            ttk.Label(frm, text="(You can also drag & drop a folder onto the box below)").pack(anchor='w')
            # enable drop on the entry
            self.folder_entry.drop_target_register(DND_FILES)
            self.folder_entry.dnd_bind('<<Drop>>', self._on_drop)
        else:
            ttk.Label(frm, text="(Drag-and-drop requires optional package tkinterdnd2; fallback to Select Folder)").pack(anchor='w')

        options_row = ttk.Frame(frm)
        options_row.pack(fill='x', pady=(6,6))
        ttk.Checkbutton(options_row, text="Recursive", variable=self.recursive).pack(side='left')
        ttk.Button(options_row, text="Scan / Preview", command=self.scan_and_preview).pack(side='left', padx=(10,0))

        # Treeview for preview
        self.tree = ttk.Treeview(frm, columns=("old", "new"), show='headings', selectmode='extended', height=15)
        self.tree.heading("old", text="Current filename")
        self.tree.heading("new", text="Proposed new filename")
        self.tree.column("old", width=380)
        self.tree.column("new", width=220)
        self.tree.pack(fill='both', expand=True)

        # Add vertical scrollbar
        vsb = ttk.Scrollbar(self.tree.master, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.place(relx=1.0, rely=0, anchor='ne', relheight=1.0)

        # Bottom controls
        bottom = ttk.Frame(frm)
        bottom.pack(fill='x', pady=(8,0))
        ttk.Button(bottom, text="Rename Selected", command=self.rename_selected).pack(side='left')
        ttk.Button(bottom, text="Undo Last", command=self.undo_last).pack(side='left', padx=(6,0))
        ttk.Button(bottom, text="Refresh", command=self.scan_and_preview).pack(side='right')
        ttk.Button(bottom, text="Exit", command=self.root.destroy).pack(side='right', padx=(6,0))

        # Info label
        self.info_label = ttk.Label(frm, text="Load a folder and click Scan / Preview.", foreground="blue")
        self.info_label.pack(fill='x', pady=(6,0))

        # Bind double-click to toggle selection
        self.tree.bind("<Double-1>", self._on_double_click)

    def _on_drop(self, event):
        """Handle drop from tkinterdnd2 (DND_FILES) — event.data may be a string with path(s)."""
        data = event.data
        # data may come quoted; split if multiple
        # Example: '{C:\path\to\folder}'
        # we take the first path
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

        # Build data list
        data = []
        seen_newnames = {}
        for p in sorted(files):
            new_date = extract_and_convert_date(p.name)
            if new_date:
                new_name = f"{new_date}{p.suffix}"
            else:
                new_name = None
            # check conflict with existing file
            conflict = False
            if new_name:
                target = folder_p / new_name
                # if target exists and is not the same file, it's a conflict
                if target.exists() and target.resolve() != p.resolve():
                    # we will mark as conflict and plan to suggest suffix later
                    conflict = True
                    # propose with suffix number to preview
                    i = 1
                    candidate = folder_p / f"{new_date}_{i}{p.suffix}"
                    while candidate.exists() or f"{candidate.name}" in seen_newnames:
                        i += 1
                        candidate = folder_p / f"{new_date}_{i}{p.suffix}"
                    new_name = candidate.name
            # If multiple files would map to same new name (within preview), disambiguate
            if new_name:
                if new_name in seen_newnames:
                    # find a suffix not used yet
                    i = 1
                    base = new_name.rsplit('.',1)[0]
                    ext = p.suffix
                    candidate = f"{base}_{i}{ext}"
                    while candidate in seen_newnames or (folder_p / candidate).exists():
                        i += 1
                        candidate = f"{base}_{i}{ext}"
                    new_name = candidate
                seen_newnames[new_name] = True

            data.append({'path': p, 'old': p.name, 'new': new_name, 'selected': True, 'conflict': conflict})

        self.files = data
        self._refresh_tree()
        self.info_label.config(text=f"Scanned {len(self.files)} files. Double-click a row to toggle selection.")

    def _refresh_tree(self):
        # clear tree
        for r in self.tree.get_children():
            self.tree.delete(r)
        for i, item in enumerate(self.files):
            new_display = item['new'] or "(no date found — skipped)"
            tags = ()
            if not item['new']:
                tags = ('nodate',)
            elif item.get('conflict'):
                tags = ('conflict',)
            # show selection by prefix marker for clarity
            sel_mark = "☑ " if item['selected'] else "☐ "
            self.tree.insert('', 'end', iid=str(i), values=(sel_mark + item['old'], new_display), tags=tags)

        # tag styling
        self.tree.tag_configure('nodate', foreground='gray')
        self.tree.tag_configure('conflict', foreground='orange')

    def _on_double_click(self, event):
        # Toggle selection of clicked row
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
        # Build list of selected items with new names
        to_rename = [f for f in self.files if f['selected'] and f['new']]
        if not to_rename:
            messagebox.showinfo("Nothing selected", "No files selected for renaming (or no date found).")
            return

        # Confirm with user (preview)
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
                # Final safety: if destination exists, disambiguate with suffix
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

        # Write undo log
        if performed:
            log_path = folder / UNDO_LOG_FILENAME
            # store as list of dicts plus a timestamp
            record = {'performed': performed}
            try:
                with open(log_path, 'w', encoding='utf-8') as f:
                    json.dump(record, f, indent=2)
            except Exception as e:
                messagebox.showwarning("Log write failed", f"Renamed files but could not write undo log:\n{e}")

        # Report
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

        # Undo in reverse order
        errors = []
        undone = 0
        for entry in reversed(performed):
            old = self.current_folder / entry['old']
            new = self.current_folder / entry['new']
            try:
                # If 'new' exists and old doesn't, move it back
                if new.exists() and not old.exists():
                    new.replace(old)  # atomic where possible
                    undone += 1
                else:
                    # can't undo (missing, or old exists)
                    errors.append((entry, "target missing or original exists"))
            except Exception as e:
                errors.append((entry, str(e)))

        if not errors:
            # remove undo log after successful undo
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
