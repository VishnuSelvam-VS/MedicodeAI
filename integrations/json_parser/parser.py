"""
MediCodeAI - JSON Clinical Report Parser

Accepts a JSON medical report with flexible field naming and produces
normalised clinical text + structured data suitable for the pipeline.
"""

import json
from typing import Dict, Any, List, Optional


# Field name aliases → normalised key
_FIELD_ALIASES: Dict[str, str] = {
    # Free-text clinical note
    "clinical_note":    "clinical_note",
    "clinical_notes":   "clinical_note",
    "medical_report":   "clinical_note",
    "report":           "clinical_note",
    "text":             "clinical_note",
    "note":             "clinical_note",
    "notes":            "clinical_note",
    "discharge_summary": "clinical_note",
    "summary":          "clinical_note",
    "history_present_illness": "clinical_note",
    "hpi":              "clinical_note",
    "soap_note":        "clinical_note",

    # Diagnosis
    "diagnosis":        "diagnosis",
    "diagnoses":        "diagnosis",
    "primary_diagnosis":"diagnosis",
    "impression":       "diagnosis",
    "assessment":       "diagnosis",

    # Procedures
    "procedure":        "procedures",
    "procedures":       "procedures",
    "operations":       "procedures",
    "surgeries":        "procedures",

    # Medications
    "medication":       "medications",
    "medications":      "medications",
    "drugs":            "medications",
    "prescription":     "medications",
    "prescriptions":    "medications",
    "rx":               "medications",
    "treatment":        "medications",
    "treatments":       "medications",

    # Lab
    "lab_finding":      "lab_findings",
    "lab_findings":     "lab_findings",
    "labs":             "lab_findings",
    "laboratory":       "lab_findings",
    "investigations":   "lab_findings",
    "test_results":     "lab_findings",

    # Vitals
    "vitals":           "vitals",
    "vital_signs":      "vitals",
    "vitals_signs":     "vitals",

    # Patient info
    "patient_id":       "patient_id",
    "patient":          "patient_id",
    "mrn":              "patient_id",
    "encounter_date":   "encounter_date",
    "date":             "encounter_date",
    "service_date":     "encounter_date",
    "dob":              "dob",
}


def _to_list(val: Any) -> List[str]:
    """Coerce a value to a flat list of strings."""
    if val is None:
        return []
    if isinstance(val, list):
        return [str(v).strip() for v in val if str(v).strip()]
    if isinstance(val, dict):
        # e.g. {"temperature": "38.5C", "bp": "120/80"}
        return [f"{k}: {v}" for k, v in val.items()]
    s = str(val).strip()
    return [s] if s else []


class JSONClinicalParser:
    """
    Parses a JSON medical report into:
      - `clinical_text`: free-text string suitable for the OCR/extraction pipeline
      - `structured`:    normalised dict with pre-parsed fields
    """

    def parse(self, raw_bytes: bytes) -> Dict[str, Any]:
        """
        Input: raw bytes of a JSON file.
        Output:
        {
            "clinical_text": "...",   # text to pass through clinical extractor
            "structured": {           # pre-parsed JSON fields
                "patient_id": "...",
                "encounter_date": "...",
                "diagnoses": [...],
                "procedures": [...],
                "medications": [...],
                "lab_findings": [...],
                "vitals": [...],
            },
            "raw": {...}              # original JSON object
        }
        """
        try:
            data: Dict[str, Any] = json.loads(raw_bytes.decode("utf-8", errors="replace"))
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON: {e}")

        if not isinstance(data, dict):
            raise ValueError("JSON root must be an object (dict).")

        # Normalise all keys
        normalised: Dict[str, Any] = {}
        for key, val in data.items():
            canonical = _FIELD_ALIASES.get(key.lower().strip())
            if canonical:
                if canonical in normalised:
                    # Merge lists
                    if isinstance(normalised[canonical], list):
                        normalised[canonical].extend(_to_list(val))
                    else:
                        normalised[canonical] = str(normalised[canonical]) + " " + str(val)
                else:
                    normalised[canonical] = val

        # Extract structured fields
        patient_id      = str(normalised.get("patient_id",      "UNKNOWN")).strip()
        encounter_date  = str(normalised.get("encounter_date",  "")).strip()
        clinical_note   = str(normalised.get("clinical_note",   "")).strip()
        diagnoses       = _to_list(normalised.get("diagnosis",   []))
        procedures      = _to_list(normalised.get("procedures",  []))
        medications     = _to_list(normalised.get("medications", []))
        lab_findings    = _to_list(normalised.get("lab_findings",[]))
        vitals          = _to_list(normalised.get("vitals",      []))

        # Build free-text to pass through the extraction pipeline
        text_parts: List[str] = []

        if clinical_note:
            text_parts.append(clinical_note)

        if diagnoses:
            text_parts.append("Diagnosis: " + ", ".join(diagnoses) + ".")

        if procedures:
            text_parts.append("Procedures: " + "; ".join(procedures) + ".")

        if medications:
            text_parts.append("Medications: " + "; ".join(medications) + ".")

        if lab_findings:
            text_parts.append("Lab findings: " + "; ".join(lab_findings) + ".")

        if vitals:
            text_parts.append("Vitals: " + "; ".join(vitals) + ".")

        if not text_parts:
            # Try to stringify all values
            text_parts = [f"{k}: {v}" for k, v in data.items() if isinstance(v, str) and v.strip()]

        if not text_parts:
            raise ValueError("JSON does not contain recognisable clinical content.")

        clinical_text = " ".join(text_parts)

        return {
            "clinical_text": clinical_text,
            "structured": {
                "patient_id":     patient_id,
                "encounter_date": encounter_date,
                "diagnoses":      diagnoses,
                "procedures":     procedures,
                "medications":    medications,
                "lab_findings":   lab_findings,
                "vitals":         vitals,
            },
            "raw": data,
        }

    def parse_string(self, text: str) -> Dict[str, Any]:
        return self.parse(text.encode("utf-8"))
