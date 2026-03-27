from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from audit_log import EXPORT_DIR, append_log, ensure_data_dirs
from extractor import ExtractedDocument, extract_document
from rules_engine import VoucherDraft, build_voucher
from tally_xml import voucher_to_tally_xml


ensure_data_dirs()


def process_saved_file(path: Path) -> dict[str, Any]:
    parsed: ExtractedDocument = extract_document(path)
    voucher: VoucherDraft = build_voucher(parsed)
    xml = voucher_to_tally_xml(voucher)
    xml_path = EXPORT_DIR / f"{path.stem}.xml"
    json_path = EXPORT_DIR / f"{path.stem}.json"
    xml_path.write_text(xml, encoding="utf-8")
    json_path.write_text(
        json.dumps(
            {
                "extracted_fields": parsed.to_dict(),
                "voucher": voucher.to_dict(),
                "xml_path": str(xml_path),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    append_log(
        {
            "uploaded_file": path.name,
            "extracted_fields": parsed.to_dict(),
            "final_mapped_voucher": voucher.to_dict(),
            "success": True,
            "xml_path": str(xml_path),
        }
    )
    return {
        "uploaded_file": path.name,
        "extracted_fields": parsed.to_dict(),
        "voucher": voucher.to_dict(),
        "tally_xml": xml,
        "xml_path": str(xml_path),
        "json_path": str(json_path),
    }
