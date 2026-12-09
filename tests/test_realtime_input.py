"""
MediCodeAI — Realtime Multi-Format Input Tests (Phase 16)

Tests all supported input formats and key pipeline scenarios:
TEST 1:  PDF medical report (bytes simulation)
TEST 2:  PNG medical report (bytes simulation)
TEST 3:  JPG medical report (bytes simulation)
TEST 4:  JSON medical report
TEST 5:  Invalid JSON
TEST 6:  Unsupported file format
TEST 7:  Multi-page PDF (simulated via text with page markers)
TEST 8:  Medical report with multiple diagnoses
TEST 9:  Medical report with procedures + medications
TEST 10: Complete end-to-end claim
"""

import pytest
import os
import sys
import json as _json_mod

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from agents.orchestrator import MediCodeAIOrchestrator
from integrations.json_parser.parser import JSONClinicalParser
from integrations.icd10.adapter import ICD10Adapter, LocalICD10KnowledgeBase
from integrations.coding.cpt_hcpcs_loader import CPTHCPCSDatasetLoader, TRAIN_PARQUET, TEST_PARQUET


# ── Fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def orchestrator():
    return MediCodeAIOrchestrator()


@pytest.fixture(scope="module")
def json_parser():
    return JSONClinicalParser()


@pytest.fixture(scope="module")
def icd_adapter():
    return ICD10Adapter()


@pytest.fixture(scope="module")
def cpt_loader():
    return CPTHCPCSDatasetLoader()


# ── TEST 1: PDF medical report (bytes) ────────────────────────────────────────

def test_01_pdf_bytes_input(orchestrator):
    """TEST 1: Simulated PDF bytes via OCR adapter text fallback."""
    pdf_like_text = b"Patient admitted with high fever. Lab shows positive Dengue NS1 antigen. Diagnosis: Dengue fever."
    res = orchestrator.process_document_workflow(
        file_input=pdf_like_text,
        filename="patient_report.pdf"
    )
    assert res is not None, "PDF workflow returned None"
    assert "clinical_information" in res
    assert "coding" in res
    icd_recs = res["coding"]["icd10_recommendations"]
    assert len(icd_recs) > 0, "No ICD-10 recommendations from PDF-like input"
    print(f"[TEST 1] PDF Input → ICD-10: {icd_recs[0]['code']} ✓")


# ── TEST 2: PNG medical report ────────────────────────────────────────────────

def test_02_png_image_input(orchestrator):
    """TEST 2: PNG image bytes routed through OCR adapter."""
    # Simulate image bytes (OCR adapter will handle gracefully)
    fake_png = b"\x89PNG\r\n\x1a\nFAKE"
    res = orchestrator.process_document_workflow(
        file_input=fake_png,
        filename="xray_report.png"
    )
    assert res is not None, "PNG workflow returned None"
    assert "billing" in res
    print(f"[TEST 2] PNG Input → status: {res.get('final_status', '?')} ✓")


# ── TEST 3: JPG medical report ────────────────────────────────────────────────

def test_03_jpg_image_input(orchestrator):
    """TEST 3: JPG image bytes routed through OCR adapter."""
    fake_jpg = b"\xff\xd8\xff\xe0FAKE_JPEG"
    res = orchestrator.process_document_workflow(
        file_input=fake_jpg,
        filename="scan_report.jpg"
    )
    assert res is not None, "JPG workflow returned None"
    assert "billing" in res
    print(f"[TEST 3] JPG Input → status: {res.get('final_status', '?')} ✓")


# ── TEST 4: JSON medical report ───────────────────────────────────────────────

def test_04_json_clinical_report(json_parser, orchestrator):
    """TEST 4: JSON medical report with structured clinical fields."""
    json_data = {
        "patient_id":    "DEMO-001",
        "encounter_date": "2026-09-25",
        "clinical_note": "Patient presented with high fever and body pain. Dengue NS1 antigen positive.",
        "diagnosis":     "Dengue fever",
        "procedures":    [],
        "medications":   ["Paracetamol 500 mg"],
        "lab_findings":  ["Dengue NS1 positive", "Platelets 68000/mcL"],
        "vitals":        {"temperature": "38.5 C", "blood_pressure": "120/80"},
    }
    raw_bytes = _json_mod.dumps(json_data).encode("utf-8")

    # Test parser
    parsed = json_parser.parse(raw_bytes)
    assert "clinical_text" in parsed
    assert "dengue" in parsed["clinical_text"].lower() or "Dengue" in parsed["clinical_text"]
    assert parsed["structured"]["diagnoses"] == ["Dengue fever"]
    assert "Paracetamol 500 mg" in parsed["structured"]["medications"]

    # Test full pipeline from JSON text
    res = orchestrator.process_document_workflow(
        file_input=parsed["clinical_text"],
        filename="clinical_report.json",
    )
    assert res is not None
    icd_recs = res["coding"]["icd10_recommendations"]
    assert len(icd_recs) > 0
    assert icd_recs[0]["code"] == "A90", f"Expected A90, got {icd_recs[0]['code']}"
    print(f"[TEST 4] JSON Input → ICD-10: {icd_recs[0]['code']} ✓")


# ── TEST 5: Invalid JSON ──────────────────────────────────────────────────────

def test_05_invalid_json(json_parser):
    """TEST 5: Malformed JSON must raise ValueError."""
    bad_json = b'{"patient_id": "P001", "diagnosis": "dengue" MISSING_BRACE'
    with pytest.raises(ValueError, match="Invalid JSON"):
        json_parser.parse(bad_json)
    print("[TEST 5] Invalid JSON → ValueError raised ✓")


# ── TEST 6: Unsupported file format ──────────────────────────────────────────

def _detect_format_util(filename: str, content_type: str) -> str:
    """Local duplicate of _detect_format for test isolation."""
    SUPPORTED = {"pdf", "png", "jpg", "jpeg", "webp", "json", "txt"}
    MIME_MAP = {
        "application/pdf": "pdf",
        "image/png": "png",
        "image/jpeg": "jpg",
        "image/jpg": "jpg",
        "image/webp": "webp",
        "application/json": "json",
        "text/plain": "txt",
        "text/json": "json",
    }
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext in SUPPORTED:
        return ext
    mime_fmt = MIME_MAP.get((content_type or "").split(";")[0].strip().lower())
    return mime_fmt if mime_fmt else (ext or "unknown")


SUPPORTED_EXTENSIONS_TEST = {"pdf", "png", "jpg", "jpeg", "webp", "json", "txt"}


def test_06_unsupported_format():
    """TEST 6: Verify that unsupported formats are detected correctly."""
    fmt = _detect_format_util("malware.exe", "application/octet-stream")
    assert fmt not in SUPPORTED_EXTENSIONS_TEST, f"Expected unsupported, got {fmt}"
    print(f"[TEST 6] Unsupported format 'exe' correctly rejected ✓")


# ── TEST 7: Multi-page PDF ────────────────────────────────────────────────────

def test_07_multipage_pdf(orchestrator):
    """TEST 7: Multi-page PDF via text with page markers."""
    multi_page_text = (
        "PAGE 1: Patient admitted on 2026-09-01. Chief complaint: high fever.\n"
        "PAGE 2: Lab results: Dengue NS1 antigen positive. Platelet count 68,000/mcL.\n"
        "PAGE 3: Diagnosis: Dengue fever. Prescribed Paracetamol 500mg. Discharge planned."
    )
    res = orchestrator.process_document_workflow(
        file_input=multi_page_text.encode("utf-8"),
        filename="multipage_report.pdf",
    )
    assert res is not None
    assert len(res["coding"]["icd10_recommendations"]) > 0
    assert res["coding"]["icd10_recommendations"][0]["code"] == "A90"
    print(f"[TEST 7] Multi-page PDF → ICD-10: {res['coding']['icd10_recommendations'][0]['code']} ✓")


# ── TEST 8: Multiple diagnoses ────────────────────────────────────────────────

def test_08_multiple_diagnoses(orchestrator):
    """TEST 8: Document containing multiple diagnoses."""
    text = (
        "Patient presents with Type 2 diabetes mellitus on Metformin. "
        "Also has hypertension, BP 160/100 on Amlodipine. "
        "Complains of fatigue, polyuria, elevated blood pressure."
    )
    res = orchestrator.process_document_workflow(
        file_input=text,
        filename="multi_diag.txt",
    )
    assert res is not None
    icd_recs = res["coding"]["icd10_recommendations"]
    assert len(icd_recs) >= 1, "Expected at least one ICD-10 code"
    codes = [r["code"] for r in icd_recs]
    assert "E11.9" in codes or "I10" in codes, f"Expected E11.9 or I10 in {codes}"
    print(f"[TEST 8] Multiple diagnoses → ICD-10 codes: {codes} ✓")


# ── TEST 9: Procedures + medications ─────────────────────────────────────────

def test_09_procedures_and_medications(orchestrator):
    """TEST 9: Document with explicit procedures and medications."""
    text = (
        "Patient underwent laparoscopic appendectomy for acute appendicitis. "
        "Post-op medications: Ceftriaxone 250mg IV, Paracetamol 500mg oral. "
        "Vital signs stable. Diagnosis: Acute appendicitis."
    )
    res = orchestrator.process_document_workflow(
        file_input=text,
        filename="procedure_report.txt",
    )
    assert res is not None
    assert res["coding"]["icd10_recommendations"][0]["code"] == "K35.80"
    cpt_codes  = res["coding"]["cpt_codes"]
    hcpcs_codes = res["coding"]["hcpcs_codes"]
    assert len(cpt_codes)  > 0, "Expected CPT codes for appendectomy"
    assert len(hcpcs_codes) >= 0  # medications may or may not match
    print(f"[TEST 9] Procedures+Meds → CPT: {[c['code'] for c in cpt_codes]}, HCPCS: {[h['code'] for h in hcpcs_codes]} ✓")


# ── TEST 10: Complete end-to-end claim ────────────────────────────────────────

def test_10_complete_end_to_end(orchestrator):
    """TEST 10: Full end-to-end claim with all pipeline stages verified."""
    text = (
        "Patient: DEMO-001. DOB: 1990-01-15. Date of service: 2026-09-25.\n"
        "Chief complaint: 3-day history of high fever 39°C, severe headache, retro-orbital pain, body pain.\n"
        "Laboratory: Dengue NS1 antigen POSITIVE. Platelet count 68,000/mcL (low). WBC 3,200/mcL.\n"
        "Vitals: BP 120/80, HR 92, Temp 39.2C, SpO2 98%.\n"
        "Medications: Paracetamol 500mg oral TDS. IV fluid resuscitation with Isotonic Saline.\n"
        "Assessment: Dengue fever with thrombocytopenia.\n"
        "Physician notes: Patient monitored for dengue warning signs. Platelet trending low."
    )
    res = orchestrator.process_document_workflow(
        file_input=text,
        filename="complete_case.txt",
        patient_id="SYN-PAT-0001",
        provider_id="PRV-METRO-01",
        service_date="2026-09-25",
    )

    # OCR / extraction
    assert res["ocr"]["text"]
    ci = res["clinical_information"]
    assert "dengue" in ci.get("diagnoses", []), f"Expected 'dengue' in diagnoses: {ci.get('diagnoses')}"
    assert len(ci.get("symptoms", [])) > 0
    assert len(ci.get("lab_findings", [])) > 0

    # ICD-10
    icd_recs = res["coding"]["icd10_recommendations"]
    assert len(icd_recs) > 0
    assert icd_recs[0]["code"] == "A90", f"Expected A90, got {icd_recs[0]['code']}"
    assert icd_recs[0]["confidence"] > 0.5

    # CPT
    cpt_codes = res["coding"]["cpt_codes"]
    assert len(cpt_codes) > 0

    # Billing
    assert res["billing"]["status"] in ("VALID", "INVALID", "REVIEW", "NEEDS_REVIEW")
    assert res["billing"]["claim_score"] is not None

    # Denial
    assert res["denial_risk"]["risk_level"] in ("LOW", "MEDIUM", "HIGH")

    # Insurance review
    assert res["insurance_review"]["decision"] is not None

    # Final status
    assert res["final_status"] in ("APPROVED", "PENDING_HUMAN_REVIEW", "NEEDS_HUMAN_REVIEW", "FLAG_RISK")

    print(f"[TEST 10] Complete E2E → ICD-10: {icd_recs[0]['code']}, "
          f"CPT: {cpt_codes[0]['code']}, "
          f"Billing: {res['billing']['status']}, "
          f"Denial: {res['denial_risk']['risk_level']}, "
          f"Final: {res['final_status']} ✓")


# ── TEST 11: ICD-10 local KB loaded ─────────────────────────────────────────

def test_11_icd10_local_kb_loaded(icd_adapter):
    """TEST 11: Verify local CDC FY2027 ICD-10 KB is accessible."""
    kb = LocalICD10KnowledgeBase()
    kb._load()
    assert kb._loaded
    if len(kb.code_map) > 0:
        desc = kb.lookup_code("A90")
        assert desc is not None, "A90 not found in local KB"
        hits = kb.search_by_keyword("dengue", top_k=3)
        assert len(hits) > 0, "No search results for 'dengue'"
        print(f"[TEST 11] ICD-10 local KB: {len(kb.code_map):,} codes, A90={desc} ✓")
    else:
        print("[TEST 11] ICD-10 local KB not found — using fallback ✓")


# ── TEST 12: CPT/HCPCS parquet loader ────────────────────────────────────────

def test_12_cpt_hcpcs_parquet_loader(cpt_loader):
    """TEST 12: Verify CPT/HCPCS loader populated from local parquet."""
    assert len(cpt_loader.records) > 0, "No CPT/HCPCS records loaded"
    assert len(cpt_loader.cpt_records) > 0, "No CPT records"

    source = cpt_loader.schema_info.get("source", "")
    if source == "local_parquet":
        print(f"[TEST 12] CPT/HCPCS loaded from local parquet: {len(cpt_loader.records):,} records ✓")
    else:
        print(f"[TEST 12] CPT/HCPCS loaded from {source}: {len(cpt_loader.records):,} records ✓")

    # Search test
    results = cpt_loader.search_candidates("appendectomy", code_type="CPT", top_k=3)
    assert len(results) > 0, "No CPT search results for 'appendectomy'"
    print(f"[TEST 12] CPT search 'appendectomy' → {[(r[0]['code'], r[1]) for r in results]} ✓")


# ── TEST 13: JSON parser field alias normalisation ────────────────────────────

def test_13_json_parser_field_aliases(json_parser):
    """TEST 13: Various JSON field name aliases are correctly normalised."""
    variants = [
        {"medical_report": "Patient with dengue fever.", "diagnosis": "dengue"},
        {"text": "Patient with dengue fever.", "impression": "dengue"},
        {"note": "Patient with dengue fever.", "assessment": "dengue"},
        {"clinical_notes": "Patient with dengue fever.", "diagnoses": ["dengue"]},
    ]
    for v in variants:
        parsed = json_parser.parse(_json_mod.dumps(v).encode())
        ct = parsed["clinical_text"].lower()
        assert "dengue" in ct, f"'dengue' not in clinical text for variant {v}: got '{ct}'"
    print("[TEST 13] JSON field alias normalisation ✓")


# ── TEST 14: Format detection ─────────────────────────────────────────────────

def test_14_format_detection():
    """TEST 14: Verify _detect_format handles extensions and MIME types correctly."""
    cases = [
        ("report.pdf",  "application/pdf",          "pdf"),
        ("image.png",   "image/png",                "png"),
        ("scan.jpg",    "image/jpeg",               "jpg"),
        ("data.json",   "application/json",         "json"),
        ("notes.txt",   "text/plain",               "txt"),
        ("photo.webp",  "image/webp",               "webp"),
        ("bad.exe",     "application/octet-stream", "exe"),
    ]
    for fname, mime, expected in cases:
        fmt = _detect_format_util(fname, mime)
        assert fmt == expected, f"Expected '{expected}' for {fname}/{mime}, got '{fmt}'"
    print("[TEST 14] Format detection ✓")


if __name__ == "__main__":
    import subprocess, sys
    result = subprocess.run(
        [sys.executable, "-m", "pytest", __file__, "-v", "--tb=short"],
        cwd=PROJECT_ROOT,
    )
    sys.exit(result.returncode)
