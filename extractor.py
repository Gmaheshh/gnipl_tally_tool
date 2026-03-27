from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

try:
    from PIL import Image
except Exception:  # pragma: no cover
    Image = None

from classifier import classify_document, document_type_label
from supplier_templates import find_matching_template

try:
    import pytesseract
except Exception:  # pragma: no cover
    pytesseract = None

try:
    from pdf2image import convert_from_path
except Exception:  # pragma: no cover
    convert_from_path = None

try:
    from pypdf import PdfReader
except Exception:  # pragma: no cover
    PdfReader = None


DATE_PATTERNS = [
    r"\b\d{2}[-/]\d{2}[-/]\d{4}\b",
    r"\b\d{2}\.\d{2}\.\d{4}\b",
    r"\b\d{4}[-/]\d{2}[-/]\d{2}\b",
]


@dataclass
class ExtractedItem:
    description: str | None = None
    hsn_sac: str | None = None
    quantity: float | None = None
    unit: str | None = None
    taxable_value: float | None = None


@dataclass
class ExtractedDocument:
    supplier_name: str | None = None
    supplier_gstin: str | None = None
    document_type: str = "other"
    document_type_label: str = "Other"
    document_number: str | None = None
    document_date: str | None = None
    po_number: str | None = None
    original_invoice_number: str | None = None
    original_invoice_date: str | None = None
    item_description: str | None = None
    hsn_sac: str | None = None
    quantity: float | None = None
    unit: str | None = None
    taxable_value: float | None = None
    cgst: float | None = None
    sgst: float | None = None
    igst: float | None = None
    grand_total: float | None = None
    items: list[ExtractedItem] = field(default_factory=list)
    raw_text: str = ""
    warnings: list[str] = field(default_factory=list)
    source_file: str | None = None
    field_confidence: dict[str, str] = field(default_factory=dict)
    matched_template: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["items"] = [asdict(item) for item in self.items]
        return payload


def extract_document(file_path: str | Path) -> ExtractedDocument:
    path = Path(file_path)
    raw_text = extract_raw_text(path)
    document_type = classify_document(raw_text)

    parsed = ExtractedDocument(
        document_type=document_type,
        document_type_label=document_type_label(document_type),
        raw_text=raw_text,
        source_file=path.name,
    )
    _apply_template_extraction(parsed, raw_text)
    _apply_regex_extraction(parsed, raw_text)
    _post_process(parsed)
    return parsed


def extract_raw_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        text = _extract_pdf_text(path)
        if text.strip():
            return text
        return _ocr_pdf(path)
    if suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}:
        return _ocr_image(path)
    return path.read_text(encoding="utf-8", errors="ignore")


def _extract_pdf_text(path: Path) -> str:
    if PdfReader is None:
        return ""
    try:
        reader = PdfReader(str(path))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(pages)
    except Exception:
        return ""


def _ocr_pdf(path: Path) -> str:
    if convert_from_path is None or pytesseract is None:
        return ""
    try:
        pages = convert_from_path(str(path), dpi=250)
    except Exception:
        return ""
    extracted_pages = []
    for page in pages:
        extracted_pages.append(pytesseract.image_to_string(page))
    return "\n".join(extracted_pages)


def _ocr_image(path: Path) -> str:
    if pytesseract is None or Image is None:
        return ""
    try:
        with Image.open(path) as image:
            return pytesseract.image_to_string(image)
    except Exception:
        return ""


def _extract_number(text: str) -> float | None:
    cleaned = text.replace(",", "").strip()
    try:
        return round(float(cleaned), 2)
    except ValueError:
        return None


def _find_value(patterns: list[str], text: str, flags: int = re.IGNORECASE) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, text, flags)
        if match:
            if match.groups():
                return next((group for group in match.groups() if group), match.group(0))
            return match.group(0)
    return None


def _find_amount(label_patterns: list[str], text: str) -> float | None:
    value = _find_value(label_patterns, text)
    return _extract_number(value) if value else None


def _set_field(parsed: ExtractedDocument, field_name: str, value: Any, confidence: str) -> None:
    if value in ("", None):
        return
    current = getattr(parsed, field_name)
    if current not in ("", None, [], {}):
        current_rank = _confidence_rank(parsed.field_confidence.get(field_name, "low"))
        new_rank = _confidence_rank(confidence)
        if current_rank >= new_rank:
            return
    setattr(parsed, field_name, value)
    parsed.field_confidence[field_name] = confidence


def _confidence_rank(value: str) -> int:
    return {"low": 1, "medium": 2, "high": 3}.get(value, 1)


def _apply_template_extraction(parsed: ExtractedDocument, text: str) -> None:
    supplier_name, template = find_matching_template(text)
    if not template:
        return
    parsed.matched_template = supplier_name
    _set_field(parsed, "supplier_name", supplier_name, "high")
    field_patterns = template.get("field_patterns", {})
    for field_name, patterns in field_patterns.items():
        if not patterns:
            continue
        value = _find_value(patterns, text, flags=re.IGNORECASE | re.MULTILINE)
        if not value:
            continue
        if field_name in {"quantity", "taxable_value", "cgst", "sgst", "igst", "grand_total"}:
            value = _extract_number(str(value))
        elif field_name == "document_type":
            value = "credit_note" if "credit note" in str(value).lower() else str(value).lower().replace(" ", "_")
            parsed.document_type_label = document_type_label(value)
        _set_field(parsed, field_name, value, "high")


def _apply_regex_extraction(parsed: ExtractedDocument, text: str) -> None:
    compact_text = re.sub(r"[ \t]+", " ", text)
    flattened_text = re.sub(r"\s*\n\s*", " ", text)

    _set_field(parsed, "supplier_name", _find_value(
        [
            r"(?:supplier|vendor|seller)\s*name\s*[:\-]\s*(.+)",
            r"^(atlas\s+copco.*?)(?:gstin|credit note|debit note|tax invoice|invoice|\n|$)",
            r"^(atlas copco.+)$",
        ],
        text,
        flags=re.IGNORECASE | re.MULTILINE,
    ), "medium")
    _set_field(parsed, "supplier_gstin", _find_value(
        [r"(?:gstin|gst no|gst)\s*[:\-]?\s*([0-9A-Z]{15})"],
        text,
    ), "medium")
    _set_field(parsed, "document_number", _find_value(
        [
            r"(?:invoice\s*no|invoice\s*number|credit\s*note\s*(?:no|number)?|cn\s*no)\s*[:\-]?\s*([A-Z]{1,4}\d{6,})",
            r"(?:invoice\s*no|invoice\s*number|credit\s*note\s*(?:no|number)?|cn\s*no)\s*[\n\r\s:.-]+([A-Z]{1,4}\d{6,})",
            r"\b(CK\d{10,})\b",
        ],
        compact_text,
    ), "medium")
    _set_field(parsed, "document_date", _find_value(
        [
            rf"(?:invoice\s*date|document\s*date|credit\s*note\s*date|date)\s*[:\-]?\s*({'|'.join(DATE_PATTERNS)})",
            rf"(?:invoice\s*date|document\s*date|credit\s*note\s*date|date)\s*[\n\r\s:.-]+({'|'.join(DATE_PATTERNS)})",
        ],
        compact_text,
    ), "medium")
    _set_field(parsed, "po_number", _find_value(
        [
            r"(?:po\s*no|po\s*number|purchase\s*order\s*no|purchase\s*order\s*number)\s*[:\-]?\s*([A-Z0-9\/\-]+)",
            r"(?:po\s*no|po\s*number|purchase\s*order\s*no|purchase\s*order\s*number)\s*[\n\r\s:.-]+([A-Z0-9\/\-]+)",
        ],
        compact_text,
    ), "medium")
    _set_field(parsed, "original_invoice_number", _find_value(
        [
            r"(?:original\s*invoice\s*(?:no|number)?|reference\s*invoice\s*(?:no|number)?|ref\s*invoice\s*no|invoice\s*reference)\s*[:\-]?\s*([A-Z]{1,4}\d{6,})",
            r"(?:original\s*invoice\s*(?:no|number)?|reference\s*invoice\s*(?:no|number)?|ref\s*invoice\s*no|invoice\s*reference)\s*[\n\r\s:.-]+([A-Z]{1,4}\d{6,})",
            r"\b(FK\d{10,})\b",
        ],
        compact_text,
    ), "medium")
    _set_field(parsed, "original_invoice_date", _find_value(
        [
            rf"(?:original\s*invoice\s*date|reference\s*invoice\s*date)\s*[:\-]?\s*({'|'.join(DATE_PATTERNS)})",
            rf"(?:original\s*invoice\s*date|reference\s*invoice\s*date)\s*[\n\r\s:.-]+({'|'.join(DATE_PATTERNS)})",
        ],
        compact_text,
    ), "medium")
    _set_field(parsed, "item_description", _find_value(
        [
            r"(?:item description|description|material description)\s*[:\-]\s*(.+)",
            r"(FILTER KIT DD180\+)",
        ],
        text,
        flags=re.IGNORECASE | re.MULTILINE,
    ), "medium")
    _set_field(parsed, "hsn_sac", _find_value(
        [
            r"(?:hsn\/sac\s*code|hsn\/sac|hsn|sac)\s*[:\-]?\s*([0-9A-Z]{4,})",
            r"(?:hsn\/sac\s*code|hsn\/sac|hsn|sac)\s*[\n\r\s:.-]+([0-9A-Z]{4,})",
        ],
        compact_text,
    ), "medium")
    quantity_value = _find_value([r"(?:qty|quantity)\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)"], compact_text)
    _set_field(parsed, "quantity", _extract_number(quantity_value) if quantity_value else None, "medium")
    _set_field(parsed, "unit", _find_value([r"(?:unit|uom)\s*[:\-]?\s*([A-Z]{1,5})"], compact_text), "low")
    _set_field(parsed, "taxable_value", _find_amount(
        [
            r"(?:taxable\s*value|taxable\s*amount|assessable\s*value|subtotal)\s*[:\-]?\s*([0-9,]+\.\d{2})",
            r"(?:taxable\s*value|taxable\s*amount|assessable\s*value|subtotal)\s*[\]\)\sA-Z]*([0-9,]+\.\d{2})",
        ],
        compact_text,
    ), "medium")
    _set_field(parsed, "cgst", _find_amount([r"(?:cgst(?:\s*\(\d+%?\))?)\s*[:\-]?\s*([0-9,]+\.\d{2})"], compact_text), "medium")
    _set_field(parsed, "sgst", _find_amount([r"(?:sgst(?:\s*\(\d+%?\))?)\s*[:\-]?\s*([0-9,]+\.\d{2})"], compact_text), "medium")
    _set_field(parsed, "igst", _find_amount([r"(?:igst(?:\s*\(\d+%?\))?)\s*[:\-]?\s*([0-9,]+\.\d{2})"], compact_text), "medium")
    _set_field(parsed, "grand_total", _find_amount(
        [
            r"(?:grand\s*total|invoice\s*total|total\s*amount|net\s*amount|item\s*total|total)\s*[:\-]?\s*([0-9,]+\.\d{2})",
            r"(?:grand\s*total|invoice\s*total|total\s*amount|net\s*amount|item\s*total|total)\s*[\]\)\sA-Z]*([0-9,]+\.\d{2})",
        ],
        compact_text,
    ), "medium")

    line_item_match = re.search(
        r"(\d{6,})\s+([A-Z0-9\-\+\/\s]+?)\s+(\d+(?:\.\d+)?)\s+(PC|PCS|NOS|NO|EA|SET|KG)\s+([0-9,]+\.\d{2})\s+([0-9,]+\.\d{2})",
        flattened_text,
        re.IGNORECASE,
    )
    if line_item_match:
        _set_field(parsed, "item_description", parsed.item_description or line_item_match.group(2).strip(), "high")
        _set_field(parsed, "quantity", parsed.quantity or _extract_number(line_item_match.group(3)), "high")
        unit_value = parsed.unit
        if not unit_value or str(unit_value).upper() in {"PRICE", "PRICE/UNIT"}:
            _set_field(parsed, "unit", line_item_match.group(4).upper(), "high")
        _set_field(parsed, "taxable_value", parsed.taxable_value or _extract_number(line_item_match.group(6)), "high")

    if not parsed.hsn_sac:
        _set_field(parsed, "hsn_sac", _find_value([r"HSN\/SAC\s+Code\s*[:\-]?\s*([0-9A-Z]{4,})"], flattened_text), "high")

    if not parsed.document_type or parsed.document_type == "other":
        lowered = text.lower()
        if "credit note" in lowered or re.search(r"\bCK\d{10,}\b", text):
            parsed.document_type = "credit_note"
            parsed.document_type_label = document_type_label("credit_note")
            parsed.field_confidence["document_type"] = parsed.field_confidence.get("document_type", "high")
        elif "debit note" in lowered:
            parsed.document_type = "debit_note"
            parsed.document_type_label = document_type_label("debit_note")
            parsed.field_confidence["document_type"] = parsed.field_confidence.get("document_type", "high")

    if parsed.item_description or parsed.quantity or parsed.taxable_value:
        parsed.items.append(
            ExtractedItem(
                description=parsed.item_description,
                hsn_sac=parsed.hsn_sac,
                quantity=parsed.quantity,
                unit=parsed.unit,
                taxable_value=parsed.taxable_value,
            )
        )


def _normalise_date(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    value = value.replace(".", "-")
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(value, fmt).strftime("%d-%m-%Y")
        except ValueError:
            continue
    return value


def _post_process(parsed: ExtractedDocument) -> None:
    parsed.document_date = _normalise_date(parsed.document_date)
    parsed.original_invoice_date = _normalise_date(parsed.original_invoice_date)
    if not parsed.supplier_name and "atlas copco" in parsed.raw_text.lower():
        parsed.supplier_name = "Atlas Copco (India) Ltd"
        parsed.field_confidence["supplier_name"] = parsed.field_confidence.get("supplier_name", "medium")
    elif parsed.supplier_name and "atlas copco" in parsed.supplier_name.lower():
        parsed.supplier_name = "Atlas Copco (India) Ltd"
        parsed.field_confidence["supplier_name"] = parsed.field_confidence.get("supplier_name", "medium")

    for field_name in [
        "supplier_name",
        "document_type",
        "document_number",
        "document_date",
        "po_number",
        "original_invoice_number",
        "original_invoice_date",
        "item_description",
        "hsn_sac",
        "quantity",
        "unit",
        "taxable_value",
        "cgst",
        "sgst",
        "igst",
        "grand_total",
    ]:
        if getattr(parsed, field_name) not in (None, "", []):
            parsed.field_confidence.setdefault(field_name, "low")

    line_total = round(sum(item.taxable_value or 0 for item in parsed.items), 2)
    header_total = round(parsed.taxable_value or 0, 2)
    if line_total and header_total and abs(line_total - header_total) > 1:
        parsed.warnings.append(
            f"Line taxable total {line_total:.2f} does not match header taxable value {header_total:.2f}."
        )

    tax_total = round((parsed.taxable_value or 0) + (parsed.cgst or 0) + (parsed.sgst or 0) + (parsed.igst or 0), 2)
    grand_total = round(parsed.grand_total or 0, 2)
    if tax_total and grand_total and abs(tax_total - grand_total) > 1:
        parsed.warnings.append(
            f"Taxable plus tax total {tax_total:.2f} does not match grand total {grand_total:.2f}."
        )

    if not parsed.items and any([parsed.item_description, parsed.quantity, parsed.taxable_value]):
        parsed.items.append(
            ExtractedItem(
                description=parsed.item_description,
                hsn_sac=parsed.hsn_sac,
                quantity=parsed.quantity,
                unit=parsed.unit,
                taxable_value=parsed.taxable_value,
            )
        )

    low_confidence_fields = sorted([field for field, confidence in parsed.field_confidence.items() if confidence == "low"])
    if low_confidence_fields:
        parsed.warnings.append(f"Low confidence fields: {', '.join(low_confidence_fields)}.")
