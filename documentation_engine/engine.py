"""
Documentation Quality Engine for MediCodeAI (v3)
Provides deterministic clinical documentation validation, scoring,
completeness checks, warning detection, and contradiction flags.

v3 changes:
  - Added 9-item supporting documents checklist (medical report, physician assessment,
    laboratory results, imaging report, medication record, itemized charges, insurance
    information, pre-authorization evidence, original invoice).
  - Supporting documents are now a scored component (25 pts max).
  - Score breakdown: Diagnosis(20) + Evidence(15) + Symptoms(8) + Labs(12) +
                     Treatment(8) + Dates(5) + SupportingDocs(25) + Deductions
  - Status thresholds: COMPLETE ≥ 85, INCOMPLETE ≥ 55, DEFICIENT < 55.
"""

from typing import Dict, Any, List, Union


def _get(obj, key: str, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# ── Supporting document labels (human-readable) ──────────────────────────────
SUPPORTING_DOC_LABELS = {
    "medical_report":        "Medical Report",
    "physician_assessment":  "Physician Assessment",
    "laboratory_results":    "Laboratory Results",
    "imaging_report":        "Imaging Report",
    "medication_record":     "Medication Record",
    "itemized_charges":      "Itemized Charges",
    "insurance_information": "Insurance Information",
    "pre_authorization":     "Pre-Authorization Evidence",
    "original_invoice":      "Original Invoice",
}


class DocumentationQualityEngine:
    """Deterministic Clinical Documentation Quality and Completeness Analyzer (v3)."""

    def analyze(
        self,
        clinical_info,           # ClinicalInformation | DocumentAnalysisObject | dict
        raw_text: str = "",
    ) -> Dict[str, Any]:
        """
        Performs rule-based deterministic checks across clinical documentation elements.

        Score components (max 100):
          20 pts  — Primary confirmed diagnosis present
          15 pts  — Supporting clinical evidence (labs / imaging / symptoms)
           8 pts  — Symptoms documented
          12 pts  — Lab/imaging for severe diagnoses
           8 pts  — Treatment / procedure documented
           5 pts  — Encounter dates present
          25 pts  — Supporting documents checklist (9 items, ~2.77 pts each)
          Deductions for contradictions / consistency issues

        Returns: score, status, missing_information, warnings, contradictions,
                 checks, supporting_documents
        """
        score = 0
        missing_information: List[str] = []
        warnings: List[str] = []
        contradictions: List[str] = []

        # ── Resolve fields ─────────────────────────────────────────────────────
        diagnoses_raw        = _get(clinical_info, "diagnoses", [])
        symptoms_raw         = _get(clinical_info, "symptoms", [])
        lab_findings         = _get(clinical_info, "lab_findings", [])
        imaging_findings     = _get(clinical_info, "imaging_findings", [])
        procedures_raw       = _get(clinical_info, "procedures", [])
        medications_raw      = _get(clinical_info, "medications", [])
        treatments_raw       = _get(clinical_info, "treatments", [])
        dates_raw            = _get(clinical_info, "dates", [])
        evidence_raw         = _get(clinical_info, "clinical_evidence", [])
        confirmed_diagnoses  = _get(clinical_info, "confirmed_diagnoses", [])
        negated_conditions   = _get(clinical_info, "negated_conditions", [])
        historical_conditions = _get(clinical_info, "historical_conditions", [])
        consistency_issues   = _get(clinical_info, "consistency_issues", [])
        insurance_info       = _get(clinical_info, "insurance_information", {}) or {}

        # Supporting documents (from DAO.insurance_information or top-level)
        supporting_docs = (
            _get(clinical_info, "supporting_documents", None)
            or insurance_info.get("supporting_documents", {})
        )

        def _nonempty(v) -> bool:
            if v is None:
                return False
            if isinstance(v, list):
                return len(v) > 0
            return bool(v)

        # Flatten diagnosis names
        diag_names: List[str] = []
        for d in (confirmed_diagnoses or []):
            if isinstance(d, dict):
                diag_names.append(d.get("entity", "").lower())
            elif hasattr(d, "entity"):
                diag_names.append(d.entity.lower())
        for d in (diagnoses_raw or []):
            if isinstance(d, str):
                diag_names.append(d.lower())

        has_confirmed_diagnoses = _nonempty(confirmed_diagnoses) or _nonempty(diagnoses_raw) or _nonempty(diag_names)

        # Rule 6: If clinical_extraction missed it, scan raw_text for explicit confirmed diagnosis
        # (e.g. 'Confirmed Primary Diagnosis: GERD' in Assessment section)
        if not has_confirmed_diagnoses and raw_text:
            import re as _re
            _EXPLICIT_CONFIRMED = _re.compile(
                r"Confirmed\s+Primary\s+Diagnosis\s*:\s*(.+?)(?:[\n\r]|$)",
                _re.IGNORECASE,
            )
            m_dx = _EXPLICIT_CONFIRMED.search(raw_text)
            if m_dx:
                has_confirmed_diagnoses = True
                diag_names.append(m_dx.group(1).strip().lower())

        has_symptoms    = _nonempty(symptoms_raw)
        
        if not has_symptoms and raw_text:
            import re
            symptom_match = re.search(r"(?:Chief Complaint|History of Present Illness|Patient History|Symptoms)\s*[:-]?\s*(.+?)(?:\n\n|\n[A-Z]|$)", raw_text, re.IGNORECASE | re.DOTALL)
            if symptom_match:
                has_symptoms = True
                if not symptoms_raw:
                    symptoms_raw = [symptom_match.group(1).strip()]
        
        has_labs        = _nonempty(lab_findings)
        has_imaging     = _nonempty(imaging_findings)
        has_procedures  = _nonempty(procedures_raw)
        has_medications = _nonempty(medications_raw)
        has_treatments  = _nonempty(treatments_raw)
        has_dates       = _nonempty(dates_raw)
        has_evidence    = _nonempty(evidence_raw) or has_labs or has_imaging or has_symptoms

        negated_names: List[str] = []
        for n in (negated_conditions or []):
            if isinstance(n, dict):
                negated_names.append(n.get("entity", "").lower())
            elif hasattr(n, "entity"):
                negated_names.append(n.entity.lower())

        # ── 1. Primary Diagnosis Presence (20 pts) ────────────────────────────
        if has_confirmed_diagnoses:
            score += 20
            overlap = [n for n in negated_names if any(n in d for d in diag_names)]
            if overlap:
                warnings.append(
                    f"Potential negation conflict: condition(s) {overlap} appear in both "
                    "confirmed and negated lists. Human review advised."
                )
        else:
            missing_information.append("Primary confirmed diagnosis is missing from the clinical note.")

        # ── 2. Supporting Evidence Presence (15 pts) ──────────────────────────
        if has_evidence:
            score += 15
        else:
            missing_information.append(
                "Supporting clinical evidence, symptoms, lab findings, or imaging are missing."
            )

        # ── 3. Symptoms Documentation (8 pts) ─────────────────────────────────
        if has_symptoms:
            score += 8
        else:
            warnings.append("No patient-reported symptoms documented.")

        # ── 4. Lab / Imaging for Severe Diagnoses (12 pts) ───────────────────
        severe_terms = {
            "dengue", "pneumonia", "sepsis", "appendicitis", "uti",
            "acute kidney injury", "aki", "renal failure", "covid-19",
            "myocardial infarction", "heart attack",
        }
        has_severe = any(term in d for d in diag_names for term in severe_terms)
        if not has_severe or (has_labs or has_imaging):
            score += 12
        else:
            warnings.append(
                "Severe/acute diagnosis documented without supporting lab or imaging evidence."
            )

        # ── 5. Treatment / Procedure Documentation (8 pts) ───────────────────
        if has_procedures or has_medications or has_treatments:
            score += 8
        else:
            warnings.append("No medical treatment, prescription, or procedure documented.")

        # ── 6. Dates Documentation (5 pts) ───────────────────────────────────
        if has_dates or "date" in raw_text.lower():
            score += 5
        else:
            warnings.append("Missing encounter/service date in clinical documentation.")

        # ── 7. Supporting Documents Checklist (25 pts) ───────────────────────
        text_lower = raw_text.lower()
        import re as _re

        # Rule 7: Differentiate report-documented sections from external separate files
        info_in_report = {
            "medical_report":        bool(_re.search(r"diagnosis|assessment|admit|patient|clinical\s+presentation", text_lower)),
            "physician_assessment":  bool(_re.search(r"physician|doctor|assessment", text_lower)),
            "laboratory_results":    bool(_re.search(r"laboratory\s+results?|cbc|metabolic\s+panel|blood\s+test|lab", text_lower)),
            "imaging_report":        bool(_re.search(r"imaging|diagnostic\s+study|x[\s-]?ray|ct|mri|no\s+imaging", text_lower)),
            "medication_record":     bool(_re.search(r"medication|prescription|clinical\s+management|proton-pump|omeprazole|drug", text_lower)),
            "itemized_charges":      bool(_re.search(r"billing|claim\s+amount|grand\s+total|unit\s+amount|\$\d+", text_lower)),
            "insurance_information": bool(_re.search(r"insurance|payer|policy\s+id|coverage", text_lower)),
            "pre_authorization":     bool(_re.search(r"authorization|not_required|auth", text_lower)),
            "original_invoice":      bool(_re.search(r"billing|grand\s+total|invoice|\$\d+", text_lower)),
        }

        separate_files_uploaded = {}
        if isinstance(supporting_docs, dict) and "checks" in supporting_docs:
            separate_files_uploaded = supporting_docs.get("checks", {})

        supporting_doc_checks: Dict[str, bool] = {}
        supporting_available: List[str] = []
        supporting_missing: List[str] = []

        for key in SUPPORTING_DOC_LABELS:
            # Present if documented in current report OR uploaded as separate file
            present = info_in_report.get(key, False) or separate_files_uploaded.get(key, False)
            supporting_doc_checks[key] = present
            if present:
                supporting_available.append(key)
            else:
                supporting_missing.append(key)

        doc_count = len(SUPPORTING_DOC_LABELS)
        available_count = len(supporting_available)
        doc_score = round((available_count / doc_count) * 25) if doc_count > 0 else 0
        score += doc_score

        # Only warn about missing core files if neither documented nor uploaded
        if supporting_missing:
            missing_doc_labels = [SUPPORTING_DOC_LABELS.get(k, k) for k in supporting_missing]
            warnings.append(
                f"Separate supporting files not attached ({len(supporting_missing)}/{doc_count}): "
                f"{', '.join(missing_doc_labels)} (sections are evaluated from current report)."
            )

        # ── 8. Contradiction Checks (Deductions) ─────────────────────────────
        text_lower = raw_text.lower()

        if "no fever" in text_lower and "high fever" in text_lower:
            score -= 10
            contradictions.append("Contradictory fever status: 'no fever' and 'high fever' both present.")

        if "denies chest pain" in text_lower and "severe chest pain" in text_lower:
            score -= 10
            contradictions.append("Contradictory chest pain assertion found.")

        if "negative for infection" in text_lower and "acute pneumonia" in text_lower:
            score -= 10
            contradictions.append("Contradictory infection vs. pneumonia diagnosis detected.")

        for issue in (consistency_issues or []):
            issue_str = str(issue)
            if "CONFLICT" in issue_str or "NEGATED" in issue_str:
                score -= 8
                contradictions.append(issue_str)

        # ── 9. Ambiguous Documentation Warning ───────────────────────────────
        if any(kw in text_lower for kw in ("rule out", "possible", "suspected", "r/o")):
            warnings.append(
                "Ambiguous documentation: 'possible', 'suspected', or 'rule out' detected. "
                "These conditions should NOT be coded as confirmed diagnoses."
            )

        # ── 10. Historical Conditions Warning ─────────────────────────────────
        historical_names: List[str] = []
        for h in (historical_conditions or []):
            if isinstance(h, dict):
                historical_names.append(h.get("entity", ""))
            elif hasattr(h, "entity"):
                historical_names.append(h.entity)
        if historical_names:
            warnings.append(
                f"Historical conditions detected (PMH — NOT coded as primary diagnoses): "
                f"{', '.join(historical_names)}"
            )

        # ── Clamp and determine final status ─────────────────────────────────
        score = max(0, min(100, score))

        if score >= 85:
            status = "COMPLETE"
        elif score >= 55:
            status = "INCOMPLETE"
        else:
            status = "DEFICIENT"

        return {
            "status":              status,
            "score":               score,
            "missing_information": missing_information,
            "warnings":            warnings,
            "contradictions":      contradictions,
            "checks": {
                "diagnosis_present":         has_confirmed_diagnoses,
                "evidence_present":          has_evidence,
                "symptoms_present":          has_symptoms,
                "treatment_present":         has_procedures or has_medications or has_treatments,
                "procedure_present":         has_procedures,
                "contradictions_found":      len(contradictions) > 0,
                "negated_count":             len(negated_names),
                "historical_count":          len(historical_names),
                "confirmed_diagnosis_count": len(confirmed_diagnoses) if isinstance(confirmed_diagnoses, list) else 0,
            },
            "supporting_documents": {
                "checks":    supporting_doc_checks,
                "available": supporting_available,
                "missing":   supporting_missing,
                "score":     doc_score,
                "total":     doc_count,
                "labels":    SUPPORTING_DOC_LABELS,
            },
            "score_breakdown": {
                "diagnosis":           20 if has_confirmed_diagnoses else 0,
                "supporting_evidence": 15 if has_evidence else 0,
                "symptoms":            8 if has_symptoms else 0,
                "lab_imaging":         12 if (not has_severe or has_labs or has_imaging) else 0,
                "treatment":           8 if (has_procedures or has_medications or has_treatments) else 0,
                "dates":               5 if (has_dates or "date" in text_lower) else 0,
                "supporting_docs":     doc_score,
            },
        }
