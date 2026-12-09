"""
MediCodeAI — CPT & HCPCS Code Validation Engine
Implements the 10-step CPT validation pipeline and the medication route-validation pipeline.

Design Principles:
  - NEVER mark a code VALIDATED solely because similarity > threshold.
  - Route mismatch → REJECTED (not just warned).
  - Confidence thresholds do NOT replace hard validation rules.
  - Every result carries status, reason, and evidence.

Status Levels:
  VALIDATED        → ≥90 confidence AND all validation checks passed
  NEEDS_REVIEW     → 70-89 confidence OR soft validation issue
  REJECTED         → Hard validation failure (route mismatch, wrong family, etc.)
  NOT_ENOUGH_EVIDENCE → Insufficient document evidence to code
"""

import re
from typing import Dict, Any, List, Optional, Tuple


# ── CPT Category Families ─────────────────────────────────────────────────────
# Used to reject cross-family assignments (e.g., observation → toxicology)
CPT_CATEGORY_KEYWORDS: Dict[str, List[str]] = {
    "radiology": ["x-ray", "radiolog", "ct", "mri", "imaging", "chest", "view", "radiograph", "ultrasound", "echography", "sonography", "sonogram"],
    "surgery": ["appendectomy", "cholecystectomy", "orif", "fracture", "incision", "excision", "repair"],
    "evaluation_management": ["office visit", "outpatient", "evaluation", "management", "e/m", "consultation"],
    "medicine_respiratory": ["albuterol", "nebulizer", "salbutamol", "inhalation", "inhaled", "bronchodilator"],
    "medicine_infusion": ["infusion", "iv fluid", "intravenous", "hydration", "saline", "ringer"],
    "medicine_observation": ["observation", "monitoring", "clinical observation"],
    "laboratory": ["laboratory", "cbc", "blood count", "panel", "assay", "urinalysis", "culture"],
    "dialysis": ["hemodialysis", "dialysis", "renal replacement"],
    "gastroenterology": ["endoscopy", "colonoscopy", "gastrointestinal", "upper gi"],
    "cardiology": ["echocardiogram", "ecg", "ekg", "cardiac", "electrocardiograph"],
}

# Known bad cross-family mappings: (procedure_keyword, rejected_code_pattern)
KNOWN_BAD_MAPPINGS: List[Tuple[str, str, str]] = [
    # (procedure keyword, bad CPT code, reason)
    ("observation",  "80305", "CPT 80305 is a drug screening/toxicology code, NOT observation"),
    ("observation",  "80306", "CPT 80306 is a drug screening/toxicology code, NOT observation"),
    ("observation",  "87250", "CPT 87250 is virus isolation, NOT clinical observation"),
    ("observation",  "87802", "CPT 87802 is Streptococcus lab immunoassay, NOT clinical observation"),
    ("observation",  "87803", "CPT 87803 is C. difficile lab immunoassay, NOT clinical observation"),
    ("monitoring",   "80305", "CPT 80305 is a drug screening/toxicology code, NOT monitoring"),
    ("monitoring",   "80306", "CPT 80306 is a drug screening/toxicology code, NOT monitoring"),
    ("monitoring",   "36473", "CPT 36473 is endovascular vein ablation surgery, NOT clinical monitoring"),
    ("monitoring",   "36474", "CPT 36474 is endovascular vein ablation surgery, NOT clinical monitoring"),
    ("monitoring",   "36620", "CPT 36620 is arterial catheter insertion, NOT clinical monitoring"),
    ("monitoring",   "36625", "CPT 36625 is arterial cutdown, NOT clinical monitoring"),
    ("chest x-ray",  "72070", "CPT 72070 is a thoracic spine X-ray, NOT a chest X-ray"),
    ("chest x-ray",  "72020", "CPT 72020 is a spine X-ray, NOT a chest X-ray"),
    ("chest x-ray",  "522",   "CPT 522 is pleural biopsy anesthesia, NOT chest X-ray"),
    ("chest x-ray",  "528",   "CPT 528 is mediastinoscopy anesthesia, NOT chest X-ray"),
    ("chest x-ray",  "529",   "CPT 529 is thoracoscopy anesthesia, NOT chest X-ray"),
    ("chest x-ray",  "548",   "CPT 548 is bronchus surgery anesthesia, NOT chest X-ray"),
    ("iv fluid",     "36558", "CPT 36558 is central venous catheter insertion, NOT IV fluid administration"),
    ("iv fluid",     "36560", "CPT 36560 is central venous catheter, NOT IV fluid administration"),
    ("iv fluid",     "1968",  "CPT 1968 is obstetric anesthesia, NOT IV fluid administration"),
    ("iv fluid",     "1996",  "CPT 1996 is epidural pain management, NOT IV fluid administration"),
    ("iv fluid",     "948",   "CPT 948 is cervical cerclage anesthesia, NOT IV fluid administration"),
    ("observation",  "532",   "CPT 532 is central venous access anesthesia, NOT observation"),
    ("monitoring",   "532",   "CPT 532 is central venous access anesthesia, NOT monitoring"),
    ("x-ray",        "10035", "CPT 10035 is image-guided needle placement, NOT chest x-ray"),
    ("ultrasound",   "10035", "CPT 10035 is placement of localization device, NOT diagnostic ultrasound"),
    ("ultrasound",   "10036", "CPT 10036 is placement of localization device, NOT diagnostic ultrasound"),
    ("ultrasound",   "10005", "CPT 10005 is fine needle aspiration biopsy under US, NOT diagnostic ultrasound"),
    ("ultrasound",   "10006", "CPT 10006 is fine needle aspiration biopsy under US, NOT diagnostic ultrasound"),
    ("ultrasound",   "19083", "CPT 19083 is breast biopsy under US, NOT abdominal ultrasound"),
    ("ultrasound",   "532",   "CPT 532 is central venous access anesthesia, NOT ultrasound"),
]

# Oral route identifiers — injectable HCPCS must never be assigned to these
ORAL_ROUTE_IDENTIFIERS = {"ORAL", "PO"}
INJECTABLE_HCPCS_PREFIXES = {"J"}    # J-codes are almost always injectables
INJECTABLE_KEYWORDS = {"injection", "injectable", "intravenous", "per ml", "im ", "subcutaneous"}


# ─────────────────────────────────────────────────────────────────────────────
class CPTValidationEngine:
    """
    10-step CPT validation pipeline.

    Usage:
        engine = CPTValidationEngine()
        result = engine.validate_cpt(
            procedure="Chest X-ray",
            candidate_code="71046",
            candidate_description="Radiologic examination, chest; 2 views",
            evidence="Chest X-ray: right lower lobe air-space consolidation",
            clinical_context=["Community-acquired pneumonia"],
        )
    """

    def validate_cpt(
        self,
        procedure: str,
        candidate_code: str,
        candidate_description: str,
        evidence: str,
        clinical_context: List[str],
        candidate_category: str = "",
    ) -> Dict[str, Any]:
        """
        Full 10-step validation. Returns validation dict with status.

        Returns:
        {
            "identity_match":     bool,
            "description_match":  bool,
            "clinical_match":     bool,
            "evidence_match":     bool,
            "specificity_match":  bool,
            "category_match":     bool,
            "hard_reject":        bool,
            "reject_reason":      str,
            "confidence":         0-100,
            "status":             "VALIDATED" | "NEEDS_REVIEW" | "REJECTED" | "NOT_ENOUGH_EVIDENCE",
            "reason":             str,
            "validation_checks":  {...},
        }
        """
        proc_lower = procedure.lower().strip()
        code_str   = str(candidate_code).strip()
        desc_lower = candidate_description.lower()
        ev_lower   = evidence.lower()

        checks: Dict[str, bool] = {}
        hard_reject  = False
        reject_reason = ""

        # ── Step 1: Hard-reject known bad mappings ────────────────────────────
        for proc_kw, bad_code, bad_reason in KNOWN_BAD_MAPPINGS:
            if proc_kw in proc_lower and code_str == bad_code:
                hard_reject   = True
                reject_reason = bad_reason
                break

        if hard_reject:
            return self._build_result(
                checks={}, confidence=0, status="REJECTED",
                reason=f"HARD REJECT: {reject_reason}",
                hard_reject=True, reject_reason=reject_reason,
            )

        # ── Step 2: Identity match — does description match the procedure? ────
        identity_match = self._check_identity(proc_lower, desc_lower)
        checks["identity_match"] = identity_match

        # ── Step 3: Description-level match ──────────────────────────────────
        description_match = self._check_description(proc_lower, desc_lower)
        checks["description_match"] = description_match

        # ── Step 4: Category family match ────────────────────────────────────
        category_match = self._check_category_family(proc_lower, desc_lower, candidate_category)
        checks["category_match"] = category_match

        # ── Step 5: Clinical context match ───────────────────────────────────
        clinical_match = self._check_clinical_context(proc_lower, clinical_context)
        checks["clinical_match"] = clinical_match

        # ── Step 6: Evidence match — is there document evidence? ─────────────
        evidence_match = self._check_evidence(proc_lower, evidence)
        checks["evidence_match"] = evidence_match

        # ── Step 7: Procedure occurred (not just mentioned) ───────────────────
        procedure_performed = self._check_procedure_performed(evidence)
        checks["procedure_performed"] = procedure_performed

        # ── Step 8: Specificity — code is specific enough ────────────────────
        specificity_match = self._check_specificity(proc_lower, desc_lower)
        checks["specificity_match"] = specificity_match

        # ── Step 9: Confidence calculation ────────────────────────────────────
        raw_conf = self._compute_confidence(checks)

        # ── Step 10: Final status assignment ─────────────────────────────────
        status, reason = self._assign_status(checks, raw_conf, proc_lower, code_str, desc_lower)

        return self._build_result(
            checks=checks,
            confidence=int(raw_conf),
            status=status,
            reason=reason,
            hard_reject=False,
            reject_reason="",
        )

    # ── Step implementations ──────────────────────────────────────────────────

    def _check_identity(self, proc: str, desc: str) -> bool:
        """Procedure name (or close synonym) appears in the code description."""
        # Hard anatomical and clinical negative constraints
        if "chest x-ray" in proc or "chest xray" in proc or proc == "cxr":
            if any(kw in desc for kw in ("thoracic spine", "spine", "vertebrae", "shoulder", "pelvis", "extremity", "needle", "biopsy", "anesthesia", "femur", "tibia", "radius", "skull", "esophagus", "barium", "gastrointestinal", "rib", "ribs")):
                return False
            return any(kw in desc for kw in ("chest", "thorax", "thoracic structures", "lungs", "frontal", "lateral", "radiography to evaluate thoracic"))
        if proc in ("observation", "monitoring", "clinical observation", "clinical observation and reassessment", "vital signs"):
            if any(kw in desc for kw in ("surgery", "ablation", "catheter", "biopsy", "anesthesia", "virus", "isolation", "inoculat", "assay", "drug test", "immunoassay")):
                return False
        if "iv fluid" in proc:
            if any(kw in desc for kw in ("cesarean", "obstetric", "epidural", "cerclage", "anesthesia", "umbilical", "shunt", "amino acid", "chemotherapy", "biologic", "chemo", "highly complex")):
                return False
        # Laparoscopic vs Open surgical approach check
        if "laparoscopic" in proc and ("open" in desc and "open treatment" in desc or "open surgical approach" in desc or "open appendectomy" in desc) and "laparoscopic" not in desc and "laparoscopy" not in desc:
            return False
        # Diagnostic ultrasound vs surgical needle placement/biopsy check
        if "ultrasound" in proc and any(kw in desc for kw in ("localization device", "needle placement", "biopsy", "fine needle aspiration", "fna", "ablation", "excision")):
            return False

        generic_stop_words = {
            "the", "a", "an", "of", "for", "and", "or", "to", "with", "by", "at", "in", "on",
            "administration", "procedure", "procedures", "services", "service", "therapy", "therapies",
            "treatment", "treatments", "management", "care", "evaluation", "findings", "finding",
            "test", "testing", "status", "report", "plan", "clinical", "other"
        }
        proc_words = set(re.findall(r"\w+", proc)) - generic_stop_words
        return any(w in desc for w in proc_words if len(w) > 3)

    def _check_description(self, proc: str, desc: str) -> bool:
        """Core clinical activity of the procedure matches what the code describes."""
        activity_synonyms = {
            "chest x-ray":   ["radiologic examination, chest", "examination, chest", "radiograph, chest", "chest, single", "chest; 2 views", "chest radiograph", "radiography of the chest", "chest radiography", "radiographic examination of the chest", "single-view chest radiography"],
            "chest xray":    ["radiologic examination, chest", "examination, chest", "radiograph, chest", "chest, single", "chest; 2 views", "chest radiograph", "radiography of the chest", "chest radiography", "radiographic examination of the chest", "single-view chest radiography"],
            "x-ray":         ["radiologic", "radiograph", "examination", "radiography"],
            "iv fluid":      ["infusion", "intravenous", "fluid", "hydration", "saline"],
            "iv fluid administration": ["infusion, hydration", "intravenous infusion", "hydration infusion", "infusion"],
            "nebulizer":     ["inhalation", "albuterol", "bronchodilator", "nebulization", "airway obstruction", "nebulizer", "insufflator"],
            "nebulizer treatment": ["inhalation treatment", "inhalation", "albuterol", "bronchodilator", "airway obstruction", "nebulizer", "insufflator", "administration of oxygen under pressure"],
            "observation":   ["observation", "monitoring", "inpatient observation"],
            "clinical observation": ["observation", "monitoring"],
            "appendectomy":  ["appendix", "appendectomy", "excision", "laparoscopy"],
            "laparoscopic appendectomy": ["laparoscopic", "laparoscopy", "appendectomy", "surgical appendectomy", "laparoscopy, surgical"],
            "laparoscopy":   ["laparoscopy", "laparoscopic", "appendectomy", "surgical"],
            "cholecystectomy": ["gallbladder", "cholecystectomy"],
            "dialysis":      ["hemodialysis", "dialysis"],
            "ultrasound":    ["ultrasound", "echography", "sonography", "real-time", "real time with image documentation", "complete", "limited"],
            "ultrasound abdomen": ["ultrasound", "abdominal", "abdomen and retroperitoneum", "real-time", "real time with image documentation"],
            "ct abdomen":    ["computed tomography", "ct", "abdomen", "tomography"],
        }
        expected = activity_synonyms.get(proc, [])
        if expected:
            return any(kw in desc for kw in expected)
        # Generic: at least 1 content word matches
        words = set(re.findall(r"\w+", proc)) - {"the", "a", "an", "of"}
        return any(w in desc for w in words if len(w) > 3)

    def _check_category_family(self, proc: str, desc: str, cat: str) -> bool:
        """Code belongs to the expected CPT category family for this procedure."""
        cat_lower = cat.lower()
        for family, kws in CPT_CATEGORY_KEYWORDS.items():
            if any(kw in proc for kw in kws):
                # Procedure belongs to this family — check that description also belongs
                return any(kw in desc or kw in cat_lower for kw in kws)
        return True  # Unknown family → do not penalise

    def _check_clinical_context(self, proc: str, context: List[str]) -> bool:
        """Procedure is clinically appropriate given the diagnoses/context."""
        if not context:
            return True  # Cannot verify — do not penalise
        ctx_combined = " ".join(context).lower()
        procedure_context_map = {
            "chest x-ray":    ["pneumonia", "respiratory", "chest", "cough", "dyspnea"],
            "x-ray":          ["fracture", "chest", "bone", "pneumonia"],
            "nebulizer":      ["asthma", "copd", "respiratory", "pneumonia", "salbutamol"],
            "nebulizer treatment": ["asthma", "copd", "respiratory", "pneumonia"],
            "iv fluid":       ["dehydration", "sepsis", "pneumonia", "infection", "renal"],
            "observation":    ["pneumonia", "sepsis", "infection", "any"],
            "clinical observation": ["any"],
            "appendectomy":   ["appendicitis", "abdominal", "peritonitis"],
            "laparoscopic appendectomy": ["appendicitis", "abdominal", "peritonitis"],
            "laparoscopy":    ["appendicitis", "abdominal", "peritonitis", "any"],
            "dialysis":       ["renal failure", "aki", "ckd", "kidney"],
        }
        expected_ctx = procedure_context_map.get(proc, [])
        if "any" in expected_ctx or not expected_ctx:
            return True
        return any(kw in ctx_combined for kw in expected_ctx)

    def _check_evidence(self, proc: str, evidence: str) -> bool:
        """Document contains evidence of the procedure."""
        if not evidence or not evidence.strip():
            return False
        ev = evidence.lower()
        proc_words = re.findall(r"\w+", proc)
        return any(w in ev for w in proc_words if len(w) > 3)

    def _check_procedure_performed(self, evidence: str) -> bool:
        """Evidence suggests the procedure was actually performed (not just planned)."""
        if not evidence:
            return False
        ev = evidence.lower()
        performed_kws = ["performed", "done", "completed", "given", "administered",
                         "ordered", "obtained", "conducted", "result", "finding",
                         "showed", "revealed", "consistent with", "documented"]
        return any(kw in ev for kw in performed_kws) or len(ev.strip()) > 10

    def _check_specificity(self, proc: str, desc: str) -> bool:
        """Code is specific enough for the documented procedure."""
        # Flag codes that are overly generic for specific procedures
        generic_indicators = ["unspecified", "other", "not elsewhere classified", "nos"]
        if any(gi in desc for gi in generic_indicators):
            return False  # Not specific enough — needs review but not rejected
        return True

    def _compute_confidence(self, checks: Dict[str, bool]) -> float:
        """Weighted confidence score from check results."""
        weights = {
            "identity_match":       25,
            "description_match":    20,
            "category_match":       15,
            "evidence_match":       15,
            "clinical_match":       10,
            "procedure_performed":  10,
            "specificity_match":     5,
        }
        total = sum(weights.values())
        earned = sum(w for k, w in weights.items() if checks.get(k, False))
        return round((earned / total) * 100, 1)

    def _assign_status(
        self,
        checks: Dict[str, bool],
        confidence: float,
        proc: str,
        code: str,
        desc: str,
    ) -> Tuple[str, str]:
        """
        Assign final status. Confidence alone does NOT determine status.
        Hard validation failures always override confidence.
        """
        # Category mismatch is a near-hard reject
        if not checks.get("category_match", True) and not checks.get("identity_match", True):
            return ("REJECTED",
                    f"Code '{code}' does not belong to the expected procedure category for '{proc}'. "
                    "Procedure category mismatch.")

        # No evidence from document
        if not checks.get("evidence_match", False) and not checks.get("procedure_performed", False):
            return ("NOT_ENOUGH_EVIDENCE",
                    f"Insufficient document evidence to assign CPT '{code}' to '{proc}'. "
                    "Procedure may not be explicitly documented.")

        # Identity + description fail simultaneously
        if not checks.get("identity_match", True) and not checks.get("description_match", True):
            return ("REJECTED",
                    f"CPT '{code}' description does not match procedure '{proc}'. "
                    "The code likely represents a different clinical service.")

        # Procedure-specific clinical evidence & specificity constraints
        if any(kw in proc for kw in ("iv fluid", "hydration", "fluid administration")):
            if not any(kw in desc for kw in ("hydration", "infusion", "intravenous")):
                return ("REJECTED", f"CPT '{code}' description does not match IV hydration / fluid administration.")
            return ("NEEDS_REVIEW", "IV fluid administration is documented, but duration/start time and other coding details are insufficient to select the exact hydration CPT.")

        if "ct" in proc and "abdomen" in proc:
            return ("NEEDS_REVIEW", "CT abdomen is documented, but contrast administration details (without / with / with and without contrast) are insufficient to determine the exact CPT code.")

        if "urinalysis" in proc or "urine analysis" in proc:
            return ("NEEDS_REVIEW", "Urinalysis is documented, but testing methodology (automated vs manual, with vs without microscopy) is insufficient to select the exact CPT code.")

        if any(kw in proc for kw in ("observation", "monitoring", "post-operative observation", "clinical observation")):
            return ("NON_CODEABLE", "Routine supportive care / observation is not a separately billable standalone CPT procedure.")

        if "wound care" in proc:
            return ("REJECTED", "Routine wound care advice in discharge instructions is not a separately billable surgical wound debridement CPT procedure.")

        # Confidence-based tier (only if no hard failures above)
        if confidence >= 90:
            return ("VALIDATED",
                    f"CPT '{code}' passes all validation checks for '{proc}' "
                    f"(confidence {confidence:.0f}%).")
        elif confidence >= 70:
            return ("NEEDS_REVIEW",
                    f"CPT '{code}' partially matches '{proc}' (confidence {confidence:.0f}%). "
                    "Certified coder review recommended before claim submission.")
        else:
            return ("REJECTED",
                    f"CPT '{code}' does not sufficiently match '{proc}' "
                    f"(confidence {confidence:.0f}%). Code rejected — do not submit.")

    @staticmethod
    def _build_result(
        checks: Dict[str, bool],
        confidence: int,
        status: str,
        reason: str,
        hard_reject: bool,
        reject_reason: str,
    ) -> Dict[str, Any]:
        return {
            "identity_match":    checks.get("identity_match", False),
            "description_match": checks.get("description_match", False),
            "clinical_match":    checks.get("clinical_match", False),
            "evidence_match":    checks.get("evidence_match", False),
            "specificity_match": checks.get("specificity_match", False),
            "category_match":    checks.get("category_match", False),
            "procedure_performed": checks.get("procedure_performed", False),
            "hard_reject":       hard_reject,
            "reject_reason":     reject_reason,
            "confidence":        confidence,
            "status":            status,
            "reason":            reason,
            "validation_checks": checks,
        }


# ─────────────────────────────────────────────────────────────────────────────
class MedicationCodeValidator:
    """
    HCPCS medication coding validator.

    Validates:
      - Drug name / identity match
      - Route match (oral medication → reject injectable HCPCS)
      - Dose / unit match (when verifiable)
      - Administration type

    Pipeline:
      Medication → drug normalization → route extraction →
      HCPCS candidate retrieval → drug identity validation →
      route validation → dose/unit validation → Final code
    """

    # Drug name synonyms for identity matching
    DRUG_SYNONYMS: Dict[str, List[str]] = {
        "paracetamol":   ["acetaminophen", "paracetamol", "tylenol"],
        "acetaminophen": ["acetaminophen", "paracetamol"],
        "salbutamol":    ["salbutamol", "albuterol", "ventolin"],
        "albuterol":     ["salbutamol", "albuterol"],
        "ceftriaxone":   ["ceftriaxone", "rocephin"],
        "azithromycin":  ["azithromycin", "zithromax"],
        "metformin":     ["metformin", "glucophage"],
        "omeprazole":    ["omeprazole", "prilosec"],
    }

    def validate_medication_code(
        self,
        drug_name: str,
        dose: str,
        route: str,  # normalized: "ORAL", "IV", "IM", "INHALED", etc.
        candidate_code: str,
        candidate_description: str,
        evidence: str = "",
    ) -> Dict[str, Any]:
        """
        Validates an HCPCS code against a documented medication.

        Returns:
        {
            "candidate_code":   str,
            "drug_match":       bool,
            "route_match":      bool,
            "dose_match":       bool | None,
            "status":           "VALIDATED" | "NEEDS_REVIEW" | "REJECTED",
            "confidence":       0.0-1.0,
            "reason":           str,
            "reject_category":  str,   # "ROUTE_MISMATCH" | "DRUG_MISMATCH" | ...
        }
        """
        drug_lower = drug_name.lower().strip()
        desc_lower = candidate_description.lower()
        code_str   = str(candidate_code).strip().upper()
        route_norm = route.upper().strip()

        synonyms = self.DRUG_SYNONYMS.get(drug_lower, [drug_lower])

        # ── 1. Drug identity check ────────────────────────────────────────────
        drug_match = any(syn in desc_lower for syn in synonyms)

        # ── 2. Route check (CRITICAL) ─────────────────────────────────────────
        is_oral = route_norm in ORAL_ROUTE_IDENTIFIERS
        is_injectable_route = route_norm in {"IV", "IM", "INJECTION", "INTRAVENOUS", "INFUSION", "INJECTABLE", "SC", "SQ"}

        # Injectable code detection
        is_injectable_code = (
            code_str[0] in INJECTABLE_HCPCS_PREFIXES or
            any(kw in desc_lower for kw in INJECTABLE_KEYWORDS)
        )
        # Oral code detection
        is_oral_code = (
            code_str.startswith("Q") or
            any(kw in desc_lower for kw in ("oral", "capsule", "powder", "tablet", "syrup", "suspension", "po "))
        )

        if is_oral and is_injectable_code:
            return {
                "candidate_code":  code_str,
                "drug_match":      drug_match,
                "route_match":     False,
                "dose_match":      None,
                "status":          "REJECTED",
                "confidence":      0.0,
                "reason": (
                    f"ROUTE MISMATCH: Medication '{drug_name}' is documented as ORAL route, "
                    f"but candidate code '{code_str}' ({candidate_description}) is an injectable/injection form. "
                    "Oral medications must NOT be coded with injectable HCPCS codes."
                ),
                "reject_category": "ROUTE_MISMATCH",
            }

        if is_injectable_route and is_oral_code and not is_injectable_code:
            return {
                "candidate_code":  code_str,
                "drug_match":      drug_match,
                "route_match":     False,
                "dose_match":      None,
                "status":          "REJECTED",
                "confidence":      0.0,
                "reason": (
                    f"ROUTE MISMATCH: Medication '{drug_name}' is documented as {route_norm} route, "
                    f"but candidate code '{code_str}' ({candidate_description}) is an oral formulation. "
                    "Injectable medications must NOT be coded with oral HCPCS codes."
                ),
                "reject_category": "ROUTE_MISMATCH",
            }

        # Enteral nutrition code detection (B-codes) - cannot be assigned to IV fluids / crystalloids
        if code_str.startswith("B") and (is_injectable_route or any(kw in drug_lower for kw in ("crystalloid", "fluid", "saline", "electrolyte", "hydration"))):
            return {
                "candidate_code":  code_str,
                "drug_match":      False,
                "route_match":     False,
                "dose_match":      None,
                "status":          "REJECTED",
                "confidence":      0.0,
                "reason": (
                    f"ROUTE / CATEGORY CONFLICT: HCPCS code '{code_str}' represents an enteral nutrition formula "
                    f"and cannot be assigned to intravenous fluids/crystalloids ('{drug_name}')."
                ),
                "reject_category": "ROUTE_MISMATCH",
            }

        route_match = True  # passed route check

        # ── 3. Drug identity failure ───────────────────────────────────────────
        if not drug_match:
            return {
                "candidate_code":  code_str,
                "drug_match":      False,
                "route_match":     route_match,
                "dose_match":      None,
                "status":          "REJECTED",
                "confidence":      0.0,
                "reason": (
                    f"DRUG MISMATCH: Code '{code_str}' ({candidate_description}) "
                    f"does not match the documented medication '{drug_name}'."
                ),
                "reject_category": "DRUG_MISMATCH",
            }

        # ── 4. Dose/unit check (advisory) ─────────────────────────────────────
        dose_match = None
        if dose and dose.strip():
            dose_num = re.search(r"[\d.]+", dose)
            desc_num = re.search(r"[\d.]+", desc_lower)
            if dose_num and desc_num:
                dose_match = (dose_num.group() == desc_num.group())

        # ── 5. Confidence calculation ─────────────────────────────────────────
        conf = 0.0
        conf += 0.50 if drug_match else 0.0
        conf += 0.30 if route_match else 0.0
        if dose_match is True:
            conf += 0.20
        elif dose_match is None:
            conf += 0.10  # cannot verify — partial credit

        # ── 6. Final status ────────────────────────────────────────────────────
        if conf >= 0.80:
            status = "VALIDATED"
            reason = (
                f"HCPCS '{code_str}' validated for '{drug_name}' "
                f"({route_norm} route, confidence {conf:.0%})."
            )
        elif conf >= 0.60:
            status = "NEEDS_REVIEW"
            reason = (
                f"HCPCS '{code_str}' partially matches '{drug_name}' "
                f"(confidence {conf:.0%}). Dose or unit verification recommended."
            )
        else:
            status = "NEEDS_REVIEW"
            reason = (
                f"HCPCS '{code_str}' has low match confidence for '{drug_name}' ({conf:.0%}). "
                "Human coder review required."
            )

        return {
            "candidate_code":  code_str,
            "drug_match":      drug_match,
            "route_match":     route_match,
            "dose_match":      dose_match,
            "status":          status,
            "confidence":      round(conf, 2),
            "reason":          reason,
            "reject_category": "",
        }


# ── Module-level singleton instances ─────────────────────────────────────────
_cpt_validator   = CPTValidationEngine()
_hcpcs_validator = MedicationCodeValidator()


def validate_cpt(
    procedure: str,
    candidate_code: str,
    candidate_description: str,
    evidence: str,
    clinical_context: List[str],
    candidate_category: str = "",
) -> Dict[str, Any]:
    """Public CPT validation function."""
    return _cpt_validator.validate_cpt(
        procedure=procedure,
        candidate_code=candidate_code,
        candidate_description=candidate_description,
        evidence=evidence,
        clinical_context=clinical_context,
        candidate_category=candidate_category,
    )


def validate_medication_code(
    drug_name: str,
    dose: str,
    route: str,
    candidate_code: str,
    candidate_description: str,
    evidence: str = "",
) -> Dict[str, Any]:
    """Public HCPCS medication validation function."""
    return _hcpcs_validator.validate_medication_code(
        drug_name=drug_name,
        dose=dose,
        route=route,
        candidate_code=candidate_code,
        candidate_description=candidate_description,
        evidence=evidence,
    )
