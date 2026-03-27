from __future__ import annotations


DOCUMENT_TYPES = (
    "purchase_invoice",
    "credit_note",
    "debit_note",
    "packing_list",
    "other",
)


KEYWORDS = {
    "credit_note": ["credit note", "cn no", "cn number"],
    "debit_note": ["debit note", "dn no", "dn number"],
    "packing_list": ["packing list", "pack list"],
    "purchase_invoice": ["tax invoice", "invoice", "purchase invoice"],
}


def classify_document(text: str) -> str:
    lowered = (text or "").lower()
    for doc_type in ("credit_note", "debit_note", "packing_list", "purchase_invoice"):
        if any(keyword in lowered for keyword in KEYWORDS[doc_type]):
            return doc_type
    return "other"


def document_type_label(document_type: str) -> str:
    return {
        "purchase_invoice": "Purchase Invoice",
        "credit_note": "Vendor Credit Note",
        "debit_note": "Vendor Debit Note",
        "packing_list": "Packing List",
        "other": "Other",
    }.get(document_type, "Other")
