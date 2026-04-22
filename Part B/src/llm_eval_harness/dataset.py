"""Load and validate JSONL test case datasets."""

import json
from pathlib import Path

from llm_eval_harness.errors import DatasetValidationError
from llm_eval_harness.models import TestCase

REQUIRED_FIELDS = ("id", "input", "expected")


def load_test_cases(path: str | Path) -> list[TestCase]:
    """Load validated test cases from a JSONL file."""
    input_path = Path(path)
    if not input_path.exists():
        raise DatasetValidationError(f"Input file does not exist: {input_path}")

    cases: list[TestCase] = []
    seen_ids: set[str] = set()

    with input_path.open("r", encoding="utf-8") as handle:
        for line_number, raw_line in enumerate(handle, start=1):
            line = raw_line.strip()
            if not line:
                raise DatasetValidationError(
                    f"Line {line_number}: blank lines are not allowed in the JSONL file."
                )

            try:
                record: object = json.loads(line)
            except json.JSONDecodeError as exc:
                raise DatasetValidationError(
                    f"Line {line_number}: invalid JSON: {exc.msg}."
                ) from exc

            if not isinstance(record, dict):
                raise DatasetValidationError(
                    f"Line {line_number}: each JSONL entry must be an object."
                )

            for field_name in REQUIRED_FIELDS:
                if field_name not in record:
                    raise DatasetValidationError(
                        f"Line {line_number}: missing required field '{field_name}'."
                    )
                if not isinstance(record[field_name], str):
                    raise DatasetValidationError(
                        f"Line {line_number}: field '{field_name}' must be a string."
                    )
                if not record[field_name].strip():
                    raise DatasetValidationError(
                        f"Line {line_number}: field '{field_name}' must not be empty."
                    )

            case_id = record["id"].strip()
            if case_id in seen_ids:
                raise DatasetValidationError(f"Line {line_number}: duplicate case id '{case_id}'.")

            seen_ids.add(case_id)
            cases.append(
                TestCase(
                    case_id=case_id,
                    input_text=record["input"].strip(),
                    expected_text=record["expected"].strip(),
                )
            )

    if not cases:
        raise DatasetValidationError("Input JSONL file did not contain any test cases.")

    return cases
