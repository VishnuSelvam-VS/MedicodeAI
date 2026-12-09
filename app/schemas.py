"""
FastAPI Request and Response Schemas for MediCodeAI REST Endpoints
"""

from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field


class DocumentTextRequest(BaseModel):
    document_id: Optional[str] = "DOC_001"
    text: str


class ClinicalExtractRequest(BaseModel):
    text: str


class DocumentationAnalyzeRequest(BaseModel):
    text: str
    diagnoses: Optional[List[str]] = Field(default_factory=list)
    symptoms: Optional[List[str]] = Field(default_factory=list)
    lab_findings: Optional[List[str]] = Field(default_factory=list)
    clinical_evidence: Optional[List[str]] = Field(default_factory=list)


class CodingRecommendRequest(BaseModel):
    text: str
    diagnoses: Optional[List[str]] = Field(default_factory=list)
    procedures: Optional[List[str]] = Field(default_factory=list)


class ClaimCreateRequest(BaseModel):
    document_id: str
    patient_id: Optional[str] = None
    provider_id: Optional[str] = None
    service_date: Optional[str] = None
    icd_codes: List[str] = Field(default_factory=list)
    cpt_codes: List[str] = Field(default_factory=list)


class ReviewSubmissionRequest(BaseModel):
    action: str = Field(..., description="APPROVE, REJECT, EDIT, REQUEST_INFO")
    edited_code: Optional[str] = None
    comments: Optional[str] = None
    reviewer_id: str = "REV_DOCTOR_01"
