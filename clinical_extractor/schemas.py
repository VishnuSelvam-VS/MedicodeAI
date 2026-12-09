"""
Pydantic Schemas for Expanded Clinical Information Extraction (12 Elements)
Integrates MedCodeAI Extraction Engine data structures.
"""

from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field


class ClinicalEntity(BaseModel):
    name: str
    category: str
    confidence: float = 0.90
    evidence: Optional[str] = None


class ExtractedDiseaseRecord(BaseModel):
    disease_name: str = Field(..., alias="Disease name")
    indication_effects: str = Field(..., alias="Indication/Effects")

    class Config:
        populate_by_name = True


class ClinicalInformation(BaseModel):
    diagnoses: List[str] = Field(default_factory=list, description="1. Extracted normalized diagnoses")
    symptoms: List[str] = Field(default_factory=list, description="2. Extracted patient symptoms / indications")
    procedures: List[str] = Field(default_factory=list, description="3. Extracted medical and surgical procedures")
    medications: List[str] = Field(default_factory=list, description="4. Extracted prescribed medications and dosages")
    treatments: List[str] = Field(default_factory=list, description="5. Extracted therapeutic interventions and treatments")
    lab_findings: List[str] = Field(default_factory=list, description="6. Extracted laboratory test results")
    imaging_findings: List[str] = Field(default_factory=list, description="7. Extracted radiology and imaging findings")
    vital_signs: List[str] = Field(default_factory=list, description="8. Extracted patient vital signs (BP, HR, Temp, SpO2)")
    clinical_evidence: List[str] = Field(default_factory=list, description="9. Key clinical sentence evidence spans")
    medical_history: List[str] = Field(default_factory=list, description="10. Relevant past medical history")
    dates: List[str] = Field(default_factory=list, description="11. Extracted encounter and service dates")
    physician_notes: List[str] = Field(default_factory=list, description="12. Physician clinical notes and impressions")

    medcode_records: List[Dict[str, str]] = Field(default_factory=list, description="Original MedCodeAI disease-symptom pairs")
    raw_entities: List[ClinicalEntity] = Field(default_factory=list, description="Raw structured entity objects")
