"""
Clinical Extraction Adapter Interface
Exposes extract_clinical_information(text) required by MediCodeAI.
Wraps ClinicalExtractor with MedCodeAI extraction rules.
"""

from typing import Dict, Any, Union
from clinical_extractor.extractor import ClinicalExtractor
from clinical_extractor.schemas import ClinicalInformation


class ClinicalExtractionAdapter:
    """Standard Adapter for Clinical Information Extraction service."""

    def __init__(self):
        self.extractor = ClinicalExtractor()

    def extract_clinical_information(self, text: str) -> Dict[str, Any]:
        """
        Standard Interface Output:
        {
            "diagnoses": [],
            "symptoms": [],
            "procedures": [],
            "medications": [],
            "lab_findings": [],
            "clinical_evidence": [],
            "dates": [],
            "raw_entities": []
        }
        """
        info: ClinicalInformation = self.extractor.extract(text)
        return {
            "diagnoses": info.diagnoses,
            "symptoms": info.symptoms,
            "procedures": info.procedures,
            "medications": info.medications,
            "treatments": info.treatments,
            "lab_findings": info.lab_findings,
            "imaging_findings": info.imaging_findings,
            "vital_signs": info.vital_signs,
            "clinical_evidence": info.clinical_evidence,
            "medical_history": info.medical_history,
            "dates": info.dates,
            "physician_notes": info.physician_notes,
            "medcode_records": info.medcode_records,
            "raw_entities": [e.model_dump() for e in info.raw_entities]
        }
