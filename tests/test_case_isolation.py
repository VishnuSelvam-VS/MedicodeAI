import os
import sys
import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from app.main import app

client = TestClient(app)

CASE_1_TEXT = """
case_id: CASE-20261001-0001
patient: PAT-2026-0001
provider / plan: MediShield Gold
policy_id: POL-2026-2000
coverage_start: 2026-01-01
coverage_end: 2026-12-31
admission_date: 2026-02-01
authorization_status: OBTAINED
authorization_reference: AUTH-2026-901
covered_services: "Inpatient hospitalization and medically necessary diagnostic and therapeutic services."
exclusions: "Routine wellness screening and services not medically necessary for the documented condition."
claim_total: USD 11,400.00

Itemized charges:
Consultation: 800.00
Laboratory investigations: 1600.00
Imaging / diagnostic service: 1500.00
Medicines: 2500.00
Inpatient / service charges: 5000.00

Pre-authorization was obtained for the planned admission. AUTH-2026-901.
Diagnosis: Community-acquired pneumonia.
"""

CASE_2_TEXT = """
case_id: CASE-20261001-0002
patient: SYN-0002
provider / plan: HealthSecure Plus
policy_id: POL-2026-2001
coverage_start: 2026-01-01
coverage_end: 2026-12-31
admission_date: 2026-02-05
authorization_status: OBTAINED
authorization_reference: AUTH-260205-1001
covered_services: "Inpatient hospitalization and medically necessary diagnostic and therapeutic services."
exclusions: "Routine wellness screening and services not medically necessary for the documented condition."
claim_total: 12550.00

Itemized charges:
Consultation: 900.00
Laboratory investigations: 1950.00
Imaging / diagnostic service: 1800.00
Medicines: 2450.00
Inpatient / service charges: 5450.00

Pre-authorization was obtained for the planned admission. AUTH-260205-1001.
Diagnosis: Acute gastroenteritis with dehydration.
"""

def analyze_case(case_text, case_id, filename):
    res = client.post(
        "/api/v1/analyze",
        files={"file": (filename, case_text, "text/plain")},
        data={"case_id": case_id}
    )
    assert res.status_code == 200, res.text
    return res.json()

def test_bidirectional_case_isolation():
    # ── Order 1: CASE 1 followed by CASE 2 ───────────────────────────
    res1_order1 = analyze_case(CASE_1_TEXT, "CASE-20261001-0001", "case1.txt")
    res2_order1 = analyze_case(CASE_2_TEXT, "CASE-20261001-0002", "case2.txt")

    # ── Order 2: CASE 2 followed by CASE 1 ───────────────────────────
    res2_order2 = analyze_case(CASE_2_TEXT, "CASE-20261001-0002", "case2.txt")
    res1_order2 = analyze_case(CASE_1_TEXT, "CASE-20261001-0001", "case1.txt")

    # ── Assertions for CASE-20261001-0001 (Must be identical across both orders) ──
    for res1 in [res1_order1, res1_order2]:
        assert res1["case_id"] == "CASE-20261001-0001"
        assert res1["claim_data"]["policy_id"] == "POL-2026-2000"
        assert res1["claim_data"]["insurance_provider"] == "MediShield Gold"
        assert res1["claim_data"]["policy_active"] is True
        assert res1["claim_data"]["coverage_valid"] is True
        assert res1["claim_data"]["total_billed_amount"] == 11400.00
        assert res1["insurance"]["billing"]["status"] == "CONSISTENT"
        assert res1["billing_validation"]["status"] == "CONSISTENT"
        assert res1["insurance"]["policy"]["policy_id"] == "POL-2026-2000"
        assert res1["insurance"]["policy"]["active"] is True
        assert res1["insurance"]["policy"]["coverage_valid"] is True
        assert res1["insurance"]["authorization"]["status"] == "OBTAINED"
        assert res1["insurance"]["authorization"]["reference"] == "AUTH-2026-901"
        assert res1["insurance"]["benefits"]["status"] == "SUPPORTED"
        assert res1["insurance"]["benefits"]["exclusion_match"] is False
        assert res1["insurance"]["financial"]["status"] == "UNCERTAIN"
        assert res1["insurance"]["final_status"] in ("APPROVED", "NEEDS_HUMAN_REVIEW", "FLAG_RISK")
        assert res1["final_status"] in ("APPROVED", "NEEDS_HUMAN_REVIEW", "FLAG_RISK")

    # ── Assertions for CASE-20261001-0002 (Must be identical across both orders) ──
    for res2 in [res2_order1, res2_order2]:
        assert res2["case_id"] == "CASE-20261001-0002"
        assert res2["claim_data"]["policy_id"] == "POL-2026-2001"
        assert res2["claim_data"]["insurance_provider"] == "HealthSecure Plus"
        assert res2["claim_data"]["policy_active"] is True
        assert res2["claim_data"]["coverage_valid"] is True
        assert res2["claim_data"]["total_billed_amount"] == 12550.00
        assert res2["insurance"]["billing"]["status"] == "CONSISTENT"
        assert res2["billing_validation"]["status"] == "CONSISTENT"
        assert res2["insurance"]["policy"]["policy_id"] == "POL-2026-2001"
        assert res2["insurance"]["policy"]["active"] is True
        assert res2["insurance"]["policy"]["coverage_valid"] is True
        assert res2["insurance"]["authorization"]["status"] == "OBTAINED"
        assert res2["insurance"]["authorization"]["reference"] == "AUTH-260205-1001"
        assert res2["insurance"]["benefits"]["status"] == "SUPPORTED"
        assert res2["insurance"]["benefits"]["exclusion_match"] is False
        assert res2["insurance"]["financial"]["status"] == "UNCERTAIN"
        assert res2["insurance"]["final_status"] in ("APPROVED", "NEEDS_HUMAN_REVIEW", "FLAG_RISK")
        assert res2["final_status"] in ("APPROVED", "NEEDS_HUMAN_REVIEW", "FLAG_RISK")

    # ── Test GET /api/claims/{case_id}/insurance endpoint ────────────
    ins1_res = client.get("/api/claims/CASE-20261001-0001/insurance")
    assert ins1_res.status_code == 200
    ins1 = ins1_res.json()
    assert ins1["case_id"] == "CASE-20261001-0001"
    assert ins1["policy"]["policy_id"] == "POL-2026-2000"
    assert ins1["policy"]["active"] is True
    assert ins1["policy"]["coverage_valid"] is True
    assert ins1["authorization"]["status"] == "OBTAINED"
    assert ins1["benefits"]["status"] == "SUPPORTED"
    assert ins1["billing"]["status"] == "CONSISTENT"
    assert ins1["financial"]["status"] == "UNCERTAIN"
    assert ins1["final_status"] in ("APPROVED", "NEEDS_HUMAN_REVIEW", "FLAG_RISK")

    ins2_res = client.get("/api/claims/CASE-20261001-0002/insurance")
    assert ins2_res.status_code == 200
    ins2 = ins2_res.json()
    assert ins2["case_id"] == "CASE-20261001-0002"
    assert ins2["policy"]["policy_id"] == "POL-2026-2001"
    assert ins2["policy"]["active"] is True
    assert ins2["policy"]["coverage_valid"] is True
    assert ins2["authorization"]["status"] == "OBTAINED"
    assert ins2["benefits"]["status"] == "SUPPORTED"
    assert ins2["billing"]["status"] == "CONSISTENT"
    assert ins2["financial"]["status"] == "UNCERTAIN"
    assert ins2["final_status"] in ("APPROVED", "NEEDS_HUMAN_REVIEW", "FLAG_RISK")
