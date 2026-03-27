from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
EXPORT_DIR = DATA_DIR / "exports"
AUDIT_LOG_PATH = DATA_DIR / "audit_log.jsonl"


def ensure_data_dirs() -> None:
    for path in (DATA_DIR, UPLOAD_DIR, EXPORT_DIR):
        path.mkdir(parents=True, exist_ok=True)
    AUDIT_LOG_PATH.touch(exist_ok=True)


def _to_jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {key: _to_jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_to_jsonable(item) for item in value]
    return value


def append_log(entry: dict[str, Any]) -> None:
    ensure_data_dirs()
    payload = {
        "logged_at": datetime.now().isoformat(timespec="seconds"),
        **_to_jsonable(entry),
    }
    with AUDIT_LOG_PATH.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def load_logs() -> list[dict[str, Any]]:
    ensure_data_dirs()
    records: list[dict[str, Any]] = []
    with AUDIT_LOG_PATH.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return records


def is_duplicate_document(supplier_name: str | None, document_number: str | None) -> bool:
    if not supplier_name or not document_number:
        return False
    supplier_name = supplier_name.strip().lower()
    document_number = document_number.strip().lower()
    for record in reversed(load_logs()):
        extracted = record.get("extracted_fields", {})
        prev_supplier = str(extracted.get("supplier_name", "")).strip().lower()
        prev_document = str(extracted.get("document_number", "")).strip().lower()
        if prev_supplier == supplier_name and prev_document == document_number:
            return True
    return False
