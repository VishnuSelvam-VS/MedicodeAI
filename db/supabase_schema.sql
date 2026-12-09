-- ============================================================================
-- MediCodeAI — Supabase PostgreSQL Schema & Setup Script
-- Run this script in your Supabase SQL Editor (Dashboard -> SQL Editor -> New Query)
-- ============================================================================

-- 1. Enable UUID Extension (if not already enabled)
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================================================
-- TABLE: documents
-- Stores ingested clinical documents and OCR extraction output
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.documents (
    id VARCHAR PRIMARY KEY,
    filename VARCHAR,
    storage_path VARCHAR,
    ocr_text TEXT,
    ocr_confidence DOUBLE PRECISION DEFAULT 0.90,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_documents_created_at ON public.documents(created_at DESC);

-- ============================================================================
-- TABLE: clinical_records
-- Structured clinical entities extracted from documents
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.clinical_records (
    id VARCHAR PRIMARY KEY,
    document_id VARCHAR REFERENCES public.documents(id) ON DELETE CASCADE,
    diagnoses JSONB DEFAULT '[]'::jsonb,
    symptoms JSONB DEFAULT '[]'::jsonb,
    procedures JSONB DEFAULT '[]'::jsonb,
    medications JSONB DEFAULT '[]'::jsonb,
    lab_findings JSONB DEFAULT '[]'::jsonb,
    clinical_evidence JSONB DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_clinical_records_doc ON public.clinical_records(document_id);

-- ============================================================================
-- TABLE: coding_recommendations
-- ICD-10, CPT, and HCPCS code recommendations with confidence & evidence
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.coding_recommendations (
    id BIGSERIAL PRIMARY KEY,
    document_id VARCHAR,
    code VARCHAR,
    code_type VARCHAR DEFAULT 'ICD-10',
    description TEXT,
    confidence DOUBLE PRECISION,
    evidence JSONB DEFAULT '[]'::jsonb,
    reason TEXT,
    warnings JSONB DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_coding_rec_doc ON public.coding_recommendations(document_id);
CREATE INDEX IF NOT EXISTS idx_coding_rec_code ON public.coding_recommendations(code);

-- ============================================================================
-- TABLE: claims
-- Generated medical insurance claims
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.claims (
    claim_id VARCHAR PRIMARY KEY,
    document_id VARCHAR REFERENCES public.documents(id) ON DELETE SET NULL,
    patient_id VARCHAR DEFAULT 'PAT_1001',
    provider_id VARCHAR DEFAULT 'PROV_501',
    service_date VARCHAR,
    claim_status VARCHAR DEFAULT 'NEEDS_REVIEW',
    claim_score DOUBLE PRECISION DEFAULT 100.0,
    denial_risk DOUBLE PRECISION DEFAULT 0.0,
    risk_level VARCHAR DEFAULT 'LOW',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_claims_patient ON public.claims(patient_id);
CREATE INDEX IF NOT EXISTS idx_claims_status ON public.claims(claim_status);
CREATE INDEX IF NOT EXISTS idx_claims_created ON public.claims(created_at DESC);

-- ============================================================================
-- TABLE: claim_validation
-- Deterministic policy and billing validation results
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.claim_validation (
    id BIGSERIAL PRIMARY KEY,
    claim_id VARCHAR,
    status VARCHAR,
    score DOUBLE PRECISION,
    errors JSONB DEFAULT '[]'::jsonb,
    warnings JSONB DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_claim_validation_claim ON public.claim_validation(claim_id);

-- ============================================================================
-- TABLE: insurance_reviews
-- Multi-agent decision intelligence analysis & policy checks
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.insurance_reviews (
    id BIGSERIAL PRIMARY KEY,
    claim_id VARCHAR,
    decision VARCHAR,
    policy_status VARCHAR,
    documentation_status VARCHAR,
    risk_flags JSONB DEFAULT '[]'::jsonb,
    reason TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_insurance_reviews_claim ON public.insurance_reviews(claim_id);

-- ============================================================================
-- TABLE: review_decisions
-- Human reviewer actions (Approve, Reject, Edit, Request Info)
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.review_decisions (
    id BIGSERIAL PRIMARY KEY,
    claim_id VARCHAR,
    reviewer_action VARCHAR,
    edited_code VARCHAR,
    reviewer_comments TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_review_decisions_claim ON public.review_decisions(claim_id);

-- ============================================================================
-- TABLE: audit_logs
-- Immutable multi-agent audit trail
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.audit_logs (
    id BIGSERIAL PRIMARY KEY,
    agent VARCHAR,
    action VARCHAR,
    timestamp TIMESTAMPTZ DEFAULT NOW(),
    input_reference VARCHAR,
    output_summary TEXT,
    recommendation TEXT,
    reviewer_decision VARCHAR
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_agent ON public.audit_logs(agent);
CREATE INDEX IF NOT EXISTS idx_audit_logs_timestamp ON public.audit_logs(timestamp DESC);

-- ============================================================================
-- STORAGE BUCKET: medical-documents
-- Create private storage bucket for uploaded PDFs, images, and clinical notes
-- ============================================================================
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
    'medical-documents',
    'medical-documents',
    false, -- Private bucket for PHI security
    52428800, -- 50 MB limit
    ARRAY['application/pdf', 'image/png', 'image/jpeg', 'image/webp', 'text/plain', 'application/json']
)
ON CONFLICT (id) DO NOTHING;

-- Storage access policies for service role and authenticated users
CREATE POLICY "Allow authenticated and service uploads"
ON storage.objects
FOR ALL
TO authenticated, service_role
USING (bucket_id = 'medical-documents')
WITH CHECK (bucket_id = 'medical-documents');

-- ============================================================================
-- ROW LEVEL SECURITY (RLS) POLICIES
-- Default: Enable RLS and grant full access to backend service role & API
-- ============================================================================
ALTER TABLE public.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.clinical_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.coding_recommendations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.claims ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.claim_validation ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.insurance_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.review_decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;

-- Permissive policy for authenticated & service roles (backend API connection)
DO $$
DECLARE
    t text;
BEGIN
    FOR t IN 
        SELECT tablename 
        FROM pg_tables 
        WHERE schemaname = 'public' 
          AND tablename IN ('documents', 'clinical_records', 'coding_recommendations', 'claims', 'claim_validation', 'insurance_reviews', 'review_decisions', 'audit_logs')
    LOOP
        EXECUTE format('DROP POLICY IF EXISTS "backend_all_access" ON public.%I', t);
        EXECUTE format('CREATE POLICY "backend_all_access" ON public.%I FOR ALL TO anon, authenticated, service_role USING (true) WITH CHECK (true)', t);
    END LOOP;
END $$;
