from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from audit_log import is_duplicate_document
from extractor import ExtractedDocument


BASE_DIR = Path(__file__).resolve().parent
MAPPINGS_PATH = BASE_DIR / "supplier_mappings.json"


@dataclass
class VoucherEntry:
    ledger: str
    amount: float
    entry_type: str


@dataclass
class VoucherDraft:
    voucher_type: str
    document_type: str
    party_ledger: str
    supplier_name: str
    document_number: str | None
    document_date: str | None
    narration: str
    entries: list[VoucherEntry] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "voucher_type": self.voucher_type,
            "document_type": self.document_type,
            "party_ledger": self.party_ledger,
            "supplier_name": self.supplier_name,
            "document_number": self.document_number,
            "document_date": self.document_date,
            "narration": self.narration,
            "entries": [entry.__dict__ for entry in self.entries],
            "warnings": self.warnings,
        }


def load_mappings() -> dict[str, Any]:
    with MAPPINGS_PATH.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def resolve_supplier_mapping(supplier_name: str | None) -> tuple[str, dict[str, Any]]:
    mappings = load_mappings()
    default_mapping = mappings["default"]
    if not supplier_name:
        return "default", default_mapping

    supplier_name_lower = supplier_name.strip().lower()
    for name, mapping in mappings.items():
        if name == "default":
            continue
        if supplier_name_lower == name.lower():
            return name, mapping
        aliases = [alias.lower() for alias in mapping.get("aliases", [])]
        if supplier_name_lower in aliases:
            return name, mapping
    return "default", default_mapping


def build_voucher(parsed: ExtractedDocument) -> VoucherDraft:
    supplier_name, mapping = resolve_supplier_mapping(parsed.supplier_name)
    ledgers = mapping.get("ledgers", {})
    voucher_type = mapping.get("voucher_type_by_document", {}).get(parsed.document_type, "Journal")
    party_ledger = ledgers.get("party", supplier_name)
    narration_template = mapping.get(
        "narration_template",
        "{document_type_label} {document_number} dated {document_date} for {supplier_name}",
    )
    narration = narration_template.format(
        document_type_label=parsed.document_type_label,
        document_number=parsed.document_number or "NA",
        document_date=parsed.document_date or "NA",
        original_invoice_number=parsed.original_invoice_number or "NA",
        supplier_name=parsed.supplier_name or supplier_name,
        item_description=parsed.item_description or "goods/services",
    )
    draft = VoucherDraft(
        voucher_type=voucher_type,
        document_type=parsed.document_type,
        party_ledger=party_ledger,
        supplier_name=parsed.supplier_name or supplier_name,
        document_number=parsed.document_number,
        document_date=parsed.document_date,
        narration=narration,
        warnings=list(parsed.warnings),
    )

    taxable = round(parsed.taxable_value or 0, 2)
    cgst = round(parsed.cgst or 0, 2)
    sgst = round(parsed.sgst or 0, 2)
    igst = round(parsed.igst or 0, 2)
    grand_total = round(parsed.grand_total or taxable + cgst + sgst + igst, 2)

    if parsed.document_type == "purchase_invoice":
        draft.entries.append(VoucherEntry(ledger=party_ledger, amount=grand_total, entry_type="credit"))
        if taxable:
            draft.entries.append(VoucherEntry(ledger=ledgers.get("purchase", "Purchase Ledger"), amount=taxable, entry_type="debit"))
        if cgst:
            draft.entries.append(VoucherEntry(ledger=ledgers.get("cgst_input", "Input CGST"), amount=cgst, entry_type="debit"))
        if sgst:
            draft.entries.append(VoucherEntry(ledger=ledgers.get("sgst_input", "Input SGST"), amount=sgst, entry_type="debit"))
        if igst:
            draft.entries.append(VoucherEntry(ledger=ledgers.get("igst_input", "Input IGST"), amount=igst, entry_type="debit"))
    elif parsed.document_type == "credit_note":
        draft.entries.append(VoucherEntry(ledger=party_ledger, amount=grand_total, entry_type="debit"))
        if taxable:
            draft.entries.append(
                VoucherEntry(
                    ledger=ledgers.get("purchase_reversal", "Purchase Return"),
                    amount=taxable,
                    entry_type="credit",
                )
            )
        if cgst:
            draft.entries.append(
                VoucherEntry(
                    ledger=ledgers.get("cgst_reversal", ledgers.get("cgst_input", "Input CGST Reversal")),
                    amount=cgst,
                    entry_type="credit",
                )
            )
        if sgst:
            draft.entries.append(
                VoucherEntry(
                    ledger=ledgers.get("sgst_reversal", ledgers.get("sgst_input", "Input SGST Reversal")),
                    amount=sgst,
                    entry_type="credit",
                )
            )
        if igst:
            draft.entries.append(
                VoucherEntry(
                    ledger=ledgers.get("igst_reversal", ledgers.get("igst_input", "Input IGST Reversal")),
                    amount=igst,
                    entry_type="credit",
                )
            )
    else:
        if grand_total:
            draft.entries.append(VoucherEntry(ledger=party_ledger, amount=grand_total, entry_type="debit"))
            draft.entries.append(VoucherEntry(ledger="Suspense Ledger", amount=grand_total, entry_type="credit"))
        draft.warnings.append("Fallback journal mapping used. Review ledger selection before import.")

    debits = round(sum(item.amount for item in draft.entries if item.entry_type == "debit"), 2)
    credits = round(sum(item.amount for item in draft.entries if item.entry_type == "credit"), 2)
    if abs(debits - credits) > 1:
        draft.warnings.append(f"Voucher is not balanced. Debits {debits:.2f}, credits {credits:.2f}.")

    if is_duplicate_document(parsed.supplier_name, parsed.document_number):
        draft.warnings.append("Duplicate supplier and document number found in audit log.")

    return draft
