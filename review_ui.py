from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import requests
import streamlit as st

from audit_log import EXPORT_DIR, UPLOAD_DIR, ensure_data_dirs
from classifier import document_type_label
from extractor import ExtractedDocument
from processor import process_saved_file
from rules_engine import build_voucher
from supplier_templates import upsert_template
from tally_xml import voucher_to_tally_xml


ensure_data_dirs()
BACKEND_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000")


def _save_uploaded_file(uploaded_file) -> Path:
    path = UPLOAD_DIR / uploaded_file.name
    path.write_bytes(uploaded_file.getvalue())
    return path


def _process_with_backend(paths: list[Path]) -> list[dict[str, Any]]:
    files = [("files", (path.name, path.read_bytes())) for path in paths]
    response = requests.post(f"{BACKEND_URL}/process-batch", files=files, timeout=90)
    response.raise_for_status()
    return response.json()["results"]


def _process_locally(paths: list[Path]) -> list[dict[str, Any]]:
    return [process_saved_file(path) for path in paths]


def _editable_field(label: str, value: Any, key: str) -> Any:
    if isinstance(value, (int, float)) or label in {"quantity", "taxable_value", "cgst", "sgst", "igst", "grand_total"}:
        return st.text_input(label, value="" if value is None else str(value), key=key)
    return st.text_input(label, value="" if value is None else value, key=key)


def _save_template_with_backend(extracted_fields: dict[str, Any]) -> None:
    response = requests.post(f"{BACKEND_URL}/save-template", json={"extracted_fields": extracted_fields}, timeout=30)
    response.raise_for_status()


def _get_backend_status() -> dict[str, Any]:
    response = requests.get(f"{BACKEND_URL}/status", timeout=10)
    response.raise_for_status()
    return response.json()


def _backend_available() -> bool:
    try:
        _get_backend_status()
        return True
    except Exception:
        return False


st.set_page_config(page_title="GNIPL Tally Voucher Tool", layout="wide")
st.title("GNIPL Tally Voucher Automation")
st.caption("Upload supplier PDFs or images, review extracted fields, correct errors, and export Tally XML.")

try:
    backend_status = _get_backend_status()
    st.caption(f"Processing mode: {backend_status.get('mode', 'ocr-template-rules')}")
except Exception:
    st.caption("Processing mode: ocr-template-rules")
    st.info("Backend not detected. Running in Streamlit-only mode.")

uploaded_files = st.file_uploader(
    "Upload purchase invoices, credit notes, packing lists, or scans",
    type=["pdf", "png", "jpg", "jpeg", "tiff", "bmp"],
    accept_multiple_files=True,
)

backend_available = _backend_available()
use_backend = st.toggle("Use FastAPI backend", value=backend_available, disabled=not backend_available)

if st.button("Process documents", type="primary", disabled=not uploaded_files):
    saved_paths = [_save_uploaded_file(file) for file in uploaded_files]
    with st.spinner("Processing supplier documents..."):
        try:
            results = _process_with_backend(saved_paths) if use_backend else _process_locally(saved_paths)
            st.session_state["results"] = results
        except Exception as exc:
            st.error(f"Processing failed: {exc}")

results = st.session_state.get("results", [])

for index, result in enumerate(results):
    if not result or result.get("success") is False:
        st.error(f"{result.get('uploaded_file', 'Unknown file')}: {result.get('error', 'Processing failed')}")
        continue

    extracted = result["extracted_fields"]
    st.divider()
    st.subheader(result["uploaded_file"])

    warnings = extracted.get("warnings", []) + result["voucher"].get("warnings", [])
    if warnings:
        for warning in warnings:
            st.warning(warning)

    matched_template = extracted.get("matched_template")
    if matched_template:
        st.caption(f"Matched supplier template: {matched_template}")

    left, right = st.columns([1.2, 1])
    with left:
        st.markdown("#### Review extracted fields")
        editable = {}
        confidence_map = extracted.get("field_confidence", {})
        for field_name in [
            "supplier_name",
            "supplier_gstin",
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
            confidence = confidence_map.get(field_name, "low")
            label = f"{field_name} [{confidence}]"
            editable[field_name] = _editable_field(label, extracted.get(field_name), f"{index}_{field_name}")

        if st.button("Rebuild voucher", key=f"rebuild_{index}"):
            parsed = ExtractedDocument(
                supplier_name=editable["supplier_name"] or None,
                supplier_gstin=editable["supplier_gstin"] or None,
                document_type=editable["document_type"] or "other",
                document_type_label=document_type_label(editable["document_type"] or "other"),
                document_number=editable["document_number"] or None,
                document_date=editable["document_date"] or None,
                po_number=editable["po_number"] or None,
                original_invoice_number=editable["original_invoice_number"] or None,
                original_invoice_date=editable["original_invoice_date"] or None,
                item_description=editable["item_description"] or None,
                hsn_sac=editable["hsn_sac"] or None,
                quantity=float(editable["quantity"]) if editable["quantity"] else None,
                unit=editable["unit"] or None,
                taxable_value=float(editable["taxable_value"]) if editable["taxable_value"] else None,
                cgst=float(editable["cgst"]) if editable["cgst"] else None,
                sgst=float(editable["sgst"]) if editable["sgst"] else None,
                igst=float(editable["igst"]) if editable["igst"] else None,
                grand_total=float(editable["grand_total"]) if editable["grand_total"] else None,
                source_file=result["uploaded_file"],
                matched_template=extracted.get("matched_template"),
            )
            parsed.field_confidence = {field: "high" for field in editable}
            voucher = build_voucher(parsed)
            xml = voucher_to_tally_xml(voucher)
            result["extracted_fields"] = parsed.to_dict()
            result["voucher"] = voucher.to_dict()
            result["tally_xml"] = xml
            st.session_state["results"][index] = result
            st.success("Voucher rebuilt with corrected values.")

        if st.button("Save supplier template from reviewed fields", key=f"save_template_{index}"):
            try:
                if use_backend and backend_available:
                    _save_template_with_backend(result["extracted_fields"])
                else:
                    upsert_template(result["extracted_fields"])
                st.success("Supplier template saved. Future documents from this supplier will use it first.")
            except Exception as exc:
                st.error(f"Template save failed: {exc}")

    with right:
        st.markdown("#### Voucher draft")
        st.json(result["voucher"], expanded=True)
        st.markdown("#### Tally XML")
        st.code(result["tally_xml"], language="xml")

        xml_filename = f"{Path(result['uploaded_file']).stem}_reviewed.xml"
        st.download_button(
            "Download Tally XML",
            data=result["tally_xml"],
            file_name=xml_filename,
            mime="application/xml",
            key=f"download_{index}",
        )

        export_json = json.dumps(result, indent=2)
        st.download_button(
            "Download JSON",
            data=export_json,
            file_name=f"{Path(result['uploaded_file']).stem}_reviewed.json",
            mime="application/json",
            key=f"download_json_{index}",
        )

        if st.button("Save reviewed XML", key=f"save_{index}"):
            export_path = EXPORT_DIR / xml_filename
            export_path.write_text(result["tally_xml"], encoding="utf-8")
            st.success(f"Saved to {export_path}")

        if os.getenv("TALLY_IMPORT_URL") and st.button("Post to Tally", key=f"post_{index}"):
            response = requests.post(
                f"{BACKEND_URL}/post-to-tally",
                data={"xml": result["tally_xml"]},
                timeout=60,
            )
            if response.ok:
                st.success("Voucher posted to Tally.")
            else:
                st.error(response.text)
