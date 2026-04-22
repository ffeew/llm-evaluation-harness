import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from llm_eval_harness.dataset import load_test_cases
from llm_eval_harness.errors import DatasetValidationError


class DatasetTests(unittest.TestCase):
    def test_rejects_duplicate_ids(self) -> None:
        content = '{"id":"q1","input":"a","expected":"b"}\n{"id":"q1","input":"c","expected":"d"}\n'
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "cases.jsonl"
            path.write_text(content, encoding="utf-8")
            with self.assertRaises(DatasetValidationError):
                load_test_cases(path)

    def test_rejects_missing_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "cases.jsonl"
            path.write_text('{"id":"q1","input":"a"}\n', encoding="utf-8")
            with self.assertRaises(DatasetValidationError):
                load_test_cases(path)

    def test_rejects_empty_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "cases.jsonl"
            path.write_text("", encoding="utf-8")
            with self.assertRaises(DatasetValidationError):
                load_test_cases(path)

    def test_rejects_invalid_json_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "cases.jsonl"
            path.write_text('{"id":"q1","input":"a","expected":"b"\n', encoding="utf-8")
            with self.assertRaises(DatasetValidationError):
                load_test_cases(path)
