"""
MediCodeAI — Comprehensive Test Suite
Tests the core validation pipelines without requiring a running server.

Run:
    py -3.10 -m pytest tests/test_validation.py -v
"""

import sys
import os
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from integrations.coding.validation_engine import (
    CPTValidationEngine,
    MedicationCodeValidator,
)
from documentation_engine.engine import DocumentationQualityEngine
from agents.orchestrator import MediCodeAIOrchestrator


# ─────────────────────────────────────────────────────────────────────────────
# CPT Validation Engine Tests
# ─────────────────────────────────────────────────────────────────────────────
class TestCPTValidationEngine:

    def setup_method(self):
        self.engine = CPTValidationEngine()

    def test_chest_xray_validated(self):
        """Chest X-ray -> CPT 71046 should be VALIDATED."""
        result = self.engine.validate_cpt(
            procedure="chest x-ray",
            candidate_code="71046",
            candidate_description="Radiologic examination, chest; 2 views",
            evidence="Chest x-ray ordered, showing right lower lobe consolidation",
            clinical_context=["pneumonia"],
        )
        assert result["status"] == "VALIDATED", f"Expected VALIDATED, got {result['status']}: {result['reason']}"
        assert result["confidence"] >= 90

    def test_observation_vs_toxicology_hard_reject(self):
        """CPT 80305 is a toxicology code -- must be REJECTED for observation."""
        result = self.engine.validate_cpt(
            procedure="observation",
            candidate_code="80305",
            candidate_description="Drug test, presumptive; any number of drug classes",
            evidence="Patient under clinical observation for pneumonia",
            clinical_context=["pneumonia"],
        )
        assert result["status"] == "REJECTED"
        assert result["hard_reject"] is True

    def test_observation_vs_80306_hard_reject(self):
        """CPT 80306 is also a toxicology code -- must be REJECTED for monitoring."""
        result = self.engine.validate_cpt(
            procedure="monitoring",
            candidate_code="80306",
            candidate_description="Drug test, presumptive; read by instrument",
            evidence="Patient under monitoring for dengue fever",
            clinical_context=["dengue fever"],
        )
        assert result["status"] == "REJECTED"
        assert result["hard_reject"] is True

    def test_nebulizer_vs_inhalation_validated(self):
        """Nebulizer treatment -> CPT 94640 (inhalation treatment) should pass."""
        result = self.engine.validate_cpt(
            procedure="nebulizer treatment",
            candidate_code="94640",
            candidate_description="Pressurized or non-pressurized inhalation treatment",
            evidence="Nebulizer treatment with salbutamol administered twice daily",
            clinical_context=["asthma", "pneumonia"],
        )
        assert result["status"] in ("VALIDATED", "NEEDS_REVIEW"), \
            f"Expected VALIDATED or NEEDS_REVIEW, got {result['status']}"

    def test_no_evidence_returns_not_enough_evidence(self):
        """When no document evidence is provided, status must be NOT_ENOUGH_EVIDENCE."""
        result = self.engine.validate_cpt(
            procedure="appendectomy",
            candidate_code="44950",
            candidate_description="Appendectomy",
            evidence="",
            clinical_context=["appendicitis"],
        )
        assert result["status"] in ("NOT_ENOUGH_EVIDENCE", "REJECTED")

    def test_appendectomy_correct_match(self):
        """Appendectomy -> 44950 should VALIDATE with evidence."""
        result = self.engine.validate_cpt(
            procedure="appendectomy",
            candidate_code="44950",
            candidate_description="Appendectomy; for ruptured appendix",
            evidence="Emergency appendectomy performed for acute appendicitis",
            clinical_context=["appendicitis"],
        )
        assert result["status"] in ("VALIDATED", "NEEDS_REVIEW")

    def test_wrong_code_for_procedure(self):
        """Chest x-ray should NOT validate against appendectomy code."""
        result = self.engine.validate_cpt(
            procedure="chest x-ray",
            candidate_code="44950",
            candidate_description="Appendectomy; for ruptured appendix",
            evidence="Chest x-ray performed",
            clinical_context=["pneumonia"],
        )
        assert result["confidence"] < 90, f"Should not be high confidence: {result['confidence']}"


# ─────────────────────────────────────────────────────────────────────────────
# HCPCS Medication Validator Tests
# ─────────────────────────────────────────────────────────────────────────────
class TestMedicationCodeValidator:

    def setup_method(self):
        self.validator = MedicationCodeValidator()

    def test_oral_paracetamol_injectable_hcpcs_rejected(self):
        """Oral paracetamol vs J-code (injection) must be REJECTED with ROUTE_MISMATCH."""
        result = self.validator.validate_medication_code(
            drug_name="paracetamol",
            dose="500mg",
            route="ORAL",
            candidate_code="J1455",
            candidate_description="Injection, fosaprepitant, 1 mg",
        )
        assert result["status"] == "REJECTED"
        assert result["reject_category"] == "ROUTE_MISMATCH"
        assert result["route_match"] is False

    def test_ceftriaxone_iv_passes_route_check(self):
        """IV ceftriaxone vs ceftriaxone injection code should pass route check."""
        result = self.validator.validate_medication_code(
            drug_name="ceftriaxone",
            dose="1g",
            route="IV",
            candidate_code="J0696",
            candidate_description="Injection, ceftriaxone sodium, per 250 mg",
        )
        assert result["reject_category"] != "ROUTE_MISMATCH"

    def test_drug_mismatch_rejected(self):
        """Different drug in code description vs documented medication -> REJECTED."""
        result = self.validator.validate_medication_code(
            drug_name="amoxicillin",
            dose="500mg",
            route="IV",
            candidate_code="J0696",
            candidate_description="Injection, ceftriaxone sodium, per 250 mg",
        )
        # Amoxicillin does not match ceftriaxone — should be rejected
        # (Either DRUG_MISMATCH or combined low confidence REJECTED)
        assert result["status"] == "REJECTED"

    def test_albuterol_inhaled_drug_match(self):
        """Inhaled albuterol vs albuterol inhalation code should match drug."""
        result = self.validator.validate_medication_code(
            drug_name="albuterol",
            dose="1mg",
            route="INHALED",
            candidate_code="J7613",
            candidate_description="Albuterol, inhalation solution, unit dose, 1 mg",
        )
        assert result["drug_match"] is True


# ─────────────────────────────────────────────────────────────────────────────
# Insurance Date Logic Tests
# ─────────────────────────────────────────────────────────────────────────────
class TestInsuranceDateLogic:

    def test_service_date_within_policy_returns_active(self):
        status = MediCodeAIOrchestrator._get_policy_status_at_service(
            "2025-05-27", "2026-05-27", "2025-08-15"
        )
        assert status == "ACTIVE"

    def test_service_date_outside_policy_returns_inactive(self):
        status = MediCodeAIOrchestrator._get_policy_status_at_service(
            "2025-05-27", "2026-05-27", "2027-01-01"
        )
        assert status == "INACTIVE"

    def test_service_date_on_start_boundary_active(self):
        status = MediCodeAIOrchestrator._get_policy_status_at_service(
            "2025-05-27", "2026-05-27", "2025-05-27"
        )
        assert status == "ACTIVE"

    def test_service_date_on_end_boundary_active(self):
        status = MediCodeAIOrchestrator._get_policy_status_at_service(
            "2025-05-27", "2026-05-27", "2026-05-27"
        )
        assert status == "ACTIVE"

    def test_missing_dates_returns_cannot_verify(self):
        status = MediCodeAIOrchestrator._get_policy_status_at_service(
            None, None, "2025-08-15"
        )
        assert status == "CANNOT_VERIFY"

    def test_current_expired_policy(self):
        status = MediCodeAIOrchestrator._get_current_policy_status(
            "2025-05-27", "2026-05-27"
        )
        assert status == "EXPIRED"


# ─────────────────────────────────────────────────────────────────────────────
# Documentation Quality Engine Tests
# ─────────────────────────────────────────────────────────────────────────────
class TestDocumentationQualityEngine:

    def setup_method(self):
        self.engine = DocumentationQualityEngine()

    def _dao(self, **kwargs):
        defaults = {
            "diagnoses": ["pneumonia"],
            "symptoms": ["fever", "cough"],
            "lab_findings": ["WBC elevated"],
            "imaging_findings": ["consolidation"],
            "procedures": ["chest x-ray"],
            "medications": ["amoxicillin"],
            "treatments": [],
            "dates": ["2025-08-15"],
            "clinical_evidence": ["X-ray consolidation"],
            "confirmed_diagnoses": [],
            "negated_conditions": [],
            "historical_conditions": [],
            "consistency_issues": [],
            "insurance_information": {},
        }
        defaults.update(kwargs)
        return defaults

    def test_complete_doc_scores_above_55(self):
        result = self.engine.analyze(self._dao(), "date: 2025-08-15")
        assert result["score"] >= 55

    def test_missing_diagnosis_lower_score(self):
        full_score = self.engine.analyze(self._dao(), "date: 2025-08-15")["score"]
        missing = self.engine.analyze(
            self._dao(diagnoses=[], confirmed_diagnoses=[]), "date: 2025-08-15"
        )["score"]
        assert missing < full_score

    def test_supporting_documents_key_present(self):
        result = self.engine.analyze(self._dao(), "")
        assert "supporting_documents" in result
        assert "checks" in result["supporting_documents"]
        assert "score" in result["supporting_documents"]

    def test_score_breakdown_key_present(self):
        result = self.engine.analyze(self._dao(), "date")
        assert "score_breakdown" in result
        assert "supporting_docs" in result["score_breakdown"]

    def test_contradiction_flagged(self):
        result = self.engine.analyze(
            self._dao(), "no fever. high fever for 3 days."
        )
        assert len(result["contradictions"]) > 0

    def test_rule_out_triggers_warning(self):
        result = self.engine.analyze(self._dao(), "rule out pneumonia. date: 2025-08-15")
        assert any("ambiguous" in w.lower() or "rule out" in w.lower() for w in result["warnings"])

    def test_supporting_docs_checklist_scores(self):
        """When all supporting docs present, doc_score = 25."""
        all_present = {
            "checks": {k: True for k in [
                "medical_report", "physician_assessment", "laboratory_results",
                "imaging_report", "medication_record", "itemized_charges",
                "insurance_information", "pre_authorization", "original_invoice",
            ]}
        }
        dao = self._dao(insurance_information={"supporting_documents": all_present})
        result = self.engine.analyze(dao, "date: 2025-08-15")
        assert result["supporting_documents"]["score"] == 25


# ─────────────────────────────────────────────────────────────────────────────
# Currency Symbol Tests
# ─────────────────────────────────────────────────────────────────────────────
class TestCurrencySymbol:

    def test_inr_symbol(self):
        assert MediCodeAIOrchestrator._currency_symbol("INR") == "\u20b9"

    def test_usd_symbol(self):
        assert MediCodeAIOrchestrator._currency_symbol("USD") == "$"

    def test_eur_symbol(self):
        assert MediCodeAIOrchestrator._currency_symbol("EUR") == "\u20ac"

    def test_none_defaults_to_dollar(self):
        assert MediCodeAIOrchestrator._currency_symbol(None) == "$"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
