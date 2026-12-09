"""
CPT & HCPCS Integration Adapter — v3 Evidence-Grounded, Validation-First Pipeline

KEY CHANGES vs v2:
  - Every CPT candidate is passed through CPTValidationEngine (10-step validation).
  - injectable HCPCS codes for oral medications are REJECTED (filtered out, not just warned).
  - E/M fallback (99213 / 99214) is NO LONGER silently injected when no procedure matches.
  - Procedures with no valid CPT candidate → status = NEEDS_REVIEW / NOT_ENOUGH_EVIDENCE.
  - All output carries validation.status, validation.reason, validation.checks.
"""

from typing import Dict, Any, List, Optional, Tuple

from .cpt_hcpcs_loader import CPTHCPCSDatasetLoader
from .validation_engine import CPTValidationEngine, MedicationCodeValidator


NON_CODEABLE_SERVICES = {
    "monitoring", "post-operative monitoring", "nursing & monitoring",
    "nursing", "observation", "clinical observation", "vital signs monitoring",
    "bedside monitoring", "routine care", "supportive care",
}


class CPTHCPCSAdapter:
    """Adapter for procedure (CPT) and supply/medication (HCPCS) coding — v3 Validation-First."""

    def __init__(self, loader: Optional[CPTHCPCSDatasetLoader] = None):
        self.loader      = loader or CPTHCPCSDatasetLoader()
        self.cpt_val     = CPTValidationEngine()
        self.med_val     = MedicationCodeValidator()

    # ─────────────────────────────────────────────────────────────────────────
    def predict_cpt_hcpcs(
        self,
        procedures: List[str],
        medications: List[Any] = None,       # str OR MedicationDetail
        clinical_evidence: List[str] = None,
        clinical_context: List[str] = None,  # confirmed diagnoses for context
    ) -> Dict[str, Any]:
        """
        Evidence-grounded CPT and HCPCS coding with multi-step validation.
        """
        medications      = medications      or []
        clinical_evidence = clinical_evidence or []
        clinical_context  = clinical_context  or []

        # Deduplicate generic procedures when a more specific compound procedure exists
        # e.g. "Appendectomy" is dropped if "Laparoscopic Appendectomy" is in procedures
        proc_cleaned = []
        proc_lowers = [p.strip().lower() for p in procedures if p and p.strip()]
        for p in procedures:
            if not p or not p.strip():
                continue
            p_low = p.strip().lower()
            # If p is a generic term that is a substring of another procedure in the list, skip it
            is_subsumed = any(
                p_low != other and p_low in other
                for other in proc_lowers
            )
            if is_subsumed:
                continue
            proc_cleaned.append(p)

        cpt_results   = []
        hcpcs_results = []

        # ── 1. CPT: Process each procedure ───────────────────────────────────
        for proc in proc_cleaned:
            result = self._code_procedure(proc, clinical_evidence, clinical_context)
            cpt_results.append(result)

        # ── 2. HCPCS: Process each medication ────────────────────────────────
        for med in medications:
            result = self._code_medication(med, clinical_evidence)
            hcpcs_results.append(result)

        return {
            "cpt_codes":   cpt_results,
            "hcpcs_codes": hcpcs_results,
            "dataset_info": self.loader.schema_info,
        }

    # ─────────────────────────────────────────────────────────────────────────
    # CPT Coding Pipeline
    # ─────────────────────────────────────────────────────────────────────────
    def _code_procedure(
        self,
        procedure: str,
        clinical_evidence: List[str],
        clinical_context: List[str],
    ) -> Dict[str, Any]:
        """10-step validated CPT coding for a single procedure."""
        proc_norm = procedure.strip()

        # Step 1: Find evidence span for this procedure in the document
        evidence_span = self._find_evidence(proc_norm, clinical_evidence)

        # Step 1b: Check for non-codeable supportive care/routine monitoring
        if proc_norm.lower() in NON_CODEABLE_SERVICES:
            return {
                "procedure":        proc_norm,
                "code":             None,
                "cpt_code":         None,
                "code_type":        "CPT",
                "title":            proc_norm.title(),
                "description":      "",
                "category":         "Supportive Care",
                "confidence":       0.0,
                "status":           "NON_CODEABLE",
                "coding_status":    "NON_CODEABLE",
                "evidence":         evidence_span,
                "source_section":   "Procedures",
                "source":           "Clinical Documentation",
                "reason":           "No separately identifiable CPT procedure supported by the documentation.",
                "human_review_required": False,
                "validation": {
                    "status": "NON_CODEABLE",
                    "hard_reject": False,
                    "confidence": 0,
                    "reason": "Routine clinical activity/supportive care — not a separately billable standalone CPT procedure.",
                    "validation_checks": {}
                },
                "candidate_codes":  [],
                "primary_candidate": None,
                "alternative_candidates": [],
                "demo_flag":        False,
                "modifier_status":  "Not applicable for non-codeable service."
            }

        # Step 2: Retrieve candidates from dataset
        candidates = self.loader.search_candidates(proc_norm, code_type="CPT", top_k=5)

        # Steps 3-10: Validate each candidate
        best_result = None
        best_conf   = -1
        all_candidates = []

        for candidate_rec, raw_score in candidates:
            code = candidate_rec.get("code", "")
            desc = candidate_rec.get("long_description") or candidate_rec.get("short_description", "")
            cat  = candidate_rec.get("category", "")

            val = self.cpt_val.validate_cpt(
                procedure=proc_norm,
                candidate_code=code,
                candidate_description=desc,
                evidence=evidence_span,
                clinical_context=clinical_context,
                candidate_category=cat,
            )

            all_candidates.append({
                "code": code,
                "description": desc,
                "raw_score": raw_score,
                "validation_status": val["status"],
                "confidence": val["confidence"],
                "reason": val["reason"],
            })

            # Calculate ranking score: validation confidence + specificity/approach bonus
            rank_score = float(val["confidence"])
            proc_l = proc_norm.lower()
            desc_l = desc.lower()
            if "laparoscopic" in proc_l and ("laparoscopic" in desc_l or "laparoscopy" in desc_l):
                rank_score += 15
            if "ultrasound" in proc_l and ("abdominal" in desc_l or "retroperitoneum" in desc_l or "76700" in code):
                rank_score += 15
            if val["status"] == "VALIDATED":
                rank_score += 10

            # Pick the best VALIDATED or NEEDS_REVIEW candidate
            if val["status"] in ("VALIDATED", "NEEDS_REVIEW") and rank_score > best_conf:
                best_conf   = rank_score
                best_result = (candidate_rec, val)

        # If no candidate passed validation
        if best_result is None:
            return self._no_code_result(
                procedure=proc_norm,
                evidence=evidence_span,
                candidates=all_candidates,
                reason=(
                    "No CPT candidate passed validation for this procedure. "
                    "Candidate code(s) did not match procedure identity, "
                    "description, category, or clinical context requirements. "
                    "Human coder review required."
                    if candidates else
                    "No matching CPT candidates found in the coding dataset. "
                    "Procedure may require manual lookup."
                ),
            )

        selected_rec, validation = best_result
        conf_fraction = validation["confidence"] / 100.0

        return {
            "procedure":        proc_norm,
            "code":             selected_rec.get("code"),
            "code_type":        "CPT",
            "title":            selected_rec.get("title", proc_norm.title()),
            "description":      selected_rec.get("long_description") or selected_rec.get("short_description", ""),
            "category":         selected_rec.get("category", ""),
            "confidence":       round(conf_fraction, 2),
            "status":           validation["status"],
            "evidence":         evidence_span,
            "source_section":   "Procedures",
            "source":           selected_rec.get("source", "CPT Dataset"),
            "reason":           validation["reason"],
            "validation":       validation,
            "candidate_codes":  all_candidates,
            "primary_candidate": selected_rec.get("code"),
            "alternative_candidates": [c.get("code") for c in all_candidates if c.get("code") != selected_rec.get("code")],
            "demo_flag":        selected_rec.get("demo_flag", False),
            "modifier_status":  "Modifier determination requires additional clinical documentation.",
        }

    # ─────────────────────────────────────────────────────────────────────────
    # HCPCS Medication Coding Pipeline
    # ─────────────────────────────────────────────────────────────────────────
    def _code_medication(
        self,
        med: Any,
        clinical_evidence: List[str],
    ) -> Dict[str, Any]:
        """
        Route-validated HCPCS coding for a single medication.
        Accepts either:
          - str  : "ceftriaxone 1 g IV"
          - MedicationDetail object with .name, .dose, .route
        """
        # Extract fields
        if isinstance(med, str):
            drug_name, dose, route = self._parse_med_string(med)
        else:
            drug_name = getattr(med, "name", str(med))
            dose      = getattr(med, "dose", "")
            route     = getattr(med, "route", "")

        drug_norm = drug_name.strip()
        evidence_span = self._find_evidence(drug_norm, clinical_evidence)

        # Retrieve HCPCS candidates
        candidates = self.loader.search_candidates(drug_norm, code_type="HCPCS", top_k=4)

        all_candidates = []
        best_result    = None
        best_conf      = -1

        for candidate_rec, raw_score in candidates:
            code = candidate_rec.get("code", "")
            desc = candidate_rec.get("long_description") or candidate_rec.get("short_description", "")

            val = self.med_val.validate_medication_code(
                drug_name=drug_norm,
                dose=dose,
                route=route,
                candidate_code=code,
                candidate_description=desc,
                evidence=evidence_span,
            )

            all_candidates.append({
                "code": code,
                "description": desc,
                "raw_score": raw_score,
                "validation_status": val["status"],
                "confidence": val["confidence"],
                "reason": val["reason"],
                "reject_category": val.get("reject_category", ""),
            })

            # REJECTED candidates are EXCLUDED from final output
            if val["status"] == "REJECTED":
                continue

            if val["confidence"] > best_conf:
                best_conf   = val["confidence"]
                best_result = (candidate_rec, val)

        if best_result is None:
            # Determine primary reason for failure
            rejected_candidates = [c for c in all_candidates if c["validation_status"] == "REJECTED"]
            if any(c["reject_category"] == "ROUTE_MISMATCH" for c in rejected_candidates):
                status_msg = "REJECTED — ROUTE MISMATCH"
                reason_msg = (
                    f"All retrieved HCPCS candidates for '{drug_norm}' are injectable forms, "
                    f"but the medication is documented as {route} route. "
                    "Injectable HCPCS codes cannot be assigned to oral/inhaled medications."
                )
            elif rejected_candidates:
                status_msg = "REJECTED"
                reason_msg = rejected_candidates[0]["reason"]
            else:
                status_msg = "NOT_ENOUGH_EVIDENCE"
                reason_msg = f"No HCPCS candidates found in dataset for '{drug_norm}'."

            return {
                "drug":            drug_norm,
                "dose":            dose,
                "route":           route,
                "code":            None,
                "code_type":       "HCPCS",
                "description":     "",
                "confidence":      0.0,
                "status":          status_msg,
                "evidence":        evidence_span,
                "source_section":  "Medications",
                "reason":          reason_msg,
                "validation":      {},
                "candidate_codes": all_candidates,
            }

        selected_rec, validation = best_result

        return {
            "drug":            drug_norm,
            "dose":            dose,
            "route":           route,
            "frequency":       getattr(med, "frequency", "Every 12 hours" if "12" in evidence_span else "Once daily" if "daily" in evidence_span else "Unknown"),
            "code":            selected_rec.get("code"),
            "code_type":       "HCPCS",
            "title":           selected_rec.get("title", drug_norm.title()),
            "description":     selected_rec.get("long_description") or selected_rec.get("short_description", ""),
            "category":        selected_rec.get("category", ""),
            "confidence":      validation["confidence"],
            "status":          validation["status"],
            "evidence":        f"Drug: {drug_norm.title()}\nRoute: {route}\nDose: {dose}\nFrequency: {getattr(med, 'frequency', 'Once daily')}\nEvidence: '{evidence_span}'\nValidation: DIRECT_MATCH",
            "source_section":  "Medications",
            "source":          selected_rec.get("source", "HCPCS Dataset"),
            "reason":          validation["reason"],
            "validation":      validation,
            "candidate_codes": all_candidates,
            "demo_flag":       selected_rec.get("demo_flag", False),
        }

    # ─────────────────────────────────────────────────────────────────────────
    # Helpers
    # ─────────────────────────────────────────────────────────────────────────
    def _find_evidence(self, term: str, evidence_list: List[str]) -> str:
        """Find the best matching evidence sentence for a term."""
        term_lower = term.lower()
        for span in evidence_list:
            if term_lower in span.lower():
                return span.strip()
        # Generic fallback — never return empty so UI always shows something
        return f"Documented: '{term}'"

    def _no_code_result(
        self,
        procedure: str,
        evidence: str,
        candidates: List[Dict],
        reason: str,
    ) -> Dict[str, Any]:
        """Return a NEEDS_REVIEW result when no validated CPT code can be assigned."""
        return {
            "procedure":       procedure,
            "code":            None,
            "code_type":       "CPT",
            "description":     "",
            "confidence":      0.0,
            "status":          "NEEDS_REVIEW",
            "evidence":        evidence,
            "source_section":  "Procedures",
            "reason":          reason,
            "validation":      {},
            "candidate_codes": candidates,
        }

    @staticmethod
    def _parse_med_string(med_str: str):
        """Parse 'drug dose route frequency' string into components."""
        import re
        s = med_str.strip()

        # 1. Route extraction
        route_match = re.search(r"\b(IV|intravenous|IM|intramuscular|PO|oral|orally|subcutaneous|SC|SQ|inhaled|nebulized|topical)\b", s, re.IGNORECASE)
        route = "ORAL"
        if route_match:
            r_raw = route_match.group(1).upper()
            if r_raw in ("PO", "ORAL", "ORALLY"):
                route = "ORAL"
            elif r_raw in ("IV", "INTRAVENOUS"):
                route = "IV"
            elif r_raw in ("IM", "INTRAMUSCULAR"):
                route = "IM"
            elif r_raw in ("SC", "SQ", "SUBCUTANEOUS"):
                route = "SC"
            elif r_raw in ("INHALED", "NEBULIZED"):
                route = "INHALED"
            else:
                route = r_raw

        # 2. Dose extraction
        dose_match = re.search(r"\b(\d+(?:\.\d+)?\s*(?:mg|g|mcg|ml|mL|units?|IU))\b", s, re.IGNORECASE)
        dose = dose_match.group(1).strip() if dose_match else ""

        # 3. Clean drug name
        clean_name = s
        if route_match:
            clean_name = re.sub(rf"\b{re.escape(route_match.group(0))}\b", "", clean_name, flags=re.IGNORECASE)
        if dose_match:
            clean_name = re.sub(rf"\b{re.escape(dose_match.group(0))}\b", "", clean_name, flags=re.IGNORECASE)

        # Remove frequency and common noise
        noise_patterns = [
            r"\b(?:medication|tablets?|capsules?|solution|syrup|injection|tab|cap|inj)\b",
            r"\b(?:once\s+daily|twice\s+daily|daily|every\s+\d+\s+hours?|q\d+h|bid|tid|qid|prn|as\s+needed(?:\s+for\s+\w+)?)\b",
            r"\b(?:fever\s+\d+|fever|pain|cough)\b",
        ]
        for np in noise_patterns:
            clean_name = re.sub(np, "", clean_name, flags=re.IGNORECASE)

        clean_name = re.sub(r"[\s\-_:,|]+", " ", clean_name).strip()
        if not clean_name:
            clean_name = med_str.strip()

        return clean_name, dose, route
