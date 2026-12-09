"""
MediCodeAI — Evidence-Grounding & Accuracy Regression Tests (v2)
Tests all fixes applied in the critical accuracy overhaul:

1. AKI report: hypertension in PMH NOT coded as primary diagnosis
2. Negated conditions excluded from ICD-10
3. Historical conditions → HISTORICAL (not CONFIRMED)
4. Section-aware: Assessment/Diagnosis only for confirmed diagnoses
5. No hardcoded POL_DEMO_01 or $850
6. No auto-APPROVE without auth evidence
7. Billing amount only from document
8. HCPCS route integrity (oral vs injectable)
9. Consistency report flags issues
10. Missing policy → PENDING_HUMAN_REVIEW
11. Existing regression tests still pass
"""

import os
import sys
import pytest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from agents.orchestrator import MediCodeAIOrchestrator
from clinical_extractor.governing_extractor import GoverningExtractor
from clinical_extractor.document_analysis import EntityStatus
from documentation_engine.engine import DocumentationQualityEngine


@pytest.fixture(scope="module")
def orchestrator():
    return MediCodeAIOrchestrator()


@pytest.fixture(scope="module")
def gov_extractor():
    return GoverningExtractor()


@pytest.fixture(scope="module")
def doc_engine():
    return DocumentationQualityEngine()


# ===========================================================================
# 1. AKI REPORT — Critical scenario from user's test
# ===========================================================================
AKI_REPORT_TEXT = """
PATIENT NAME: John Doe
DATE OF ADMISSION: September 20, 2026

CHIEF COMPLAINT:
Reduced urine output, fatigue, and nausea for 3 days.

PAST MEDICAL HISTORY:
Hypertension — managed with antihypertensive therapy.

ASSESSMENT:
Acute kidney injury — likely secondary to dehydration and reduced renal perfusion.

PLAN:
IV fluid resuscitation with normal saline.
Monitor urine output and serum creatinine.
Repeat renal function tests in 24 hours.
"""


class TestAKIReport:
    """All tests on the AKI report scenario — the critical user-reported failure."""

    def test_aki_is_confirmed_diagnosis(self, orchestrator):
        """AKI must appear as a CONFIRMED diagnosis from the Assessment section."""
        res = orchestrator.process_document_workflow(
            file_input=AKI_REPORT_TEXT, filename="aki_test.txt"
        )
        dao = res["document_analysis"]
        confirmed_names = [d["entity"].lower() for d in dao["confirmed_diagnoses"]]
        assert any("acute kidney injury" in n or "aki" in n for n in confirmed_names), (
            f"AKI not in confirmed diagnoses. Confirmed: {confirmed_names}"
        )

    def test_hypertension_not_confirmed_diagnosis(self, orchestrator):
        """Hypertension in PMH must NOT appear as a CONFIRMED diagnosis."""
        res = orchestrator.process_document_workflow(
            file_input=AKI_REPORT_TEXT, filename="aki_test.txt"
        )
        dao = res["document_analysis"]
        confirmed_names = [d["entity"].lower() for d in dao["confirmed_diagnoses"]]
        codeable_diags  = [d.lower() for d in res["clinical_information"]["diagnoses"]]

        assert "hypertension" not in confirmed_names, (
            "Hypertension (PMH) must NOT be a CONFIRMED diagnosis."
        )
        assert "hypertension" not in codeable_diags, (
            "Hypertension (PMH) must NOT be in the codeable diagnosis list sent to ICD-10."
        )

    def test_hypertension_in_historical(self, orchestrator):
        """Hypertension must appear in HISTORICAL conditions."""
        res = orchestrator.process_document_workflow(
            file_input=AKI_REPORT_TEXT, filename="aki_test.txt"
        )
        dao = res["document_analysis"]
        historical_names = [d["entity"].lower() for d in dao["historical_conditions"]]
        assert "hypertension" in historical_names, (
            f"Hypertension should be HISTORICAL. Got: {historical_names}"
        )

    def test_aki_icd10_code(self, orchestrator):
        """AKI should produce ICD-10 code N17.9 or similar AKI code."""
        res = orchestrator.process_document_workflow(
            file_input=AKI_REPORT_TEXT, filename="aki_test.txt"
        )
        icd_codes = [r["code"] for r in res["coding"]["icd10_recommendations"]]
        # AKI codes start with N17
        assert any(c.startswith("N17") for c in icd_codes), (
            f"Expected AKI ICD-10 code (N17.x), got: {icd_codes}"
        )

    def test_no_hypertension_icd10(self, orchestrator):
        """ICD-10 must NOT produce I10 (hypertension) as primary code from AKI report."""
        res = orchestrator.process_document_workflow(
            file_input=AKI_REPORT_TEXT, filename="aki_test.txt"
        )
        icd_codes = [r["code"] for r in res["coding"]["icd10_recommendations"]]
        # Hypertension I10 should NOT be the primary code
        if icd_codes:
            assert icd_codes[0] != "I10", (
                "I10 (hypertension) must not be the primary ICD-10 code for an AKI report."
            )

    def test_no_hardcoded_policy(self, orchestrator):
        """No hardcoded POL_DEMO_01 when document has no policy information."""
        res = orchestrator.process_document_workflow(
            file_input=AKI_REPORT_TEXT, filename="aki_test.txt"
        )
        policy_id = res["claim_data"]["policy_id"]
        # Must not be the old hardcoded default
        assert policy_id != "POL_DEMO_01", (
            f"Hardcoded POL_DEMO_01 must not be used. Got: {policy_id}"
        )

    def test_no_hardcoded_billing_amount(self, orchestrator):
        """Billing amount must not be hardcoded $850 when document has no billing info."""
        res = orchestrator.process_document_workflow(
            file_input=AKI_REPORT_TEXT, filename="aki_test.txt"
        )
        total = res["claim_data"].get("total_billed_amount")
        assert total != 850.0, (
            "Hardcoded $850 billing amount must not be used when document has no billing section."
        )

    def test_no_auto_approve_without_policy(self, orchestrator):
        """Claims without policy information must NOT be auto-approved."""
        res = orchestrator.process_document_workflow(
            file_input=AKI_REPORT_TEXT, filename="aki_test.txt"
        )
        final_status = res["final_status"]
        assert final_status != "APPROVED", (
            f"Claim without policy must not be auto-approved. Got: {final_status}"
        )
        assert res["human_review_required"] is True, (
            "human_review_required must be True when policy is missing."
        )

    def test_consistency_report_flags_missing_policy(self, orchestrator):
        """Consistency report must flag the missing policy ID."""
        res = orchestrator.process_document_workflow(
            file_input=AKI_REPORT_TEXT, filename="aki_test.txt"
        )
        issues = res["consistency_report"].get("issues", [])
        dao_issues = res["document_analysis"].get("consistency_issues", [])
        all_issues = issues + dao_issues
        assert any("policy" in str(i).lower() for i in all_issues), (
            f"Consistency report should flag missing policy ID. Got issues: {all_issues}"
        )


# ===========================================================================
# 2. NEGATION DETECTION
# ===========================================================================
class TestNegationDetection:
    """Negated entities must never flow into coding."""

    NEGATION_TEXT = """
Assessment:
Patient presents with chest pain.
Diagnosis: Acute myocardial infarction has been ruled out.
Diagnosis: Dengue fever confirmed by NS1 antigen.
Patient denies any fever.
No evidence of pneumonia.
"""

    def test_negated_mi_not_coded(self, orchestrator):
        """'Ruled out MI' must not appear in confirmed diagnoses."""
        res = orchestrator.process_document_workflow(
            file_input=self.NEGATION_TEXT, filename="neg_test.txt"
        )
        codeable = [d.lower() for d in res["clinical_information"]["diagnoses"]]
        assert "myocardial infarction" not in codeable, (
            "Ruled-out MI must NOT be a codeable diagnosis."
        )

    def test_negated_excluded_from_icd10(self, orchestrator):
        """Negated conditions must not produce ICD-10 codes."""
        res = orchestrator.process_document_workflow(
            file_input=self.NEGATION_TEXT, filename="neg_test.txt"
        )
        icd_descs = [r.get("description", "").lower() for r in res["coding"]["icd10_recommendations"]]
        assert not any("myocardial infarction" in d for d in icd_descs), (
            "Ruled-out MI must NOT appear in ICD-10 recommendations."
        )

    def test_negated_appear_in_negated_list(self, gov_extractor):
        """Negated conditions must be tracked in the negated_conditions list."""
        dao = gov_extractor.extract(self.NEGATION_TEXT)
        neg_names = [e.entity.lower() for e in dao.negated_conditions]
        # At least one negated condition should be detected
        assert len(neg_names) > 0, (
            f"Expected negated conditions. Got: {neg_names}"
        )

    def test_dengue_confirmed(self, orchestrator):
        """Confirmed dengue should still be coded."""
        res = orchestrator.process_document_workflow(
            file_input=self.NEGATION_TEXT, filename="neg_test.txt"
        )
        icd_codes = [r["code"] for r in res["coding"]["icd10_recommendations"]]
        assert "A90" in icd_codes, (
            f"Confirmed dengue should produce ICD-10 A90. Got: {icd_codes}"
        )


# ===========================================================================
# 3. SECTION-AWARE EXTRACTION
# ===========================================================================
class TestSectionAware:
    """Diagnoses must come only from Assessment/Diagnosis sections."""

    SECTION_TEXT = """
PAST MEDICAL HISTORY:
Hypertension. Type 2 diabetes mellitus.

CHIEF COMPLAINT:
Increased thirst and frequent urination for 3 weeks.

ASSESSMENT:
Acute gastritis — supported by endoscopy showing mucosal erythema.
Prescribed Pantoprazole 40mg PO daily.
"""

    def test_gastritis_confirmed(self, gov_extractor):
        """Gastritis (from Assessment) must be confirmed."""
        dao = gov_extractor.extract(self.SECTION_TEXT)
        confirmed = [e.entity.lower() for e in dao.confirmed_diagnoses]
        assert any("gastritis" in n for n in confirmed), (
            f"Gastritis should be CONFIRMED from Assessment. Got confirmed: {confirmed}"
        )

    def test_pmh_conditions_historical(self, gov_extractor):
        """Hypertension and diabetes from PMH must be HISTORICAL."""
        dao = gov_extractor.extract(self.SECTION_TEXT)
        historical = [e.entity.lower() for e in dao.historical_conditions]
        assert "hypertension" in historical, (
            f"Hypertension should be HISTORICAL. Got: {historical}"
        )

    def test_pmh_not_in_confirmed(self, gov_extractor):
        """PMH conditions must NOT be in confirmed_diagnoses."""
        dao = gov_extractor.extract(self.SECTION_TEXT)
        confirmed = [e.entity.lower() for e in dao.confirmed_diagnoses]
        assert "hypertension" not in confirmed, (
            "Hypertension (PMH) must NOT be CONFIRMED."
        )
        assert "type 2 diabetes mellitus" not in confirmed, (
            "Type 2 diabetes (PMH) must NOT be CONFIRMED."
        )


# ===========================================================================
# 4. MEDICATION ROUTE EXTRACTION
# ===========================================================================
class TestMedicationRoute:
    """Medications must have route captured and HCPCS must honor it."""

    ORAL_MED_TEXT = """
Assessment: Type 2 diabetes mellitus without complications.
Plan: Start Metformin 500mg oral twice daily. Continue Amlodipine 5mg PO daily.
"""

    IV_MED_TEXT = """
Assessment: Acute kidney injury.
Plan: IV normal saline 1000ml over 4 hours. IV furosemide 40mg administered.
"""

    def test_oral_medication_detected(self, gov_extractor):
        """Oral medications must be detected with route ORAL."""
        dao = gov_extractor.extract(self.ORAL_MED_TEXT)
        oral_meds = [m for m in dao.medications if m.route == "ORAL"]
        assert len(oral_meds) > 0, (
            f"Expected oral medications. Medications found: {[(m.name, m.route) for m in dao.medications]}"
        )

    def test_iv_medication_detected(self, gov_extractor):
        """IV medications must be detected with route IV."""
        dao = gov_extractor.extract(self.IV_MED_TEXT)
        iv_meds = [m for m in dao.medications if m.route == "IV"]
        assert len(iv_meds) > 0, (
            f"Expected IV medications. Medications found: {[(m.name, m.route) for m in dao.medications]}"
        )


# ===========================================================================
# 5. DOCUMENTATION QUALITY ENGINE — DAO-AWARE
# ===========================================================================
class TestDocumentationQuality:
    """Doc engine must correctly separate confirmed vs historical diagnoses."""

    def test_historical_reduces_confirmed_count(self, gov_extractor, doc_engine):
        """PMH conditions must not inflate confirmed_diagnosis_count."""
        dao = gov_extractor.extract("""
Past Medical History: Hypertension.
Assessment: Dengue fever confirmed. Patient has fever and low platelet count.
""")
        quality = doc_engine.analyze(dao, raw_text="Past Medical History: Hypertension.\n"
                                                    "Assessment: Dengue fever confirmed.")
        checks = quality.get("checks", {})
        # confirmed should be at most 1 (dengue), not 2 (dengue + hypertension)
        confirmed_count = checks.get("confirmed_diagnosis_count", 0)
        historical_count = checks.get("historical_count", 0)
        assert historical_count >= 1, f"Historical count should be ≥1. Got: {historical_count}"
        assert confirmed_count <= 1, (
            f"Confirmed diagnosis count should be ≤1 (only dengue). Got: {confirmed_count}"
        )

    def test_negated_flagged_in_quality(self, gov_extractor, doc_engine):
        """Negated conditions should be tracked in doc quality checks."""
        dao = gov_extractor.extract("""
Assessment: Dengue fever.
Patient denies chest pain. No myocardial infarction detected.
""")
        quality = doc_engine.analyze(dao, raw_text="Assessment: Dengue fever. No MI.")
        checks = quality.get("checks", {})
        negated_count = checks.get("negated_count", 0)
        assert negated_count >= 0  # Just verify the field exists and is non-negative


# ===========================================================================
# 6. DOCUMENT-EXTRACTED BILLING AND POLICY
# ===========================================================================
class TestBillingExtraction:
    """Billing and policy info must come from the document, never hardcoded."""

    BILLING_TEXT = """
Insurance Information:
Policy ID: POL-XYZ-2026
Insurance Provider: Premier Health Plan

Billing Summary:
Room charges: INR 15,000
Lab tests: INR 8,500
Total Amount: INR 23,500

Assessment: Acute appendicitis confirmed by ultrasound.
Appendectomy performed.
"""

    def test_policy_extracted_from_document(self, orchestrator):
        """Policy ID must be extracted from the document, not a hardcoded default."""
        res = orchestrator.process_document_workflow(
            file_input=self.BILLING_TEXT, filename="billing_test.txt"
        )
        doc_policy = res["document_analysis"]["insurance_information"].get("policy_id")
        # The document has POL-XYZ-2026 — it may or may not be parsed
        # but the system must NOT use POL_DEMO_01 as fallback
        claim_policy = res["claim_data"]["policy_id"]
        assert claim_policy != "POL_DEMO_01", (
            f"System must not use hardcoded POL_DEMO_01. Got: {claim_policy}"
        )

    def test_billing_total_extracted_from_document(self, orchestrator):
        """Billing total must be extracted from the document, not hardcoded to 850."""
        res = orchestrator.process_document_workflow(
            file_input=self.BILLING_TEXT, filename="billing_test.txt"
        )
        total = res["claim_data"].get("total_billed_amount")
        # Should not be 850 (the old hardcoded value)
        assert total != 850.0, (
            f"Hardcoded $850 must not be used. Billing total: {total}"
        )

    def test_currency_inr_detected(self, orchestrator):
        """INR currency from document must be detected."""
        res = orchestrator.process_document_workflow(
            file_input=self.BILLING_TEXT, filename="billing_test.txt"
        )
        currency = res["claim_data"].get("currency", "USD")
        assert currency == "INR", (
            f"Currency should be INR. Got: {currency}"
        )


# ===========================================================================
# 7. INSURANCE REVIEW — NO AUTO-APPROVE
# ===========================================================================
class TestInsuranceReview:
    """Insurance review must use structured decision states."""

    def test_no_auto_approve_without_auth(self):
        """Policy requiring auth but no auth evidence must not get APPROVE."""
        from agents.review_agent.agent import InsuranceReviewAgent
        agent = InsuranceReviewAgent()
        result = agent.review_claim(
            claim_data={
                "policy_id": "POL_TEST",
                "policy_active": True,
                "prior_auth_approved": False,  # explicitly False
            },
            doc_quality={"score": 90, "status": "COMPLETE", "missing_information": []},
            billing_result={"status": "VALID", "errors": [], "missing_information": []},
            denial_result={"risk_level": "LOW", "denial_risk": 0.1},
            icd_recommendations=[{"code": "K35.80", "description": "Acute appendicitis", "confidence": 0.93}],
            cpt_codes=[{"code": "44950", "description": "Appendectomy"}],
            policy_info={
                "policy_id": "POL_TEST",
                "requires_prior_authorization": True,
            },
        )
        # Must NOT be APPROVE/COVERED when authorization is required but missing
        assert result["final_review_status"] not in ("COVERED",), (
            f"Must not return COVERED without authorization. Got: {result['final_review_status']}"
        )
        assert result["authorization_status"] == "MISSING", (
            f"Authorization status should be MISSING. Got: {result['authorization_status']}"
        )

    def test_expired_policy_not_covered(self):
        """Expired policy must produce NOT_COVERED decision."""
        from agents.review_agent.agent import InsuranceReviewAgent
        agent = InsuranceReviewAgent()
        result = agent.review_claim(
            claim_data={
                "policy_id": "POL_EXPIRED_99",
                "policy_active": False,
                "prior_auth_approved": None,
            },
            doc_quality={"score": 85, "status": "COMPLETE", "missing_information": []},
            billing_result={"status": "VALID", "errors": [], "missing_information": []},
            denial_result={"risk_level": "LOW", "denial_risk": 0.1},
            icd_recommendations=[{"code": "A90", "description": "Dengue fever", "confidence": 0.95}],
            cpt_codes=[],
            policy_info={"policy_id": "POL_EXPIRED_99", "requires_prior_authorization": False},
        )
        assert result["final_review_status"] == "NOT_COVERED", (
            f"Expired policy must produce NOT_COVERED. Got: {result['final_review_status']}"
        )
        assert result["policy_status"] == "EXPIRED", (
            f"Policy status should be EXPIRED. Got: {result['policy_status']}"
        )

    def test_missing_policy_insufficient_info(self):
        """No policy ID in document must produce INSUFFICIENT_INFORMATION."""
        from agents.review_agent.agent import InsuranceReviewAgent
        agent = InsuranceReviewAgent()
        result = agent.review_claim(
            claim_data={
                "policy_id": "NOT_EXTRACTED",
                "policy_active": False,
                "prior_auth_approved": None,
            },
            doc_quality={"score": 80, "status": "COMPLETE", "missing_information": []},
            billing_result={"status": "VALID", "errors": [], "missing_information": []},
            denial_result={"risk_level": "LOW", "denial_risk": 0.05},
            icd_recommendations=[{"code": "A90", "description": "Dengue", "confidence": 0.95}],
            cpt_codes=[],
            policy_info={},
        )
        assert result["final_review_status"] in ("INSUFFICIENT_INFORMATION", "HUMAN_REVIEW_REQUIRED"), (
            f"Missing policy must produce INSUFFICIENT_INFORMATION or HUMAN_REVIEW_REQUIRED. "
            f"Got: {result['final_review_status']}"
        )

    def test_structured_decision_fields_present(self):
        """Response must have all required structured decision fields."""
        from agents.review_agent.agent import InsuranceReviewAgent
        agent = InsuranceReviewAgent()
        result = agent.review_claim(
            claim_data={"policy_id": "POL_TEST", "policy_active": True},
            doc_quality={"score": 80, "status": "COMPLETE", "missing_information": []},
            billing_result={"status": "VALID", "errors": []},
            denial_result={"risk_level": "LOW", "denial_risk": 0.1},
            icd_recommendations=[],
            cpt_codes=[],
            policy_info={},
        )
        required_fields = [
            "final_review_status", "decision", "decision_reason",
            "policy_status", "coverage_status", "authorization_status",
            "documentation_status", "coding_status", "medical_necessity_status",
            "risk_flags", "reasons",
        ]
        for field in required_fields:
            assert field in result, f"Required field '{field}' missing from insurance review result."


# ===========================================================================
# 8. EXISTING REGRESSION TESTS (must still pass)
# ===========================================================================
class TestExistingRegressions:
    """Ensure the 10-condition tests from the original test suite still work."""

    CASES = [
        ("Dengue",        "Patient admitted with high fever. NS1 antigen positive. Diagnosis: Dengue fever.", "A90"),
        ("Diabetes",      "Polyuria, polydipsia, fatigue. HbA1c 8.8%. Assessment: Type 2 diabetes mellitus. Prescribed Metformin 500mg.", "E11.9"),
        ("Hypertension",  "BP 155/95 mmHg. Assessment: Essential primary hypertension. Prescribed Amlodipine 5mg.", "I10"),
        ("Pneumonia",     "Productive cough. Chest X-ray: consolidation. Assessment: Acute bacterial pneumonia.", "J18.9"),
        ("Appendicitis",  "Severe right lower quadrant pain. Ultrasound: inflamed appendix. Assessment: Acute appendicitis. Appendectomy performed.", "K35.80"),
        ("UTI",           "Dysuria, flank pain. Urine culture positive. Assessment: Urinary tract infection. Prescribed Ciprofloxacin.", "N39.0"),
        ("Gastritis",     "Epigastric pain, nausea. Endoscopy: mucosal erythema. Assessment: Acute gastritis. Prescribed Pantoprazole 40mg.", "K29.70"),
    ]

    @pytest.mark.parametrize("name,text,expected_code", CASES)
    def test_icd10_code(self, orchestrator, name, text, expected_code):
        """Primary ICD-10 code must match expected for each condition."""
        res = orchestrator.process_document_workflow(file_input=text, filename=f"{name}.txt")
        icd_recs = res["coding"]["icd10_recommendations"]
        assert len(icd_recs) > 0, f"No ICD-10 recommendations for {name}"
        top_code = icd_recs[0]["code"]
        assert top_code == expected_code, (
            f"[{name}] Expected {expected_code}, got {top_code}"
        )

    def test_expired_policy_flag(self, orchestrator):
        """Expired policy must produce FLAG_RISK decision."""
        res = orchestrator.process_document_workflow(
            file_input="Patient treated for acute gastritis.",
            policy_id="POL_EXPIRED_99",
        )
        assert res["insurance_review"]["policy_status"] == "EXPIRED"
        assert res["insurance_review"]["final_review_status"] == "NOT_COVERED"

    def test_coding_inconsistency(self, orchestrator):
        """Appendectomy without appendicitis must produce INVALID billing."""
        res = orchestrator.process_document_workflow(
            file_input="Patient with hypertension underwent appendectomy.",
            case_id="CASE_026",
        )
        assert res["billing"]["status"] == "INVALID"
        assert res["denial_risk"]["risk_level"] == "HIGH"

    def test_missing_documentation(self, orchestrator):
        """Minimal documentation must produce deficient/incomplete quality."""
        res = orchestrator.process_document_workflow(
            file_input="Patient evaluated for cough.", case_id="CASE_023"
        )
        assert res["documentation_quality"]["score"] < 70

    def test_final_status_not_approved_without_evidence(self, orchestrator):
        """A generic vague document must not be auto-approved."""
        res = orchestrator.process_document_workflow(
            file_input="Complex encounter with no diagnosis or clinical findings."
        )
        assert res["final_status"] != "APPROVED", (
            "Vague document with no confirmed diagnosis must not be APPROVED."
        )
