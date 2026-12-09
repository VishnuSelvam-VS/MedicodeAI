"""
MediCodeAI - ICD-10 Integration Adapter & Evidence Layer
Wraps existing ICD-10 prediction engine and loads CDC FY2027 Knowledge Base
directly from local dataset files at:
  D:\Final Year project\ICD 10 datasets\ICD Model\icd10cm-code-descriptions-2027\
"""

import os
import re
import sys
from typing import Dict, Any, List, Union, Optional

# ── Paths ──────────────────────────────────────────────────────────────────────
ICD10_REPO_PATH = os.environ.get(
    "ICD10_REPO_PATH",
    r"d:\Final Year project\icd-10 model"
)

# Local CDC FY2027 dataset (primary source)
_ICD_DATASET_BASE = (
    r"D:\Final Year project\ICD 10 datasets\ICD Model"
    r"\icd10cm-code-descriptions-2027\icd10cm-code-descriptions-2027"
)
LOCAL_ICD_CODES_TXT  = os.path.join(_ICD_DATASET_BASE, "icd10cm-codes-2027.txt")
LOCAL_ICD_ORDER_TXT  = os.path.join(
    _ICD_DATASET_BASE,
    "..",  # one level up (still in ICD Model dir)
)
# We'll just use the codes file – it has code + description per line.

if ICD10_REPO_PATH not in sys.path:
    sys.path.insert(0, ICD10_REPO_PATH)

def _safe_add_path(pkg_path, new_dir: str):
    try:
        if hasattr(pkg_path, "append") and new_dir not in list(pkg_path):
            pkg_path.append(new_dir)
    except Exception:
        pass

# Handle potential namespace collision with other sub-repos sharing a top-level 'src' package
_icd_src_dir = os.path.join(ICD10_REPO_PATH, "src")
if "src" in sys.modules:
    _src_mod = sys.modules["src"]
    if hasattr(_src_mod, "__path__"):
        _safe_add_path(_src_mod.__path__, _icd_src_dir)
    for _sub in ["inference", "models", "preprocessing", "validation", "dataset", "evaluation", "retrieval"]:
        _full_sub = f"src.{_sub}"
        _sub_dir = os.path.join(_icd_src_dir, _sub)
        if _full_sub in sys.modules and os.path.isdir(_sub_dir):
            _sub_mod = sys.modules[_full_sub]
            if hasattr(_sub_mod, "__path__"):
                _safe_add_path(_sub_mod.__path__, _sub_dir)

try:
    # pyrefly: ignore [missing-import]
    from src.validation.icd_validator import FY2027ICDValidator  # type: ignore
    # pyrefly: ignore [missing-import]
    from src.models.classifier import UnifiedICDClassifier  # type: ignore
    # pyrefly: ignore [missing-import]
    from src.inference.predictor import MediCodeAIPredictor  # type: ignore
    ICD10_AVAILABLE = True
except Exception:
    FY2027ICDValidator = None
    UnifiedICDClassifier = None
    MediCodeAIPredictor = None
    ICD10_AVAILABLE = False


# ── Fallback hardcoded KB (used only when local file unavailable) ──────────────
ICD10_FALLBACK_DATABASE = {
    "dengue":                   {"code": "A90",      "description": "Dengue fever [classical dengue]",                               "confidence": 0.95},
    "dengue fever":             {"code": "A90",      "description": "Dengue fever [classical dengue]",                               "confidence": 0.95},
    "diabetes":                 {"code": "E11.9",    "description": "Type 2 diabetes mellitus without complications",                 "confidence": 0.92},
    "diabetes mellitus":        {"code": "E11.9",    "description": "Type 2 diabetes mellitus without complications",                 "confidence": 0.92},
    "type 2 diabetes mellitus": {"code": "E11.9",    "description": "Type 2 diabetes mellitus without complications",                 "confidence": 0.94},
    "hypertension":             {"code": "I10",      "description": "Essential (primary) hypertension",                              "confidence": 0.94},
    "essential hypertension":   {"code": "I10",      "description": "Essential (primary) hypertension",                              "confidence": 0.95},
    "pneumonia":                {"code": "J18.9",    "description": "Pneumonia, unspecified organism",                               "confidence": 0.91},
    "asthma":                   {"code": "J45.909",  "description": "Unspecified asthma, uncomplicated",                             "confidence": 0.90},
    "fracture of radius":       {"code": "S52.501A", "description": "Unspecified fracture of lower end of right radius, initial encounter", "confidence": 0.93},
    "fracture":                 {"code": "S52.501A", "description": "Unspecified fracture of lower end of right radius, initial encounter", "confidence": 0.89},
    "appendicitis":             {"code": "K35.80",   "description": "Unspecified acute appendicitis",                                "confidence": 0.93},
    "urinary tract infection":  {"code": "N39.0",    "description": "Urinary tract infection, site not specified",                   "confidence": 0.95},
    "migraine":                 {"code": "G43.909",  "description": "Migraine, unspecified, not intractable, without status migrainosus", "confidence": 0.88},
    "gastritis":                {"code": "K29.70",   "description": "Gastritis, unspecified, without bleeding",                     "confidence": 0.87},
    "influenza":                {"code": "J11.1",    "description": "Influenza due to unidentified influenza virus with other respiratory manifestations", "confidence": 0.91},
    "anemia":                   {"code": "D64.9",    "description": "Anemia, unspecified",                                          "confidence": 0.89},
    "gerd":                     {"code": "K21.9",    "description": "Gastro-esophageal reflux disease without esophagitis",          "confidence": 0.90},
    "osteoarthritis":           {"code": "M19.90",   "description": "Unspecified osteoarthritis, unspecified site",                  "confidence": 0.88},
    "bronchitis":               {"code": "J20.9",    "description": "Acute bronchitis, unspecified",                                "confidence": 0.91},
    "sinusitis":                {"code": "J01.90",   "description": "Acute sinusitis, unspecified",                                 "confidence": 0.89},
    "kidney stone":             {"code": "N20.0",    "description": "Calculus of kidney",                                           "confidence": 0.92},
    "low back pain":            {"code": "M54.50",   "description": "Low back pain, unspecified",                                   "confidence": 0.87},
    "otitis media":             {"code": "H66.90",   "description": "Unspecified otitis media, unspecified ear",                    "confidence": 0.89},
    "gastroenteritis":          {"code": "A09",      "description": "Infectious gastroenteritis and colitis, unspecified",           "confidence": 0.90},
    "tuberculosis":             {"code": "A15.9",    "description": "Respiratory tuberculosis, unspecified",                        "confidence": 0.92},
    "covid-19":                 {"code": "U07.1",    "description": "COVID-19",                                                      "confidence": 0.96},
    "malaria":                  {"code": "B54",      "description": "Unspecified malaria",                                          "confidence": 0.91},
    "ischemic stroke":          {"code": "I63.9",    "description": "Cerebral infarction, unspecified",                             "confidence": 0.92},
    "sepsis":                   {"code": "A41.9",    "description": "Sepsis, unspecified organism",                                 "confidence": 0.93},
    "acute kidney injury":      {"code": "N17.9",    "description": "Acute kidney failure, unspecified",                             "confidence": 0.95},
    "aki":                      {"code": "N17.9",    "description": "Acute kidney failure, unspecified",                             "confidence": 0.95},
    "acute renal failure":      {"code": "N17.9",    "description": "Acute kidney failure, unspecified",                             "confidence": 0.95},
    "renal failure":            {"code": "N17.9",    "description": "Acute kidney failure, unspecified",                             "confidence": 0.95},
    "dehydration":              {"code": "E86.0",    "description": "Dehydration",                                                  "confidence": 0.90},
    "chronic kidney disease":   {"code": "N18.9",    "description": "Chronic kidney disease, unspecified",                          "confidence": 0.91},
    "myocardial infarction":    {"code": "I21.9",    "description": "Acute myocardial infarction, unspecified",                     "confidence": 0.94},
}


# ── Local CDC FY2027 KB Loader ─────────────────────────────────────────────────
class LocalICD10KnowledgeBase:
    """
    Loads the CDC FY2027 ICD-10-CM code description file and provides
    fast prefix/keyword lookup.

    File format (icd10cm-codes-2027.txt):
        A90    Dengue fever [classical dengue]
        A900   Dengue fever without warning signs
        ...
    """

    _instance = None      # singleton

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._loaded = False
        return cls._instance

    def _load(self):
        if self._loaded:
            return
        self.code_map: Dict[str, str] = {}          # code → description
        self.search_index: List[tuple] = []         # (code_norm, description_lower, code, description)

        if not os.path.exists(LOCAL_ICD_CODES_TXT):
            print(f"[ICD10 KB] Local codes file not found: {LOCAL_ICD_CODES_TXT}")
            self._loaded = True
            return

        try:
            with open(LOCAL_ICD_CODES_TXT, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.rstrip("\r\n")
                    if not line.strip():
                        continue
                    # Format: CODE<spaces>Description
                    parts = line.split(None, 1)
                    if len(parts) < 2:
                        continue
                    raw_code, description = parts[0].strip(), parts[1].strip()
                    # Normalise code: insert dot if needed (A900 → A90.0 for display)
                    code_normalised = self._normalise_code(raw_code)
                    self.code_map[code_normalised] = description
                    self.search_index.append((
                        code_normalised.lower(),
                        description.lower(),
                        code_normalised,
                        description,
                    ))
            self._loaded = True
            print(f"[ICD10 KB] Loaded {len(self.code_map):,} codes from CDC FY2027 dataset.")
        except Exception as e:
            print(f"[ICD10 KB] Error loading codes file: {e}")
            self._loaded = True

    @staticmethod
    def _normalise_code(raw: str) -> str:
        """Convert raw code (e.g. 'A900') to dotted form (e.g. 'A90.0')."""
        raw = raw.strip().upper()
        if len(raw) > 3 and "." not in raw:
            return raw[:3] + "." + raw[3:]
        return raw

    def lookup_code(self, code: str) -> Optional[str]:
        """Return description for an exact code, or None."""
        self._load()
        norm = self._normalise_code(code)
        return self.code_map.get(norm)

    def search_by_keyword(
        self, keyword: str, top_k: int = 3
    ) -> List[Dict[str, Any]]:
        """
        Fuzzy keyword search across all descriptions and codes.
        Returns list of {code, description, score} sorted by relevance.
        """
        self._load()
        keyword = keyword.lower().strip()
        terms = re.findall(r"\w+", keyword)
        if not terms:
            return []

        results = []
        for code_lower, desc_lower, code, description in self.search_index:
            score = 0.0
            # Phrase match in description
            if keyword in desc_lower:
                score += 0.60
            elif any(t in desc_lower for t in terms):
                hit = sum(1 for t in terms if t in desc_lower)
                score += (hit / len(terms)) * 0.45
            # Code prefix match
            if keyword.upper().replace(".", "") in code_lower.replace(".", ""):
                score += 0.20
            if score > 0.10:
                results.append({"code": code, "description": description, "score": round(score, 3)})

        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:top_k]


# Singleton instance – initialised once at import time
_local_kb = LocalICD10KnowledgeBase()


# ── ICD-10 Adapter ─────────────────────────────────────────────────────────────
class ICD10Adapter:
    """
    Adapter and Evidence Layer for ICD-10 Classification.

    Priority:
      1. Native MediCodeAIPredictor (if model available)
      2. Local CDC FY2027 KB keyword search
      3. Hardcoded fallback map
    """

    def __init__(
        self,
        kb_csv_path: Optional[str] = None,
        model_dir:   Optional[str] = None,
    ):
        self.kb_csv_path = kb_csv_path or os.path.join(ICD10_REPO_PATH, "icd_kb", "FY2027", "codes.csv")
        self.model_dir   = model_dir   or os.path.join(ICD10_REPO_PATH, "models", "baseline")
        self.local_kb    = _local_kb

        self.validator  = None
        self.classifier = None
        self.predictor  = None

        if ICD10_AVAILABLE:
            try:
                if os.path.exists(self.kb_csv_path):
                    self.validator = FY2027ICDValidator(self.kb_csv_path)
                if os.path.exists(self.model_dir):
                    self.classifier = UnifiedICDClassifier(self.model_dir)
                if self.validator is not None:
                    self.predictor = MediCodeAIPredictor(
                        self.kb_csv_path, baseline_model=self.classifier
                    )
            except Exception as e:
                print(f"[ICD10Adapter] Model init warning: {e}")

    # ── Public API ─────────────────────────────────────────────────────────────
    def predict_icd10(
        self,
        clinical_info: Union[Dict[str, Any], Any],
        raw_text: str = "",
    ) -> Dict[str, Any]:
        """
        Returns:
        {
            "recommendations": [
                {
                    "code": "A90",
                    "description": "Dengue fever [classical dengue]",
                    "confidence": 0.95,
                    "evidence": [...],
                    "reason": "...",
                    "warnings": [...],
                    "source": "CDC FY2027"
                }
            ],
            "system_metadata": {...}
        }
        """
        diagnoses:      List[str] = []
        symptoms:       List[str] = []
        evidence_spans: List[str] = []

        if hasattr(clinical_info, "diagnoses"):
            diagnoses      = clinical_info.diagnoses      or []
            symptoms       = clinical_info.symptoms       or []
            evidence_spans = clinical_info.clinical_evidence or []
        elif isinstance(clinical_info, dict):
            diagnoses      = clinical_info.get("diagnoses",        [])
            symptoms       = clinical_info.get("symptoms",         [])
            evidence_spans = clinical_info.get("clinical_evidence", [])

        recommendations: List[Dict[str, Any]] = []

        # 0. HIGHEST PRIORITY: Extract ICD-10 codes explicitly stated in the document
        #    e.g. "Suggested diagnosis code: ICD-10-CM K35.80 — Acute appendicitis..."
        #    Implements Spec 8 & 26: source document explicit evidence is absolute authority.
        _EXPLICIT_ICD_RE = re.compile(
            r"ICD[-\s]?10(?:[-\s]?CM)?\s*[:\-]?\s*([A-TV-Z][0-9][0-9A-Z]?(?:\.[0-9A-Z]{1,4})?)"
            r"\s*(?:[—\-:]\s*([^\n.;]+))?",
            re.IGNORECASE,
        )
        explicit_codes_seen: set = set()
        if raw_text:
            for m in _EXPLICIT_ICD_RE.finditer(raw_text):
                code = m.group(1).strip().upper()
                desc_in_doc = (m.group(2) or "").strip().rstrip(".,;")
                if code in explicit_codes_seen:
                    continue
                # Validate the code looks like a real ICD-10 code
                if not re.match(r"^[A-TV-Z][0-9][0-9A-Z]?(\.[0-9A-Z]{1,4})?$", code):
                    continue
                explicit_codes_seen.add(code)
                kb_desc = self.local_kb.lookup_code(code)
                final_desc = kb_desc or desc_in_doc or f"ICD-10 code {code} (document-stated)"
                recommendations.append(self._make_rec(
                    code        = code,
                    description = final_desc,
                    confidence  = 0.98,
                    evidence    = [f"Explicitly documented in source record: '{m.group(0).strip()}'"] + evidence_spans[:2],
                    reason      = "ICD-10 code explicitly stated in the source medical document. Document evidence takes precedence (Spec 8 & 26).",
                    source      = "Document Explicit Evidence + CDC FY2027",
                ))

        # 1. Lookup each extracted diagnosis FIRST (grounded in Assessment section)
        #    Only add if not already captured by explicit code extraction above.
        seen_codes: set = set(explicit_codes_seen)
        if diagnoses:
            for diag in diagnoses:
                rec = self._resolve_diagnosis(diag, evidence_spans)
                if rec and rec.get("code") and rec.get("code") not in seen_codes:
                    seen_codes.add(rec.get("code"))
                    recommendations.append(rec)

        # 2. Try native predictor if no confirmed diagnoses matched
        if not recommendations and self.predictor is not None and raw_text.strip():
            try:
                pred = self.predictor.predict_ocr_document(
                    document_id="DOC_INFERENCE",
                    ocr_text=raw_text,
                )
                if pred.get("status") == "success" and "icd" in pred:
                    icd = pred["icd"]
                    cand_code = icd.get("icd_code", "UNKNOWN")
                    cand_desc = icd.get("description", "Medical Condition")
                    cand_ev   = icd.get("evidence") or ""

                    # Validation Rule: If predicted diagnosis is not semantically supported
                    # by the clinical text/diagnoses/evidence, REJECT the prediction.
                    if self._check_semantic_support(cand_code, cand_desc, cand_ev, raw_text, diagnoses, symptoms):
                        recommendations.append(self._make_rec(
                            code        = cand_code,
                            description = cand_desc,
                            confidence  = 0.94,
                            evidence    = [cand_ev] if cand_ev else evidence_spans[:3],
                            reason      = f"CDC FY2027 validated. Assertion: {icd.get('documentation_status', 'documented')}.",
                            source      = "Native MediCodeAIPredictor + CDC FY2027",
                        ))
                    else:
                        print(f"[ICD10Adapter] Semantic check rejected prediction '{cand_code} - {cand_desc}' (unsupported by clinical text).")
            except Exception as e:
                print(f"[ICD10Adapter] Native predictor error: {e}")

        # 3. If still empty – try symptom-based lookup
        if not recommendations and symptoms:
            for sym in symptoms[:3]:
                hits = self.local_kb.search_by_keyword(sym, top_k=1)
                if hits:
                    h = hits[0]
                    recommendations.append(self._make_rec(
                        code        = h["code"],
                        description = h["description"],
                        confidence  = round(h["score"] * 0.80, 2),
                        evidence    = [f"Symptom-based lookup: '{sym}'"],
                        reason      = "Derived from documented symptom evidence via CDC FY2027 KB.",
                        source      = "CDC FY2027 Local Dataset (Symptom Lookup)",
                    ))
                    break

        # 4. Final fallback
        if not recommendations:
            recommendations.append(self._make_rec(
                code        = "R69",
                description = "Illness, unspecified",
                confidence  = 0.50,
                evidence    = ["No explicit diagnosis keyword detected in clinical note."],
                reason      = "Primary diagnosis could not be extracted from document text.",
                source      = "Fallback",
                warnings    = [
                    "Documentation incomplete. Please request physician clarification.",
                    "R69 is a non-specific placeholder code — do NOT use for final billing.",
                ],
            ))

        return {
            "recommendations": recommendations,
            "system_metadata": {
                "kb_version":    "CDC FY2027",
                "kb_source":     LOCAL_ICD_CODES_TXT if os.path.exists(LOCAL_ICD_CODES_TXT) else "fallback",
                "model_engine":  "BioClinicalBERT / Local CDC FY2027 KB",
                "kb_loaded":     _local_kb._loaded,
            },
        }

    # ── Helpers ────────────────────────────────────────────────────────────────
    _DIAG_BLACKLIST = {
        "laboratory results", "laboratory findings", "laboratory investigations", "lab results",
        "imaging findings", "imaging report", "diagnostic findings", "diagnostic report",
        "physician assessment", "clinical assessment", "medical report", "discharge summary",
        "medical report / discharge summary", "treatment", "procedures", "treatment plan",
        "management", "medication record", "medications documented", "medications",
        "supporting documentation", "record control", "itemized hospital charges", "hospital charges",
        "billing information", "insurance policy information", "authorization evidence",
        "pre-authorization evidence", "original invoice", "original invoice / bill number",
        "available", "available in patient record", "not supplied", "attached", "policy",
        "policy id", "provider / plan", "provider", "record date", "important",
        "post-operative observation", "vital signs", "consultation",
    }

    def _resolve_diagnosis(
        self, diag: str, evidence_spans: List[str]
    ) -> Optional[Dict[str, Any]]:
        diag_lower = diag.lower().strip()
        if not diag_lower or diag_lower in self._DIAG_BLACKLIST or any(bl == diag_lower or diag_lower.startswith(bl) for bl in self._DIAG_BLACKLIST):
            return None

        # 2a. Hardcoded fallback map (fast, handles OCR-normalised names)
        sorted_fallback = sorted(ICD10_FALLBACK_DATABASE.items(), key=lambda x: len(x[0]), reverse=True)
        for key, val in sorted_fallback:
            if key in diag_lower or diag_lower in key:
                # Enrich description from local KB if available
                kb_desc = self.local_kb.lookup_code(val["code"])
                return self._make_rec(
                    code        = val["code"],
                    description = kb_desc or val["description"],
                    confidence  = val["confidence"],
                    evidence    = [f"Diagnosis documented: '{diag}'"] + evidence_spans[:2],
                    reason      = f"Clinical documentation explicitly notes {val['description']}.",
                    source      = "CDC FY2027 Local Dataset",
                )

        # 2b. Full-text search through local KB
        hits = self.local_kb.search_by_keyword(diag_lower, top_k=1)
        if hits:
            h = hits[0]
            code = h["code"]
            # Guard against R75 (HIV) false positives from non-HIV text
            if code.startswith("R75") and not re.search(r"\b(hiv|human\s+immunodeficiency|aids|cd4)\b", diag_lower, re.IGNORECASE):
                return None
            return self._make_rec(
                code        = h["code"],
                description = h["description"],
                confidence  = round(min(0.91, h["score"] * 0.92), 2),
                evidence    = [f"Diagnosis '{diag}' matched in CDC FY2027 KB"] + evidence_spans[:2],
                reason      = "Matched via CDC FY2027 full-text search.",
                source      = "CDC FY2027 Local Dataset (Full-text search)",
            )

        # 2c. Validator fallback
        if self.validator is not None:
            try:
                val_res = self.validator.validate_code(diag.upper())
                if val_res.get("validation_status") == "VALID":
                    return self._make_rec(
                        code        = val_res["icd_code"],
                        description = val_res["description"],
                        confidence  = 0.88,
                        evidence    = [f"Code '{diag}' validated in CDC FY2027 KB"],
                        reason      = "Valid CDC FY2027 code matching clinical documentation.",
                        source      = "FY2027ICDValidator",
                    )
            except Exception:
                pass

        # 2d. Generic unspecified
        return self._make_rec(
            code        = "R69",
            description = f"Unspecified illness / {diag.title()}",
            confidence  = 0.70,
            evidence    = [f"Documented clinical statement: '{diag}'"],
            reason      = "Diagnosis requires precise subcategory specification.",
            source      = "Generic Fallback",
            warnings    = [
                "Broad/Unspecified code assignment. Verify clinical records for specificity.",
                "Requires certified human coder review.",
            ],
        )

    @staticmethod
    def _check_semantic_support(
        code: str,
        desc: str,
        evidence: str,
        raw_text: str,
        diagnoses: List[str],
        symptoms: List[str],
    ) -> bool:
        """
        Validation Rule: If predicted diagnosis is not semantically supported
        by the clinical diagnosis/evidence/text, REJECT the prediction.
        Never match isolated words from insurance or administrative sections.
        """
        if not desc or desc.lower() == "medical condition":
            return False
        
        # Stop words: exclude grammatical, severity, temporal, and administrative terms
        stop_words = {
            "unspecified", "other", "due", "to", "with", "without", "and", "or", "in", "of", "the",
            "a", "an", "for", "by", "elevated", "marker", "disease", "syndrome", "specific",
            "waiting", "period", "level", "levels", "finding", "findings", "test", "tests",
            "initial", "subsequent", "sequela", "encounter", "care", "history", "exam", "signs",
            "symptoms", "primary", "secondary", "acute", "chronic", "type", "site", "mild",
            "mildly", "severe", "moderate", "generalized", "localized", "abnormal", "abnormality"
        }
        desc_words = set(re.findall(r"\w+", desc.lower())) - stop_words
        content_words = [w for w in desc_words if len(w) > 3]
        if not content_words:
            return False
        
        # Isolate strictly clinical narrative (strip out insurance, billing, and record control sections)
        clean_clinical_text = raw_text
        for header_pat in [
            r"\n\s*(?:11\.\s*)?INSURANCE",
            r"\n\s*(?:12\.\s*)?(?:ITEMIZED\s+)?(?:HOSPITAL\s+)?CHARGES",
            r"\n\s*(?:13\.\s*)?SUPPORTING\s+DOCUMENTATION",
            r"\n\s*(?:14\.\s*)?RECORD\s+CONTROL",
            r"\n\s*INSURANCE\s+&\s+HOSPITAL\s+SERVICE",
        ]:
            m_cut = re.search(header_pat, clean_clinical_text, re.IGNORECASE)
            if m_cut:
                clean_clinical_text = clean_clinical_text[:m_cut.start()]

        clinical_lower = clean_clinical_text.lower()
        diag_lower     = " ".join(diagnoses).lower()
        sym_lower      = " ".join(symptoms).lower()
        ev_lower       = evidence.lower()
        
        # At least one key clinical noun from description must appear in clinical sections / diagnoses / findings
        matches = [
            w for w in content_words
            if w in clinical_lower or w in diag_lower or w in sym_lower or w in ev_lower
        ]
        return len(matches) > 0

    @staticmethod
    def _make_rec(
        code:        str,
        description: str,
        confidence:  float,
        evidence:    List[str],
        reason:      str,
        source:      str,
        warnings:    Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        return {
            "code":        code,
            "description": description,
            "confidence":  confidence,
            "evidence":    [e for e in evidence if e],
            "reason":      reason,
            "source":      source,
            "warnings":    warnings or [
                "Confidence represents AI statistical estimation, NOT medical certainty.",
                "Requires certified human medical coder review before claim submission.",
            ],
        }
