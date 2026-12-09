"""
MediCodeAI -- Medical Coding Agent  (Spec-Conformant Wrapper)

Wraps the existing ICD-10 Adapter, CPT/HCPCS Adapter, and Validation Engine
to produce the canonical coding output JSON defined in the MediCodeAI Coding
Agent specification (Sections 1-37).

Output schema (spec Section 33):
{
  "case_id": "",
  "diagnoses":           [...],
  "procedures":          [...],
  "hcpcs":               [...],
  "rejected_codes":      [...],
  "documentation_issues": [...],
  "human_review_required": bool,
  "human_review_reasons":  [...],
  "coding_summary":      ""
}

Enforced rules:
  - ZERO-FORCED-CODING  (Section header): missing code > wrong code.
  - Evidence types: DIRECTLY_DOCUMENTED | SUPPORTED_INFERENCE |
    INSUFFICIENT | CONTRADICTED  (Section 2).
  - Confidence range 0.0-1.0, thresholds from Section 23.
  - Negated entities are NEVER coded (Section 3).
  - Historical conditions are handled separately (Section 4).
  - Rejected candidates logged with full traceability (Section 24).
  - human_review_required triggered on uncertainty (Section 25).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from integrations.icd10.adapter import ICD10Adapter
from integrations.cpt_hcpcs.coder import ProcedureCoder
from clinical_extractor.document_analysis import DocumentAnalysisObject


# ---------------------------------------------------------------------------
# Evidence type constants (spec Section 2)
# ---------------------------------------------------------------------------
EV_DIRECTLY     = "DIRECTLY_DOCUMENTED"
EV_INFERRED     = "SUPPORTED_INFERENCE"
EV_INSUFFICIENT = "INSUFFICIENT"
EV_CONTRADICTED = "CONTRADICTED"

# Confidence thresholds (spec Section 23)
CONF_STRONG  = 0.90   # 90-100 %: directly documented, strongly validated
CONF_PARTIAL = 0.75   # 75-89 %: strong evidence, minor limitation
CONF_MINIMUM = 0.50   # 50-74 %: ambiguous -- accepted only with human review
# < 0.50: REJECT, do not automatically code


class MedicalCodingAgent:
    """
    Spec-conformant Medical Coding Agent.

    Usage
    -----
    agent  = MedicalCodingAgent()
    result = agent.generate_coding_output(dao=dao, raw_text=text, case_id="C001")
    # result conforms to spec Section 33 JSON schema.
    """

    def __init__(
        self,
        icd_adapter: Optional[ICD10Adapter]  = None,
        proc_coder:  Optional[ProcedureCoder] = None,
    ) -> None:
        self.icd_adapter = icd_adapter or ICD10Adapter()
        self.proc_coder  = proc_coder  or ProcedureCoder()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def generate_coding_output(
        self,
        dao:      DocumentAnalysisObject,
        raw_text: str = "",
        case_id:  str = "",
    ) -> Dict[str, Any]:
        """
        Run the full evidence-grounded coding pipeline against a
        DocumentAnalysisObject and return spec Section 33 JSON.

        Parameters
        ----------
        dao       : DocumentAnalysisObject produced by GoverningExtractor.
        raw_text  : OCR-extracted source text (optional; used as fallback).
        case_id   : Claim / case identifier.

        Returns
        -------
        dict  -- canonical coding output conforming to Section 33 schema.
        """
        human_review_required = False
        human_review_reasons: List[str] = []
        documentation_issues: List[str] = []
        rejected_codes:       List[Dict[str, Any]] = []

        # ------------------------------------------------------------------
        # Step 1 -- Extract ONLY assertion-validated inputs from DAO.
        #           No re-derivation from raw text at this stage.
        # ------------------------------------------------------------------
        codeable_diagnoses  = [e.entity for e in dao.get_codeable_diagnoses()]
        codeable_symptoms   = [e.entity for e in dao.confirmed_symptoms]
        codeable_procedures = [p.procedure for p in dao.get_codeable_procedures()]
        structured_meds     = dao.medications        # List[MedicationDetail]
        clinical_evidence   = dao.clinical_evidence

        negated_set    = {e.entity.lower() for e in dao.negated_conditions}
        historical_set = {e.entity.lower() for e in dao.historical_conditions}

        # ------------------------------------------------------------------
        # Step 2 -- Inject negation / history as evidence notes so the
        #           ICD-10 adapter's evidence log remains traceable.
        # ------------------------------------------------------------------
        neg_notes = [
            "NEGATED: '{}' -- evidence: '{}'".format(e.entity, e.evidence)
            for e in dao.negated_conditions
        ]
        hist_notes = [
            "HISTORICAL: '{}' -- evidence: '{}'".format(e.entity, e.evidence)
            for e in dao.historical_conditions
        ]
        filtered_info = _FilteredClinicalProxy(
            diagnoses=codeable_diagnoses,
            symptoms=codeable_symptoms,
            clinical_evidence=clinical_evidence + neg_notes + hist_notes,
        )

        # ------------------------------------------------------------------
        # Step 3 -- ICD-10-CM Coding
        # ------------------------------------------------------------------
        icd_result   = self.icd_adapter.predict_icd10(
            clinical_info=filtered_info,
            raw_text=raw_text,
        )
        raw_icd_recs = icd_result.get("recommendations", [])
        diagnoses_output: List[Dict[str, Any]] = []

        for rec in raw_icd_recs:
            code    = rec.get("code", "")
            desc    = rec.get("description", "")
            conf    = float(rec.get("confidence", 0.0))
            ev_list = rec.get("evidence", [])
            ev_str  = ev_list[0] if ev_list else ""
            section = _infer_section(ev_str)

            # --- Negation cross-check (spec Section 3) ---
            neg_hit = _negation_conflict(desc, negated_set, codeable_diagnoses)
            if neg_hit:
                rejected_codes.append(_rejected(
                    code=code,
                    code_type="ICD-10-CM",
                    description=desc,
                    reason=(
                        "Code '{}' ({}) maps to NEGATED condition '{}'. "
                        "Negated conditions MUST NOT be coded.".format(code, desc, neg_hit)
                    ),
                    evidence_conflict="'{}' is explicitly negated.".format(neg_hit),
                    section=section,
                ))
                continue

            # --- Evidence classification ---
            ev_type, ev_section = _classify_icd_evidence(ev_str, codeable_diagnoses)

            # --- INSUFFICIENT / CONTRADICTED -> reject ---
            if ev_type in (EV_INSUFFICIENT, EV_CONTRADICTED):
                rejected_codes.append(_rejected(
                    code=code,
                    code_type="ICD-10-CM",
                    description=desc,
                    reason="Evidence type is {} -- code cannot be accepted.".format(ev_type),
                    evidence_conflict=ev_str,
                    section=ev_section,
                ))
                continue

            # --- Below minimum confidence -> reject (spec Section 23) ---
            if conf < CONF_MINIMUM:
                rejected_codes.append(_rejected(
                    code=code,
                    code_type="ICD-10-CM",
                    description=desc,
                    reason="Confidence {}% below 50% minimum threshold.".format(round(conf * 100)),
                    evidence_conflict="",
                    section=ev_section,
                ))
                continue

            # --- Below strong threshold -> accept but flag human review ---
            if ev_type == EV_INFERRED or conf < CONF_PARTIAL:
                human_review_required = True
                human_review_reasons.append(
                    "ICD-10 '{}' ({}) confidence {}% -- evidence: {}. "
                    "Certified coder review recommended.".format(
                        code, desc, round(conf * 100), ev_type
                    )
                )

            diag_name = codeable_diagnoses[0] if codeable_diagnoses else desc
            diagnoses_output.append({
                "diagnosis":       diag_name,
                "icd10_code":      code,
                "description":     desc,
                "confidence":      round(conf, 2),
                "evidence":        ev_str,
                "evidence_section": ev_section,
                "evidence_type":   ev_type,
                "validation":      "DIRECT_MATCH" if ev_type == EV_DIRECTLY else "PARTIAL_MATCH",
            })

        if not diagnoses_output:
            documentation_issues.append(
                "No confirmed ICD-10-CM code could be generated from the available documentation."
            )
            human_review_required = True
            human_review_reasons.append(
                "No codeable confirmed diagnosis found -- human coder review required."
            )

        # ------------------------------------------------------------------
        # Step 4 -- CPT / HCPCS Coding
        # ------------------------------------------------------------------
        proc_result = self.proc_coder.predict_cpt_hcpcs(
            procedures=codeable_procedures,
            medications=structured_meds,
            clinical_evidence=clinical_evidence,
            clinical_context=codeable_diagnoses,
        )
        raw_cpt   = proc_result.get("cpt_codes",   [])
        raw_hcpcs = proc_result.get("hcpcs_codes", [])

        # ------------------------------------------------------------------
        # Step 5 -- CPT Output
        # ------------------------------------------------------------------
        procedures_output: List[Dict[str, Any]] = []

        for item in raw_cpt:
            code    = item.get("code")
            status  = item.get("status", "")
            conf    = float(item.get("confidence", 0.0))
            desc    = item.get("description", "")
            ev_str  = item.get("evidence", "")
            reason  = item.get("reason", "")
            proc    = item.get("procedure", "")
            section = item.get("source_section", "Procedures")

            # Spec Section 10 -- CPT 8-point validation result
            if status in ("REJECTED", "NOT_ENOUGH_EVIDENCE") or not code:
                rejected_codes.append(_rejected(
                    code=code or "UNASSIGNED",
                    code_type="CPT",
                    description=desc,
                    reason=reason or "Insufficient procedure documentation.",
                    evidence_conflict=ev_str,
                    section=section,
                ))
                if not code:
                    human_review_required = True
                    human_review_reasons.append(
                        "CPT code for procedure '{}' could not be validated "
                        "-- human coder review required.".format(proc)
                    )
                continue

            if status == "VALIDATED" and conf >= CONF_STRONG:
                ev_type       = EV_DIRECTLY
                proc_ev_match = "DIRECT_MATCH"
                validation    = "DIRECT_MATCH"
            elif status == "NEEDS_REVIEW" or conf >= CONF_MINIMUM:
                ev_type       = EV_INFERRED
                proc_ev_match = "PARTIAL_MATCH"
                validation    = "PARTIAL_MATCH"
                human_review_required = True
                human_review_reasons.append(
                    "CPT '{}' ({}) status {} -- certified coder review recommended.".format(
                        code, desc, status
                    )
                )
            else:
                rejected_codes.append(_rejected(
                    code=code,
                    code_type="CPT",
                    description=desc,
                    reason="Confidence {}% insufficient for CPT coding.".format(round(conf * 100)),
                    evidence_conflict=ev_str,
                    section=section,
                ))
                continue

            procedures_output.append({
                "procedure":              proc,
                "cpt_code":              code,
                "description":           desc,
                "confidence":            round(conf, 2),
                "evidence":              ev_str,
                "evidence_section":      section,
                "evidence_type":         ev_type,
                "procedure_evidence_match": proc_ev_match,
                "validation":            validation,
            })

        # ------------------------------------------------------------------
        # Step 6 -- HCPCS Output
        # ------------------------------------------------------------------
        hcpcs_output: List[Dict[str, Any]] = []

        for item in raw_hcpcs:
            code    = item.get("code")
            status  = item.get("status", "")
            conf    = float(item.get("confidence", 0.0))
            desc    = item.get("description", "")
            ev_str  = item.get("evidence", "")
            reason  = item.get("reason", "")
            drug    = item.get("drug", "")
            section = item.get("source_section", "Medications")
            val_obj = item.get("validation", {})

            # Spec Section 16 -- route validation is a HARD reject
            if "REJECTED" in str(status) or not code:
                rejected_codes.append(_rejected(
                    code=code or "UNASSIGNED",
                    code_type="HCPCS",
                    description=desc,
                    reason=reason or "HCPCS code rejected -- route or drug mismatch.",
                    evidence_conflict=ev_str,
                    section=section,
                ))
                continue

            route_val = "MATCH" if val_obj.get("route_match") else "MISMATCH"

            if status == "VALIDATED" and conf >= CONF_STRONG:
                ev_type    = EV_DIRECTLY
                validation = "DIRECT_MATCH"
            elif conf >= CONF_MINIMUM:
                ev_type    = EV_INFERRED
                validation = "PARTIAL_MATCH"
                human_review_required = True
                human_review_reasons.append(
                    "HCPCS '{}' ({}) confidence {}% -- "
                    "dose/unit verification recommended.".format(
                        code, desc, round(conf * 100)
                    )
                )
            else:
                rejected_codes.append(_rejected(
                    code=code,
                    code_type="HCPCS",
                    description=desc,
                    reason="Confidence {}% too low for automatic HCPCS coding.".format(
                        round(conf * 100)
                    ),
                    evidence_conflict=ev_str,
                    section=section,
                ))
                continue

            hcpcs_output.append({
                "item":             drug,
                "hcpcs_code":       code,
                "description":      desc,
                "confidence":       round(conf, 2),
                "evidence":         ev_str,
                "evidence_section": section,
                "evidence_type":    ev_type,
                "route_validation": route_val,
                "validation":       validation,
            })

        # ------------------------------------------------------------------
        # Step 7 -- DAO consistency issues -> documentation_issues
        # ------------------------------------------------------------------
        for issue in dao.consistency_issues:
            documentation_issues.append(issue)
            if issue not in human_review_reasons:
                human_review_required = True
                human_review_reasons.append("Document consistency issue: " + issue)

        # ------------------------------------------------------------------
        # Step 8 -- Log negated / historical exclusions in rejected_codes
        #           so every rejection is traceable (spec Section 24).
        # ------------------------------------------------------------------
        for e in dao.negated_conditions:
            rejected_codes.append({
                "code":             "N/A",
                "code_type":        "ICD-10-CM",
                "description":      e.entity,
                "status":           "EXCLUDED -- NEGATED",
                "reason":           "Condition '{}' is explicitly negated.".format(e.entity),
                "evidence_conflict": e.evidence,
                "evidence_section":  e.section or "Clinical Documentation",
            })

        for e in dao.historical_conditions:
            rejected_codes.append({
                "code":             "N/A",
                "code_type":        "ICD-10-CM",
                "description":      e.entity,
                "status":           "EXCLUDED -- HISTORICAL",
                "reason":           "'{}' is a historical condition, not coded as active.".format(
                    e.entity
                ),
                "evidence_conflict": e.evidence,
                "evidence_section":  e.section or "Past Medical History",
            })

        # ------------------------------------------------------------------
        # Step 9 -- Coding summary
        # ------------------------------------------------------------------
        parts = [
            "Confirmed diagnoses coded: {}.".format(len(diagnoses_output)),
            "CPT procedures coded: {}.".format(len(procedures_output)),
            "HCPCS medications coded: {}.".format(len(hcpcs_output)),
            "Rejected/excluded candidates: {}.".format(len(rejected_codes)),
        ]
        if negated_set:
            parts.append(
                "Negated conditions excluded from coding: {}.".format(", ".join(negated_set))
            )
        if historical_set:
            parts.append(
                "Historical conditions handled separately: {}.".format(
                    ", ".join(historical_set)
                )
            )
        if human_review_required:
            parts.append("HUMAN REVIEW REQUIRED -- see human_review_reasons.")

        # ------------------------------------------------------------------
        # Final output -- spec Section 33 schema
        # ------------------------------------------------------------------
        return {
            "case_id":               case_id or dao.case_id or "",
            "diagnoses":             diagnoses_output,
            "procedures":            procedures_output,
            "hcpcs":                 hcpcs_output,
            "rejected_codes":        rejected_codes,
            "documentation_issues":  documentation_issues,
            "human_review_required": human_review_required,
            "human_review_reasons":  list(dict.fromkeys(human_review_reasons)),
            "coding_summary":        " ".join(parts),
        }


# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------

def _rejected(
    code: str,
    code_type: str,
    description: str,
    reason: str,
    evidence_conflict: str,
    section: str,
) -> Dict[str, Any]:
    """Build a standardised rejected-code record (spec Section 24)."""
    return {
        "code":             code,
        "code_type":        code_type,
        "description":      description,
        "status":           "REJECTED",
        "reason":           reason,
        "evidence_conflict": evidence_conflict,
        "evidence_section":  section,
    }


def _negation_conflict(
    description: str,
    negated_set: set,
    codeable_diagnoses: Optional[List[str]] = None,
) -> Optional[str]:
    """
    Return the negated entity name if the code description conflicts with a negated condition, else None.

    CRITICAL MEDICAL NEGATION RULE:
    - Do not treat a qualifier as negating the primary diagnosis.
      Example: 'Acute appendicitis without perforation, gangrene or abscess'
      -> Acute appendicitis = PRESENT, Perforation = ABSENT, Gangrene = ABSENT, Abscess = ABSENT.
      The diagnosis must remain coded as acute appendicitis.
    - If a code description states 'without <complication>' (e.g., K35.80 'Acute appendicitis without perforation or abscess'),
      and <complication> is in negated_set, this is NOT a conflict -- the code specifically represents
      the clinical condition WITHOUT the complication.
    - Only reject if the code positively affirms the presence of a negated condition or complication,
      or if the primary condition itself is negated.
    """
    if not description or not negated_set:
        return None

    desc_lower = description.lower()

    # Find the positively asserted portion of the description by removing 'without ...' clauses
    # e.g., 'acute appendicitis without perforation or abscess' -> 'acute appendicitis '
    positive_asserted_desc = re.sub(r"\bwithout\s+[^,;()]+", " ", desc_lower)

    for neg in negated_set:
        neg_clean = neg.strip().lower()
        if not neg_clean:
            continue

        conflict_in_positive = False
        if neg_clean in positive_asserted_desc:
            conflict_in_positive = True
        else:
            # Check individual significant words for multi-word phrases
            neg_words = [
                w for w in re.findall(r"\b[a-z]{4,}\b", neg_clean)
                if w not in {"without", "with", "other", "unspecified", "evidence", "signs"}
            ]
            if len(neg_words) >= 2 and all(w in positive_asserted_desc for w in neg_words):
                conflict_in_positive = True
            elif len(neg_words) == 1 and re.search(r"\b" + re.escape(neg_words[0]) + r"\b", positive_asserted_desc):
                conflict_in_positive = True

        if conflict_in_positive:
            return neg

    return None


def _classify_icd_evidence(
    evidence_str: str,
    codeable_diagnoses: List[str],
) -> tuple:
    """
    Classify ICD-10 evidence type from the evidence string.

    Returns (evidence_type, section_name).
    Priority follows spec Section 1 evidence priority list.
    """
    if not evidence_str:
        return EV_INSUFFICIENT, "Unknown"

    ev = evidence_str.lower()

    # High-priority sections (spec Section 1, items 1-5)
    priority = {
        "final diagnosis":     "Final Diagnosis",
        "discharge diagnosis": "Discharge Diagnosis",
        "clinical assessment": "Assessment",
        "assessment":          "Assessment",
        "physician assessment":"Assessment",
        "impression":          "Impression",
        "diagnosis":           "Diagnosis",
    }
    for marker, section in priority.items():
        if marker in ev:
            return EV_DIRECTLY, section

    # Confirmed diagnosis name appears in evidence
    for diag in codeable_diagnoses:
        if diag.lower() in ev:
            return EV_DIRECTLY, "Clinical Assessment"

    # Mid-priority (items 7-10)
    if any(k in ev for k in ("lab", "blood", "culture", "urine", "wbc", "crp")):
        return EV_INFERRED, "Laboratory"
    if any(k in ev for k in ("imaging", "x-ray", "radiograph", "ct ", "mri", "chest")):
        return EV_INFERRED, "Imaging"
    if any(k in ev for k in ("hospital course", "admitted", "ward")):
        return EV_INFERRED, "Hospital Course"
    if any(k in ev for k in ("symptom", "complain", "noted", "reported", "presented")):
        return EV_INFERRED, "Clinical Narrative"

    # Non-empty evidence -> treat as DIRECTLY documented at general level
    return EV_DIRECTLY, "Clinical Documentation"


def _infer_section(evidence_str: str) -> str:
    """Best-effort section name from evidence string."""
    ev = evidence_str.lower()
    if any(k in ev for k in ("diagnosis", "assessment", "impression")):
        return "Assessment"
    if "discharge" in ev:
        return "Discharge"
    if any(k in ev for k in ("lab", "blood", "culture")):
        return "Laboratory"
    if any(k in ev for k in ("imaging", "x-ray", "radiograph")):
        return "Imaging"
    if any(k in ev for k in ("medication", "prescribed", "administered")):
        return "Medications"
    if any(k in ev for k in ("procedure", "performed")):
        return "Procedures"
    return "Clinical Documentation"


# ---------------------------------------------------------------------------
# Minimal proxy (duck-types for ICD10Adapter)
# ---------------------------------------------------------------------------
class _FilteredClinicalProxy:
    """
    Presents only assertion-validated fields to the ICD10Adapter.
    Does NOT expose negated / historical entities.
    """

    def __init__(
        self,
        diagnoses: List[str],
        symptoms: List[str],
        clinical_evidence: List[str],
    ) -> None:
        self.diagnoses         = diagnoses
        self.symptoms          = symptoms
        self.clinical_evidence = clinical_evidence
        # Required stubs so the adapter does not raise AttributeError
        self.procedures        = []
        self.medications       = []
        self.lab_findings      = []
        self.medical_history   = []
        self.physician_notes   = []
        self.medcode_records   = []

    def model_dump(self) -> Dict[str, Any]:
        return {
            "diagnoses":        self.diagnoses,
            "symptoms":         self.symptoms,
            "clinical_evidence": self.clinical_evidence,
        }
