# GNIPL Tally Voucher Automation Tool

Desktop-first internal tool for Gujarat Nippon International Pvt Ltd to convert supplier PDFs, scans, and images into reviewable Tally Prime voucher drafts and Tally-compatible XML.

## What it does

- Upload single or multiple supplier documents
- Detect document type
- Extract accounting fields using PDF text extraction, OCR, and optional LLM enrichment
- Map values to supplier-specific Tally ledgers
- Flag duplicate document numbers
- Flag header total mismatches
- Let staff review and correct fields in Streamlit
- Export JSON and Tally XML
- Optionally post XML directly to Tally Prime
- Keep audit logs of each run

## Folder structure

```text
gnipl_tally_tool/
├── app.py
├── audit_log.py
├── classifier.py
├── extractor.py
├── requirements.txt
├── review_ui.py
├── rules_engine.py
├── supplier_mappings.json
├── tally_xml.py
├── README.md
├── data/
│   ├── audit_log.jsonl
│   ├── exports/
│   └── uploads/
└── samples/
    ├── atlas_copco_credit_note.json
    └── atlas_copco_credit_note.xml
```

## Install

Python 3.11+ is recommended.

```bash
cd /Users/apple/gnipl_tally_tool
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Optional system tools for OCR on scanned PDFs and images:

```bash
brew install tesseract poppler
```

## Run

Start the backend:

```bash
cd /Users/apple/gnipl_tally_tool
source .venv/bin/activate
uvicorn app:app --reload --port 8000
```

Start the desktop review UI:

```bash
cd /Users/apple/gnipl_tally_tool
source .venv/bin/activate
streamlit run review_ui.py
```

Open:

- Backend docs: `http://127.0.0.1:8000/docs`
- Streamlit UI: `http://localhost:8501`

## Optional LLM enrichment

The extractor works without an LLM. If you want secondary parsing assistance:

```bash
export OPENAI_API_KEY="your_api_key"
export OPENAI_MODEL="gpt-5-mini"
```

The LLM pass is only used to improve field extraction after OCR/text capture. If no API key is present, the tool stays fully usable.

## Tally posting

If Tally Prime is exposing the XML import endpoint, set:

```bash
export TALLY_IMPORT_URL="http://127.0.0.1:9000"
```

The UI and API can then post generated XML directly to Tally.

## Non-technical workflow

1. Start the backend and Streamlit UI.
2. Upload one or more supplier PDFs or images.
3. Review the detected fields and warnings.
4. Correct any errors.
5. Export XML or post to Tally Prime.
6. Check logs in `data/audit_log.jsonl`.

## Atlas Copco sample

Sample parsed JSON:
- [samples/atlas_copco_credit_note.json](/Users/apple/gnipl_tally_tool/samples/atlas_copco_credit_note.json)

Sample Tally XML:
- [samples/atlas_copco_credit_note.xml](/Users/apple/gnipl_tally_tool/samples/atlas_copco_credit_note.xml)
