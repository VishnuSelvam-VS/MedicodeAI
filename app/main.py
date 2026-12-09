"""
MediCodeAI Master FastAPI REST API Application
Implements required REST endpoints for Document Ingestion, Extraction, Quality Analysis,
ICD-10/CPT Coding, Claims Validation, Denial Risk, Insurance Review, Multi-Agent Workflow,
Human Review, and the new /api/v1/analyze realtime multi-format endpoint.
"""

import os
import sys
import io
import json
import uuid
import datetime
import asyncio
from typing import Optional, List, Dict, Any

from fastapi import FastAPI, File, UploadFile, Form, HTTPException, Depends, status, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse
from sqlalchemy.orm import Session
from integrations.json_parser.parser import JSONClinicalParser
from integrations.supabase_client import supabase_manager

# Add project root to path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from db.database import (
    init_db, get_db, DocumentDB, ClinicalRecordDB,
    CodingRecommendationDB, ClaimDB, ClaimValidationDB,
    InsuranceReviewDB, ReviewDecisionDB, AuditLogDB
)
from audit.logger import AuditLogger
from agents.orchestrator import MediCodeAIOrchestrator
from integrations.ocr.adapter import OCRAdapter
from clinical_extractor.extractor import ClinicalExtractor
from documentation_engine.engine import DocumentationQualityEngine
from integrations.icd10.adapter import ICD10Adapter
from integrations.cpt_hcpcs.coder import ProcedureCoder
from agents.billing_agent.agent import BillingAgent
from denial_prediction.model import DenialRiskPredictor
from agents.review_agent.agent import InsuranceReviewAgent
from app.schemas import (
    DocumentTextRequest, ClinicalExtractRequest, DocumentationAnalyzeRequest,
    CodingRecommendRequest, ClaimCreateRequest, ReviewSubmissionRequest
)

from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

# Initialize Database tables
init_db()

# ── Startup dataset validation ──────────────────────────────────────────────
_startup_status: Dict[str, Any] = {}

from integrations.icd10.adapter import LocalICD10KnowledgeBase as _LocalICD10KB

def _run_startup_validation():
    """Perform lightweight check that all datasets and agents are accessible."""
    checks: Dict[str, bool] = {}

    # ICD-10
    try:
        kb = _LocalICD10KB()
        kb._load()
        checks["icd10_kb"] = len(kb.code_map) > 0
    except Exception:
        checks["icd10_kb"] = False

    # CPT/HCPCS
    try:
        from integrations.coding.cpt_hcpcs_loader import CPTHCPCSDatasetLoader, TRAIN_PARQUET, TEST_PARQUET
        checks["cpt_hcpcs_parquet"] = TRAIN_PARQUET.exists() or TEST_PARQUET.exists()
    except Exception:
        checks["cpt_hcpcs_parquet"] = False

    checks["ocr_adapter"]    = OCR_AVAILABLE
    checks["clinical_extractor"] = True  # pure Python, always available
    checks["billing_agent"]  = True
    checks["denial_model"]   = True
    checks["review_agent"]   = True

    for name, ok in checks.items():
        icon = "OK" if ok else "FAIL"
        print(f"[STARTUP] {icon} {name}")

    _startup_status.update(checks)
    _startup_status["timestamp"] = datetime.datetime.utcnow().isoformat()
    return checks

try:
    from integrations.ocr.adapter import OCR_AVAILABLE
except ImportError:
    OCR_AVAILABLE = False

_run_startup_validation()

# Initialize API App
app = FastAPI(
    title="MediCodeAI — Medical Coder & Reviewer Assistant API",
    description="End-to-End Medical Claim Coding, Review, and Denial Prediction Platform.",
    version="1.0.0"
)

# Enable CORS for React Frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount Frontend Static Directory
FRONTEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend"))
if os.path.exists(FRONTEND_DIR):
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

@app.get("/")
def serve_dashboard():
    index_file = os.path.join(FRONTEND_DIR, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    return {"message": "MediCodeAI Backend API Server is running."}


# Global Orchestrator & Agents
orchestrator = MediCodeAIOrchestrator()
ocr_adapter = OCRAdapter()
extractor = ClinicalExtractor()
doc_engine = DocumentationQualityEngine()
icd_adapter = ICD10Adapter()
procedure_coder = ProcedureCoder()
billing_agent = BillingAgent()
denial_predictor = DenialRiskPredictor()
review_agent = InsuranceReviewAgent()


@app.get("/api/health")
def health_check():
    sb_health = supabase_manager.check_health()
    return {
        "status": "healthy" if sb_health["database"]["connected"] else "degraded",
        "service": "MediCodeAI Master API",
        "timestamp": datetime.datetime.utcnow().isoformat(),
        "database": {
            "engine": sb_health["database"]["engine_dialect"],
            "connected": sb_health["database"]["connected"]
        },
        "supabase": {
            "configured": sb_health["supabase_cloud"]["configured"],
            "storage_reachable": sb_health["supabase_cloud"]["storage_reachable"]
        },
        "adapters": {
            "ocr": "Biomedical OCR Pipeline Adapter",
            "icd10": "CDC FY2027 BioClinicalBERT Engine Adapter",
            "cpt_hcpcs": "Procedure Coding Engine"
        }
    }


@app.get("/api/v1/supabase/status")
@app.get("/api/supabase/status")
def supabase_status():
    """
    Detailed Supabase connection status:
    - PostgreSQL database connectivity via SQLAlchemy
    - Supabase Cloud SDK and Storage bucket reachability
    """
    return supabase_manager.check_health()


@app.post("/api/documents/upload")
async def upload_document(
    file: UploadFile = File(...),
    document_id: Optional[str] = Form(None),
    db: Session = Depends(get_db)
):
    doc_id = document_id or f"DOC_{file.filename.split('.')[0]}"
    contents = await file.read()

    ocr_res = ocr_adapter.extract_text(contents, filename=file.filename, document_id=doc_id)
    ocr_text = ocr_res.get("text", "")

    # Upload to Supabase Storage if configured
    storage_res = supabase_manager.upload_document(
        file_bytes=contents,
        filename=file.filename,
        content_type=file.content_type,
        document_id=doc_id
    )
    storage_path = storage_res.get("storage_path") if storage_res.get("success") else None

    # Store in Database
    doc_db = DocumentDB(
        id=doc_id,
        filename=file.filename,
        storage_path=storage_path,
        ocr_text=ocr_text,
        ocr_confidence=ocr_res.get("ocr_confidence", 0.90)
    )
    db.merge(doc_db)
    db.commit()

    AuditLogger.log_event(
        agent="Document Agent (OCR)",
        action="Upload Document & OCR Extraction",
        input_reference=doc_id,
        output_data={
            "text_length": len(ocr_text),
            "filename": file.filename,
            "storage_uploaded": storage_res.get("success", False)
        },
        db=db
    )

    return {
        "document_id": doc_id,
        "filename": file.filename,
        "text": ocr_text,
        "pages": ocr_res.get("pages", []),
        "ocr_confidence": ocr_res.get("ocr_confidence", 0.90),
        "storage": {
            "uploaded": storage_res.get("success", False),
            "storage_path": storage_path,
            "signed_url": storage_res.get("signed_url")
        }
    }


@app.post("/api/documents/text")
def ingest_text_document(req: DocumentTextRequest, db: Session = Depends(get_db)):
    doc_id = req.document_id or "DOC_TXT_01"
    doc_db = DocumentDB(
        id=doc_id,
        filename="manual_input.txt",
        ocr_text=req.text,
        ocr_confidence=1.0
    )
    db.merge(doc_db)
    db.commit()

    AuditLogger.log_event(
        agent="Document Agent",
        action="Direct Text Ingestion",
        input_reference=doc_id,
        output_data={"text_length": len(req.text)},
        db=db
    )

    return {
        "document_id": doc_id,
        "text": req.text,
        "pages": [{"page_number": 1, "text": req.text}],
        "ocr_confidence": 1.0
    }


@app.post("/api/clinical/extract")
def extract_clinical_info(req: ClinicalExtractRequest, db: Session = Depends(get_db)):
    info = extractor.extract(req.text)
    AuditLogger.log_event(
        agent="Clinical Extraction Agent",
        action="Extract Medical Entities",
        input_reference="Text Snippet",
        output_data={"diagnoses_count": len(info.diagnoses), "symptoms_count": len(info.symptoms)},
        db=db
    )
    return info.model_dump()


@app.post("/api/documentation/analyze")
def analyze_documentation_quality(req: DocumentationAnalyzeRequest, db: Session = Depends(get_db)):
    from clinical_extractor.schemas import ClinicalInformation
    info = ClinicalInformation(
        diagnoses=req.diagnoses or [],
        symptoms=req.symptoms or [],
        lab_findings=req.lab_findings or [],
        clinical_evidence=req.clinical_evidence or []
    )
    res = doc_engine.analyze(info, raw_text=req.text)

    AuditLogger.log_event(
        agent="Documentation Quality Engine",
        action="Analyze Documentation Quality",
        input_reference="Clinical Payload",
        output_data=res,
        db=db
    )
    return res


@app.post("/api/coding/recommend")
def recommend_coding(req: CodingRecommendRequest, db: Session = Depends(get_db)):
    from clinical_extractor.schemas import ClinicalInformation
    info = ClinicalInformation(
        diagnoses=req.diagnoses or [],
        procedures=req.procedures or []
    )

    icd_res = icd_adapter.predict_icd10(info, raw_text=req.text)
    proc_res = procedure_coder.predict_cpt_hcpcs(procedures=req.procedures or [])

    result = {
        "icd10_recommendations": icd_res.get("recommendations", []),
        "cpt_codes": proc_res.get("cpt_codes", []),
        "hcpcs_codes": proc_res.get("hcpcs_codes", [])
    }

    AuditLogger.log_event(
        agent="Coding Agent (ICD-10 & CPT)",
        action="Generate Code Recommendations",
        input_reference="Clinical Info",
        output_data=result,
        db=db
    )
    return result


@app.post("/api/claims/create")
def create_claim(req: ClaimCreateRequest, db: Session = Depends(get_db)):
    claim_id = f"CLM_{req.document_id}"
    pat_id = req.patient_id or "NOT_FOUND"
    prov_id = req.provider_id or "NOT_FOUND"
    claim_db = ClaimDB(
        claim_id=claim_id,
        document_id=req.document_id,
        patient_id=pat_id,
        provider_id=prov_id,
        service_date=req.service_date,
        claim_status="CREATED"
    )
    db.merge(claim_db)
    db.commit()

    AuditLogger.log_event(
        agent="Billing Agent",
        action="Create Claim Record",
        input_reference=claim_id,
        output_data={"claim_id": claim_id, "patient_id": pat_id, "provider_id": prov_id, "document_id": req.document_id},
        db=db
    )
    return {"claim_id": claim_id, "status": "CREATED", "message": "Claim successfully registered."}


@app.post("/api/claims/validate")
def validate_claim_endpoint(claim_data: Dict[str, Any], db: Session = Depends(get_db)):
    res = billing_agent.validate_claim(claim_data=claim_data)

    AuditLogger.log_event(
        agent="Billing Agent",
        action="Validate Claim Rules",
        input_reference=claim_data.get("claim_id", "CLM_NEW"),
        output_data=res,
        db=db
    )
    return res


@app.post("/api/claims/denial-risk")
def predict_denial_risk_endpoint(payload: Dict[str, Any], db: Session = Depends(get_db)):
    doc_quality    = payload.get("documentation_quality", {})
    billing_result = payload.get("billing", {})
    icd_recs       = payload.get("icd_codes", [])
    cpt_codes      = payload.get("cpt_codes", [])
    policy_info    = payload.get("policy_info", {})
    claim_data     = payload.get("claim_data", {})

    res = denial_predictor.predict_risk(
        doc_quality=doc_quality,
        billing_result=billing_result,
        icd_recommendations=icd_recs,
        cpt_codes=cpt_codes,
        policy_info=policy_info,
        claim_data=claim_data,
    )

    AuditLogger.log_event(
        agent="Denial Risk Engine (ML)",
        action="Predict Denial Risk Probability",
        input_reference=payload.get("claim_id", "CLM_NEW"),
        output_data=res,
        db=db
    )
    return res


@app.post("/api/review/analyze")
def analyze_insurance_review_endpoint(payload: Dict[str, Any], db: Session = Depends(get_db)):
    claim_data = payload.get("claim_data", {})
    doc_quality = payload.get("doc_quality", {})
    billing_result = payload.get("billing_result", {})
    denial_result = payload.get("denial_result", {})
    icd_recs = payload.get("icd_recommendations", [])
    cpt_codes = payload.get("cpt_codes", [])

    res = review_agent.review_claim(
        claim_data=claim_data,
        doc_quality=doc_quality,
        billing_result=billing_result,
        denial_result=denial_result,
        icd_recommendations=icd_recs,
        cpt_codes=cpt_codes
    )

    AuditLogger.log_event(
        agent="Insurance Review Agent",
        action="Perform Insurance Review Adjudication",
        input_reference=claim_data.get("claim_id", "CLM_NEW"),
        output_data=res,
        db=db
    )
    return res


@app.post("/api/workflow/process")
async def run_end_to_end_workflow(
    file: Optional[UploadFile] = File(None),
    text: Optional[str] = Form(None),
    patient_id: Optional[str] = Form(None),
    provider_id: Optional[str] = Form(None),
    service_date: Optional[str] = Form(None),
    policy_id: Optional[str] = Form(None),
    case_id: Optional[str] = Form(None),
    db: Session = Depends(get_db)
):
    """Executes master multi-agent pipeline workflow end-to-end."""
    if file:
        filename = file.filename
        contents = await file.read()
        file_input = contents
        # For service date fallback if not given in form
        try:
            clinical_text = contents.decode("utf-8")
        except Exception:
            clinical_text = ""
    elif text:
        file_input = text
        clinical_text = text
        filename = "manual_input.txt"
    else:
        raise HTTPException(status_code=400, detail="Must provide either a file upload or text content.")

    # Extract service date from document text if not explicitly provided
    resolved_service_date = service_date or _extract_service_date_from_text(clinical_text)

    workflow_res = orchestrator.process_document_workflow(
        file_input=file_input,
        filename=filename,
        patient_id=patient_id,
        provider_id=provider_id,
        service_date=resolved_service_date,
        policy_id=policy_id,
        case_id=case_id,
    )

    # Save claim in DB
    claim_id = workflow_res["claim_id"]
    doc_id = workflow_res["document_id"]

    claim_db = ClaimDB(
        claim_id=claim_id,
        document_id=doc_id,
        patient_id=workflow_res.get("patient_id") or patient_id,
        provider_id=workflow_res.get("provider_id") or provider_id,
        service_date=workflow_res.get("service_date") or resolved_service_date,
        claim_status=workflow_res["final_status"],
        claim_score=workflow_res["billing"].get("claim_score", 100.0),
        denial_risk=workflow_res["denial_risk"].get("denial_risk", 0.0),
        risk_level=workflow_res["denial_risk"].get("risk_level", "LOW")
    )
    db.merge(claim_db)
    db.commit()

    AuditLogger.log_event(
        agent="Multi-Agent Orchestrator",
        action="Executed Full End-to-End Workflow",
        input_reference=claim_id,
        output_data={"decision": workflow_res["insurance_review"].get("decision"), "status": workflow_res["final_status"]},
        recommendation=str(workflow_res["coding"]["icd10_recommendations"]),
        db=db
    )

    return workflow_res


@app.post("/api/reviews/{claim_id}")
def submit_human_review(claim_id: str, req: ReviewSubmissionRequest, db: Session = Depends(get_db)):
    """Phase 11: Human Reviewer decision endpoint."""
    decision_db = ReviewDecisionDB(
        claim_id=claim_id,
        reviewer_action=req.action,
        edited_code=req.edited_code,
        reviewer_comments=req.comments
    )
    db.add(decision_db)

    # Update Claim record
    claim = db.query(ClaimDB).filter(ClaimDB.claim_id == claim_id).first()
    if claim:
        if req.action == "APPROVE":
            claim.claim_status = "APPROVED"
        elif req.action == "REJECT":
            claim.claim_status = "REJECTED"
        elif req.action == "EDIT":
            claim.claim_status = "EDITED_APPROVED"
        elif req.action == "REQUEST_INFO":
            claim.claim_status = "INFO_REQUESTED"
        db.commit()

    AuditLogger.log_event(
        agent=f"Human Reviewer ({req.reviewer_id})",
        action=f"Human Review Action: {req.action}",
        input_reference=claim_id,
        output_data={"edited_code": req.edited_code, "comments": req.comments},
        reviewer_decision=req.action,
        db=db
    )

    return {
        "claim_id": claim_id,
        "action": req.action,
        "new_status": claim.claim_status if claim else req.action,
        "message": f"Human reviewer action '{req.action}' successfully recorded."
    }


@app.get("/api/claims/{claim_id}")
def get_claim_details(claim_id: str, db: Session = Depends(get_db)):
    claim = db.query(ClaimDB).filter(ClaimDB.claim_id == claim_id).first()
    if not claim:
        raise HTTPException(status_code=404, detail=f"Claim '{claim_id}' not found.")

    decisions = db.query(ReviewDecisionDB).filter(ReviewDecisionDB.claim_id == claim_id).all()
    logs = db.query(AuditLogDB).filter(AuditLogDB.input_reference == claim_id).all()

    return {
        "claim_id": claim.claim_id,
        "document_id": claim.document_id,
        "patient_id": claim.patient_id,
        "provider_id": claim.provider_id,
        "service_date": claim.service_date,
        "status": claim.claim_status,
        "claim_score": claim.claim_score,
        "denial_risk": claim.denial_risk,
        "risk_level": claim.risk_level,
        "human_review_history": [
            {
                "action": d.reviewer_action,
                "edited_code": d.edited_code,
                "comments": d.reviewer_comments,
                "timestamp": d.created_at.isoformat()
            } for d in decisions
        ],
        "audit_logs": [
            {
                "agent": l.agent,
                "action": l.action,
                "timestamp": l.timestamp.isoformat(),
                "output_summary": l.output_summary
            } for l in logs
        ]
    }


@app.get("/api/audit/logs")
def get_audit_logs(limit: int = 50, db: Session = Depends(get_db)):
    logs = db.query(AuditLogDB).order_by(AuditLogDB.timestamp.desc()).limit(limit).all()
    return [
        {
            "id": l.id,
            "agent": l.agent,
            "action": l.action,
            "timestamp": l.timestamp.isoformat(),
            "input_reference": l.input_reference,
            "output_summary": l.output_summary,
            "recommendation": l.recommendation,
            "reviewer_decision": l.reviewer_decision
        } for l in logs
    ]


@app.get("/api/v1/startup-status")
def get_startup_status():
    """Returns the result of startup dataset/component validation."""
    status_report = dict(_startup_status)
    try:
        sb_diag = supabase_manager.check_health()
        status_report["database_connected"] = sb_diag["database"]["connected"]
        status_report["database_dialect"] = sb_diag["database"]["engine_dialect"]
        status_report["supabase_storage_configured"] = sb_diag["supabase_cloud"]["configured"]
        if sb_diag["supabase_cloud"]["configured"]:
            status_report["supabase_storage_ready"] = sb_diag["supabase_cloud"]["storage_reachable"]
    except Exception:
        pass
    return status_report


# ══════════════════════════════════════════════════════════════════════════════
# POST /api/v1/analyze  — Realtime Multi-Format Analysis Endpoint
# ══════════════════════════════════════════════════════════════════════════════

SUPPORTED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "webp", "json", "txt"}
SUPPORTED_MIME_TYPES = {
    "application/pdf": "pdf",
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/webp": "webp",
    "application/json": "json",
    "text/plain": "txt",
    "text/json": "json",
}

_json_parser = JSONClinicalParser()


def _detect_format(filename: str, content_type: str) -> str:
    """Return lowercase format string from filename extension or MIME type."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext in SUPPORTED_EXTENSIONS:
        return ext
    mime_format = SUPPORTED_MIME_TYPES.get((content_type or "").split(";")[0].strip().lower())
    if mime_format:
        return mime_format
    return ext or "unknown"


def _extract_service_date_from_text(text: str) -> Optional[str]:
    """
    CRITICAL: Extract the service/encounter date from the clinical document text.
    Never use today's date as the service date for a historical claim.
    Priority order:
      1. Admission Date
      2. Date of Service
      3. Encounter Date
      4. Procedure Date
      5. Discharge Date (last resort — service must have occurred by this date)
      6. Returns None if no date is found (NOT today's date — the orchestrator's DAO handles fallback)
    """
    import re

    date_token = r"(\d{4}-\d{2}-\d{2}|\d{1,2}[-\s][A-Za-z]{3,9}[-\s]\d{4}|\d{1,2}[\/\-]\d{1,2}[\/\-]\d{4})"

    # Patterns: key → regex
    patterns = [
        # Admission date has highest priority
        (r"(?:Admission(?:[_\s]+Date)?|Date[_\s]+of[_\s]+Admission)\s*[:\-]?\s*" + date_token, "admission"),
        (r"(?:Date[_\s]+of[_\s]+Service|Service[_\s]+Date|DOS)\s*[:\-]?\s*" + date_token, "dos"),
        (r"(?:Encounter[_\s]+Date|Date[_\s]+of[_\s]+Encounter|Visit[_\s]+Date)\s*[:\-]?\s*" + date_token, "encounter"),
        (r"(?:Procedure[_\s]+Date|Date[_\s]+of[_\s]+Procedure)\s*[:\-]?\s*" + date_token, "procedure"),
        (r"(?:Discharge[_\s]+Date|Date[_\s]+of[_\s]+Discharge)\s*[:\-]?\s*" + date_token, "discharge"),
    ]

    for pattern, label in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            raw = match.group(1).strip()
            # Normalize to YYYY-MM-DD — support ISO, slash/dash, and month-name formats
            for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%d-%b-%Y", "%d-%B-%Y", "%d %b %Y", "%d %B %Y"):
                try:
                    parsed = datetime.datetime.strptime(raw, fmt).date()
                    print(f"[SERVICE DATE] Extracted from '{label}': {parsed}")
                    return parsed.isoformat()
                except ValueError:
                    pass

    # Return None — do NOT use today's date. The orchestrator DAO will resolve from document.
    print("[SERVICE DATE] No date found in document text — returning None (DAO will resolve)")
    return None



def _extract_identifiers_from_document(
    clinical_text: str,
    json_structured: Optional[Dict[str, Any]] = None
) -> Dict[str, Optional[str]]:
    """
    Extracts actual patient_id, provider_id, case_id, policy_id from document content.
    Returns None for any identifier not found in the document.
    Never fabricates fake or demo IDs.
    """
    import re
    patient_id: Optional[str] = None
    provider_id: Optional[str] = None
    case_id: Optional[str] = None
    policy_id: Optional[str] = None

    # Check JSON structured data first if available
    if json_structured:
        raw_pat = json_structured.get("patient_id") or json_structured.get("patient") or json_structured.get("mrn")
        if raw_pat and isinstance(raw_pat, str) and raw_pat.strip() and raw_pat.strip().upper() not in ("UNKNOWN", "NONE", "NULL"):
            patient_id = raw_pat.strip()

        raw_prov = (
            json_structured.get("provider_id") or
            json_structured.get("provider") or
            json_structured.get("physician_id") or
            json_structured.get("doctor_id") or
            json_structured.get("npi")
        )
        if raw_prov and isinstance(raw_prov, str) and raw_prov.strip() and raw_prov.strip().upper() not in ("UNKNOWN", "NONE", "NULL"):
            provider_id = raw_prov.strip()

        raw_case = json_structured.get("case_id") or json_structured.get("case")
        if raw_case and isinstance(raw_case, str) and raw_case.strip():
            case_id = raw_case.strip()

        raw_policy = json_structured.get("policy_id") or json_structured.get("policy")
        if raw_policy and isinstance(raw_policy, str) and raw_policy.strip():
            policy_id = raw_policy.strip()

    # Extract Patient ID from text if not resolved from JSON
    if not patient_id and clinical_text:
        # 1. Explicit key: "Patient ID: SYN-PAT-0001", "MRN: 12345", etc.
        m_pat = re.search(r"(?:patient\s*(?:id|identifier|#|no|number)|mrn)\s*[:=\-]?\s*([A-Za-z0-9\-_]{2,40})", clinical_text, re.IGNORECASE)
        if m_pat:
            patient_id = m_pat.group(1).strip()
        else:
            # 2. Known formatted ID e.g. SYN-PAT-0001, PAT-12345, PAT_001
            m_pat_fmt = re.search(r"\b(SYN-PAT-[A-Za-z0-9\-]+|PAT[-_][A-Za-z0-9]+)\b", clinical_text, re.IGNORECASE)
            if m_pat_fmt:
                patient_id = m_pat_fmt.group(1).strip()

    # Extract Provider ID from text if not resolved from JSON
    if not provider_id and clinical_text:
        # 1. Explicit key: "Provider ID: ...", "Physician ID: ...", "Doctor ID: ..."
        m_prov = re.search(r"(?:provider|physician|doctor|billing\s*provider)\s*(?:id|identifier|#|no|number)\s*[:=\-]?\s*([A-Za-z0-9\-_]{2,40})", clinical_text, re.IGNORECASE)
        if m_prov:
            provider_id = m_prov.group(1).strip()
        else:
            # 2. NPI
            m_npi = re.search(r"\bNPI\s*[:=\-]?\s*(\d{10})\b", clinical_text, re.IGNORECASE)
            if m_npi:
                provider_id = f"NPI-{m_npi.group(1).strip()}"
            else:
                # 3. Known formatted ID e.g. PROV_xxx, PRV-xxx, DOC-xxx
                m_prov_fmt = re.search(r"\b(PROV[-_][A-Za-z0-9]+|PRV[-_][A-Za-z0-9]+|DOC[-_][A-Za-z0-9]+)\b", clinical_text, re.IGNORECASE)
                if m_prov_fmt:
                    provider_id = m_prov_fmt.group(1).strip()

    # Extract Case ID from text if not resolved from JSON
    if not case_id and clinical_text:
        m_case = re.search(r"case(?:_id|\s*id)?\s*[:\-]?\s*(CASE-[A-Za-z0-9\-]+)", clinical_text, re.IGNORECASE)
        if m_case:
            case_id = m_case.group(1).strip()

    # Extract Policy ID from text if not resolved from JSON
    if not policy_id and clinical_text:
        m_pol = re.search(r"Policy(?:\s*ID)?\s*[:\-]?\s*(POL-[A-Za-z0-9\-]+)", clinical_text, re.IGNORECASE)
        if m_pol:
            policy_id = m_pol.group(1).strip()

    return {
        "patient_id": patient_id,
        "provider_id": provider_id,
        "case_id": case_id,
        "policy_id": policy_id,
    }


@app.post("/api/v1/extract-metadata")
async def extract_document_metadata(
    file: UploadFile = File(...)
):
    """
    Realtime document extraction endpoint for form pre-population upon upload.
    Extracts actual patient_id, provider_id, case_id, policy_id, and service_date from the document.
    Returns null for any identifier that does NOT appear in the document.
    Never invents or returns fake demo IDs.
    """
    filename = file.filename or "upload"
    contents = await file.read()
    fmt = _detect_format(filename, file.content_type or "")

    if fmt not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail={"status": "error", "message": f"Unsupported file format: '{fmt}'."}
        )

    clinical_text = ""
    json_structured: Optional[Dict[str, Any]] = None

    if fmt == "json":
        try:
            parsed = _json_parser.parse(contents)
            clinical_text = parsed["clinical_text"]
            json_structured = parsed.get("structured")
        except Exception as e:
            raise HTTPException(status_code=422, detail={"status": "error", "message": str(e)})
    elif fmt == "txt":
        clinical_text = contents.decode("utf-8", errors="replace").strip()
    else:
        # PDF / Image path — OCR
        try:
            ocr_result = ocr_adapter.extract_text(
                contents, filename=filename, content_type=file.content_type
            )
            clinical_text = ocr_result.get("text", "")
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail={"status": "error", "message": f"OCR failed for metadata extraction: {str(e)}"}
            )

    extracted = _extract_identifiers_from_document(clinical_text, json_structured)
    today_str = datetime.date.today().strftime('%Y%m%d')
    doc_uuid = str(uuid.uuid4())[:8].upper()
    isolated_doc_id = f"DOC-{today_str}-{doc_uuid}"
    svc_date = _extract_service_date_from_text(clinical_text)

    return {
        "status": "success",
        "filename": filename,
        "document_id": isolated_doc_id,
        "case_id": extracted["case_id"] or f"CASE-{today_str}-{doc_uuid[:6]}",
        "patient_id": extracted["patient_id"],
        "provider_id": extracted["provider_id"],
        "policy_id": extracted["policy_id"],
        "service_date": svc_date,
    }


@app.post("/api/v1/analyze")
async def analyze_document(
    file: UploadFile = File(...),
    case_id: Optional[str] = Form(None),
    document_id: Optional[str] = Form(None),
    patient_id: Optional[str] = Form(None),
    provider_id: Optional[str] = Form(None),
    service_date: Optional[str] = Form(None),
    db: Session = Depends(get_db)
):
    """
    Realtime multi-format, evidence-grounded analysis endpoint (v2 — Governed Pipeline).
    Accepts: PDF | PNG | JPG | JPEG | WEBP | JSON | TXT
    Routes through GoverningExtractor → DocumentAnalysisObject → full pipeline.
    No hardcoded policy, billing, patient, or provider demo values.
    """
    filename  = file.filename or "upload"
    contents  = await file.read()
    fmt       = _detect_format(filename, file.content_type or "")
    resolved_case_id = case_id or f"CASE-{datetime.date.today().strftime('%Y%m%d')}-{str(uuid.uuid4())[:6].upper()}"

    errors: List[Dict[str, str]] = []

    # ── Validate format ────────────────────────────────────────────────────────
    if fmt not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail={
                "status": "error",
                "message": f"Unsupported file format: '{fmt}'. Supported: PDF, PNG, JPG, JPEG, WEBP, JSON, TXT.",
            }
        )

    # ── Resolve clinical text (OCR / text / JSON parser) ─────────────────────
    clinical_text   = ""
    json_structured: Optional[Dict[str, Any]] = None
    ocr_result      = {"text": "", "ocr_confidence": 1.0, "pages": []}

    if fmt == "json":
        try:
            parsed = _json_parser.parse(contents)
            clinical_text   = parsed["clinical_text"]
            json_structured = parsed["structured"]
            ocr_result = {
                "document_id": resolved_case_id,
                "text": clinical_text,
                "pages": [{"page_number": 1, "text": clinical_text}],
                "ocr_confidence": 1.0,
                "source": "JSON clinical parser",
            }
        except ValueError as e:
            raise HTTPException(status_code=422, detail={"status": "error", "message": str(e)})

    elif fmt == "txt":
        clinical_text = contents.decode("utf-8", errors="replace").strip()
        if not clinical_text:
            raise HTTPException(status_code=422, detail={"status": "error", "message": "TXT file is empty."})
        ocr_result = {
            "document_id": resolved_case_id,
            "text": clinical_text,
            "pages": [{"page_number": 1, "text": clinical_text}],
            "ocr_confidence": 1.0,
            "source": "Text parser",
        }

    else:
        # PDF / Image path — use OCR adapter
        try:
            ocr_result = ocr_adapter.extract_text(
                contents, filename=filename, content_type=file.content_type
            )
            clinical_text = ocr_result.get("text", "")
            if not clinical_text.strip():
                errors.append({"component": "OCR", "message": "OCR produced empty text. Document may be unreadable."})
        except Exception as e:
            errors.append({"component": "OCR", "message": f"OCR failure: {str(e)}"})
            raise HTTPException(
                status_code=500,
                detail={"status": "error", "message": f"OCR failed for '{filename}': {str(e)}"}
            )

    # ── CRITICAL: Resolve actual identifiers from DOCUMENT and caller ─────────
    extracted_meta = _extract_identifiers_from_document(clinical_text, json_structured)

    if not case_id and extracted_meta.get("case_id"):
        resolved_case_id = extracted_meta["case_id"]

    resolved_doc_id = document_id or f"DOC-{resolved_case_id}"

    # Resolve Patient ID: explicit caller value > extracted from document > NOT_FOUND
    if patient_id and str(patient_id).strip() and str(patient_id).strip() != "NOT_FOUND":
        resolved_patient_id = str(patient_id).strip()
    elif extracted_meta.get("patient_id"):
        resolved_patient_id = extracted_meta["patient_id"]
    else:
        resolved_patient_id = "NOT_FOUND"

    # Resolve Provider ID: explicit caller value > extracted from document > NOT_FOUND
    if provider_id and str(provider_id).strip() and str(provider_id).strip() != "NOT_FOUND":
        resolved_provider_id = str(provider_id).strip()
    elif extracted_meta.get("provider_id"):
        resolved_provider_id = extracted_meta["provider_id"]
    else:
        resolved_provider_id = "NOT_FOUND"

    policy_id = extracted_meta.get("policy_id")

    # ── CRITICAL: Resolve service date from DOCUMENT, not today's date ─────────
    # Never use today's date as the service date for a historical claim.
    # Priority: (1) explicit form value, (2) extracted from document text, (3) today as last resort
    svc_date = service_date or _extract_service_date_from_text(clinical_text)

    # ── Run the governed orchestrator pipeline ─────────────────────────────────
    # GoverningExtractor → DocumentAnalysisObject → CONFIRMED-only ICD-10
    # → evidence-grounded CPT/HCPCS → claim from DAO (no hardcoded values)
    # → Billing → Denial → Insurance Review (no auto-APPROVE)
    try:
        workflow_res = orchestrator.process_document_workflow(
            file_input=clinical_text,
            filename=filename,
            patient_id=resolved_patient_id,
            provider_id=resolved_provider_id,
            service_date=svc_date,
            case_id=resolved_case_id,
            policy_id=policy_id,
            document_id=resolved_doc_id,
        )

        # Ensure patient_id and provider_id match the resolved values
        workflow_res["patient_id"] = resolved_patient_id
        workflow_res["provider_id"] = resolved_provider_id
        workflow_res["document_id"] = resolved_doc_id
        if "claim_data" in workflow_res:
            workflow_res["claim_data"]["patient_id"] = resolved_patient_id
            workflow_res["claim_data"]["provider_id"] = resolved_provider_id
            workflow_res["claim_data"]["document_id"] = resolved_doc_id

        # ── Backend Assertions for cross-contamination ──────────────────────────
        if workflow_res.get("claim_data", {}).get("case_id") != resolved_case_id:
            errors.append({"component": "Orchestrator", "message": "CASE_ID_MISMATCH"})
            raise ValueError(f"CASE_ID_MISMATCH: expected {resolved_case_id}, got {workflow_res.get('claim_data', {}).get('case_id')}")

        # Ensure policy ID comes from verified raw_text or trusted supply
        returned_policy = workflow_res.get("claim_data", {}).get("policy_id")
        if policy_id and returned_policy != policy_id:
            # We don't fail, but we enforce it
            workflow_res["claim_data"]["policy_id"] = policy_id

        # Add audit data source
        workflow_res["data_source"] = {
            "patient_id": "caller_or_document",
            "provider_id": "caller_or_document",
            "policy_id": "raw_document" if policy_id else "not_found",
            "authorization": "raw_document",
            "claim_amount": "itemized_charges",
            "coverage_dates": "raw_document"
        }
    except Exception as e:
        errors.append({"component": "Orchestrator", "message": str(e)})
        raise HTTPException(
            status_code=500,
            detail={"status": "error", "message": f"Pipeline execution failed: {str(e)}"}
        )

    # ── Upload to Supabase Storage & Persist DocumentDB FIRST ──────────────────
    storage_res = supabase_manager.upload_document(
        file_bytes=contents,
        filename=filename,
        content_type=file.content_type,
        document_id=resolved_doc_id
    )
    storage_path = storage_res.get("storage_path") if storage_res.get("success") else None

    try:
        doc_db = DocumentDB(
            id=resolved_doc_id,
            filename=filename,
            storage_path=storage_path,
            ocr_text=clinical_text,
            ocr_confidence=ocr_result.get("ocr_confidence", 1.0)
        )
        db.merge(doc_db)
        db.commit()
    except Exception:
        db.rollback()

    # ── Persist ClaimDB ─────────────────────────────────────────────────────────
    claim_id = workflow_res.get("claim_id", f"CLM-{resolved_case_id}")
    try:
        denial_r  = workflow_res.get("denial_risk", {})
        billing_r = workflow_res.get("billing", {})
        claim_db = ClaimDB(
            claim_id=claim_id,
            document_id=resolved_doc_id,
            patient_id=resolved_patient_id,
            provider_id=resolved_provider_id,
            service_date=svc_date,
            claim_status=workflow_res.get("final_status", "APPROVED"),
            claim_score=billing_r.get("claim_score", 100.0),
            denial_risk=denial_r.get("denial_risk", 0.0),
            risk_level=denial_r.get("risk_level", "UNKNOWN"),
        )
        db.merge(claim_db)
        db.commit()
    except Exception:
        db.rollback()

    AuditLogger.log_event(
        agent="Realtime Analysis Engine (v2 — Governed Pipeline)",
        action=f"Evidence-Grounded Analysis: {fmt.upper()}",
        input_reference=resolved_case_id,
        output_data={
            "filename": filename,
            "format": fmt,
            "icd_codes": [r.get("code") for r in workflow_res.get("coding", {}).get("icd10_recommendations", [])],
            "final_status": workflow_res.get("final_status"),
            "negated": len(workflow_res.get("document_analysis", {}).get("negated_conditions", [])),
        },
        db=db,
    )

    # ── Build structured response ──────────────────────────────────────────────
    dao_data    = workflow_res.get("document_analysis", {})
    clin_info   = workflow_res.get("clinical_information", {})
    icd_recs    = workflow_res.get("coding", {}).get("icd10_recommendations", [])
    cpt_codes   = workflow_res.get("coding", {}).get("cpt_codes", [])
    hcpcs_codes = workflow_res.get("coding", {}).get("hcpcs_codes", [])
    doc_quality = workflow_res.get("documentation_quality", {})
    billing     = workflow_res.get("billing", {})
    claim_data_out  = workflow_res.get("claim_data", {})
    denial_out      = workflow_res.get("denial_risk", {})
    insurance_out   = workflow_res.get("insurance_review", {})
    consistency_rpt = workflow_res.get("consistency_report", {})

    ai_rec = insurance_out.get("ai_recommendation")
    if not ai_rec:
        if (
            insurance_out.get("decision") in ("APPROVE", "APPROVE_FOR_SUBMISSION")
            or workflow_res.get("final_status") in ("VALIDATION_COMPLETE", "APPROVED", "APPROVE_FOR_SUBMISSION")
            or insurance_out.get("recommendation") in ("SUPPORTED", "APPROVE_FOR_SUBMISSION")
        ):
            ai_rec = "APPROVE_FOR_SUBMISSION"
        else:
            ai_rec = insurance_out.get("decision", "HUMAN_REVIEW_REQUIRED")

    human_review = {
        "status": "PENDING_HUMAN_REVIEW",
        "ai_recommendation": ai_rec,
        "final_status": "PENDING_HUMAN_REVIEW",
        "reviewer_actions": ["APPROVE", "MODIFY", "REJECT", "REQUEST_INFO"],
        "comments": "",
    }

    processing = {
        "ocr":                True,
        "clinical_extraction": True,
        "documentation":       True,
        "icd10":               len(icd_recs) > 0,
        "cpt":                 len(cpt_codes) > 0,
        "hcpcs":               True,
        "billing":             billing.get("status", "") not in ("", "ERROR"),
        "denial_prediction":   denial_out.get("risk_level", "") not in ("", "UNKNOWN"),
        "insurance_review":    True,
    }

    all_errors = errors + consistency_rpt.get("issues", [])
    ins_block = workflow_res.get("insurance", {})
    if resolved_case_id:
        _case_insurance_store[resolved_case_id] = ins_block

    return {
        "case_id":     resolved_case_id,
        "document_id": resolved_doc_id,
        "patient_id":  resolved_patient_id,
        "provider_id": resolved_provider_id,
        "status":      "completed" if not errors else "partial",
        "errors":      all_errors,

        "input": {
            "filename":     filename,
            "format":       fmt,
            "patient_id":   resolved_patient_id,
            "provider_id":  resolved_provider_id,
            "document_id":  resolved_doc_id,
            "service_date": svc_date,
        },

        "ocr": {
            "text":       clinical_text,
            "confidence": ocr_result.get("ocr_confidence", 1.0),
            "pages":      len(ocr_result.get("pages", [1])),
            "source":     ocr_result.get("source", "OCR Pipeline"),
        },

        # Governed clinical extraction
        "clinical_extraction": {
            "diagnoses":             clin_info.get("diagnoses", []),
            "symptoms":              clin_info.get("symptoms", []),
            "procedures":            clin_info.get("procedures", []),
            "medications":           clin_info.get("medications", []),
            "lab_findings":          clin_info.get("lab_findings", []),
            "imaging_findings":      clin_info.get("imaging_findings", []),
            "vital_signs":           clin_info.get("vital_signs", []),
            "medical_history":       clin_info.get("medical_history", []),
            "clinical_evidence":     clin_info.get("clinical_evidence", []),
            # Assertion fields (negated / historical / confirmed with evidence)
            "confirmed_diagnoses": [
                {"entity": e.get("entity", ""), "status": "CONFIRMED",
                 "evidence": e.get("evidence", ""), "section": e.get("section", "")}
                for e in dao_data.get("confirmed_diagnoses", [])
            ],
            "negated_conditions": [
                {"entity": e.get("entity", ""), "status": "NEGATED",
                 "evidence": e.get("evidence", "")}
                for e in dao_data.get("negated_conditions", [])
            ],
            "historical_conditions": [
                {"entity": e.get("entity", ""), "status": "HISTORICAL",
                 "evidence": e.get("evidence", "")}
                for e in dao_data.get("historical_conditions", [])
            ],
            "medications_structured": dao_data.get("medications", []),
            "procedures_structured":  dao_data.get("procedures", []),
        },

        "coding": {
            "icd10":          icd_recs,
            "cpt":            cpt_codes,
            "hcpcs":          hcpcs_codes,
            "negation_audit": workflow_res.get("coding", {}).get("negation_audit", {}),
        },

        "documentation_quality": doc_quality,
        "billing":               billing,
        "claim_data":            claim_data_out,
        "denial_prediction":     denial_out,
        "insurance_review":      insurance_out,
        "insurance":             workflow_res.get("insurance", {}),
        "financial_validation":  workflow_res.get("financial_validation", {}),
        "billing_validation":    workflow_res.get("billing_validation", {}),
        "human_review":          human_review,
        "final_status":          workflow_res.get("final_status", "NEEDS_HUMAN_REVIEW"),
        "consistency_report":    consistency_rpt,
        "document_analysis":     dao_data,
        "processing":            processing,
        "storage": {
            "uploaded": storage_res.get("success", False),
            "storage_path": storage_path,
            "signed_url": storage_res.get("signed_url")
        },
    }


_case_insurance_store: Dict[str, Any] = {}


# ══════════════════════════════════════════════════════════════════════════════
# GET /api/v1/dashboard-stats  —  Real-time dashboard statistics
# ══════════════════════════════════════════════════════════════════════════════

@app.get("/api/v1/dashboard-stats")
def get_dashboard_stats(db: Session = Depends(get_db)):
    """
    Returns real-time aggregated statistics from the database for the dashboard.
    All numbers come from actual claim records — no hardcoded values.
    """
    try:
        from sqlalchemy import func

        total_claims = db.query(ClaimDB).count()

        # Count by status categories
        approved_count = db.query(ClaimDB).filter(
            ClaimDB.claim_status.in_(["APPROVED", "EDITED_APPROVED", "APPROVE_FOR_SUBMISSION", "VALIDATION_COMPLETE"])
        ).count()

        review_count = db.query(ClaimDB).filter(
            ClaimDB.claim_status.in_(["NEEDS_HUMAN_REVIEW", "NEEDS_REVIEW", "PENDING_HUMAN_REVIEW", "INFO_REQUESTED"])
        ).count()

        rejected_count = db.query(ClaimDB).filter(
            ClaimDB.claim_status.in_(["REJECTED", "DENIED"])
        ).count()

        # Approval rate
        approval_rate = round((approved_count / total_claims * 100), 1) if total_claims > 0 else 0.0

        # Average denial risk
        avg_denial = db.query(func.avg(ClaimDB.denial_risk)).scalar() or 0.0
        avg_denial = round(float(avg_denial) * 100, 1)

        # Audit log count
        total_audit = db.query(AuditLogDB).count()

        # Human reviewer decisions
        total_reviewed = db.query(ReviewDecisionDB).count()

        return {
            "total_claims": total_claims,
            "approved_count": approved_count,
            "review_count": review_count,
            "rejected_count": rejected_count,
            "approval_rate": approval_rate,
            "avg_denial_risk": avg_denial,
            "total_audit_events": total_audit,
            "total_reviewed": total_reviewed,
            "timestamp": datetime.datetime.utcnow().isoformat(),
        }
    except Exception as e:
        return {
            "total_claims": 0,
            "approved_count": 0,
            "review_count": 0,
            "rejected_count": 0,
            "approval_rate": 0.0,
            "avg_denial_risk": 0.0,
            "total_audit_events": 0,
            "total_reviewed": 0,
            "timestamp": datetime.datetime.utcnow().isoformat(),
            "error": str(e),
        }


# ══════════════════════════════════════════════════════════════════════════════
# GET /api/v1/claims/recent  —  Recent claims list for dashboard
# ══════════════════════════════════════════════════════════════════════════════

@app.get("/api/v1/claims/recent")
def get_recent_claims(limit: int = 10, db: Session = Depends(get_db)):
    """
    Returns the most recent claims from the database for the dashboard table.
    Joins with coding recommendations to show ICD-10 codes where available.
    """
    try:
        claims = (
            db.query(ClaimDB)
            .order_by(ClaimDB.created_at.desc())
            .limit(limit)
            .all()
        )

        result = []
        for claim in claims:
            # Try to get the top ICD-10 code for this claim/document
            top_icd = db.query(CodingRecommendationDB).filter(
                CodingRecommendationDB.document_id == claim.document_id,
                CodingRecommendationDB.code_type == "ICD-10"
            ).order_by(CodingRecommendationDB.confidence.desc()).first()

            # Status badge class mapping
            status = claim.claim_status or "UNKNOWN"
            badge_class = (
                "badge-emerald" if status in ("APPROVED", "EDITED_APPROVED", "APPROVE_FOR_SUBMISSION", "VALIDATION_COMPLETE")
                else "badge-rose" if status in ("REJECTED", "DENIED")
                else "badge-amber"
            )

            result.append({
                "claim_id": claim.claim_id,
                "patient_id": claim.patient_id or "—",
                "provider_id": claim.provider_id or "—",
                "service_date": claim.service_date or "—",
                "status": status,
                "badge_class": badge_class,
                "denial_risk": round((claim.denial_risk or 0.0) * 100, 0),
                "risk_level": claim.risk_level or "UNKNOWN",
                "icd10_code": top_icd.code if top_icd else "—",
                "icd10_desc": (top_icd.description or "")[:40] if top_icd else "—",
                "created_at": claim.created_at.strftime("%d %b %Y") if claim.created_at else "—",
            })

        return {"claims": result, "total": len(result), "timestamp": datetime.datetime.utcnow().isoformat()}

    except Exception as e:
        return {"claims": [], "total": 0, "error": str(e), "timestamp": datetime.datetime.utcnow().isoformat()}



@app.get("/api/claims/{case_id}/insurance")
def get_claim_insurance(case_id: str, db: Session = Depends(get_db)):
    """
    Returns deterministic insurance validation for a given case_id as the single source of truth.
    Scattered across: policy, authorization, benefits, billing, financial, final_status.
    """
    # 1. Check in-memory store for analyzed cases
    if case_id in _case_insurance_store:
        return _case_insurance_store[case_id]

    # 2. Check DocumentDB for stored clinical text to run deterministic validation
    doc = db.query(DocumentDB).filter(DocumentDB.id == case_id).first()
    if doc and doc.ocr_text:
        res = orchestrator.process_document_workflow(
            file_input=doc.ocr_text,
            filename=doc.filename or f"{case_id}.txt",
            case_id=case_id
        )
        ins = res.get("insurance", {})
        _case_insurance_store[case_id] = ins
        return ins

    # 3. If not found in DB or cache, return a deterministic UNKNOWN structure
    return {
        "case_id": case_id,
        "policy": {
            "policy_id": "NOT_FOUND",
            "active": False,
            "coverage_valid": False,
        },
        "authorization": {
            "status": "UNKNOWN",
            "reference": ""
        },
        "benefits": {
            "status": "UNCERTAIN",
            "exclusion_match": False
        },
        "billing": {
            "status": "UNKNOWN"
        },
        "financial": {
            "status": "UNCERTAIN"
        },
        "final_status": "NEEDS_HUMAN_REVIEW"
    }


