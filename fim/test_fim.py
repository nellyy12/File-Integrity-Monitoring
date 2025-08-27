
import os
import tempfile
import unittest
from io import StringIO

# Import from the fim_app in the same directory
import importlib.util
import sys
from pathlib import Path

APP_PATH = Path(__file__).resolve().parent / "fim_app.py"
spec = importlib.util.spec_from_file_location("fim_app", APP_PATH)
fim_app = importlib.util.module_from_spec(spec)
sys.modules["fim_app"] = fim_app
spec.loader.exec_module(fim_app)


class OutputCollector:
    def __init__(self):
        self.lines = []

    def __call__(self, text: str):
        self.lines.append(text)

    def getvalue(self):
        return "\n".join(self.lines)


class TestFileAnalyzer(unittest.TestCase):
    def setUp(self):
        self.out = OutputCollector()
        self.analyzer = fim_app.FileAnalyzer(self.out)

    def test_analyze_added_file(self):
        with tempfile.NamedTemporaryFile(delete=False) as tf:
            tf.write(b"hello")
            path = tf.name
        try:
            self.analyzer.analyze_added_file(path)
            text = self.out.getvalue()
            self.assertIn("[ADDED]", text)
            self.assertIn(path, text)
            self.assertIn("bytes", text)
        finally:
            os.unlink(path)

    def test_analyze_deleted_file(self):
        # simulate a deleted file by passing a path that doesn't exist
        path = os.path.join(tempfile.gettempdir(), "nonexistent_foo_bar.baz")
        self.analyzer.analyze_deleted_file(path)
        text = self.out.getvalue()
        self.assertIn("[DELETED]", text)
        self.assertIn(path, text)

    def test_analyze_modified_file(self):
        with tempfile.NamedTemporaryFile(delete=False) as tf:
            tf.write(b"world")
            path = tf.name
        try:
            self.analyzer.analyze_modified_file(path)
            text = self.out.getvalue()
            self.assertIn("[MODIFIED]", text)
            self.assertIn(path, text)
            self.assertIn("bytes", text)
        finally:
            os.unlink(path)


class TestEndToEnd(unittest.TestCase):
    def test_monitor_changes(self):
        # Create a temporary directory with files
        with tempfile.TemporaryDirectory() as tmpdir:
            # Prepare baselines in a separate working directory to avoid polluting cwd
            cwd = os.getcwd()
            os.chdir(tmpdir)
            try:
                # Create files
                p1 = Path(tmpdir) / "a.txt"
                p2 = Path(tmpdir) / "b.txt"
                p1.write_text("aaa", encoding="utf-8")
                p2.write_text("bbb", encoding="utf-8")

                out = OutputCollector()
                analyzer = fim_app.FileAnalyzer(out)
                baseline_mgr = fim_app.BaselineManager()
                monitor = fim_app.FileChangeMonitor(analyzer, baseline_mgr)

                # First run creates baseline; no changes expected
                monitor.check(tmpdir)
                self.assertIn("Baseline up to date", out.getvalue())

                # Modify and delete and add
                out.lines.clear()
                p1.write_text("aaa_modified", encoding="utf-8")   # modified
                p2.unlink()                                        # deleted
                (Path(tmpdir) / "c.txt").write_text("ccc", encoding="utf-8")  # added

                monitor.check(tmpdir)
                txt = out.getvalue()
                self.assertIn("[ADDED]", txt)
                self.assertIn("[DELETED]", txt)
                self.assertIn("[MODIFIED]", txt)
            finally:
                os.chdir(cwd)


if __name__ == "__main__":
    unittest.main()
