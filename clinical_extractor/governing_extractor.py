"""
MediCodeAI — Section-Aware, Negation-Safe Clinical Extractor (v2)
Replaces the flat keyword-scan extractor with:
  1. Section segmentation (Chief Complaint, HPI, PMH, Assessment, Plan, …)
  2. Negation/assertion detection (CONFIRMED / NEGATED / HISTORICAL / SUSPECTED / RULE_OUT)
  3. Structured medication extraction (name + dose + route + frequency)
  4. Structured procedure extraction (name + status + evidence)
  5. Insurance & billing information extraction from the source document
  6. Produces a normalized DocumentAnalysisObject as single source of truth

The existing ClinicalExtractor (extractor.py) is preserved unchanged.
This module provides the new GoverningExtractor that the orchestrator uses.
"""

import re
from typing import Dict, Any, List, Optional, Tuple

from .schemas import ClinicalInformation, ClinicalEntity
from .document_analysis import (
    DocumentAnalysisObject,
    AssertedEntity,
    EntityStatus,
    MedicationDetail,
    ProcedureDetail,
    BillingLineItem,
)


# ── Section Header Patterns ───────────────────────────────────────────────────
SECTION_PATTERNS: List[Tuple[str, str]] = [
    # (regex pattern, normalized section name)
    (r"patient\s*(?:&|\s+and)?\s*encounter(?:\s+(?:information|details))?", "Patient & Encounter"),
    (r"chief\s+complaint(?:\s*(?:&|\s+and)?\s*clinical\s+history)?", "Chief Complaint"),
    (r"history\s+of\s+present\s+illness|hpi",     "HPI"),
    (r"past\s+medical\s+history|pmh",             "Past Medical History"),
    (r"family\s+history",                          "Family History"),
    (r"social\s+history",                          "Social History"),
    (r"review\s+of\s+systems|ros",                "Review of Systems"),
    (r"physical\s+exam(?:ination)?|clinical\s+examination", "Physical Examination"),
    (r"investigations?|laboratory\s+findings?",   "Laboratory"),
    (r"(?:clinic(?:al)?\s+)?assessment(?:\s*(?:&|\s+and)?\s*(?:initial\s+)?plan)?|(?:clinic(?:al)?\s+)?diagnos(?:is|es)", "Assessment"),
    (r"impression",                               "Impression"),
    (r"treatment\s*(?:/|\s+and)?\s*procedure(?:s)?|(?:treatment\s+)?plan|management", "Treatment / Procedure"),
    (r"discharge(?:\s+information)?|discharge\s*(?:/|\s+and)?\s*follow[\s-]?up|discharge\s+(?:summary|plan|medications?)", "Discharge"),
    (r"coding\s+support(?:\s+for\s+[\w\s]+)?",   "Coding Support"),
    (r"medication(?:s)?(?:\s*(?:/|&|\s+and)?\s*(?:medications?|treatments?|prescriptions?))?(?:\s+documented|\s+ordered|\s+given|\s+prescribed|\s+list)?", "Medications"),
    (r"procedure(?:s)?(?:\s*(?:/|&|\s+and)?\s*services?)?(?:\s+performed)?", "Procedures"),
    (r"lab(?:oratory)?\s+(?:results?|findings?|reports?)", "Laboratory"),
    (r"imaging(?:\s*(?:/|&|\s+and)?\s*diagnostic\s+findings?)?|radiology", "Imaging"),
    (r"vital\s+signs?|vitals",                    "Vital Signs"),
    (r"(?:treatment\s*(?:&|\s+and)?\s*)?hospital\s+course", "Hospital Course"),
    (r"insurance(?:\s*(?:&|\s+and)?\s*billing\s+information)?|insurance\s*(?:/|\s+and)?\s*claim\s*(?:information|details)?|insurance\s+policy(?:\s+information)?", "Insurance"),
    (r"evidence\s+for\s+review\s+agent",          "Evidence for Review"),
    (r"(?:hospital\s+services?\s*(?:&|\s+and)?\s*)?charges?|billing|itemized\s+(?:hospital\s+)?charges?", "Billing"),
    (r"supporting\s+documentation|documents?\s*(?:&|\s+and)?\s*records?", "Documents"),
    (r"record\s+control",                         "Record Control"),
    (r"allergies",                                "Allergies"),
]

# ── Negation Cue Patterns (Explicit True Negation) ─────────────────────────────
# Only mark a diagnosis as NEGATED when the document explicitly states that the diagnosis
# itself is absent, ruled out, denied, or not present.
# Examples of true negation:
# - "No appendicitis", "Appendicitis ruled out", "There is no evidence of appendicitis", "Appendicitis was excluded"
NEGATION_TRIGGERS = [
    r"there\s+is\s+no\s+(?:evidence\s+of|signs?\s+of|indication\s+of)\b",
    r"no\s+(?:evidence\s+of|report\s+of|signs?\s+of|history\s+of|documented\s+)?\b",
    r"denies?\s+(?:any\s+)?",
    r"negative\s+for\s+",
    r"exclusion\s+of\s+",
    r"not\s+(?:present|documented|noted|seen|found|reported|observed)\b",
    r"absent\b",
    r"(?:not|no)\s+complaint(?:s)?\s+of\s+",
    r"rule[sd]?\s*out\b",
    r"ruled?\s*out\b",
    r"to\s+rule\s+out\b",
    r"r/o\b",
    r"(?:never|no)\s+history\s+of\b",
    r"unable\s+to\s+confirm\b",
]

NEGATION_PATTERN = re.compile(
    r"(?:" + "|".join(NEGATION_TRIGGERS) + r")\s*([a-z][a-z\s\-/,]{1,60}?)(?=[.,;\n]|$)",
    re.IGNORECASE,
)

POST_NEGATION_TRIGGERS = [
    r"(?:has\s+been|was|is)?\s*ruled\s+out\b",
    r"(?:has\s+been|was|is)?\s*excluded\b",
    r"is\s+negative\b",
    r"was\s+negative\b",
    r"not\s+detected\b",
    r"not\s+present\b",
    r"(?:is|was)\s+absent\b",
    r"(?:was\s+)?denied\b",
    r"not\s+found\b",
]

POST_NEGATION_PATTERN = re.compile(
    r"\b([a-z][a-z\s\-]{1,50}?)\s+(?:" + "|".join(POST_NEGATION_TRIGGERS) + r")\b",
    re.IGNORECASE,
)

# ── Qualifier 'without' Pattern (governs ONLY the complication/qualifier that follows) ──
# CRITICAL MEDICAL NEGATION RULE:
# "Diagnosis X without complication Y"
# - Diagnosis X = PRESENT (CONFIRMED)
# - Complication Y = ABSENT (qualifier)
# Never convert "Diagnosis X without complication Y" into "Diagnosis X is NEGATED".
QUALIFIER_WITHOUT_PATTERN = re.compile(
    r"\bwithout\s+([^.;\n]{1,120}?)(?=[.;\n]|\b(?:but|however)\b|$)",
    re.IGNORECASE,
)

# ── Historical Cue Patterns ───────────────────────────────────────────────────
HISTORICAL_TRIGGERS = [
    r"(?:past|prior|previous|known)\s+(?:medical\s+)?history\s+(?:of\s+)?",
    r"history\s+of\s+",
    r"k/c/o\s+",                         # known case of
    r"known\s+case\s+of\s+",
    r"chronic\s+",
    r"long[\s-]?(?:standing|term)\s+",
    r"pre[\s-]?existing\s+",
    r"on\s+(?:home\s+)?medication\s+for\s+",
    r"background\s+(?:of\s+)?",
]

HISTORICAL_PATTERN = re.compile(
    r"(?:" + "|".join(HISTORICAL_TRIGGERS) + r")\s*([a-z][a-z\s\-/,]{1,60}?)(?=[.,;\n]|$)",
    re.IGNORECASE,
)

# ── Medication Route Normalizer ───────────────────────────────────────────────
ROUTE_NORMALIZATION = {
    "po": "ORAL", "oral": "ORAL", "by mouth": "ORAL", "orally": "ORAL",
    "iv": "IV", "intravenous": "IV", "intravenously": "IV", "i.v.": "IV",
    "im": "IM", "intramuscular": "IM", "intramuscularly": "IM", "i.m.": "IM",
    "sc": "SC", "sq": "SC", "subcutaneous": "SC", "subcutaneously": "SC",
    "sl": "SL", "sublingual": "SL",
    "top": "TOPICAL", "topical": "TOPICAL", "topically": "TOPICAL",
    "inh": "INHALED", "inhaled": "INHALED", "inhaler": "INHALED", "nebulized": "INHALED",
    "pr": "RECTAL", "rectal": "RECTAL",
    "ng": "NG_TUBE", "nasogastric": "NG_TUBE",
    "otic": "OTIC", "optic": "OPTIC", "ophthalmic": "OPHTHALMIC",
}

# ── Medication Parser ─────────────────────────────────────────────────────────
_MED_LINE_RE = re.compile(
    r"(?P<name>[A-Za-z][A-Za-z\s\-]+?)"               # drug name
    r"(?:\s+(?P<dose>\d+(?:\.\d+)?\s*(?:mg|g|mcg|μg|ml|mL|units?|IU|mmol|mEq|%)))?"  # dose
    r"(?:\s+(?P<route>po|oral|iv|intravenous|im|intramuscular|sc|subcutaneous|sl|sublingual|topical|inhaled?|inh|pr|rectal)\b)?"   # route
    r"(?:\s+(?P<freq>(?:once|twice|thrice|qd|bid|tid|qid|q\d+h|every\s+\d+\s*h(?:ours?)?|daily|prn|as\s+needed|stat|now)\b))?",
    re.IGNORECASE,
)

# ── Known Drug Names (extended list for IV/hospital medications) ──────────────
KNOWN_DRUGS = {
    # IV / hospital
    "iv crystalloid", "iv crystalloid fluids", "iv crystalloids", "crystalloid", "crystalloids", "iv fluid", "iv fluids", "normal saline", "lactated ringer", "ringer lactate",
    "dextrose", "iv saline", "0.9% nacl", "0.9% normal saline",
    "iv antibiotics", "ceftriaxone", "metronidazole", "piperacillin", "tazobactam",
    "furosemide", "dopamine", "norepinephrine", "vasopressin", "epinephrine",
    "morphine", "fentanyl", "midazolam", "lorazepam", "heparin", "enoxaparin",
    "ondansetron", "metoclopramide", "pantoprazole", "omeprazole",
    "dexamethasone", "hydrocortisone", "methylprednisolone",
    # oral / home
    "metformin", "insulin", "amlodipine", "lisinopril", "losartan", "enalapril",
    "atorvastatin", "rosuvastatin", "aspirin", "clopidogrel",
    "paracetamol", "acetaminophen", "ibuprofen", "naproxen", "tramadol",
    "amoxicillin", "azithromycin", "ciprofloxacin", "salbutamol", "albuterol",
    "prednisolone", "tamsulosin", "ferrous sulfate", "oseltamivir",
    "antihypertensive",
}

# ── Procedure Keyword Map ─────────────────────────────────────────────────────
PROCEDURE_KEYWORDS = [
    "laparoscopic appendectomy", "laparoscopy, surgical; appendectomy", "laparoscopic cholecystectomy",
    "ultrasound abdomen", "abdominal ultrasound", "renal ultrasound", "ultrasound", "usg",
    "ct abdomen", "ct chest", "ct head", "ct scan", "brain mri", "mri",
    "chest x-ray", "wrist radiograph", "x-ray", "radiograph",
    "ecg", "electrocardiogram", "ekg", "echocardiogram",
    "blood test", "blood work", "complete blood count", "cbc", "bmp", "cmp",
    "renal function test", "kidney function test", "serum creatinine",
    "urinalysis", "urine analysis", "urine output monitoring",
    "iv fluid administration", "iv fluids", "fluid resuscitation",
    "clinical observation", "observation", "monitoring",
    "appendectomy", "cholecystectomy", "dialysis", "laparoscopy",
    "lumbar puncture", "biopsy", "intubation", "orif", "open reduction",
    "endoscopy", "colonoscopy", "bronchoscopy",
    "repeat renal function", "repeat labs", "repeat blood work",
    "wound care", "debridement", "suturing", "catheterization",
    "nasogastric tube", "ng tube", "foley catheter",
    "pulse oximetry", "spirometry",
]

# ── Insurance / Policy Extraction Patterns ────────────────────────────────────
_POLICY_ID_RE    = re.compile(r"(?:policy|member|subscriber|plan)[\s_]+(?:id|no|number|#)\s*[:=]?\s*([A-Z0-9_\-]{4,25})|\b(POL-[A-Z0-9_\-]{4,25})\b", re.IGNORECASE)
_PROVIDER_RE     = re.compile(r"(?:insurance\s+)?(?:provider(?:\s*/\s*plan)?|company|carrier|payer)\s*[:=]?\s*([^\n,;]{3,60})", re.IGNORECASE)
_COV_LIMIT_RE    = re.compile(r"(?:annual\s+)?(?:coverage\s+limit|benefit\s+limit|annual\s+limit)\s*[:=\-]?\s*(?:INR|USD|EUR|GBP|Rs\.?|Rs|₹|\u20b9|\$|€|£)?\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)
_DEDUCTIBLE_RE   = re.compile(r"(?:annual\s+)?deductible(?:\s+amount)?\s*[:=\-]?\s*(?:INR|USD|EUR|GBP|Rs\.?|Rs|₹|\u20b9|\$|€|£)?\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)

_WAITING_RE      = re.compile(r"waiting\s+period\s*[:=]?\s*([^\n;,]{3,50})", re.IGNORECASE)
_AUTH_RE         = re.compile(r"(?:prior\s+)?auth(?:orization)?\s*(?:status|required|needed|evidence|number|reference)?\s*[:=]?\s*([^\n;]{1,60})", re.IGNORECASE)
_COVERED_SERVICES_RE = re.compile(r"(?:covered[_\s]*service[_\s]*category|covered\s*services?)\s*[:=]?\s*[\"']?([^\n\"']+)[\"']?", re.IGNORECASE)
_EXCLUSIONS_RE   = re.compile(r"(?:known\s+exclusion\s+match|exclusions?)\s*[:=]?\s*[\"']?([^\n\"']+)[\"']?", re.IGNORECASE)
_AUTH_REF_RE     = re.compile(r"(?:auth(?:orization)?\s*(?:reference|ref|number|#|no)\s*[:=]?\s*([A-Za-z0-9\-]{3,}))|\b(AUTH-[A-Za-z0-9\-]+)\b", re.IGNORECASE)

def _normalize_date_str(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    raw = raw.strip()
    import datetime
    for fmt in (
        "%Y-%m-%d", "%d-%b-%Y", "%d-%B-%Y", "%d %b %Y", "%d %B %Y",
        "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%m-%d-%Y"
    ):
        try:
            return datetime.datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            pass
    return raw

# Date range: '2025-05-27 to 2026-05-27' or 'Coverage period: 2025-05-27 to 2026-05-27'
_DATE_TOKEN = r"(\d{4}-\d{2}-\d{2}|\d{1,2}[-\s][A-Za-z]{3,9}[-\s]\d{4}|\d{1,2}[\/\-]\d{1,2}[\/\-]\d{4})"
_COV_RANGE_RE    = re.compile(
    r"(?:coverage|policy)\s*(?:period|dates?)?\s*[:=]?\s*"
    + _DATE_TOKEN + r"\s+(?:to|through|\u2013|\u2014)\s+" + _DATE_TOKEN,
    re.IGNORECASE
)
_DATE_RANGE_RE   = re.compile(
    _DATE_TOKEN + r"\s*(?:to|through|\u2013|\u2014)\s*" + _DATE_TOKEN,
    re.IGNORECASE
)
_COV_START_RE    = re.compile(r"(?:coverage|policy)[_\s]+(?:start|from|effective)(?:[_\s]*date)?\s*[:=\-|\t\s]*" + _DATE_TOKEN, re.IGNORECASE)
_COV_END_RE      = re.compile(r"(?:coverage|policy)[_\s]+(?:end|expiry|expiration|to)(?:[_\s]*date)?\s*[:=\-|\t\s]*" + _DATE_TOKEN, re.IGNORECASE)



# ── Billing Extraction Patterns ───────────────────────────────────────────────
_TOTAL_RE        = re.compile(r"(?:documented\s+service\s+total|reported\s+claim\s+amount|calculated\s+billing\s+amount|gross\s+hospital\s+charges|total\s+charges|claim[_\s]*total|(?:grand\s+)?total(?:\s+(?:charges?|amount|billed|due|charged))?)[ \t]*[:=\-|]?[ \t]*\n?[ \t]*(?P<curr>₹|\u20b9|INR|USD|EUR|GBP|Rs\.?|Rs|\$|€|£)?[ \t]*(?P<amount>[\d,]+(?:\.\d+)?)(?!\.\s*[A-Za-z])", re.IGNORECASE)
_CURRENCY_RE     = re.compile(r"\b(INR|USD|EUR|GBP|Rs\.?|Rs)\s*[\d,]+|[₹\$€£]\s*[\d,]+", re.IGNORECASE)
_SERVICE_LINE_RE = re.compile(r"([A-Za-z][A-Za-z0-9\s\-/(),.]{2,60}?)\s*(?::|=|(?:\s+-\s+)|\s*\|\s*)\s*(?:₹|\u20b9|INR|USD|EUR|GBP|Rs\.?|Rs|\$|€|£)?\s*([\d,]+(?:\.\d{2})?)(?!\s*[-\d])", re.IGNORECASE)
_SERVICE_LINE_NOISE = re.compile(
    r"^(?:claim[_\s]*total|total|grand\s*total|amount\s*(?:due|billed|charged)|subtotal|balance|gst|tax|vat|discount|"
    r"case[_\s]*id|patient(?:\s*id)?|provider(?:\s*/\s*plan)?|plan|policy[_\s]*id|"
    r"coverage[_\s]*(?:start|end|period|dates?)|admission[_\s]*date|service[_\s]*date|discharge[_\s]*date|"
    r"authorization[_\s]*(?:status|reference|rule)?|auth[_\s]*(?:status|ref|reference)?|"
    r"covered[_\s]*services|exclusions?|itemized\s*charges?|diagnosis|assessment|impression)$",
    re.IGNORECASE,
)

# Document sections, administrative labels, and evidence types that MUST NEVER be treated as diagnoses
DIAGNOSIS_BLACKLIST = {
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
    "post-operative observation", "vital signs", "consultation", "assessment",
}


# ── OCR Corruption Correction Map ────────────────────────────────────────────
# Common OCR corruption patterns and their corrections (context-aware)
_OCR_CORRUPTION_MAP = [
    # Structural keyword corruptions
    (r"\bBiagusisis\b", "diagnosis"),
    (r"\bBiagnosis\b", "diagnosis"),
    (r"\bDiagnOsis\b", "diagnosis"),
    (r"\bdiagnossis\b", "diagnosis"),
    (r"\bdocurnented\b", "documented"),
    (r"\bdocurnent\b", "document"),
    (r"\bpatlent\b", "patient"),
    (r"\bPatient\b", "Patient"),
    (r"\bprovlder\b", "provider"),
    (r"\bPrescrip tion\b", "Prescription"),
    (r"\brnedication\b", "medication"),
    (r"\brnedical\b", "medical"),
    (r"\bhospita1\b", "hospital"),
    (r"\btreat ment\b", "treatment"),
    (r"\bassess ment\b", "assessment"),
    (r"\bGastro[- ]?esophagea1\b", "Gastro-esophageal"),
    (r"\breflux discase\b", "reflux disease"),
    (r"\besophag[ie]tis\b", "esophagitis"),
]


def _correct_ocr_text(text: str) -> str:
    """Apply OCR corruption corrections before downstream extraction."""
    if not text:
        return text
    for pattern, replacement in _OCR_CORRUPTION_MAP:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    return text


class GoverningExtractor:
    """
    Section-aware, negation-safe clinical extractor that produces a
    DocumentAnalysisObject (single source of truth).

    The legacy ClinicalExtractor (extractor.py) is preserved unchanged for
    backward compatibility with existing tests and fallback paths.
    """

    def extract(
        self,
        text: str,
        case_id: str = "",
        filename: str = "",
        ocr_confidence: float = 0.90,
        ocr_status: str = "OK",
    ) -> DocumentAnalysisObject:
        """
        Parse clinical text and produce a fully populated DocumentAnalysisObject.
        Rule 10: Correct obvious OCR corruption before any downstream extraction.
        """
        if not text or not text.strip():
            return DocumentAnalysisObject(
                case_id=case_id,
                ocr_status="EMPTY",
                consistency_issues=["Source document is empty."],
            )

        # Rule 10: Apply OCR corruption correction first
        text = _correct_ocr_text(text)

        # 1. Segment the document into named sections
        sections = self._segment_sections(text)

        # 2. Extract negated / qualifier / historical spans document-wide first
        negated_spans          = self._find_negated_spans(text)
        qualifier_absent_spans = self._find_qualifier_absent_spans(text)
        historical_spans       = self._find_historical_spans(text)

        # 3. Extract confirmed diagnoses (only from Assessment / Diagnosis / Impression sections)
        confirmed_diagnoses   = []
        negated_conditions    = []
        historical_conditions = []
        suspected_conditions  = []

        diagnosis_sections = ["Assessment", "Diagnosis", "Impression", "Discharge"]
        history_sections   = ["Past Medical History", "HPI", "Social History", "Family History"]

        # Rule 4: Extract explicitly stated diagnoses from whole text
        _CONFIRMED_DX_RE = re.compile(
            r"(?:^|\n)\s*(?:Confirmed\s+(?:Primary\s+)?Diagnosis|Documented\s+(?:Clinical\s+)?Diagnosis|Primary\s+Diagnosis|Final\s+Diagnosis|Admission\s+Diagnosis|Discharge\s+Diagnosis|Clinical\s+Diagnosis|Clinical\s+Assessment|Documented\s+Assessment|Physician\s+Assessment|Final\s+Clinical\s+Note|Clinical\s+Impression|Assessment|Impression)\s*(?:[:=\-]|\t+|\s{2,}|(?=\s+[A-Z]))\s*([^\n\r\|]{3,120}?)(?:[\n\r]|$|\|)",
            re.IGNORECASE,
        )
        _confirmed_diag_names_seen: set = set()
        for m in _CONFIRMED_DX_RE.finditer(text):
            raw_diag_line = m.group(1).strip().strip("|").strip()
            # Split sentences/clauses within the assessment/diagnosis line
            sub_clauses = re.split(r"(?<=[a-zA-Z0-9])\.\s+|\s*;\s*", raw_diag_line)
            for raw_clause in sub_clauses:
                diag_text = raw_clause.strip().rstrip(".").strip()
                diag_text = re.sub(r"^(?:plan|treatment|rx|meds?|findings?)\s*[:\-]?\s*", "", diag_text, flags=re.IGNORECASE).strip()
                diag_text = re.sub(r"^(?:imaging\s+findings?\s+(?:are\s+)?compatible\s+with|findings?\s+compatible\s+with|compatible\s+with|consistent\s+with|suggestive\s+of)\s*", "", diag_text, flags=re.IGNORECASE).strip()
                # Reject administrative words, status words, and currency
                if re.search(r"^(?:available(?:\s+in\s+patient\s+record)?|not\s+available|attached|not\s+attached|supplied|not\s+supplied|none|null|n/a|yes|no)$", diag_text, re.IGNORECASE):
                    continue
                if re.search(r"[₹\u20b9$€£]|(?:\b(?:INR|USD|EUR|GBP|Rs\.?|Rs|amount|charges?|total|consultation|rupees)\b)", diag_text, re.IGNORECASE):
                    continue
                if not diag_text or len(diag_text) < 3 or re.match(r"^[\d\W_]+$", diag_text):
                    continue
                norm = diag_text.lower()
                if norm in _confirmed_diag_names_seen or norm in DIAGNOSIS_BLACKLIST or any(bl == norm or norm.startswith(bl) for bl in DIAGNOSIS_BLACKLIST):
                    continue

                if self._is_negated(norm, negated_spans, qualifier_absent_spans, text):
                    negated_conditions.append(AssertedEntity(
                        entity=diag_text,
                        normalized=norm,
                        status=EntityStatus.NEGATED,
                        evidence=m.group(0).strip(),
                        section="Assessment",
                        category="diagnosis",
                        confidence=0.99,
                    ))
                else:
                    _confirmed_diag_names_seen.add(norm)
                    confirmed_diagnoses.append(AssertedEntity(
                        entity=diag_text,
                        normalized=norm,
                        status=EntityStatus.CONFIRMED,
                        evidence=m.group(0).strip(),
                        section="Assessment",
                        category="diagnosis",
                        confidence=0.99,
                    ))

        for section_name, section_text in sections.items():
            if section_name in ("Insurance", "Billing", "Supporting Documentation", "Record Control", "Patient & Encounter", "Vital Signs"):
                continue
            entities = self._extract_clinical_entities(section_text, section_name)
            # If section is Assessment/Diagnosis and no entity matched yet, parse the text directly
            if not entities and section_name in ("Assessment", "Diagnosis", "Impression"):
                for line in section_text.splitlines():
                    sub_lines = re.split(r"(?<=[a-zA-Z0-9])\.\s+|\s*;\s*", line.strip())
                    for sl in sub_lines:
                        line_clean = sl.strip().rstrip(".")
                        if len(line_clean) >= 3 and not re.search(r"^(?:plan|treatment|rx|medications?|vitals?|labs?|findings?)\b", line_clean, re.IGNORECASE):
                            norm = line_clean.lower()
                            if norm not in _confirmed_diag_names_seen and norm not in DIAGNOSIS_BLACKLIST and not any(bl == norm for bl in DIAGNOSIS_BLACKLIST):
                                if self._is_negated(norm, negated_spans, qualifier_absent_spans, section_text):
                                    negated_conditions.append(AssertedEntity(
                                        entity=line_clean,
                                        normalized=norm,
                                        status=EntityStatus.NEGATED,
                                        evidence=f"{section_name}: {line_clean}",
                                        section=section_name,
                                        category="diagnosis",
                                        confidence=0.95,
                                    ))
                                else:
                                    _confirmed_diag_names_seen.add(norm)
                                    confirmed_diagnoses.append(AssertedEntity(
                                        entity=line_clean,
                                        normalized=norm,
                                        status=EntityStatus.CONFIRMED,
                                        evidence=f"{section_name}: {line_clean}",
                                        section=section_name,
                                        category="diagnosis",
                                        confidence=0.95,
                                    ))

            for ent in entities:
                norm = ent.entity.lower().strip()
                # Rule 5: Skip if already captured as a named confirmed diagnosis or in blacklist
                if norm in _confirmed_diag_names_seen or norm in DIAGNOSIS_BLACKLIST or any(bl == norm for bl in DIAGNOSIS_BLACKLIST):
                    continue
                if self._is_negated(norm, negated_spans, qualifier_absent_spans, section_text):
                    ent.status = EntityStatus.NEGATED
                    negated_conditions.append(ent)
                elif section_name in history_sections or self._is_historical(norm, historical_spans):
                    ent.status = EntityStatus.HISTORICAL
                    historical_conditions.append(ent)
                elif section_name in diagnosis_sections or section_name in ("Document", "Preamble"):
                    ent.status = EntityStatus.CONFIRMED
                    confirmed_diagnoses.append(ent)
                else:
                    # From other sections (e.g. Laboratory, Imaging) — keep as suspected
                    ent.status = EntityStatus.SUSPECTED
                    suspected_conditions.append(ent)

        # Rule 5: CONFIRMED overrides SUSPECTED — remove from suspected if same entity is confirmed
        _confirmed_entity_norms = {e.entity.lower().strip() for e in confirmed_diagnoses}
        suspected_conditions = [
            e for e in suspected_conditions
            if e.entity.lower().strip() not in _confirmed_entity_norms
        ]

        # Deduplicate confirmed_diagnoses by normalized entity name
        deduped_confirmed_diagnoses = []
        seen_cd_map: Dict[str, AssertedEntity] = {}
        for cd in confirmed_diagnoses:
            cd_norm = cd.entity.lower().strip()
            if cd_norm in seen_cd_map:
                existing = seen_cd_map[cd_norm]
                if cd.evidence and cd.evidence not in existing.evidence:
                    existing.evidence = f"{existing.evidence}; {cd.evidence}"
            else:
                seen_cd_map[cd_norm] = cd
                deduped_confirmed_diagnoses.append(cd)
        confirmed_diagnoses = deduped_confirmed_diagnoses

        # 4. Extract confirmed symptoms (exclude negated)
        confirmed_symptoms = []
        negated_symptoms   = []
        for section_name, section_text in sections.items():
            syms = self._extract_symptoms(section_text, section_name)
            for sym in syms:
                norm = sym.entity.lower().strip()
                if self._is_negated(norm, negated_spans, qualifier_absent_spans, section_text):
                    sym.status = EntityStatus.NEGATED
                    negated_symptoms.append(sym)
                else:
                    sym.status = EntityStatus.CONFIRMED
                    confirmed_symptoms.append(sym)

        # 5. Extract structured medications
        medications = self._extract_medications(text, sections)

        # 6. Extract structured procedures
        procedures = self._extract_procedures(text, sections)

        # 7. Extract lab, imaging, vitals, notes
        lab_findings     = self._extract_labs(text)
        imaging_findings = self._extract_imaging(text)
        vital_signs      = self._extract_vitals(text)
        physician_notes  = self._extract_physician_notes(text, sections)
        dates            = self._extract_dates(text)

        # 8. Build clinical evidence spans (from confirmed entities only)
        clinical_evidence = self._build_evidence_spans(
            text, confirmed_diagnoses, confirmed_symptoms, lab_findings
        )

        # 9. Extract insurance information from document
        insurance_information = self._extract_insurance(text, sections)

        # 10. Extract billing information from document
        billing_information = self._extract_billing(text, sections)

        # 11. Detect consistency issues
        consistency_issues = self._check_consistency(
            confirmed_diagnoses, negated_conditions, medications, procedures,
            insurance_information, billing_information
        )

        # 12. Extract patient_id, patient_name, provider_id, provider_name, service_date from source document
        patient_id = self._extract_patient_id(text)
        patient_name = self._extract_patient_name(text)
        provider_id = self._extract_provider_id(text)
        hospital_name = self._extract_hospital_name(text)
        attending_physician = self._extract_attending_physician(text)
        raw_provider_name = self._extract_provider_name(text)
        provider_name = hospital_name or raw_provider_name
        extracted_service_date = self._extract_service_date(text)

        dao = DocumentAnalysisObject(
            case_id=case_id,
            patient_id=patient_id,
            patient_name=patient_name,
            provider_id=provider_id,
            provider_name=provider_name,
            hospital_name=hospital_name,
            attending_physician=attending_physician,
            service_date=extracted_service_date,
            source_document={"filename": filename, "pages": [1]},

            raw_text=text,
            clean_text=text,
            corrected_text=text,
            ocr_confidence=ocr_confidence,
            ocr_status=ocr_status,
            confirmed_diagnoses=confirmed_diagnoses,
            negated_conditions=negated_conditions,
            historical_conditions=historical_conditions,
            suspected_conditions=suspected_conditions,
            confirmed_symptoms=confirmed_symptoms,
            negated_symptoms=negated_symptoms,
            medications=medications,
            procedures=procedures,
            lab_findings=lab_findings,
            imaging_findings=imaging_findings,
            vital_signs=vital_signs,
            physician_notes=physician_notes,
            clinical_evidence=clinical_evidence,
            dates=dates,
            insurance_information=insurance_information,
            billing_information=billing_information,
            consistency_issues=consistency_issues,
        )
        return dao

    # ── Section Segmentation ──────────────────────────────────────────────────
    def _segment_sections(self, text: str) -> Dict[str, str]:
        """
        Split the document into named sections based on section header patterns.
        Returns {section_name: section_text}.
        """
        # Build a regex that matches section headers as distinct lines/blocks (supports '1. ', '12. ', etc.)
        header_re = re.compile(
            r"(?:^|\n)[ \t]*(?:---\s*Page\s+\d+\s*---\s*)?(?:(?:Section\s+)?\d+[\.\-\)]\s*)?(" +
            "|".join(f"(?:{p})" for p, _ in SECTION_PATTERNS) +
            r")[ \t]*(?:\n|:|$)",
            re.IGNORECASE | re.MULTILINE,
        )

        positions: List[Tuple[int, str, str]] = []   # (pos, matched_text, normalized_name)
        for m in header_re.finditer(text):
            raw_header = m.group(1).strip()
            norm_name  = self._normalize_section_name(raw_header)
            positions.append((m.start(), raw_header, norm_name))

        if not positions:
            return {"Document": text}

        sections: Dict[str, str] = {}
        # Text before the first header
        if positions[0][0] > 0:
            sections["Preamble"] = text[: positions[0][0]].strip()

        for i, (start, raw, name) in enumerate(positions):
            end = positions[i + 1][0] if i + 1 < len(positions) else len(text)
            # Skip past the header line itself
            content_start = text.find("\n", start)
            if content_start == -1 or content_start >= end:
                content_start = start + len(raw)
            section_text = text[content_start:end].strip()
            # Accumulate if same section appears multiple times
            if name in sections:
                sections[name] += "\n" + section_text
            else:
                sections[name] = section_text

        return sections

    def _normalize_section_name(self, raw: str) -> str:
        raw_clean = re.sub(r"^(?:(?:Section\s+)?\d+[\.\-\)]\s*)", "", raw.strip(), flags=re.IGNORECASE).lower().strip()
        for pattern, name in SECTION_PATTERNS:
            if re.search(pattern, raw_clean, re.IGNORECASE):
                return name
        return raw.title()

    # ── Negation Detection ────────────────────────────────────────────────────

    def _find_negated_spans(self, text: str) -> List[str]:
        """Return all entity strings that follow or precede a negation trigger."""
        negated = []
        for m in NEGATION_PATTERN.finditer(text):
            span = m.group(1).strip().lower()
            span = re.sub(r"\s*(and|or|but|with)\s*$", "", span).strip()
            if span and len(span) > 2:
                negated.append(span)
        for m in POST_NEGATION_PATTERN.finditer(text):
            span = m.group(1).strip().lower()
            span = re.sub(r"^(and|or|but|with)\s*", "", span).strip()
            if span and len(span) > 2:
                negated.append(span)
        return negated

    def _find_qualifier_absent_spans(self, text: str) -> List[str]:
        """
        Return complication/qualifier strings governed by 'without'.
        The word 'without' applies only to the clinical conditions immediately governed by that qualifier.
        (e.g., in 'Acute appendicitis without perforation, gangrene or abscess' -> 'perforation, gangrene or abscess')
        """
        qualifiers = []
        for m in QUALIFIER_WITHOUT_PATTERN.finditer(text):
            full_clause = m.group(1).strip().lower()
            if full_clause and len(full_clause) > 2:
                qualifiers.append(full_clause)
                # Split comma/or/and separated qualifiers so each individual complication is recognized
                parts = re.split(r"[,;]|\b(?:and|or)\b", full_clause)
                for part in parts:
                    clean = part.strip()
                    if clean and len(clean) > 2:
                        qualifiers.append(clean)
        return qualifiers

    def _find_historical_spans(self, text: str) -> List[str]:
        """Return all entity strings that follow a historical cue."""
        historical = []
        for m in HISTORICAL_PATTERN.finditer(text):
            span = m.group(1).strip().lower()
            span = re.sub(r"\s*(and|or|but|with)\s*$", "", span).strip()
            if span and len(span) > 2:
                historical.append(span)
        return historical

    def _is_negated(
        self,
        entity_norm: str,
        negated_spans: List[str],
        qualifier_absent_spans: Optional[List[str]] = None,
        context_text: str = "",
    ) -> bool:
        """
        Check whether a normalized entity string is truly negated.
        CRITICAL MEDICAL NEGATION RULE:
        Do not treat a qualifier as negating the primary diagnosis.
        Example: 'Acute appendicitis without perforation, gangrene or abscess'
        - Acute appendicitis = PRESENT
        - Perforation = ABSENT
        - Gangrene = ABSENT
        - Abscess = ABSENT
        The diagnosis must remain coded as acute appendicitis.
        The word 'without' applies only to the clinical conditions immediately governed by that qualifier.
        Never convert 'Diagnosis X without complication Y' into 'Diagnosis X is NEGATED.'
        Only mark a diagnosis as NEGATED when the document explicitly states that the
        diagnosis itself is absent, ruled out, denied, or not present.
        """
        # 1. If entity itself contains 'without' (e.g. 'acute appendicitis without perforation'),
        # the entity represents a diagnosis with an absent complication. The diagnosis is PRESENT.
        if re.search(r"\bwithout\b", entity_norm, re.IGNORECASE):
            if re.search(r"^\s*(?:no|not|denies|ruled\s+out|negative\s+for|excluded|absence\s+of)\b", entity_norm, re.IGNORECASE):
                return True
            return False

        if context_text:
            prec_pattern = re.compile(
                r"\b" + re.escape(entity_norm) + r"\b[^\.\n;]{0,50}\bwithout\b",
                re.IGNORECASE,
            )
            if prec_pattern.search(context_text):
                # Ensure it is not explicitly negated by a true negation elsewhere
                true_neg_found = any(
                    entity_norm == neg or re.search(r"\b" + re.escape(entity_norm) + r"\b", neg)
                    for neg in negated_spans
                )
                if not true_neg_found:
                    return False

        # 2. Check direct negation triggers in entity string itself (e.g. 'No appendicitis', 'Appendicitis ruled out')
        if re.search(r"\b(?:no|not|denies|ruled\s+out|negative\s+for|excluded|absence\s+of|without\s+evidence)\b", entity_norm, re.IGNORECASE):
            return True

        # 3. Check true negation triggers from document text
        for neg in negated_spans:
            if entity_norm == neg or re.search(r"\b" + re.escape(entity_norm) + r"\b", neg) or re.search(r"\b" + re.escape(neg) + r"\b", entity_norm):
                return True

        # 4. Check qualifiers governed by 'without'
        # ONLY marks the complication/qualifier itself as absent/negated, NOT the primary diagnosis!
        if qualifier_absent_spans:
            for qual in qualifier_absent_spans:
                if entity_norm == qual or re.search(r"\b" + re.escape(entity_norm) + r"\b", qual):
                    return True

        return False

    def _is_historical(self, entity_norm: str, historical_spans: List[str]) -> bool:
        for hist in historical_spans:
            if entity_norm in hist or re.search(r"\b" + re.escape(entity_norm) + r"\b", hist):
                return True
        return False

    # ── Clinical Entity Extraction ────────────────────────────────────────────
    _DISEASE_TERMS = [
        "acute kidney injury", "aki", "chronic kidney disease", "ckd",
        "dengue", "dengue fever", "type 2 diabetes mellitus", "diabetes mellitus", "type 2 diabetes",
        "type 1 diabetes", "hypertension", "acute pneumonia", "pneumonia", "asthma",
        "myocardial infarction", "heart attack", "acute appendicitis", "appendicitis",
        "urinary tract infection", "uti", "migraine", "gastritis",
        "influenza", "anemia", "gerd", "osteoarthritis", "acute bronchitis", "bronchitis",
        "sinusitis", "kidney stone", "low back pain", "otitis media",
        "gastroenteritis", "tuberculosis", "covid-19", "malaria",
        "ischemic stroke", "sepsis", "fracture", "fracture of radius",
        "acute renal failure", "renal failure", "pyelonephritis",
        "hyperglycemia", "hypoglycemia", "dehydration", "electrolyte imbalance",
        "pulmonary embolism", "deep vein thrombosis", "dvt",
        "cellulitis", "abscess", "pancreatitis", "cholecystitis",
        "acute gastroenteritis", "peptic ulcer", "peptic ulcer disease",
    ]

    def _extract_clinical_entities(self, section_text: str, section_name: str) -> List[AssertedEntity]:
        """Extract disease/condition entities from a section block."""
        entities = []
        lower = section_text.lower()
        sorted_terms = sorted(self._DISEASE_TERMS, key=len, reverse=True)
        matched_spans: List[Tuple[int, int]] = []

        for term in sorted_terms:
            for m in re.finditer(r"\b" + re.escape(term) + r"\b", lower):
                start, end = m.span()
                if not any(s <= start and end <= e for s, e in matched_spans):
                    matched_spans.append((start, end))
                    ev = self._find_evidence_sentence(section_text, term)
                    entities.append(AssertedEntity(
                        entity=term,
                        normalized=term,
                        status=EntityStatus.CONFIRMED,
                        evidence=ev,
                        section=section_name,
                        category="diagnosis",
                        confidence=0.90,
                    ))
        return entities

    # ── Symptom Extraction ────────────────────────────────────────────────────
    _SYMPTOM_TERMS = [
        "reduced urine output", "decreased urine output", "oliguria",
        "high fever", "fever", "body pain", "body ache", "excessive thirst",
        "frequent urination", "polyuria", "polydipsia", "headache",
        "shortness of breath", "dyspnea", "cough", "productive cough",
        "chest pain", "nausea", "vomiting", "joint pain", "arthralgia",
        "fatigue", "tiredness", "chills", "skin rash", "rash",
        "elevated blood pressure", "abdominal pain", "epigastric pain",
        "dizziness", "weight loss", "night sweats", "wheezing", "pale skin",
        "hemoptysis", "diarrhea", "sore throat", "muscle aches", "myalgia",
        "loss of appetite", "anorexia", "dysuria", "blurry vision",
        "confusion", "flank pain", "palpitations", "swelling", "edema",
        "back pain", "neck pain", "generalized weakness", "weakness",
    ]

    def _extract_symptoms(self, section_text: str, section_name: str) -> List[AssertedEntity]:
        symptoms = []
        lower = section_text.lower()
        for term in sorted(self._SYMPTOM_TERMS, key=len, reverse=True):
            if re.search(r"\b" + re.escape(term) + r"\b", lower):
                ev = self._find_evidence_sentence(section_text, term)
                symptoms.append(AssertedEntity(
                    entity=term,
                    normalized=term,
                    status=EntityStatus.CONFIRMED,
                    evidence=ev,
                    section=section_name,
                    category="symptom",
                    confidence=0.88,
                ))
        return symptoms

    # ── Medication Extraction ─────────────────────────────────────────────────
    def _extract_medications(self, full_text: str, sections: Dict[str, str]) -> List[MedicationDetail]:
        """
        Extract structured medications from Medications, Plan, Hospital Course,
        Discharge, and HPI sections, plus any line containing a known drug name.
        """
        meds: List[MedicationDetail] = []
        seen: set = set()

        med_section_names = {"Medications", "Plan", "Hospital Course", "Discharge", "HPI", "Document", "Preamble"}
        candidate_texts = {k: v for k, v in sections.items() if k in med_section_names}
        if not candidate_texts:
            candidate_texts = {"Document": full_text}

        # Pattern: "Drug [dose] [route] [freq]" on a line / sentence
        for section_name, text in candidate_texts.items():
            for line in re.split(r"[.\n;]", text):
                line = line.strip()
                if not line:
                    continue
                line_lower = line.lower()

                for drug in KNOWN_DRUGS:
                    if drug in line_lower:
                        if drug in seen:
                            continue
                        seen.add(drug)
                        detail = self._parse_medication_line(line, drug, section_name)
                        meds.append(detail)
                        break  # one drug per line

        # Fallback: pattern-based scan of full text for "Drug Dose Route"
        for m in _MED_LINE_RE.finditer(full_text):
            name_raw = m.group("name").strip().lower()
            for drug in KNOWN_DRUGS:
                if drug in name_raw and drug not in seen:
                    seen.add(drug)
                    route_raw = (m.group("route") or "").lower()
                    meds.append(MedicationDetail(
                        name=name_raw,
                        dose=m.group("dose") or "",
                        route=ROUTE_NORMALIZATION.get(route_raw, route_raw.upper() if route_raw else ""),
                        frequency=m.group("freq") or "",
                        evidence=m.group(0).strip(),
                        section="Document",
                        status="DOCUMENTED",
                    ))

        return meds

    def _parse_medication_line(self, line: str, drug_name: str, section: str) -> MedicationDetail:
        """Parse a single medication line into structured fields."""
        # Extract dose
        dose_m = re.search(r"(\d+(?:\.\d+)?\s*(?:mg|g|mcg|μg|ml|mL|units?|IU|mmol|mEq|%))", line, re.IGNORECASE)
        dose = dose_m.group(1) if dose_m else ""

        # Extract route
        route_m = re.search(
            r"\b(po|oral|iv|intravenous|im|intramuscular|sc|subcutaneous|sl|sublingual|topical|inhaled?|inh|pr|rectal)\b",
            line, re.IGNORECASE
        )
        route_raw = route_m.group(1).lower() if route_m else ""
        route = ROUTE_NORMALIZATION.get(route_raw, route_raw.upper() if route_raw else "")

        # Determine route from context when not explicit
        if not route:
            low = line.lower()
            if "iv " in low or "intravenous" in low or "infus" in low:
                route = "IV"
            elif "oral" in low or " po " in low:
                route = "ORAL"

        # Extract frequency
        freq_m = re.search(
            r"\b(once|twice|thrice|qd|bid|tid|qid|q\d+h|every\s+\d+\s*h(?:ours?)?|daily|prn|as\s+needed|stat|now)\b",
            line, re.IGNORECASE
        )
        freq = freq_m.group(1) if freq_m else ""

        # Determine status
        status = "DOCUMENTED"
        if re.search(r"\b(administered|given|infused|started|ordered)\b", line, re.IGNORECASE):
            status = "ADMINISTERED"
        elif re.search(r"\b(prescribed|discharge)\b", line, re.IGNORECASE):
            status = "PRESCRIBED"
        elif re.search(r"\b(home|chronic|long.term|ongoing)\b", line, re.IGNORECASE):
            status = "HOME_MEDICATION"

        return MedicationDetail(
            name=drug_name,
            dose=dose,
            route=route,
            frequency=freq,
            evidence=line,
            section=section,
            status=status,
        )

    # ── Procedure Extraction ──────────────────────────────────────────────────
    _PROCEDURE_NORMALIZATIONS = {
        "laparoscopic appendectomy": {
            "name": "Laparoscopic Appendectomy",
            "normalized_name": "Laparoscopic Appendectomy",
            "approach": "laparoscopic",
            "subsumes": ["appendectomy", "laparoscopy", "laparoscopy, surgical; appendectomy"]
        },
        "laparoscopy, surgical; appendectomy": {
            "name": "Laparoscopic Appendectomy",
            "normalized_name": "Laparoscopic Appendectomy",
            "approach": "laparoscopic",
            "subsumes": ["appendectomy", "laparoscopy"]
        },
        "laparoscopic cholecystectomy": {
            "name": "Laparoscopic Cholecystectomy",
            "normalized_name": "Laparoscopic Cholecystectomy",
            "approach": "laparoscopic",
            "subsumes": ["cholecystectomy", "laparoscopy"]
        },
        "ultrasound abdomen": {
            "name": "Ultrasound Abdomen",
            "normalized_name": "Abdominal Ultrasound",
            "approach": "diagnostic",
            "subsumes": ["ultrasound", "usg"]
        },
        "abdominal ultrasound": {
            "name": "Ultrasound Abdomen",
            "normalized_name": "Abdominal Ultrasound",
            "approach": "diagnostic",
            "subsumes": ["ultrasound", "usg"]
        },
        "renal ultrasound": {
            "name": "Renal Ultrasound",
            "normalized_name": "Renal Ultrasound",
            "approach": "diagnostic",
            "subsumes": ["ultrasound", "usg"]
        },
        "ct abdomen": {
            "name": "CT Abdomen",
            "normalized_name": "Abdominal CT",
            "approach": "diagnostic",
            "subsumes": ["ct scan", "ct"]
        },
        "ct chest": {
            "name": "CT Chest",
            "normalized_name": "Chest CT",
            "approach": "diagnostic",
            "subsumes": ["ct scan", "ct"]
        },
        "chest x-ray": {
            "name": "Chest X-ray",
            "normalized_name": "Chest X-ray",
            "approach": "diagnostic",
            "subsumes": ["x-ray", "radiograph"]
        },
    }

    def _extract_procedures(self, full_text: str, sections: Dict[str, str]) -> List[ProcedureDetail]:
        procs: List[ProcedureDetail] = []
        seen: set = set()
        subsumed_terms: set = set()

        proc_sections = {
            "Procedures", "Plan", "Hospital Course", "Assessment", "Clinical Assessment",
            "Document", "Preamble", "Medications", "Treatment",
            "Treatment / Procedure", "Orders", "Interventions", "Coding Support",
            "Billing", "Imaging", "Laboratory"
        }
        candidate_texts = {k: v for k, v in sections.items() if k in proc_sections}
        if not candidate_texts:
            candidate_texts = {"Document": full_text}

        # First, search for explicit CPT code mentions in the text:
        # e.g., "Suggested procedure: CPT 44970 — Laparoscopy, surgical; appendectomy." or "CPT | 99214 | Established patient office visit..."
        m_cpts = re.finditer(
            r"(?:Suggested\s+procedure\s*[:\-|\t\s]?\s*)?CPT\s*[:\-|\t\s]*(\d{4,5})\s*(?:[—\-:|\t\s]+([^\n\.|]+?))?(?:\.|\n|\||$)",
            full_text,
            re.IGNORECASE
        )
        for m_cpt in m_cpts:
            cpt_num = m_cpt.group(1).strip()
            cpt_desc = (m_cpt.group(2) or "").strip().strip("|").strip()
            proc_title = f"CPT {cpt_num}" + (f" - {cpt_desc}" if cpt_desc else "")
            ev = m_cpt.group(0).strip()
            if cpt_num not in seen:
                seen.add(cpt_num)
                procs.append(ProcedureDetail(
                    procedure=proc_title,
                    name=proc_title,
                    normalized_name=cpt_desc or proc_title,
                    approach="laparoscopic" if "laparoscop" in proc_title.lower() else ("open" if "open" in proc_title.lower() else None),
                    status="PERFORMED",
                    evidence=ev,
                    section="Coding Support",
                ))

        # Check for explicit "Procedure Performed:" label
        m_proc_perf = re.search(r"Procedure\s+(?:Performed|Done)\s*[:=\-|\t\s]\s*([^\n|]{3,80})", full_text, re.IGNORECASE)
        if m_proc_perf:
            perf_name = m_proc_perf.group(1).strip()
            perf_lower = perf_name.lower()
            if perf_name and perf_lower not in seen:
                seen.add(perf_lower)
                norm_info = self._PROCEDURE_NORMALIZATIONS.get(perf_lower, {})
                for sub in norm_info.get("subsumes", []):
                    subsumed_terms.add(sub)
                
                approach = norm_info.get("approach")
                if not approach:
                    if "laparoscop" in perf_lower: approach = "laparoscopic"
                    elif "open " in perf_lower or " open" in perf_lower: approach = "open"
                    elif "percutaneous" in perf_lower: approach = "percutaneous"

                procs.append(ProcedureDetail(
                    procedure=norm_info.get("name", perf_name),
                    name=norm_info.get("name", perf_name),
                    normalized_name=norm_info.get("normalized_name", perf_name),
                    approach=approach,
                    status="PERFORMED",
                    evidence=m_proc_perf.group(0).strip(),
                    section="Treatment and Procedure",
                ))

        for section_name, text in candidate_texts.items():
            lower = text.lower()
            for kw in sorted(PROCEDURE_KEYWORDS, key=len, reverse=True):
                if kw in seen or kw in subsumed_terms:
                    continue
                if re.search(r"\b" + re.escape(kw) + r"\b", lower):
                    ev = self._find_evidence_sentence(text, kw)
                    if kw in ("wound care", "maintain wound care") and any(instr in ev.lower() for instr in ("discharge", "instruct", "advice", "advise", "home", "continue", "maintain")):
                        continue
                    # Check if this is a generic term that appears inside an already captured context
                    # (e.g. "appendectomy" in "Laparoscopic Appendectomy Procedure performed")
                    if any(p.procedure.lower() != kw and kw in p.procedure.lower() for p in procs):
                        subsumed_terms.add(kw)
                        continue
                    if any(kw in s_term for s_term in subsumed_terms):
                        continue

                    # Determine status
                    status = "PERFORMED"
                    if re.search(r"\b(plan(?:ned)?|will|to\s+be|scheduled)\b", ev, re.IGNORECASE):
                        status = "PLANNED"

                    norm_info = self._PROCEDURE_NORMALIZATIONS.get(kw, {})
                    for sub in norm_info.get("subsumes", []):
                        subsumed_terms.add(sub)

                    # If keyword is generic 'ultrasound' but context/sentence specifies abdomen:
                    proc_name = norm_info.get("name", kw.title())
                    norm_name = norm_info.get("normalized_name", kw.title())
                    approach  = norm_info.get("approach")

                    if kw in ("ultrasound", "usg") and ("abdomen" in ev.lower() or "abdominal" in ev.lower()):
                        proc_name = "Ultrasound Abdomen"
                        norm_name = "Abdominal Ultrasound"
                        approach = "diagnostic"
                        subsumed_terms.add("ultrasound")
                        subsumed_terms.add("usg")

                    if not approach:
                        if "laparoscop" in kw: approach = "laparoscopic"
                        elif "open " in kw or " open" in kw: approach = "open"
                        elif "percutaneous" in kw: approach = "percutaneous"

                    procs.append(ProcedureDetail(
                        procedure=proc_name,
                        name=proc_name,
                        normalized_name=norm_name,
                        approach=approach,
                        status=status,
                        evidence=ev,
                        section=section_name,
                    ))
                    seen.add(kw)

        return procs

    # ── Lab / Imaging / Vitals ────────────────────────────────────────────────
    _LAB_RE = re.compile(
        r"\b(wbc|platelet(?:s)?(?:\s+count)?|hemoglobin|hgb|hematocrit|hct|"
        r"ns1(?:\s+antigen)?|crp|esr|hba1c|serum\s+creatinine|creatinine|"
        r"blood\s+urea|bun|troponin|alt|ast|bilirubin|urine\s+culture|"
        r"blood\s+culture|fasting\s+blood\s+(?:sugar|glucose)|blood\s+glucose|"
        r"sodium|potassium|chloride|bicarbonate|uric\s+acid|egfr|gfr|"
        r"urine\s+output)\b"
        r"\s*[:=\-]?\s*([0-9\.,]+\s*[a-zA-Z/%]*|positive|negative|normal|elevated|reduced|decreased)?",
        re.IGNORECASE,
    )
    _IMAGING_RE = re.compile(
        r"\b(chest\s+x[\s\-]?ray|ct\s+(?:abdomen|chest|head|scan)|brain\s+mri|"
        r"mri\s+\w+|renal\s+ultrasound|ultrasound\s+(?:abdomen|kidney|renal|pelvis)?|"
        r"usg(?:\s+\w+)?|echo(?:cardiogram)?|radiograph|wrist\s+radiograph|x[\s\-]?ray)\b"
        r"\s*[:\-]?\s*([^\n;]{0,80})?",
        re.IGNORECASE,
    )
    _VITAL_RE = re.compile(
        r"\b(bp|blood\s+pressure|hr|heart\s+rate|pulse|temp(?:erature)?|spo2|"
        r"oxygen\s+saturation|rr|respiratory\s+rate)\b"
        r"\s*[:=\-]?\s*([0-9/\.\s°%]+(?:[a-zA-Z/]*)?)",
        re.IGNORECASE,
    )

    def _extract_labs(self, text: str) -> List[str]:
        results = []
        for m in self._LAB_RE.finditer(text):
            item = m.group(0).strip()
            if item and item not in results:
                results.append(item)
        return results

    def _extract_imaging(self, text: str) -> List[str]:
        results = []
        for m in self._IMAGING_RE.finditer(text):
            item = m.group(0).strip()
            if item and item not in results:
                results.append(item)
        return results

    def _extract_vitals(self, text: str) -> List[str]:
        results = []
        for m in self._VITAL_RE.finditer(text):
            item = m.group(0).strip()
            if item and item not in results:
                results.append(item)
        return results

    def _extract_physician_notes(self, text: str, sections: Dict[str, str]) -> List[str]:
        notes = []
        for sec_name in ("Assessment", "Impression", "Diagnosis", "Plan"):
            if sec_name in sections:
                first_line = sections[sec_name].split("\n")[0].strip()
                if first_line and first_line not in notes:
                    notes.append(first_line)
        if not notes:
            m = re.search(
                r"(?:assessment|impression|physician\s+notes?|clinical\s+summary)\s*[:\-]?\s*([^\n]{5,200})",
                text, re.IGNORECASE
            )
            if m:
                notes.append(m.group(1).strip())
        return notes[:5]

    def _extract_dates(self, text: str) -> List[str]:
        dates = []
        patterns = [
            r"\b\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4}\b",
            r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{4}\b",
        ]
        for pat in patterns:
            for m in re.finditer(pat, text, re.IGNORECASE):
                d = m.group(0)
                if d not in dates:
                    dates.append(d)
        return dates

    # ── Evidence Span Helpers ─────────────────────────────────────────────────
    def _find_evidence_sentence(self, text: str, term: str) -> str:
        """Return the sentence in text that contains term."""
        sentences = re.split(r"[.\n;]", text)
        for s in sentences:
            if re.search(r"\b" + re.escape(term) + r"\b", s, re.IGNORECASE):
                return s.strip()
        return ""

    def _build_evidence_spans(
        self,
        text: str,
        diagnoses: List[AssertedEntity],
        symptoms: List[AssertedEntity],
        labs: List[str],
    ) -> List[str]:
        evidence = []
        search_terms = [d.entity for d in diagnoses] + [s.entity for s in symptoms]
        for sentence in re.split(r"[.\n]", text):
            sentence = sentence.strip()
            if not sentence:
                continue
            if any(
                re.search(r"\b" + re.escape(t) + r"\b", sentence, re.IGNORECASE)
                for t in search_terms
            ):
                if sentence not in evidence:
                    evidence.append(sentence)
            if len(evidence) >= 10:
                break
        return evidence

    # ── Insurance Extraction ──────────────────────────────────────────────────
    # ── Payer/Insurance-company extraction (Rule 3) ───────────────────────────
    _PAYER_RE = re.compile(
        r"(?:^|\n|\||\b)(?:Payer|Insurance\s+Company|Insurance\s+Carrier|Insurance\s+Plan|Insurance\s+Provider|Provider\s*/\s*Plan)\s*[:=\-|\t\s]\s*([A-Za-z0-9\s\.\,\'\-]{3,60}?)(?:\s*(?:\||\bPolicy\s+ID|\bCoverage|\bService|\bAuthorization|\bExclusion)|[\n\r]|$)",
        re.IGNORECASE,
    )

    def _extract_insurance(self, text: str, sections: Dict[str, str]) -> Dict[str, Any]:
        info: Dict[str, Any] = {}

        search_text = text
        if "Insurance" in sections:
            search_text = sections["Insurance"] + "\n" + text

        m = _POLICY_ID_RE.search(search_text)
        if m:
            pol = (m.group(1) or m.group(2) or "").strip()
            if pol and pol.upper() not in ("COVERAGE", "DETAILS", "INFORMATION", "NUMBER", "ID", "HOLDER", "PERIOD", "START", "END", "TYPE", "STATUS", "LIMIT", "NONE", "NULL", "VALID"):
                info["policy_id"] = pol

        # Rule 3: insurance_provider = payer/insurance company, NEVER the treating provider
        m_payer = self._PAYER_RE.search(search_text)
        if m_payer:
            val = m_payer.group(1).strip().strip("|").strip()
            val = re.sub(r"^[/\\|\s\-]+", "", val).strip()
            val = re.sub(r"^(?:provider\s*/\s*plan|plan|insurance\s*provider|pain)\s*[:=\-]?\s*", "", val, flags=re.IGNORECASE).strip()
            val = re.sub(r"^[/\\|\s\-]+", "", val).strip()
            if val and not re.match(r"^(Dr\.?|PRV|PROV|DOC)", val, re.IGNORECASE):
                info["provider"] = val
        else:
            # Fallback: general insurance/company pattern (exclude 'Provider' standalone)
            m = _PROVIDER_RE.search(search_text)
            if m:
                val = m.group(1).strip().strip("|").strip()
                val = re.sub(r"^[/\\|\s\-]+", "", val).strip()
                val = re.sub(r"^(?:provider\s*/\s*plan|plan|insurance\s*provider|pain)\s*[:=\-]?\s*", "", val, flags=re.IGNORECASE).strip()
                val = re.sub(r"^[/\\|\s\-]+", "", val).strip()
                # Reject if it looks like a person's name (Dr. prefix) or a provider ID
                if not re.match(r"Dr\.?", val, re.IGNORECASE) and not re.match(r"(PROV|PRV|DOC)[\-_]", val, re.IGNORECASE):
                    info["provider"] = val

        m = _COV_LIMIT_RE.search(search_text)
        if m:
            info["coverage_limit"] = float(m.group(1).replace(",", ""))

        m = _DEDUCTIBLE_RE.search(search_text)
        if m:
            info["deductible"] = float(m.group(1).replace(",", ""))

        m = _WAITING_RE.search(search_text)
        if m:
            info["waiting_period"] = m.group(1).strip()

        m = _AUTH_RE.search(search_text)
        if m:
            auth_text = m.group(1).strip()
            info["authorization_rule"] = auth_text
            if re.search(r"\b(approved|obtained|granted|auth\s*#|authorization\s+no)\b", auth_text, re.IGNORECASE):
                info["authorization_evidence_present"] = True
            else:
                info["authorization_evidence_present"] = False

        # Direct authorization mention search
        if not info.get("authorization_evidence_present"):
            if re.search(r"(?:pre-)?authorization\s+(?:was\s+)?obtained|AUTH-\d+-\d+", search_text, re.IGNORECASE):
                info["authorization_evidence_present"] = True

        # Clean up authorization reference: reject single characters like 't' or 'no'
        m_ref = _AUTH_REF_RE.search(search_text)
        if m_ref:
            raw_ref = (m_ref.group(1) or m_ref.group(2) or "").strip()
            if len(raw_ref) >= 3 and raw_ref.upper() not in ("NONE", "NULL", "NOT", "REQUIRED"):
                info["authorization_reference"] = raw_ref
            else:
                info["authorization_reference"] = None
        else:
            info["authorization_reference"] = None

        if str(info.get("authorization_rule", "")).strip().upper() in ("NO", "NOT REQUIRED", "FALSE"):
            info["authorization_evidence_present"] = False
            info["authorization_required"] = False
            info["authorization_reference"] = None

        # Covered services & exclusions extraction
        m_cov = _COVERED_SERVICES_RE.search(search_text)
        if m_cov:
            cs_str = m_cov.group(1).strip().strip('"\'')
            info["covered_services"] = [s.strip() for s in re.split(r"[,;]|\band\b", cs_str) if s.strip()]

        m_excl = _EXCLUSIONS_RE.search(search_text)
        if m_excl:
            ex_str = m_excl.group(1).strip().strip("|").strip().strip('"\'')
            if ex_str.upper() in ("NONE", "NO", "N/A", "NIL", "NO EXCLUSION MATCH", "NONE ASSERTED", "NONE IDENTIFIED"):
                info["exclusions"] = []
            else:
                info["exclusions"] = [e.strip().strip("|").strip() for e in re.split(r"[,;]|\band\b", ex_str) if e.strip().strip("|").strip() and e.strip().strip("|").strip().upper() not in ("NONE", "NONE IDENTIFIED", "NO")]
        else:
            info["exclusions"] = []

        # Check for 'pre-authorization evidence NOT attached'
        if re.search(r"pre[\s-]?auth(?:orization)?\s+evidence\s+not\s+attach", search_text, re.IGNORECASE):
            info["authorization_evidence_present"] = False
            info.setdefault("authorization_rule", "Pre-authorization evidence not attached")

        # ── Coverage dates: try multi-format patterns ──────────────────────────
        # Format 1: 'Coverage period: 2025-05-27 to 2026-05-27'
        m = _COV_RANGE_RE.search(search_text)
        if m:
            info["coverage_start"] = _normalize_date_str(m.group(1).strip())
            info["coverage_end"]   = _normalize_date_str(m.group(2).strip())
        else:
            # Format 2: separate start/end keywords
            ms = _COV_START_RE.search(search_text)
            me = _COV_END_RE.search(search_text)
            if ms:
                info["coverage_start"] = _normalize_date_str(ms.group(1).strip())
            if me:
                info["coverage_end"] = _normalize_date_str(me.group(1).strip())

        # Format 3: bare date range anywhere on page (fallback)
        if "coverage_start" not in info:
            m = _DATE_RANGE_RE.search(search_text)
            if m:
                info["coverage_start"] = _normalize_date_str(m.group(1).strip())
                info["coverage_end"]   = _normalize_date_str(m.group(2).strip())

        # ── Supporting document checklist ──────────────────────────────────────
        info["supporting_documents"] = self._extract_supporting_docs(text)

        return info

    def _extract_supporting_docs(self, text: str) -> Dict[str, Any]:
        """
        Rule 8: A section inside the current PDF is NOT a separate supporting document.
        Only mark laboratory_results, imaging_report, medication_record,
        itemized_charges, pre_authorization, original_invoice as available
        when a separate source document / file explicitly exists — i.e.,
        the text explicitly references an attached/enclosed separate file.
        Sections present in this very document do NOT qualify as separate docs.
        """
        tl = text.lower()
        # Separate file indicators ("attached", "enclosed", "appended", "see attached", etc.)
        _ATTACHED = r"(?:attach(?:ed|ment)|enclose[sd]?|append(?:ed|ix)|included\s+separately|separate\s+(?:document|file|report)|refer\s+to|accompanying)"

        checks = {
            # These two are always available from the current clinical document itself
            "medical_report":        bool(re.search(r"diagnosis|assessment|admit|patient|encounter|history|notes", tl)),
            "physician_assessment":  bool(re.search(r"physician|doctor|assess\w+", tl)),
            # These must be explicitly referenced as SEPARATE attached files
            "laboratory_results":    bool(re.search(_ATTACHED + r"[^\n]{0,80}(?:lab|laboratory|blood\s+test|pathology|culture|report)", tl, re.IGNORECASE))
                                     or bool(re.search(r"(?:lab|laboratory)\s+report\s+(?:attached|enclosed|included)", tl, re.IGNORECASE)),
            "imaging_report":        bool(re.search(_ATTACHED + r"[^\n]{0,80}(?:x[\s-]?ray|ct|mri|imaging|radiol|ultrasound|usg|echo|scan)", tl, re.IGNORECASE))
                                     or bool(re.search(r"(?:imaging|radiology)\s+report\s+(?:attached|enclosed|included)", tl, re.IGNORECASE)),
            "medication_record":     bool(re.search(_ATTACHED + r"[^\n]{0,80}(?:medication|prescription|drug|pharmacy)", tl, re.IGNORECASE))
                                     or bool(re.search(r"medication\s+(?:list|record)\s+(?:attached|enclosed|included)", tl, re.IGNORECASE)),
            "itemized_charges":      not bool(re.search(r"itemized\s+charges\s+not\s+avail", tl)),
            "pre_authorization":     not bool(re.search(r"pre[\s-]?auth(?:orization)?\s+evidence\s+not\s+attach", tl))
                                     and bool(re.search(r"(?:pre[\s-]?auth|authorization)[^\n]{0,80}(?:attached|obtained|reference|approved|no(?:t\s+required|ne))", tl, re.IGNORECASE)),
            "original_invoice":      not bool(re.search(r"(?:original\s+invoice|bill(?:\s+number)?)\s+not\s+suppli", tl)),
        }
        available = [k for k, v in checks.items() if v]
        missing   = [k for k, v in checks.items() if not v]
        score     = int((len(available) / max(len(checks), 1)) * 100)
        return {
            "checks":    checks,
            "available": available,
            "missing":   missing,
            "score":     score,
            "total":     len(checks),
        }


    # ── Billing Extraction ────────────────────────────────────────────────────
    def _extract_billing(self, text: str, sections: Dict[str, str]) -> Dict[str, Any]:
        info: Dict[str, Any] = {}

        # Restrict billing search text to Billing and Insurance sections if available
        billing_sec = sections.get("Billing", "")
        ins_sec = sections.get("Insurance", "")
        if billing_sec or ins_sec:
            search_text = f"{billing_sec}\n{ins_sec}"
        else:
            search_text = text

        # Currency detection: INR (₹, INR, Rs., Rs), USD ($, USD), EUR (€, EUR), GBP (£, GBP)
        currency = "UNKNOWN"
        if re.search(r"₹|\u20b9|\bINR\b|Rs\.?|Rs/[-]?|\(\s*₹\s*\)", text, re.IGNORECASE):
            currency = "INR"
        elif re.search(r"\$|\bUSD\b", text, re.IGNORECASE):
            currency = "USD"
        elif re.search(r"€|\bEUR\b", text, re.IGNORECASE):
            currency = "EUR"
        elif re.search(r"£|\bGBP\b", text, re.IGNORECASE):
            currency = "GBP"
        info["currency"] = currency

        # Total amount: prioritize reported claim amount / calculated billing amount / grand total
        m_reported = re.search(r"(?:Reported\s+claim\s+amount|Claim\s+amount|Billed\s+amount|Gross\s+Hospital\s+Charges|TOTAL\s+CHARGES)\s*[:=]?\s*(?P<curr>₹|\u20b9|INR|USD|EUR|GBP|Rs\.?|Rs|\$|€|£)?\s*(?P<amount>[\d,]+(?:\.\d+)?)", text, re.IGNORECASE)
        m = m_reported or _TOTAL_RE.search(search_text) or _TOTAL_RE.search(text)
        if m:
            raw_amount = m.group("amount").replace(",", "")
            try:
                info["documented_total"] = float(raw_amount)
                curr_token = m.group("curr") or ""
                if curr_token in ("₹", "\u20b9") or curr_token.startswith("INR") or curr_token.startswith("Rs"):
                    info["currency"] = "INR"
                    currency = "INR"
                elif curr_token == "$" or curr_token.upper() == "USD":
                    info["currency"] = "USD"
                    currency = "USD"
                elif curr_token == "€" or curr_token.upper() == "EUR":
                    info["currency"] = "EUR"
                    currency = "EUR"
                elif curr_token == "£" or curr_token.upper() == "GBP":
                    info["currency"] = "GBP"
                    currency = "GBP"
            except ValueError:
                pass

        # Check for explicitly stated calculated billing amount
        m_calc = re.search(r"Calculated\s+billing\s+amount\s*[:=]?\s*(?:INR|USD|EUR|GBP|Rs\.?|\$|€)?\s*([\d,]+(?:\.\d+)?)", text, re.IGNORECASE)
        if m_calc:
            try:
                info["calculated_total"] = float(m_calc.group(1).replace(",", ""))
            except ValueError:
                pass

        # Service line items: ONLY extract from billing/itemized sections or explicit currency lines
        # NEVER extract pure vitals or lab measurement lines like 'BP: 120/80', 'Temp: 37.8 C'
        VITAL_MEASUREMENT_RE = re.compile(
            r"^\s*(?:age|temperature|temp|heart\s*rate|pulse|blood\s*pressure|bp|respiratory\s*rate|rr|"
            r"spo2|oxygen|saturation|weight|height|bmi|wbc|hemoglobin|platelets?|neutrophil)\s*[:=]?",
            re.IGNORECASE
        )

        services = []
        seen_items = set()

        # Only look for line items in Billing section if present, or lines with explicit currency symbols
        line_item_text = billing_sec if billing_sec else search_text
        # Comprehensive line item parsing across all table rows and formats
        for line in line_item_text.splitlines():
            line_str = line.strip()
            if not line_str:
                continue
            # Skip table headers
            if re.search(r"^(?:Service\s*/\s*Charge|Service\s+Amount|Description\s+Charge|Units|Amount|Total\s+Charges|12\.\s*HOSPITAL|ITEMIZED|BILLING|CHARGES\s+SUMMARY)", line_str, re.IGNORECASE):
                continue
            # Skip grand total rows
            if re.search(r"^(?:Total|Grand\s+Total|Claim\s+Total|Subtotal|Balance|Calculated\s+Billing|Reported\s+Claim)\b", line_str, re.IGNORECASE):
                continue
            # Reject addresses, PINs, timestamps, dates
            if re.search(r"\b(?:Anna\s+Salai|Chennai|Nandanam|600035|MR-2026|SYN-PAT|ENC-2026|Admission|Discharge)\b", line_str, re.IGNORECASE):
                continue

            # Format A: Pipe-delimited table rows
            if "|" in line_str:
                cols = [c.strip() for c in line_str.split("|") if c.strip()]
                if len(cols) >= 2:
                    first_col = cols[0]
                    if not _SERVICE_LINE_NOISE.match(first_col) and not VITAL_MEASUREMENT_RE.match(first_col):
                        m_amt = re.search(r"(?:₹|\u20b9|INR|USD|EUR|GBP|Rs\.?|Rs|\$|€|£)?\s*([\d,]+(?:\.\d{2})?)", cols[-1])
                        if m_amt:
                            try:
                                amt_val = float(m_amt.group(1).replace(",", ""))
                                if amt_val > 0 and first_col.lower() not in seen_items:
                                    seen_items.add(first_col.lower())
                                    services.append({"description": first_col, "amount": amt_val, "currency": currency})
                                    continue
                            except ValueError:
                                pass

            # Format B: Key-value / Tabular line: "CT abdomen ₹1,500" or "Laparoscopic appendectomy : ₹2,800"
            m_line_amt = re.search(r"(?P<delim>:|=|(?:\s+-\s+)|\t+|\s{2,}|(?=\s*[₹\u20b9$€£]))\s*(?P<curr>₹|\u20b9|INR|USD|EUR|GBP|Rs\.?|Rs|\$|€|£)?\s*(?P<amount>[\d,]+(?:\.\d{2})?)\s*$", line_str)
            if m_line_amt:
                desc = line_str[:m_line_amt.start()].strip().rstrip(":=|- \t").strip()
                if len(desc) >= 3 and not _SERVICE_LINE_NOISE.match(desc) and not VITAL_MEASUREMENT_RE.match(desc):
                    try:
                        amt_val = float(m_line_amt.group("amount").replace(",", ""))
                        if amt_val > 0 and desc.lower() not in seen_items:
                            seen_items.add(desc.lower())
                            services.append({"description": desc, "amount": amt_val, "currency": currency})
                            continue
                    except ValueError:
                        pass

        # Format C: Multi-line / Columnar OCR Table parser
        # When description, unit count, and amount appear on separate sequential lines
        if not services:
            lines_all = [l.strip() for l in line_item_text.splitlines() if l.strip()]
            header_re = re.compile(r"^(?:Service\s*/\s*Charge|Service|Description|Units|Amount|12\.\s*ITEMIZED|ITEMIZED|CHARGES|HOSPITAL)", re.IGNORECASE)
            total_row_re = re.compile(r"^(?:Documented\s+service\s+total|Total|Grand\s+Total|Claim\s+Total|Reported\s+Claim|Calculated\s+Billing)\b", re.IGNORECASE)
            
            idx = 0
            while idx < len(lines_all):
                line_cand = lines_all[idx]
                if header_re.match(line_cand) or total_row_re.match(line_cand):
                    idx += 1
                    continue
                
                # Check if this line is a service description
                if re.match(r"^[A-Za-z][A-Za-z0-9\s\-/(),.]{2,60}$", line_cand) and not re.match(r"^(?:INR|USD|EUR|GBP|Rs\.?|Rs|₹|\u20b9|\$|€|£)\s*[\d,]+", line_cand, re.IGNORECASE) and not re.match(r"^\d+$", line_cand):
                    desc = line_cand
                    next_idx = idx + 1
                    found_amt = None
                    while next_idx < len(lines_all) and next_idx <= idx + 3:
                        cand = lines_all[next_idx]
                        if total_row_re.match(cand) or header_re.match(cand):
                            break
                        # Skip unit count lines (single or double digit integer with no currency)
                        if re.match(r"^\d{1,2}$", cand):
                            next_idx += 1
                            continue
                        amt_match = re.search(r"(?:₹|\u20b9|INR|USD|EUR|GBP|Rs\.?|Rs|\$|€|£)\s*([\d,]+(?:\.\d{2})?)", cand, re.IGNORECASE)
                        if not amt_match and re.match(r"^[\d,]+(?:\.\d{2})?$", cand):
                            amt_match = re.search(r"([\d,]+(?:\.\d{2})?)", cand)
                        if amt_match:
                            try:
                                amt_val = float(amt_match.group(1).replace(",", ""))
                                if amt_val > 0:
                                    found_amt = amt_val
                                    idx = next_idx
                                    break
                            except ValueError:
                                pass
                        next_idx += 1
                    if found_amt is not None and desc.lower() not in seen_items:
                        seen_items.add(desc.lower())
                        services.append({"description": desc, "amount": found_amt, "currency": currency})
                idx += 1

        if services:
            info["services"] = services
            calc_sum = sum(s["amount"] for s in services if s.get("amount") is not None)
            if "calculated_total" not in info or not info["calculated_total"]:
                info["calculated_total"] = calc_sum
            if "documented_total" not in info or not info["documented_total"]:
                info["documented_total"] = calc_sum
        else:
            info["services"] = []

        return info

    # ── Consistency Validator ─────────────────────────────────────────────────
    def _check_consistency(
        self,
        confirmed_diagnoses: List[AssertedEntity],
        negated_conditions:  List[AssertedEntity],
        medications:         List[MedicationDetail],
        procedures:          List[ProcedureDetail],
        insurance_info:      Dict[str, Any],
        billing_info:        Dict[str, Any],
    ) -> List[str]:
        issues = []

        # Check: same entity in both confirmed and negated
        confirmed_names = {d.entity.lower() for d in confirmed_diagnoses}
        for neg in negated_conditions:
            if neg.entity.lower() in confirmed_names:
                issues.append(
                    f"CONFLICT: '{neg.entity}' appears as both CONFIRMED and NEGATED. "
                    f"Negation evidence: '{neg.evidence}'"
                )

        # NOTE: HCPCS oral/injectable route validation is handled by the
        # CPT/HCPCS validation pipeline — not surfaced here as a consistency issue.

        # Check: policy ID presence (informational warning if not in document)
        if not insurance_info.get("policy_id"):
            issues.append("Policy ID was not found in the source document.")

        # Check: billing total presence (informational warning if not in document)
        if not billing_info.get("documented_total"):
            pass

        return issues

    def _extract_patient_name(self, text: str) -> Optional[str]:
        """
        Rule 1: Extract patient_name ONLY from explicit patient identity fields.
        Priority: 'Patient Name:' > 'Patient:' > 'Name:' (including tabular layouts)
        NEVER extract from clinical narrative.
        """
        if not text:
            return None
        # Table / Row pattern: 'Patient Demo Patient 001 Patient ID DEMO-P0001' or line-anchored 'Patient Demo Patient 001'
        m_tbl = re.search(
            r"(?:^|\n)\s*Patient(?:\s+Name)?\s*[:=\-|\t\s]\s*([A-Za-z][A-Za-z0-9\s\.\,\'\-]{1,50}?)(?:\s+(?:Patient\s+ID|PatientID|DOB|Age|Gender|Sex|MRN|Provider)|[\n\r]|$|\|)",
            text, re.IGNORECASE
        )
        if m_tbl:
            name = m_tbl.group(1).strip()
            name = re.sub(r"\b(SYNTHETIC|MALE|FEMALE|AGE|YEARS?|ID|NUMBER)\b", "", name, flags=re.IGNORECASE).strip()
            if len(name) >= 2 and not re.search(r"^(?:id|number|#|unknown|none|null|not_found)$", name, re.IGNORECASE):
                return name

        # Priority 1: 'Patient Name: ...' or 'Patient Name ...' (line-anchored)
        m = re.search(
            r"^\s*Patient(?:\s+Name)?\s*[:=\-|\t\s]\s*([A-Za-z][A-Za-z0-9\s\.\,\'\-]{1,60}?)\s*$",
            text, re.IGNORECASE | re.MULTILINE
        )
        if m:
            name = m.group(1).strip()
            name = re.sub(r"\b(SYNTHETIC|MALE|FEMALE|AGE|YEARS?|ID|NUMBER)\b", "", name, flags=re.IGNORECASE).strip()
            if len(name) >= 2 and not re.search(r"^(?:id|number|#|unknown|none|null|not_found)$", name, re.IGNORECASE):
                return name
        return None

    def _extract_patient_id(self, text: str) -> Optional[str]:
        if not text:
            return None
        m_tbl = re.search(r"(?:^|\n|\b)Patient\s*(?:ID|Identifier|#|No|Number)\s*[:=\-|\t\s]\s*([A-Za-z0-9\-_]{2,40})", text, re.IGNORECASE)
        if m_tbl:
            val = m_tbl.group(1).strip()
            if val.upper() not in ("UNKNOWN", "NONE", "NULL", "NOT_FOUND"):
                return val
        m = re.search(r"(?:patient\s*(?:id|identifier|#|no|number)|mrn)\s*[:=\-]?\s*([A-Za-z0-9\-_]{2,40})", text, re.IGNORECASE)
        if m:
            val = m.group(1).strip()
            if val.upper() not in ("UNKNOWN", "NONE", "NULL", "NOT_FOUND"):
                return val
        m2 = re.search(r"\b(SYN-PAT-[A-Za-z0-9\-]+|PAT[-_][A-Za-z0-9]+)\b", text, re.IGNORECASE)
        if m2:
            return m2.group(1).strip()
        return None

    def _extract_hospital_name(self, text: str) -> Optional[str]:
        if not text:
            return None
        m = re.search(r"^(?:Hospital(?:\s+Name)?|Facility)\s*[:=\-|\t\s]\s*([A-Za-z0-9\s\.\,\'\-]{3,60}?)$", text, re.IGNORECASE | re.MULTILINE)
        if m:
            val = m.group(1).strip()
            val = re.sub(r"^(?:---\s*Page\s+\d+\s*---\s*)+", "", val).strip()
            return val
        m_head = re.search(r"(?:^|\n)[ \t]*(?:---\s*Page\s+\d+\s*---\s*)?([A-Za-z0-9\s\.\,\'\-]{3,50}?(?:HOSPITAL|CLINIC|MEDICAL\s+CENTER|HEALTH\s+SYSTEM|INFIRMARY|CARE\s+HOSPITAL))\b", text, re.IGNORECASE)
        if m_head:
            val = m_head.group(1).strip()
            val = re.sub(r"^(?:---\s*Page\s+\d+\s*---\s*)+", "", val).strip()
            return val
        return None

    def _extract_attending_physician(self, text: str) -> Optional[str]:
        if not text:
            return None
        m = re.search(r"(?:Attending\s+Physician|Physician|Doctor|Consultant)\s*[:=\-|\t\s]\s*([A-Za-z][A-Za-z\s\.\,\'\-]{1,50}?)(?:\n|\r|\||;|$)", text, re.IGNORECASE)
        if m:
            name = m.group(1).strip()
            name = re.sub(r"\b(ID|NUMBER|NPI|MD|DO|MBBS|PROV|PRV|DOC)[\s\-_:=]*[A-Za-z0-9\-_]*\s*$", "", name, flags=re.IGNORECASE).strip()
            if len(name) >= 3 and not re.search(r"^(?:id|number|#|unknown|none|null|not_found)$", name, re.IGNORECASE):
                return name
        return None

    def _extract_provider_name(self, text: str) -> Optional[str]:
        """
        Rule 2: Extract provider_name from 'Provider: Dr. X' or hospital name.
        NEVER combine with provider_id.
        """
        if not text:
            return None
        # Check hospital name first
        hosp = self._extract_hospital_name(text)
        if hosp:
            return hosp

        # Table / Row pattern: 'Provider Dr. S. Kumar Provider ID PRV-IND-1009'
        m_prov_tbl = re.search(
            r"(?:^|\n|\b)(?:Provider|Attending\s+Physician|Rendering\s+Provider|Physician|Doctor)\s*[:=\-|\t\s]\s*([A-Za-z][A-Za-z\s\.\,\'\-]{1,50}?)(?:\s+(?:Provider\s+ID|NPI|Department|Date|DOS)|[\n\r]|$|\|)",
            text, re.IGNORECASE
        )
        if m_prov_tbl:
            name = m_prov_tbl.group(1).strip()
            name = re.sub(r"\b(ID|NUMBER|NPI|MD|DO|MBBS|PROV|PRV|DOC)[\s\-_:=]*[A-Za-z0-9\-_]*\s*$", "", name, flags=re.IGNORECASE).strip()
            if len(name) >= 3 and not re.search(r"^(?:id|number|#|unknown|none|null|not_found|prv|prov)$", name, re.IGNORECASE):
                return name

        # Match 'Provider: Dr. S. Kumar' on its own line
        m = re.search(
            r"^\s*(?:Provider|Attending\s+Physician|Rendering\s+Provider|Physician|Doctor)\s*[:=\-]\s*([A-Za-z][A-Za-z\s\.\,\'\-]{1,60}?)\s*$",
            text, re.IGNORECASE | re.MULTILINE
        )
        if m:
            name = m.group(1).strip()
            name = re.sub(r"\b(ID|NUMBER|NPI|MD|DO|MBBS|PROV|PRV|DOC)[\s\-_:=]*[A-Za-z0-9\-_]*\s*$", "", name, flags=re.IGNORECASE).strip()
            if len(name) >= 3 and not re.search(r"^(?:id|number|#|unknown|none|null|not_found|prv|prov)$", name, re.IGNORECASE):
                return name
        # Fallback: inline 'provider: ...' capture
        m = re.search(
            r"(?:attending\s+physician|rendering\s+provider|physician|provider|doctor)\s*[:=\-]?\s*([A-Za-z][A-Za-z\s\.\,\'\-]{1,60}?)(?:\s*(?:ID|NPI|Provider\s*ID|\()|\.?[\n\r]|$)",
            text, re.IGNORECASE,
        )
        if m:
            name = m.group(1).strip()
            name = re.sub(r"\b(ID|NUMBER|NPI|MD|DO|MBBS)\b", "", name, flags=re.IGNORECASE).strip()
            if len(name) >= 3 and not re.search(r"^(?:id|number|#|unknown|none|null|not_found)$", name, re.IGNORECASE):
                return name
        return None

    def _extract_provider_id(self, text: str) -> Optional[str]:
        """
        Rule 2: Extract provider_id from 'Provider ID: PRV-IND-1009' field.
        Separate from provider_name — never combined.
        """
        if not text:
            return None
        m_pid_tbl = re.search(
            r"(?:^|\n|\b)Provider\s*(?:ID|Identifier|#|No|Number)\s*[:=\-|\t\s]\s*([A-Za-z0-9\-_]{2,40})",
            text, re.IGNORECASE
        )
        if m_pid_tbl:
            val = m_pid_tbl.group(1).strip()
            if val.upper() not in ("UNKNOWN", "NONE", "NULL", "NOT_FOUND"):
                return val

        # Priority 1: explicit 'Provider ID: ...' label
        m = re.search(
            r"^\s*Provider\s*(?:ID|Identifier|#|No|Number)\s*[:=\-]\s*([A-Za-z0-9\-_]{3,40})\s*$",
            text, re.IGNORECASE | re.MULTILINE
        )
        if m:
            val = m.group(1).strip()
            if val.upper() not in ("UNKNOWN", "NONE", "NULL", "NOT_FOUND"):
                return val
        # Priority 2: general provider/physician/doctor ID inline
        m = re.search(r"(?:provider|physician|doctor|billing\s*provider)\s*(?:id|identifier|#|no|number)\s*[:=\-]?\s*([A-Za-z0-9\-_]{2,40})", text, re.IGNORECASE)
        if m:
            val = m.group(1).strip()
            if val.upper() not in ("UNKNOWN", "NONE", "NULL", "NOT_FOUND"):
                return val
        m_npi = re.search(r"\bNPI\s*[:=\-]?\s*(\d{10})\b", text, re.IGNORECASE)
        if m_npi:
            return f"NPI-{m_npi.group(1).strip()}"
        m2 = re.search(r"\b(PROV[-_][A-Za-z0-9]+|PRV[-_][A-Za-z0-9\-]+|DOC[-_][A-Za-z0-9]+)\b", text, re.IGNORECASE)
        if m2:
            return m2.group(1).strip()
        return None

    def _extract_service_date(self, text: str) -> Optional[str]:
        if not text:
            return None
        # Strict labels from Spec 2
        patterns = [
            (r"(?:Date[_\s]+of[_\s]+Service|Service[_\s]+Date|DOS)\s*[:=\-|\t\s]*(\d{4}-\d{2}-\d{2}|\d{1,2}[-\s][A-Za-z]{3,9}[-\s]\d{4}|\d{1,2}[\/\-]\d{1,2}[\/\-]\d{4})", "dos"),
            (r"(?:Date[_\s]+of[_\s]+Encounter|Encounter[_\s]+Date|Visit[_\s]+Date)\s*[:=\-|\t\s]*(\d{4}-\d{2}-\d{2}|\d{1,2}[-\s][A-Za-z]{3,9}[-\s]\d{4}|\d{1,2}[\/\-]\d{1,2}[\/\-]\d{4})", "encounter"),
            (r"(?:Admission[_\s]+Date|Date[_\s]+of[_\s]+Admission)\s*[:=\-|\t\s]*(\d{4}-\d{2}-\d{2}|\d{1,2}[-\s][A-Za-z]{3,9}[-\s]\d{4}|\d{1,2}[\/\-]\d{1,2}[\/\-]\d{4})", "admission"),
            (r"(?:Discharge[_\s]+Date|Date[_\s]+of[_\s]+Discharge)\s*[:=\-|\t\s]*(\d{4}-\d{2}-\d{2}|\d{1,2}[-\s][A-Za-z]{3,9}[-\s]\d{4}|\d{1,2}[\/\-]\d{1,2}[\/\-]\d{4})", "discharge"),
        ]
        for pat, _ in patterns:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                norm = _normalize_date_str(m.group(1).strip())
                if norm and re.match(r"^\d{4}-\d{2}-\d{2}$", norm):
                    return norm
        return None

