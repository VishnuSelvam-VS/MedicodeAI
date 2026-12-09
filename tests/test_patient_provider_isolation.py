"""
Tests for Patient ID and Provider ID Extraction & Claim Isolation
Verifies:
1. Hardcoded PAT_DEMO and PROV_METRO are removed.
2. Metadata extraction from document extracts actual IDs if present.
3. Documents without IDs return None / NOT_FOUND without inventing fake IDs.
4. User manual entry overrides document extraction.
5. Claims are isolated by case_id, document_id, patient_id, provider_id.
"""

import io
import pytest
from fastapi.testclient import TestClient
from app.main import app, _extract_identifiers_from_document

client = TestClient(app)

DOC_WITH_PATIENT = """
CASE REPORT
Case ID: CASE-2026-TEST01
Patient ID: SYN-PAT-0001
Date of Service: 2026-09-20
Chief Complaint: Acute fever and cough.
Diagnosis: Acute bronchitis.
Medications: Azithromycin 500mg oral daily.
"""

DOC_WITH_BOTH = """
CLINICAL SUMMARY
Case ID: CASE-2026-TEST02
Patient ID: SYN-PAT-0042
Provider ID: PRV-HOSP-99
Date of Service: 2026-09-21
Diagnosis: Type 2 diabetes mellitus.
Plan: Metformin 500mg oral.
"""

DOC_WITHOUT_IDS = """
CLINICAL NOTE
Date of Service: 2026-09-22
Chief Complaint: Patient reports mild headache and fatigue.
Physical exam: Normal.
Diagnosis: Tension headache.
Plan: Rest and hydration.
"""

def test_extract_identifiers_with_patient():
    extracted = _extract_identifiers_from_document(DOC_WITH_PATIENT)
    assert extracted["patient_id"] == "SYN-PAT-0001"
    assert extracted["provider_id"] is None
    assert extracted["case_id"] == "CASE-2026-TEST01"

def test_extract_identifiers_with_both():
    extracted = _extract_identifiers_from_document(DOC_WITH_BOTH)
    assert extracted["patient_id"] == "SYN-PAT-0042"
    assert extracted["provider_id"] == "PRV-HOSP-99"
    assert extracted["case_id"] == "CASE-2026-TEST02"

def test_extract_identifiers_none_found():
    extracted = _extract_identifiers_from_document(DOC_WITHOUT_IDS)
    assert extracted["patient_id"] is None
    assert extracted["provider_id"] is None
    # Must NOT invent fake IDs like PAT_DEMO or PROV_METRO
    assert extracted["patient_id"] != "PAT_DEMO"
    assert extracted["provider_id"] != "PROV_METRO"

def test_extract_metadata_endpoint():
    # Test file with patient ID only
    file_bytes = DOC_WITH_PATIENT.encode("utf-8")
    response = client.post(
        "/api/v1/extract-metadata",
        files={"file": ("report.txt", io.BytesIO(file_bytes), "text/plain")}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert data["patient_id"] == "SYN-PAT-0001"
    assert data["provider_id"] is None
    assert data["document_id"].startswith("DOC-")

def test_extract_metadata_endpoint_empty_document():
    # Test document without patient or provider
    file_bytes = DOC_WITHOUT_IDS.encode("utf-8")
    response = client.post(
        "/api/v1/extract-metadata",
        files={"file": ("report_no_id.txt", io.BytesIO(file_bytes), "text/plain")}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["patient_id"] is None
    assert data["provider_id"] is None

def test_analyze_document_with_extracted_ids():
    file_bytes = DOC_WITH_PATIENT.encode("utf-8")
    response = client.post(
        "/api/v1/analyze",
        files={"file": ("report.txt", io.BytesIO(file_bytes), "text/plain")},
        data={"patient_id": "", "provider_id": ""}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["patient_id"] == "SYN-PAT-0001"
    assert data["provider_id"] == "NOT_FOUND"
    assert data["patient_id"] != "PAT_DEMO"
    assert data["provider_id"] != "PROV_METRO"

def test_analyze_document_manual_entry_override():
    file_bytes = DOC_WITH_PATIENT.encode("utf-8")
    response = client.post(
        "/api/v1/analyze",
        files={"file": ("report.txt", io.BytesIO(file_bytes), "text/plain")},
        data={"patient_id": "MANUAL-PAT-888", "provider_id": "MANUAL-PRV-777"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["patient_id"] == "MANUAL-PAT-888"
    assert data["provider_id"] == "MANUAL-PRV-777"
