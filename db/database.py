"""
Database Engine & ORM Schemas for MediCodeAI
Supports SQLite (local dev default) and PostgreSQL (production).
"""

import os
import datetime
from typing import Generator
from dotenv import load_dotenv
from sqlalchemy import create_engine, Column, String, Integer, Float, Text, DateTime, JSON, ForeignKey, Boolean
from sqlalchemy.orm import declarative_base, sessionmaker, relationship

# Load environment variables from .env file
load_dotenv()

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if not DATABASE_URL or "[YOUR-PASSWORD]" in DATABASE_URL or "[PROJECT-REF]" in DATABASE_URL:
    DATABASE_URL = "sqlite:///./medicodeai.db"

# Handle Supabase / cloud provider postgres format (postgres:// -> postgresql://)
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

# Connection parameters: SQLite vs Cloud PostgreSQL (Supabase)
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine_kwargs = {"connect_args": connect_args}

if not DATABASE_URL.startswith("sqlite"):
    engine_kwargs.update({
        "pool_pre_ping": True,
        "pool_recycle": 300,
        "pool_size": 10,
        "max_overflow": 20,
    })

engine = create_engine(DATABASE_URL, **engine_kwargs)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class DocumentDB(Base):
    __tablename__ = "documents"

    id = Column(String, primary_key=True, index=True)
    filename = Column(String, nullable=True)
    storage_path = Column(String, nullable=True)
    ocr_text = Column(Text, nullable=True)
    ocr_confidence = Column(Float, default=0.90)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    clinical_record = relationship("ClinicalRecordDB", back_populates="document", uselist=False)
    claim = relationship("ClaimDB", back_populates="document", uselist=False)


class ClinicalRecordDB(Base):
    __tablename__ = "clinical_records"

    id = Column(String, primary_key=True, index=True)
    document_id = Column(String, ForeignKey("documents.id"))
    diagnoses = Column(JSON, default=list)
    symptoms = Column(JSON, default=list)
    procedures = Column(JSON, default=list)
    medications = Column(JSON, default=list)
    lab_findings = Column(JSON, default=list)
    clinical_evidence = Column(JSON, default=list)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    document = relationship("DocumentDB", back_populates="clinical_record")


class CodingRecommendationDB(Base):
    __tablename__ = "coding_recommendations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    document_id = Column(String, index=True)
    code = Column(String, index=True)
    code_type = Column(String, default="ICD-10") # ICD-10, CPT, HCPCS
    description = Column(Text)
    confidence = Column(Float)
    evidence = Column(JSON, default=list)
    reason = Column(Text, nullable=True)
    warnings = Column(JSON, default=list)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class ClaimDB(Base):
    __tablename__ = "claims"

    claim_id = Column(String, primary_key=True, index=True)
    document_id = Column(String, ForeignKey("documents.id"))
    patient_id = Column(String, default="PAT_1001")
    provider_id = Column(String, default="PROV_501")
    service_date = Column(String)
    claim_status = Column(String, default="NEEDS_REVIEW")
    claim_score = Column(Float, default=100.0)
    denial_risk = Column(Float, default=0.0)
    risk_level = Column(String, default="LOW")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    document = relationship("DocumentDB", back_populates="claim")


class ClaimValidationDB(Base):
    __tablename__ = "claim_validation"

    id = Column(Integer, primary_key=True, autoincrement=True)
    claim_id = Column(String, index=True)
    status = Column(String)
    score = Column(Float)
    errors = Column(JSON, default=list)
    warnings = Column(JSON, default=list)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class InsuranceReviewDB(Base):
    __tablename__ = "insurance_reviews"

    id = Column(Integer, primary_key=True, autoincrement=True)
    claim_id = Column(String, index=True)
    decision = Column(String)
    policy_status = Column(String)
    documentation_status = Column(String)
    risk_flags = Column(JSON, default=list)
    reason = Column(Text)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class ReviewDecisionDB(Base):
    __tablename__ = "review_decisions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    claim_id = Column(String, index=True)
    reviewer_action = Column(String) # APPROVED, REJECTED, EDITED, REQUEST_INFO
    edited_code = Column(String, nullable=True)
    reviewer_comments = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class AuditLogDB(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    agent = Column(String, index=True)
    action = Column(String)
    timestamp = Column(DateTime, default=datetime.datetime.utcnow)
    input_reference = Column(String, nullable=True)
    output_summary = Column(Text, nullable=True)
    recommendation = Column(Text, nullable=True)
    reviewer_decision = Column(String, nullable=True)


def init_db():
    Base.metadata.create_all(bind=engine)
    # Ensure backward-compatible schema migration (e.g. storage_path)
    try:
        from sqlalchemy import text, inspect
        with engine.connect() as conn:
            inspector = inspect(conn)
            if "documents" in inspector.get_table_names():
                columns = [c["name"] for c in inspector.get_columns("documents")]
                if "storage_path" not in columns:
                    conn.execute(text("ALTER TABLE documents ADD COLUMN storage_path VARCHAR"))
                    conn.commit()
    except Exception:
        pass


def get_db() -> Generator:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
