
import os
import json
from enum import Enum
from datetime import datetime
from hashlib import sha3_256

try:
    from plyer import notification
    PLYER_AVAILABLE = True
except Exception:
    PLYER_AVAILABLE = False

import tkinter as tk
from tkinter import filedialog, scrolledtext, messagebox

BASELINE_FILE = "baseline.json"
REPORT_FILE = "compliance_report.txt"


class ChangeType(Enum):
    MODIFIED = "Modified"
    ADDED = "Added"
    DELETED = "Deleted"


def _hash_file(path: str) -> str:
    """Return SHA3-256 of file bytes."""
    h = sha3_256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


class FileAnalyzer:
    """Analyze a single file and write human-friendly lines to a text widget or list collector."""
    def __init__(self, output_writer):
        # output_writer: callable(str) -> None. Allows decoupling from Tk widgets, easy to test.
        self._out = output_writer

    def _size_str(self, path: str) -> str:
        try:
            size = os.path.getsize(path)
            return f"{size} bytes"
        except FileNotFoundError:
            return "N/A"

    def analyze_added_file(self, path: str):
        self._out(f"[ADDED]  {path}  size={self._size_str(path)}")

    def analyze_deleted_file(self, path: str):
        self._out(f"[DELETED] {path}")

    def analyze_modified_file(self, path: str):
        self._out(f"[MODIFIED] {path}  size={self._size_str(path)}")


class BaselineManager:
    """Create, load, and verify baseline hashes for a directory tree."""
    def __init__(self, baseline_path=BASELINE_FILE):
        self.baseline_path = baseline_path
        self._baseline = {}

    def load(self):
        if os.path.exists(self.baseline_path):
            with open(self.baseline_path, "r", encoding="utf-8") as f:
                self._baseline = json.load(f)
        else:
            self._baseline = {}
        return self._baseline

    def save(self, baseline_dict):
        # Save with sorted keys for deterministic diffs
        with open(self.baseline_path, "w", encoding="utf-8") as f:
            json.dump(baseline_dict, f, indent=2, sort_keys=True)

    def build_for_directory(self, root_dir: str):
        baseline = {}
        for dirpath, _, filenames in os.walk(root_dir):
            for name in filenames:
                path = os.path.join(dirpath, name)
                try:
                    baseline[path] = _hash_file(path)
                except (PermissionError, FileNotFoundError):
                    # skip unreadable/transient files
                    continue
        return baseline

    def verify_integrity(self) -> bool:
        """Basic self-integrity check: baseline file exists and loads as valid JSON dict."""
        if not os.path.exists(self.baseline_path):
            return False
        try:
            with open(self.baseline_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return isinstance(data, dict)
        except Exception:
            return False


class FileChangeMonitor:
    """Compare current hashes vs. baseline, categorize changes, and write a compliance report."""
    def __init__(self, analyzer: FileAnalyzer, baseline_mgr: BaselineManager, report_path=REPORT_FILE):
        self.analyzer = analyzer
        self.baseline_mgr = baseline_mgr
        self.report_path = report_path

    def _notify(self, title: str, message: str):
        if PLYER_AVAILABLE:
            try:
                notification.notify(title=title, message=message, timeout=5)
            except Exception:
                pass  # do not crash if notifications fail

    def _write_report(self, lines):
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        header = [
            "="*70,
            f"Compliance Report - {ts}",
            "="*70,
        ]
        # Sort paths for stable outputs ("Bubble sort" is mentioned, but Python's sort is fine)
        sorted_lines = sorted(lines)
        report = "\n".join(header + sorted_lines) + "\n"
        with open(self.report_path, "a", encoding="utf-8") as f:
            f.write(report)

    def check(self, root_dir: str):
        if not os.path.isdir(root_dir):
            self.analyzer._out(f"[ERROR] Directory not found: {root_dir}")
            return

        # Load or initialize baseline
        prev = self.baseline_mgr.load()

        # Build current snapshot
        current = {}
        for dirpath, _, filenames in os.walk(root_dir):
            for name in filenames:
                path = os.path.join(dirpath, name)
                try:
                    current[path] = _hash_file(path)
                except (PermissionError, FileNotFoundError):
                    continue

        # Detect changes
        prev_paths = set(prev.keys())
        curr_paths = set(current.keys())

        added = curr_paths - prev_paths
        deleted = prev_paths - curr_paths
        common = curr_paths & prev_paths

        modified = {p for p in common if current[p] != prev[p]}

        # Analyze & output
        report_lines = []
        for p in sorted(added):
            self.analyzer.analyze_added_file(p)
            report_lines.append(f"{ChangeType.ADDED.value}: {p}")
        for p in sorted(deleted):
            self.analyzer.analyze_deleted_file(p)
            report_lines.append(f"{ChangeType.DELETED.value}: {p}")
        for p in sorted(modified):
            self.analyzer.analyze_modified_file(p)
            report_lines.append(f"{ChangeType.MODIFIED.value}: {p}")

        # Notify if anything changed
        total_changes = len(added) + len(deleted) + len(modified)
        if total_changes:
            self._notify("File Change Alert", f"Added: {len(added)}, Deleted: {len(deleted)}, Modified: {len(modified)}")
            self._write_report(report_lines)

        # Save updated baseline
        self.baseline_mgr.save(current)

        # Baseline integrity self-check
        if not self.baseline_mgr.verify_integrity():
            self._notify("Baseline Integrity Warning", "Baseline file appears to be missing or corrupted.")

        if total_changes == 0:
            self.analyzer._out("No changes detected. Baseline up to date.")


class GUIApplication:
    """Tkinter GUI wrapper around the monitor and analyzer."""
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("File Integrity Monitoring (SHA3-256)")
        self.root.geometry("900x600")

        self.selected_dir = tk.StringVar(value="")

        # Top controls
        top = tk.Frame(root)
        top.pack(fill="x", padx=10, pady=10)

        tk.Label(top, text="Directory:").pack(side="left")
        self.dir_entry = tk.Entry(top, textvariable=self.selected_dir, width=80)
        self.dir_entry.pack(side="left", padx=5)

        tk.Button(top, text="Browse", command=self.browse_dir).pack(side="left", padx=5)
        tk.Button(top, text="Run Integrity Check", command=self.run_check).pack(side="left", padx=5)
        tk.Button(top, text="Clear Output", command=self.clear_output).pack(side="left", padx=5)
        tk.Button(top, text="Exit", command=root.quit).pack(side="right", padx=5)

        # Output
        self.output = scrolledtext.ScrolledText(root, wrap="word", height=25)
        self.output.pack(fill="both", expand=True, padx=10, pady=10)

        # Plug analyzer and monitor
        self.analyzer = FileAnalyzer(self._write_line)
        self.baseline_mgr = BaselineManager(BASELINE_FILE)
        self.monitor = FileChangeMonitor(self.analyzer, self.baseline_mgr, REPORT_FILE)

        self._write_line("Ready. Choose a directory and click 'Run Integrity Check'.")

    def _write_line(self, text: str):
        self.output.insert("end", text + "\n")
        self.output.see("end")

    def browse_dir(self):
        path = filedialog.askdirectory()
        if path:
            self.selected_dir.set(path)

    def run_check(self):
        path = self.selected_dir.get().strip()
        if not path:
            messagebox.showwarning("No directory", "Please select a directory.")
            return
        self._write_line(f"=== Checking integrity of: {path} ===")
        self.monitor.check(path)
        self._write_line(f"=== Done ===")

    def clear_output(self):
        self.output.delete("1.0", "end")


def main():
    root = tk.Tk()
    app = GUIApplication(root)
    root.mainloop()


if __name__ == "__main__":
    main()
