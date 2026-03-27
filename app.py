from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import requests
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from audit_log import EXPORT_DIR, UPLOAD_DIR, append_log, ensure_data_dirs
from extractor import ExtractedDocument, extract_document
from rules_engine import VoucherDraft, VoucherEntry, build_voucher
from supplier_templates import load_templates, upsert_template
from tally_xml import voucher_to_tally_xml


ensure_data_dirs()

app = FastAPI(title="GNIPL Tally Voucher Automation", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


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


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/status")
def status() -> dict[str, Any]:
    return {
        "status": "ok",
        "mode": "ocr-template-rules",
    }


@app.get("/templates")
def get_templates() -> dict[str, Any]:
    return {"templates": load_templates()}


@app.post("/process")
async def process_document(file: UploadFile = File(...)) -> dict[str, Any]:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename.")
    destination = UPLOAD_DIR / file.filename
    destination.write_bytes(await file.read())
    try:
        return process_saved_file(destination)
    except Exception as exc:
        append_log({"uploaded_file": file.filename, "success": False, "error": str(exc)})
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/process-batch")
async def process_batch(files: list[UploadFile] = File(...)) -> dict[str, Any]:
    results = []
    for file in files:
        destination = UPLOAD_DIR / file.filename
        destination.write_bytes(await file.read())
        try:
            results.append(process_saved_file(destination))
        except Exception as exc:
            append_log({"uploaded_file": file.filename, "success": False, "error": str(exc)})
            results.append({"uploaded_file": file.filename, "success": False, "error": str(exc)})
    return {"results": results}


@app.post("/export-xml")
async def export_xml(payload: dict[str, Any]) -> dict[str, Any]:
    voucher_payload = payload["voucher"]
    voucher = VoucherDraft(
        voucher_type=voucher_payload["voucher_type"],
        document_type=voucher_payload["document_type"],
        party_ledger=voucher_payload["party_ledger"],
        supplier_name=voucher_payload["supplier_name"],
        document_number=voucher_payload.get("document_number"),
        document_date=voucher_payload.get("document_date"),
        narration=voucher_payload["narration"],
        entries=[VoucherEntry(**entry) for entry in voucher_payload.get("entries", [])],
        warnings=voucher_payload.get("warnings", []),
    )
    xml = voucher_to_tally_xml(voucher)
    filename = payload.get("filename", "voucher_export.xml")
    export_path = EXPORT_DIR / filename
    export_path.write_text(xml, encoding="utf-8")
    return {"xml": xml, "xml_path": str(export_path)}


@app.post("/post-to-tally")
async def post_to_tally(xml: str = Form(...)) -> dict[str, Any]:
    import os

    tally_url = os.getenv("TALLY_IMPORT_URL")
    if not tally_url:
        raise HTTPException(status_code=400, detail="TALLY_IMPORT_URL is not configured.")
    try:
        response = requests.post(
            tally_url,
            data=xml.encode("utf-8"),
            headers={"Content-Type": "application/xml"},
            timeout=30,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Tally post failed: {exc}") from exc
    return {"status": "posted", "response_text": response.text}


@app.post("/save-template")
async def save_template(payload: dict[str, Any]) -> dict[str, Any]:
    extracted_fields = payload.get("extracted_fields", {})
    if not extracted_fields.get("supplier_name"):
        raise HTTPException(status_code=400, detail="supplier_name is required to save a supplier template.")
    saved = upsert_template(extracted_fields)
    return {"status": "saved", "template": saved}
