"""
Tests for MediCodeAI Critical Medical Negation Rule and Billing Source-of-Truth Rule.

Rules verified:
1. CRITICAL MEDICAL NEGATION RULE:
   - "Acute appendicitis without perforation, gangrene or abscess"
     - Acute appendicitis = PRESENT
     - Perforation = ABSENT
     - Gangrene = ABSENT
     - Abscess = ABSENT
     The diagnosis must remain coded as acute appendicitis.
     The word "without" applies only to the clinical conditions immediately governed by that qualifier.
     Never convert "Diagnosis X without complication Y" into "Diagnosis X is NEGATED."
     Only mark a diagnosis as NEGATED when the document explicitly states that the diagnosis itself
     is absent, ruled out, denied, or not present.
     True negation examples:
     - "No appendicitis"
     - "Appendicitis ruled out"
     - "There is no evidence of appendicitis"
     - "Appendicitis was excluded"
     Examples that are NOT negation:
     - "Acute appendicitis without perforation"
     - "Pneumonia without respiratory failure"
     - "Diabetes without complications"
     - "Fracture without displacement"

2. BILLING SOURCE-OF-TRUTH RULE:
   - The billing agent must use monetary values extracted from the CURRENT medical claim document.
   - Never reuse billing amounts from previous claims, previous cases, cached results, database records, demo data.
   - Every billing value must be associated with the current case_id.
   - For the current document:
     reported_total = extracted current document value
     calculated_total = calculated from current document line items
   - If both values are explicitly provided and equal (abs(diff) <= 0.01):
     status = CONSISTENT
   - If abs(reported_total - calculated_total) > 0.01:
     status = INCONSISTENT
   - If neither value can be reliably extracted:
     status = NOT_AVAILABLE
   - Recommendation & status:
     AI RECOMMENDATION: APPROVE_FOR_SUBMISSION
     FINAL STATUS: PENDING_HUMAN_REVIEW
"""

import pytest
from clinical_extractor.governing_extractor import GoverningExtractor
from clinical_extractor.document_analysis import EntityStatus
from agents.coding_agent.agent import MedicalCodingAgent
from agents.billing_agent.agent import BillingAgent
from agents.insurance_claims_agent.agent import InsuranceClaimsAgent
from agents.orchestrator import MediCodeAIOrchestrator


@pytest.fixture
def extractor():
    return GoverningExtractor()


@pytest.fixture
def coding_agent():
    return MedicalCodingAgent()


@pytest.fixture
def billing_agent():
    return BillingAgent()


@pytest.fixture
def insurance_agent():
    return InsuranceClaimsAgent()


@pytest.fixture
def orchestrator():
    return MediCodeAIOrchestrator()


# ==============================================================================
# 1. MEDICAL NEGATION RULE TESTS
# ==============================================================================

def test_acute_appendicitis_without_complications_extraction(extractor):
    """
    'Acute appendicitis without perforation, gangrene or abscess'
    Correct interpretation:
    - Acute appendicitis = PRESENT (CONFIRMED)
    - Perforation = ABSENT (NEGATED qualifier)
    - Gangrene = ABSENT (NEGATED qualifier)
    - Abscess = ABSENT (NEGATED qualifier)
    """
    text = """
    Assessment:
    Patient presents with acute appendicitis without perforation, gangrene or abscess.
    Plan:
    Laparoscopic appendectomy scheduled.
    """
    dao = extractor.extract(text, case_id="CASE-APP-01")

    confirmed = [d.entity.lower() for d in dao.confirmed_diagnoses]
    negated = [n.entity.lower() for n in dao.negated_conditions]

    # Primary diagnosis MUST be confirmed and present
    assert any("appendicitis" in d for d in confirmed), f"Appendicitis must be CONFIRMED. Got: {confirmed}"
    assert not any("appendicitis" in n for n in negated), f"Appendicitis must NOT be negated. Got: {negated}"

    # Governed qualifiers MUST be detected as absent/negated
    assert any("abscess" in n for n in negated), f"Abscess should be marked absent/negated. Got: {negated}"


def test_acute_appendicitis_without_complications_coding(extractor, coding_agent):
    """
    Verify that the coding agent codes acute appendicitis and does NOT reject it
    due to 'abscess' or 'perforation' being in the negated_set when the code
    description explicitly specifies 'without perforation or abscess' (K35.80).
    """
    text = """
    Assessment:
    Acute appendicitis without perforation, gangrene or abscess.
    Plan:
    Appendectomy.
    """
    dao = extractor.extract(text, case_id="CASE-APP-02")
    coding_res = coding_agent.generate_coding_output(dao, raw_text=text)

    # Must contain acute appendicitis diagnosis recommendation
    diagnoses = coding_res.get("diagnoses", [])
    rejected = coding_res.get("rejected_codes", [])

    coded_icd = [d.get("icd10_code") for d in diagnoses]
    assert len(diagnoses) > 0, f"Expected appendicitis code to be accepted, but none found. Rejected: {rejected}"
    assert any(c.startswith("K35") for c in coded_icd), f"Expected K35 series code. Got: {coded_icd}"

    # Must NOT have rejected K35.80 due to abscess
    rejected_reasons = [r.get("reason", "") for r in rejected]
    assert not any("maps to NEGATED condition 'abscess'" in r for r in rejected_reasons), (
        f"K35.80 must not be falsely rejected for negated abscess. Rejected: {rejected}"
    )


def test_qualifier_without_examples_are_not_negated(extractor):
    """
    Examples that are NOT negation:
    - 'Acute appendicitis without perforation'
    - 'Pneumonia without respiratory failure'
    - 'Diabetes without complications'
    - 'Fracture without displacement'
    """
    examples = [
        ("Assessment: Acute appendicitis without perforation.", "appendicitis"),
        ("Assessment: Acute pneumonia without respiratory failure.", "pneumonia"),
        ("Assessment: Type 2 diabetes mellitus without complications.", "diabetes"),
        ("Assessment: Fracture without displacement.", "fracture"),
    ]

    for text, primary_disease in examples:
        dao = extractor.extract(text, case_id="CASE-QUAL-TEST")
        confirmed = [d.entity.lower() for d in dao.confirmed_diagnoses]
        negated = [n.entity.lower() for n in dao.negated_conditions]

        assert any(primary_disease in d for d in confirmed), (
            f"Primary disease '{primary_disease}' must be CONFIRMED. Confirmed: {confirmed}, Negated: {negated}"
        )
        assert not any(primary_disease in n for n in negated), (
            f"Primary disease '{primary_disease}' must NOT be negated. Negated: {negated}"
        )


def test_true_negation_examples_are_negated(extractor):
    """
    Examples of true negation:
    - 'No appendicitis'
    - 'Appendicitis ruled out'
    - 'There is no evidence of appendicitis'
    - 'Appendicitis was excluded'
    """
    true_neg_examples = [
        "Assessment: Patient has abdominal pain. No appendicitis found.",
        "Assessment: Abdominal pain. Appendicitis ruled out after ultrasound.",
        "Assessment: There is no evidence of appendicitis on clinical exam.",
        "Assessment: Appendicitis was excluded by surgical consultation.",
    ]

    for text in true_neg_examples:
        dao = extractor.extract(text, case_id="CASE-TRUE-NEG")
        confirmed = [d.entity.lower() for d in dao.confirmed_diagnoses]
        negated = [n.entity.lower() for n in dao.negated_conditions]

        assert not any("appendicitis" in d for d in confirmed), (
            f"Appendicitis must NOT be confirmed in true negation: '{text}'. Confirmed: {confirmed}"
        )
        assert any("appendicitis" in n for n in negated), (
            f"Appendicitis MUST be negated in true negation: '{text}'. Negated: {negated}"
        )


# ==============================================================================
# 2. BILLING SOURCE-OF-TRUTH RULE TESTS
# ==============================================================================

def test_billing_consistency_exact_match(billing_agent, insurance_agent):
    """
    When reported_total and calculated_total are both explicitly provided and equal:
    status = CONSISTENT.
    """
    claim_data = {
        "case_id": "CASE-BILL-001",
        "claim_id": "CLM-BILL-001",
        "reported_total": 1500.00,
        "total_billed_amount": 1500.00,
        "line_items": [
            {"description": "Consultation", "amount": 500.00},
            {"description": "Diagnostic Test", "amount": 1000.00},
        ],
        "currency": "USD",
    }
    # Billing Agent
    b_res = billing_agent.validate_claim(claim_data)
    assert b_res["case_id"] == "CASE-BILL-001"
    assert b_res["reported_total"] == 1500.00
    assert b_res["calculated_total"] == 1500.00
    assert b_res["billing_consistency"] == "CONSISTENT"

    # Insurance Claims Agent
    ins_res = insurance_agent.validate_claim(claim_data)
    b_val = ins_res["billing_validation"]
    assert b_val["case_id"] == "CASE-BILL-001"
    assert b_val["status"] == "CONSISTENT"
    assert b_val["reported_total"] == 1500.00
    assert b_val["calculated_total"] == 1500.00
    assert b_val["difference"] == 0.0


def test_billing_inconsistent_mismatch(billing_agent, insurance_agent):
    """
    When abs(reported_total - calculated_total) > 0.01:
    status = INCONSISTENT.
    """
    claim_data = {
        "case_id": "CASE-BILL-002",
        "claim_id": "CLM-BILL-002",
        "reported_total": 2000.00,
        "total_billed_amount": 2000.00,
        "line_items": [
            {"description": "Consultation", "amount": 500.00},
            {"description": "Surgery fee", "amount": 1200.00},  # Sum = 1700.00 != 2000.00
        ],
        "currency": "USD",
    }
    # Billing Agent
    b_res = billing_agent.validate_claim(claim_data)
    assert b_res["case_id"] == "CASE-BILL-002"
    assert b_res["billing_consistency"] == "INCONSISTENT"
    assert any("mismatch" in e.lower() or "inconsistency" in e.lower() for e in b_res["errors"])

    # Insurance Claims Agent
    ins_res = insurance_agent.validate_claim(claim_data)
    b_val = ins_res["billing_validation"]
    assert b_val["case_id"] == "CASE-BILL-002"
    assert b_val["status"] == "INCONSISTENT"
    assert b_val["difference"] == 300.00


def test_billing_not_available_when_no_data(billing_agent, insurance_agent):
    """
    When neither reported_total nor line items can be reliably extracted:
    status = NOT_AVAILABLE.
    Never invent a monetary value.
    """
    claim_data = {
        "case_id": "CASE-BILL-003",
        "claim_id": "CLM-BILL-003",
        "reported_total": None,
        "total_billed_amount": None,
        "line_items": [],
        "currency": "USD",
    }
    # Billing Agent
    b_res = billing_agent.validate_claim(claim_data)
    assert b_res["case_id"] == "CASE-BILL-003"
    assert b_res["billing_consistency"] == "NOT_AVAILABLE"
    assert b_res["total_billed_amount"] is None
    assert b_res["reported_total"] is None
    assert b_res["calculated_total"] is None

    # Insurance Claims Agent
    ins_res = insurance_agent.validate_claim(claim_data)
    b_val = ins_res["billing_validation"]
    assert b_val["case_id"] == "CASE-BILL-003"
    assert b_val["status"] == "NOT_AVAILABLE"
    assert b_val["reported_total"] is None
    assert b_val["calculated_total"] is None


def test_no_cross_case_amount_leakage(orchestrator):
    """
    Verify that analyzing a document with NO billing information does NOT
    leak or reuse amounts from another case, database records, or demo datasets.
    """
    doc_without_billing = """
    Patient: John Doe
    Service Date: 2026-02-15
    Assessment:
    Acute pneumonia without respiratory failure.
    Plan:
    Antibiotics.
    """
    res = orchestrator.process_document_workflow(
        file_input=doc_without_billing,
        filename="doc_no_billing.txt",
        case_id="CASE-ISOLATION-NO-BILLING",
    )

    # Document has no billing; orchestrator must not invent or fall back to demo amounts
    assert res["case_id"] == "CASE-ISOLATION-NO-BILLING"
    assert res["claim_data"]["total_billed_amount"] is None
    assert res["billing_validation"]["status"] == "NOT_AVAILABLE"
    assert res["billing_validation"]["reported_total"] is None
    assert res["billing_validation"]["calculated_total"] is None


def test_ai_recommendation_and_final_status_format(insurance_agent):
    """
    Verify output formatting:
    AI RECOMMENDATION: APPROVE_FOR_SUBMISSION
    FINAL STATUS: PENDING_HUMAN_REVIEW
    """
    claim_data = {
        "case_id": "CASE-REC-001",
        "claim_id": "CLM-REC-001",
        "policy_id": "POL-2026-001",
        "service_date": "2026-06-15",
        "date_of_service": "2026-06-15",
        "policy_active": True,
        "coverage_valid": True,
        "reported_total": 500.00,
        "total_billed_amount": 500.00,
        "diagnosis_codes": ["K35.80"],
        "line_items": [{"description": "Consultation", "amount": 500.00}],
        "currency": "USD",
    }
    policy_data = {
        "policy_id": "POL-2026-001",
        "policy_active": True,
        "coverage_valid": True,
        "coverage_start": "2025-01-01",
        "coverage_end": "2026-12-31",
        "requires_prior_authorization": False,
        "covered_services": ["consultation", "surgery"],
        "exclusions": ["cosmetic"],
        "deductible": 100.0,
        "coverage_limit": 10000.0,
    }
    clinical_doc = {
        "diagnoses": ["acute appendicitis"],
        "procedures": ["consultation"],
    }
    coding_output = {
        "icd10_codes": [{"code": "K35.80"}],
        "cpt_hcpcs_codes": [],
    }

    res = insurance_agent.validate_claim(
        claim_data=claim_data,
        policy_info=policy_data,
        clinical_doc=clinical_doc,
        coding_output=coding_output,
    )

    assert res["ai_recommendation"] in ("APPROVE_FOR_SUBMISSION", "APPROVE_FOR_SUBMISSION_WITH_FINANCIAL_REVIEW")
    assert res["final_status"] == "PENDING_HUMAN_REVIEW"
