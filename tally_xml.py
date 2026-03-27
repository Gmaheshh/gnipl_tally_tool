from __future__ import annotations

from xml.etree.ElementTree import Element, SubElement, tostring

from rules_engine import VoucherDraft


def _add_text(parent: Element, tag: str, value: str) -> Element:
    node = SubElement(parent, tag)
    node.text = value
    return node


def voucher_to_tally_xml(voucher: VoucherDraft) -> str:
    envelope = Element("ENVELOPE")
    header = SubElement(envelope, "HEADER")
    _add_text(header, "TALLYREQUEST", "Import Data")

    body = SubElement(envelope, "BODY")
    importdata = SubElement(body, "IMPORTDATA")
    requestdesc = SubElement(importdata, "REQUESTDESC")
    _add_text(requestdesc, "REPORTNAME", "Vouchers")
    staticvars = SubElement(requestdesc, "STATICVARIABLES")
    _add_text(staticvars, "SVCURRENTCOMPANY", "Gujarat Nippon International Pvt Ltd")

    requestdata = SubElement(importdata, "REQUESTDATA")
    tallymessage = SubElement(requestdata, "TALLYMESSAGE", {"xmlns:UDF": "TallyUDF"})
    voucher_node = SubElement(
        tallymessage,
        "VOUCHER",
        {"VCHTYPE": voucher.voucher_type, "ACTION": "Create", "OBJVIEW": "Accounting Voucher View"},
    )
    _add_text(voucher_node, "DATE", _as_tally_date(voucher.document_date))
    _add_text(voucher_node, "VOUCHERTYPENAME", voucher.voucher_type)
    _add_text(voucher_node, "NARRATION", voucher.narration)
    _add_text(voucher_node, "REFERENCE", voucher.document_number or "")
    _add_text(voucher_node, "PARTYLEDGERNAME", voucher.party_ledger)
    _add_text(voucher_node, "PERSISTEDVIEW", "Accounting Voucher View")

    for entry in voucher.entries:
        all_ledger = SubElement(voucher_node, "ALLLEDGERENTRIES.LIST")
        _add_text(all_ledger, "LEDGERNAME", entry.ledger)
        _add_text(all_ledger, "ISDEEMEDPOSITIVE", "No" if entry.entry_type == "debit" else "Yes")
        sign = "" if entry.entry_type == "debit" else "-"
        _add_text(all_ledger, "AMOUNT", f"{sign}{entry.amount:.2f}")

    return tostring(envelope, encoding="unicode")


def _as_tally_date(value: str | None) -> str:
    if not value:
        return ""
    day, month, year = value.split("-")
    return f"{year}{month}{day}"
