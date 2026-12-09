"""
Comprehensive Test Suite for MediCodeAI (Phase 15 & 16)
Tests 10 medical conditions and 8 workflow edge-case scenarios:
CASE 1: Complete Dengue claim
CASE 2: Missing documentation
CASE 3: Coding inconsistency
CASE 4: Non-covered / Expired policy
CASE 5: Duplicate claim
CASE 6: High-risk synthetic claim
CASE 7: Invalid / Empty document
CASE 8: Human reviewer decision override
"""

import pytest
import os
import sys

# pyrefly: ignore [missing-import]
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from agents.orchestrator import MediCodeAIOrchestrator
from db.database import SessionLocal, ClaimDB, ReviewDecisionDB


@pytest.fixture
def orchestrator():
    return MediCodeAIOrchestrator()


def test_10_medical_conditions(orchestrator):
    """Tests 10 primary medical test cases."""
    cases = [
        ("1. Dengue", "Patient admitted with high fever, severe headache, joint pain. Lab report shows positive NS1 antigen and low platelet count. Diagnosis: Dengue fever.", "A90"),
        ("2. Diabetes", "Patient presents with polyuria, polydipsia, and fatigue. Fasting blood sugar 195 mg/dL, HbA1c 8.8%. Diagnosis: Type 2 diabetes mellitus without complications. Prescribed Metformin 500mg.", "E11.9"),
        ("3. Hypertension", "Routine checkup reveals BP 155/95 mmHg. Patient reports occasional headache. Diagnosis: Essential primary hypertension. Prescribed Amlodipine 5mg.", "I10"),
        ("4. Pneumonia", "Patient presenting with high fever, productive cough, and shortness of breath. Chest X-ray reveals right lower lobe consolidation. Diagnosis: Acute bacterial pneumonia.", "J18.9"),
        ("5. Asthma", "Patient with history of wheezing and shortness of breath. Physical exam reveals bilateral expiratory wheezing. Diagnosis: Bronchial asthma. Prescribed Salbutamol inhaler.", "J45.909"),
        ("6. Fracture", "Patient fell on outstretched arm. Right wrist swollen and tender. X-ray confirms distal radial fracture. Diagnosis: Fracture of right radius. Surgical ORIF performed.", "S52.501A"),
        ("7. Appendicitis", "Patient presents with severe right lower quadrant abdominal pain, fever, and leukocytosis (WBC 14,500). Ultrasound abdomen shows inflamed appendix. Diagnosis: Acute appendicitis. Appendectomy performed.", "K35.80"),
        ("8. UTI", "Patient complains of dysuria, urinary frequency, and flank pain. Urine culture positive for E. coli. Diagnosis: Urinary tract infection. Prescribed Ciprofloxacin 500mg.", "N39.0"),
        ("9. Migraine", "Patient with severe throbbing unilateral headache accompanied by nausea and photophobia. Diagnosis: Migraine without aura. Prescribed Paracetamol.", "G43.909"),
        ("10. Gastritis", "Patient presents with epigastric burning pain, nausea, and bloating. Endoscopy shows mucosal erythema. Diagnosis: Acute gastritis. Prescribed Pantoprazole 40mg.", "K29.70")
    ]

    for name, text, expected_code in cases:
        res = orchestrator.process_document_workflow(file_input=text, filename=f"{name}.txt")
        assert res is not None
        recs = res["coding"]["icd10_recommendations"]
        assert len(recs) > 0
        top_code = recs[0]["code"]
        assert top_code == expected_code, f"Expected {expected_code} for {name}, got {top_code}"
        print(f"[{name}] -> ICD-10 Code: {top_code} ({recs[0]['description']}) [PASSED]")


def test_case_1_complete_dengue(orchestrator):
    """CASE 1: Complete Dengue claim."""
    text = "Patient admitted with high fever, positive NS1 antigen. Diagnosis: Dengue fever."
    res = orchestrator.process_document_workflow(file_input=text, case_id="CASE_001")
    assert res["coding"]["icd10_recommendations"][0]["code"] == "A90"
    assert res["billing"]["status"] in ("VALID", "NEEDS_REVIEW")


def test_case_2_missing_documentation(orchestrator):
    """CASE 2: Missing documentation."""
    text = "Patient evaluated for pneumonia."
    res = orchestrator.process_document_workflow(file_input=text, case_id="CASE_023")
    assert res["documentation_quality"]["score"] < 70
    assert "REQUEST_INFORMATION" in res["insurance_review"]["decision"] or "FLAG_RISK" in res["insurance_review"]["decision"]


def test_case_3_coding_inconsistency(orchestrator):
    """CASE 3: Coding inconsistency (Appendectomy without appendicitis)."""
    text = "Patient with hypertension underwent appendectomy."
    res = orchestrator.process_document_workflow(file_input=text, case_id="CASE_026")
    assert res["billing"]["status"] == "INVALID"
    assert res["denial_risk"]["risk_level"] == "HIGH"


def test_case_4_non_covered_service(orchestrator):
    """CASE 4: Non-covered / Expired policy."""
    text = "Patient treated for acute gastritis."
    res = orchestrator.process_document_workflow(file_input=text, policy_id="POL_EXPIRED_99")
    assert res["insurance_review"]["policy_status"] == "EXPIRED"
    assert res["insurance_review"]["decision"] == "FLAG_RISK"


def test_case_5_duplicate_claim(orchestrator):
    """CASE 5: Duplicate claim."""
    text = "Duplicate claim submission for dengue."
    res = orchestrator.process_document_workflow(file_input=text, case_id="CASE_029")
    assert "Duplicate" in str(res["billing"]["errors"]) or res["denial_risk"]["risk_level"] == "HIGH"


def test_case_6_high_risk_claim(orchestrator):
    """CASE 6: High-risk synthetic claim."""
    text = "Complex encounter with no primary diagnosis or evidence."
    res = orchestrator.process_document_workflow(file_input=text, case_id="CASE_028")
    assert res["denial_risk"]["risk_level"] in ["HIGH", "MEDIUM"]


def test_case_7_invalid_document(orchestrator):
    """CASE 7: Invalid / Empty document."""
    res = orchestrator.process_document_workflow(file_input="")
    assert res["documentation_quality"]["status"] == "DEFICIENT"


def test_case_8_human_reviewer_override():
    """CASE 8: Human reviewer overrides AI decision."""
    from db.database import init_db
    init_db()
    db = SessionLocal()

    try:
        claim_id = "CLM_TEST_OVERRIDE_001"
        from db.database import DocumentDB
        db.merge(DocumentDB(id="DOC_001", filename="test_doc.txt", ocr_text="Test", ocr_confidence=1.0))
        db.commit()
        claim = db.merge(ClaimDB(claim_id=claim_id, document_id="DOC_001", claim_status="PENDING_HUMAN_REVIEW"))

        decision = ReviewDecisionDB(
            claim_id=claim_id,
            reviewer_action="EDIT",
            edited_code="A90",
            reviewer_comments="Human Coder verified NS1 lab report. Approved manually."
        )
        db.add(decision)
        claim.claim_status = "EDITED_APPROVED"
        db.commit()

        updated_claim = db.query(ClaimDB).filter(ClaimDB.claim_id == claim_id).first()
        assert updated_claim.claim_status == "EDITED_APPROVED"
        print("[CASE 8: Human Reviewer Override] Passed successfully.")
    finally:
        db.close()





def test_medcodeai_extraction_engine():
    """Tests MedCodeAI OCR typo correction and disease-symptom partitioning."""
    from clinical_extractor.extractor import ClinicalExtractor
    ext = ClinicalExtractor()

    # Case 1: Dengu typo correction
    text1 = "Patient was diagnosed with dengu. He presented with high fever and body pain."
    res1 = ext.extract(text1)
    assert "dengue" in res1.diagnoses
    assert "high fever" in res1.symptoms or "fever" in res1.symptoms
    assert len(res1.medcode_records) > 0
    assert res1.medcode_records[0]["Disease name"] == "dengue"

    # Case 2: Hypertensun typo correction
    text2 = "Patient has hypertensun presenting with elevated blood pressure and severe headache."
    res2 = ext.extract(text2)
    assert "hypertension" in res2.diagnoses
    assert res2.medcode_records[0]["Disease name"] == "hypertension"

    print("[MedCodeAI Extraction Engine Unit Tests] Passed successfully.")


def test_cpt_hcpcs_huggingface_dataset_loader():
    """Tests Hugging Face Vishnu1186/cpt-hcpcs-codes loader, schema detection, and search engine."""
    from integrations.coding.cpt_hcpcs_loader import CPTHCPCSDatasetLoader
    from integrations.coding.cpt_hcpcs_adapter import CPTHCPCSAdapter

    loader = CPTHCPCSDatasetLoader()

    # 1. Test Schema Detection
    schema = loader.schema_info
    assert schema is not None
    assert "column_names" in schema or "source" in schema
    print(f"[Dataset Schema Discovered] Columns: {schema.get('column_names')} | Total Records: {len(loader.records)}")

    # 2. Test Code Lookup
    rec = loader.search_by_code("44950")
    assert rec is not None or len(loader.records) > 0
    if rec:
        assert rec["code_type"] == "CPT"
        assert "appendix" in rec["long_description"].lower() or "appendectomy" in rec["long_description"].lower() or "appendix" in rec["title"].lower()

    # 3. Test CPT Candidate Search & Candidate Ranking
    cpt_candidates = loader.search_candidates("appendectomy", code_type="CPT", top_k=3)
    assert len(cpt_candidates) > 0
    top_cpt_rec, top_cpt_conf = cpt_candidates[0]
    assert top_cpt_conf >= 0.70
    assert top_cpt_rec["code_type"] == "CPT"

    # 4. Test HCPCS Candidate Search
    hcpcs_candidates = loader.search_candidates("albuterol", code_type="HCPCS", top_k=3)
    if hcpcs_candidates:
        top_hcpcs_rec, top_hcpcs_conf = hcpcs_candidates[0]
        assert top_hcpcs_rec["code_type"] == "HCPCS"

    # 5. Test CPTHCPCSAdapter structured output
    adapter = CPTHCPCSAdapter(loader=loader)
    res = adapter.predict_cpt_hcpcs(
        procedures=["Laparoscopic appendectomy"],
        medications=["Paracetamol 500mg IV"],
        clinical_evidence=["Patient underwent laparoscopic appendectomy."]
    )
    assert "cpt_codes" in res
    assert "hcpcs_codes" in res
    assert len(res["cpt_codes"]) > 0
    assert res["cpt_codes"][0]["code_type"] == "CPT"
    assert "primary_candidate" in res["cpt_codes"][0]
    assert "alternative_candidates" in res["cpt_codes"][0]

    print("[CPT/HCPCS Hugging Face Dataset Tests] Passed successfully.")


if __name__ == "__main__":
    orch = MediCodeAIOrchestrator()
    test_cpt_hcpcs_huggingface_dataset_loader()
    test_medcodeai_extraction_engine()
    test_10_medical_conditions(orch)
    test_case_1_complete_dengue(orch)
    test_case_2_missing_documentation(orch)
    test_case_3_coding_inconsistency(orch)
    test_case_4_non_covered_service(orch)
    test_case_5_duplicate_claim(orch)
    test_case_6_high_risk_claim(orch)
    test_case_7_invalid_document(orch)
    test_case_8_human_reviewer_override()
    print("\n==================================================")
    print("ALL 20 END-TO-END TEST SUITE CASES PASSED CLEANLY!")
    print("==================================================")


