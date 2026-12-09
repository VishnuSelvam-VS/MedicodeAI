"""
MediCodeAI — Normalized Document Analysis Object (DAO)
Single source-of-truth container that every downstream agent consumes.
Created once during OCR/extraction, then passed immutably through the pipeline.
"""

from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field


# ── Entity Assertion Statuses ─────────────────────────────────────────────────
class EntityStatus:
    CONFIRMED     = "CONFIRMED"
    NEGATED       = "NEGATED"
    HISTORICAL    = "HISTORICAL"
    SUSPECTED     = "SUSPECTED"
    RULE_OUT      = "RULE_OUT"
    FAMILY_HISTORY = "FAMILY_HISTORY"
    REPORTED      = "REPORTED"
    NOT_DOCUMENTED = "NOT_DOCUMENTED"


# ── Asserted Clinical Entity ──────────────────────────────────────────────────
class AssertedEntity(BaseModel):
    """A clinical entity with assertion status and evidence traceability."""
    entity: str
    normalized: str = ""
    status: str = EntityStatus.CONFIRMED          # see EntityStatus constants
    evidence: str = ""                             # exact sentence from document
    section: str = ""                              # e.g. "Chief Complaint"
    page: int = 1
    category: str = ""                             # diagnosis / symptom / medication / procedure
    confidence: float = 0.90

    @property
    def is_codeable(self) -> bool:
        """Only CONFIRMED entities should be passed to ICD-10/CPT coding."""
        return self.status == EntityStatus.CONFIRMED

    @property
    def diagnosis(self) -> str:
        """Alias for entity name."""
        return self.entity

    def model_dump(self, *args, **kwargs) -> Dict[str, Any]:
        d = super().model_dump(*args, **kwargs)
        d["diagnosis"] = self.entity
        return d


# ── Medication Detail ─────────────────────────────────────────────────────────
class MedicationDetail(BaseModel):
    name: str
    dose: str = ""
    route: str = ""                                # ORAL / IV / IM / SC / TOPICAL / INHALED
    frequency: str = ""
    purpose: str = ""
    status: str = "DOCUMENTED"                     # ADMINISTERED / PRESCRIBED / HISTORICAL
    evidence: str = ""
    section: str = ""


# ── Procedure Detail ─────────────────────────────────────────────────────────
class ProcedureDetail(BaseModel):
    procedure: str
    name: str = ""
    normalized_name: str = ""
    approach: Optional[str] = None                 # laparoscopic / open / percutaneous / etc.
    date: str = ""
    status: str = "PERFORMED"                      # PERFORMED / PLANNED / CANCELLED
    evidence: str = ""
    section: str = ""
    page: int = 1


# ── Billing Line Item ─────────────────────────────────────────────────────────
class BillingLineItem(BaseModel):
    description: str
    amount: Optional[float] = None
    currency: str = ""
    quantity: int = 1


# ── Normalized Document Analysis Object ──────────────────────────────────────
class DocumentAnalysisObject(BaseModel):
    """
    The single source of truth produced by the extraction layer.
    Every downstream agent (ICD-10, CPT, HCPCS, Billing, Insurance Review)
    reads from this object and MUST NOT re-derive values from raw text independently.
    """

    # ── Source ───────────────────────────────────────────────────────────────
    case_id: str = ""
    patient_id: Optional[str] = None
    patient_name: Optional[str] = None
    provider_id: Optional[str] = None
    provider_name: Optional[str] = None
    hospital_name: Optional[str] = None
    attending_physician: Optional[str] = None
    service_date: Optional[str] = None
    source_document: Dict[str, Any] = Field(default_factory=dict)

    raw_text: str = ""
    clean_text: str = ""
    corrected_text: str = ""
    ocr_confidence: float = 0.90
    ocr_status: str = "OK"                         # OK / PARTIAL / CORRUPTED

    # ── Asserted Clinical Entities (with negation status) ────────────────────
    confirmed_diagnoses:   List[AssertedEntity] = Field(default_factory=list)
    negated_conditions:    List[AssertedEntity] = Field(default_factory=list)
    historical_conditions: List[AssertedEntity] = Field(default_factory=list)
    suspected_conditions:  List[AssertedEntity] = Field(default_factory=list)
    confirmed_symptoms:    List[AssertedEntity] = Field(default_factory=list)
    negated_symptoms:      List[AssertedEntity] = Field(default_factory=list)

    # ── Structured Clinical Details ───────────────────────────────────────────
    medications: List[MedicationDetail] = Field(default_factory=list)
    procedures:  List[ProcedureDetail]  = Field(default_factory=list)

    # ── Raw extracted strings (for backward compatibility with existing agents)
    lab_findings:     List[str] = Field(default_factory=list)
    imaging_findings: List[str] = Field(default_factory=list)
    vital_signs:      List[str] = Field(default_factory=list)
    physician_notes:  List[str] = Field(default_factory=list)
    clinical_evidence: List[str] = Field(default_factory=list)
    dates:            List[str] = Field(default_factory=list)

    # ── Insurance (extracted from document) ───────────────────────────────────
    insurance_information: Dict[str, Any] = Field(default_factory=dict)

    # ── Billing (extracted from document) ────────────────────────────────────
    billing_information: Dict[str, Any] = Field(default_factory=dict)

    # ── Consistency validation flags ─────────────────────────────────────────
    consistency_issues: List[str] = Field(default_factory=list)

    # ── Helpers ───────────────────────────────────────────────────────────────
    def get_codeable_diagnoses(self) -> List[AssertedEntity]:
        """Return only CONFIRMED diagnoses eligible for ICD-10 coding."""
        return [d for d in self.confirmed_diagnoses if d.is_codeable]

    def get_codeable_procedures(self) -> List[ProcedureDetail]:
        """Return PERFORMED procedures eligible for CPT coding."""
        return [p for p in self.procedures if p.status == "PERFORMED"]

    def get_medications_by_route(self, route: str) -> List[MedicationDetail]:
        """Filter medications by administration route (e.g. 'IV', 'ORAL')."""
        return [m for m in self.medications if m.route.upper() == route.upper()]

    def get_patient_id(self) -> Optional[str]:
        return self.patient_id

    def get_patient_name(self) -> Optional[str]:
        return self.patient_name

    def get_provider_id(self) -> Optional[str]:
        return self.provider_id

    def get_provider_name(self) -> Optional[str]:
        return self.provider_name

    def get_service_date(self) -> Optional[str]:
        return self.service_date

    def get_policy_id(self) -> Optional[str]:
        return self.insurance_information.get("policy_id")


    def get_documented_total(self) -> Optional[float]:
        return self.billing_information.get("documented_total")

    def get_currency(self) -> str:
        return self.billing_information.get("currency") or "UNKNOWN"

    def to_legacy_clinical_info(self) -> Dict[str, Any]:
        """
        Returns a dict compatible with the existing ClinicalInformation schema
        consumed by DocumentationQualityEngine and other agents that have not
        yet been updated to consume the DAO directly.
        """
        return {
            "diagnoses":       [d.entity for d in self.confirmed_diagnoses],
            "symptoms":        [s.entity for s in self.confirmed_symptoms],
            "procedures":      [p.procedure for p in self.procedures],
            "medications":     [f"{m.name} {m.dose} {m.route} {m.frequency}".strip()
                                for m in self.medications],
            "treatments":      [p.procedure for p in self.procedures],
            "lab_findings":    self.lab_findings,
            "imaging_findings": self.imaging_findings,
            "vital_signs":     self.vital_signs,
            "clinical_evidence": self.clinical_evidence,
            "medical_history": [c.entity for c in self.historical_conditions],
            "dates":           self.dates,
            "physician_notes": self.physician_notes,
            "medcode_records": [{"Disease name": d.entity, "Indication/Effects": d.evidence}
                                for d in self.confirmed_diagnoses],
            "raw_entities":    [],
        }
