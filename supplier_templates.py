from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_PATH = BASE_DIR / "supplier_templates.json"


DEFAULT_TEMPLATES: dict[str, Any] = {
    "Atlas Copco (India) Ltd": {
        "aliases": [
            "ATLAS COPCO (INDIA) PRIVATE LIMITED",
            "ATLAS COPCO (INDIA) PRIVATE LTD",
            "ATLAS COPCO (INDIA) LTD",
            "ATLAS COPCO"
        ],
        "field_patterns": {
            "supplier_name": [
                r"(Atlas Copco \(India\) Private (?:Limited|Ltd)\.?)"
            ],
            "document_type": [
                r"\bCredit Note\b"
            ],
            "document_number": [
                r"(?:Invoice No\.?|Credit Note No\.?)\s*[\n\r\s:.-]+([A-Z]{1,4}\d{6,})",
                r"\b(CK\d{10,})\b"
            ],
            "document_date": [
                r"(?:Invoice Date|Credit Note Date)\s*[\n\r\s:.-]+(\d{2}[./-]\d{2}[./-]\d{4})"
            ],
            "po_number": [
                r"(?:Purchase Order No\.?)\s*[\n\r\s:.-]+([A-Z0-9/\-]+)"
            ],
            "original_invoice_number": [
                r"(?:Original Invoice No\.?)\s*[\n\r\s:.-]+([A-Z]{1,4}\d{6,})"
            ],
            "original_invoice_date": [
                r"(?:Original Invoice date|Original Invoice Date)\s*[\n\r\s:.-]+(\d{2}[./-]\d{2}[./-]\d{4})"
            ],
            "item_description": [
                r"\d{6,}\s+([A-Z0-9\-\+\/\s]{4,}?)\s+\d+(?:\.\d+)?\s+(?:PC|PCS|NOS|EA|SET|KG)\s+[0-9,]+\.\d{2}\s+[0-9,]+\.\d{2}"
            ],
            "hsn_sac": [
                r"HSN/SAC Code\s*[:\-]?\s*([0-9A-Z]{4,})"
            ],
            "quantity": [
                r"\d{6,}\s+[A-Z0-9\-\+\/\s]{4,}?\s+(\d+(?:\.\d+)?)\s+(?:PC|PCS|NOS|EA|SET|KG)\s+[0-9,]+\.\d{2}\s+[0-9,]+\.\d{2}"
            ],
            "unit": [
                r"\d{6,}\s+[A-Z0-9\-\+\/\s]{4,}?\s+\d+(?:\.\d+)?\s+(PC|PCS|NOS|EA|SET|KG)\s+[0-9,]+\.\d{2}\s+[0-9,]+\.\d{2}"
            ],
            "taxable_value": [
                r"Subtotal\s*([0-9,]+\.\d{2})",
                r"\d{6,}\s+[A-Z0-9\-\+\/\s]{4,}?\s+\d+(?:\.\d+)?\s+(?:PC|PCS|NOS|EA|SET|KG)\s+[0-9,]+\.\d{2}\s+([0-9,]+\.\d{2})"
            ],
            "cgst": [
                r"CGST(?:\s*\(\d+%?\))?\s*[:\-]?\s*([0-9,]+\.\d{2})"
            ],
            "sgst": [
                r"SGST(?:\s*\(\d+%?\))?\s*[:\-]?\s*([0-9,]+\.\d{2})"
            ],
            "grand_total": [
                r"Grand Total\s*([0-9,]+\.\d{2})"
            ]
        }
    }
}


def ensure_templates_file() -> None:
    if not TEMPLATES_PATH.exists():
        TEMPLATES_PATH.write_text(json.dumps(DEFAULT_TEMPLATES, indent=2), encoding="utf-8")


def load_templates() -> dict[str, Any]:
    ensure_templates_file()
    with TEMPLATES_PATH.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def save_templates(payload: dict[str, Any]) -> None:
    TEMPLATES_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def find_matching_template(raw_text: str) -> tuple[str | None, dict[str, Any] | None]:
    templates = load_templates()
    lowered = raw_text.lower()
    for supplier_name, template in templates.items():
        aliases = [supplier_name, *template.get("aliases", [])]
        if any(alias.lower() in lowered for alias in aliases):
            return supplier_name, template
    return None, None


def build_template_from_review(reviewed_fields: dict[str, Any]) -> dict[str, Any]:
    supplier_name = reviewed_fields.get("supplier_name") or "New Supplier"
    document_number = reviewed_fields.get("document_number") or ""
    item_description = reviewed_fields.get("item_description") or ""
    unit = reviewed_fields.get("unit") or ""
    return {
        supplier_name: {
            "aliases": [supplier_name.upper()],
            "field_patterns": {
                "supplier_name": [re.escape(str(supplier_name))],
                "document_number": [re.escape(str(document_number))] if document_number else [],
                "item_description": [re.escape(str(item_description))] if item_description else [],
                "unit": [re.escape(str(unit))] if unit else [],
            },
        }
    }


def upsert_template(reviewed_fields: dict[str, Any]) -> dict[str, Any]:
    templates = load_templates()
    new_template = build_template_from_review(reviewed_fields)
    templates.update(new_template)
    save_templates(templates)
    return new_template
