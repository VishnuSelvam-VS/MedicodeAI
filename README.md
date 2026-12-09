# MediCodeAI — Medical Coder and Reviewer Assistant for MediClaims

> **Final Year Engineering Project · Second Review**  
> Department of Artificial Intelligence & Machine Learning  
> Rajalakshmi Engineering College (Autonomous), Thandalam, Chennai – 602105

---

## 👥 Project Team

| Name | Roll Number | Programme |
|------|------------|-----------|
| Vijay R | 231501183 | B.Tech AI & ML |
| Vishnu Selvam A | 231501186 | B.Tech AI & ML |
| Santhosh Ragavendra T J | 231501508 | B.Tech AI & ML |

**Project Guide:** Dr. J. Jasmine Gabriel — Associate Professor, Dept. of AI & ML

---

## 📌 Project Description

**MediCodeAI** is an intelligent, end-to-end multi-agent healthcare claims intelligence system that integrates:
- **Biomedical OCR** (TrOCR / CRNN) for scanning medical documents
- **BioClinicalBERT + FAISS** for ICD-10-CM code classification (CDC FY2027 validated)
- **NCCI rule engine** for claim bundling validation (Modifier -25, -59)
- **Random Forest / XGBoost denial predictor** for insurance claim risk scoring
- **Insurance Review Agent** for medical necessity and payer policy decisions
- **FastAPI backend** + interactive 10-step web dashboard

---

## 🏗️ Full System Architecture

```
MEDICAL REPORT (PDF / PNG / JPG / TXT / Handwritten)
    ↓
Phase 1:  OCR Ingestion Adapter          [integrations/ocr/]
          (TrOCR / CRNN / PyTesseract via OCR model repo)
    ↓
Phase 2:  Clinical Information Extraction [clinical_extractor/]
          Diagnoses · Symptoms · Procedures · Medications ·
          Lab findings · Imaging · Evidence sentences
    ↓
Phase 3:  Documentation Quality Engine   [documentation_engine/]
          Completeness score 0–100 · Missing element detection ·
          Contradiction flags · Doctor clarification queries
    ↓
Phase 4:  ICD-10-CM Classification       [integrations/icd10/]
Phase 5:  CPT / HCPCS Procedure Coding  [integrations/cpt_hcpcs/]
          BioClinicalBERT + FAISS · CDC FY2027 KB validation ·
          Exact clinical evidence sentences · Confidence scores
    ↓
Phase 6:  Claim Billing Construction     [agents/billing_agent/]
          CMS-1500 (ASC X12 837P) line items · Header validation ·
          ICD-CPT consistency checks · Duplicate claim detection
    ↓
Phase 7:  NCCI Bundling Rule Validation  [agents/billing_agent/]
          Modifier -25 (E/M + Surgery) · Modifier -59 (bundled procedures)
    ↓
Phase 8:  Denial Risk Prediction ML      [denial_prediction/]
          Random Forest classifier (scikit-learn) · LOW / MEDIUM / HIGH ·
          Specific risk factor identification
    ↓
Phase 9:  Insurance Review Agent         [agents/review_agent/]
          Policy eligibility · Medical necessity (LCD/NCD) ·
          Prior authorization · Benefit coverage · APPROVE / REQUEST INFO / FLAG
    ↓
Phase 10: Multi-Agent Orchestrator       [agents/orchestrator.py]
    ↓
Phase 11: Certified Human Reviewer      [Human-in-the-Loop]
          Approve codes · Edit ICD/CPT · Request documentation · Flag risk
    ↓
Phase 12: FastAPI Backend               [app/]
Phase 13: Interactive 10-Step Claims UI [frontend/]
Phase 14: Database ORM (SQLite/PG)     [db/]
Phase 15: Governance Audit Trail       [audit/]
```

---

## 🌟 Key Features

1. **Modular Integration Adapters** — `OCRAdapter` and `ICD10Adapter` decouple the backend from OCR engines and classifier internals
2. **Clinical Entity Extraction** — Structured Pydantic JSON output for diagnoses, symptoms, procedures, medications, labs, imaging, dates, evidence spans
3. **Deterministic Documentation Quality Engine** — Rule-based completeness scoring (0–100) without LLM hallucination
4. **CDC FY2027 ICD-10-CM Evidence Layer** — Top code recommendations with exact clinical evidence sentences and FY2027 billability validation
5. **Claim Billing Rule Validation** — NCCI edit checks, ICD-CPT consistency, claim scoring
6. **Denial Risk Prediction** — Random Forest (scikit-learn) predicting LOW / MEDIUM / HIGH risk with specific risk factors
7. **Insurance Review Decision Support** — Policy eligibility, medical necessity, prior auth, benefit coverage evaluation
8. **Human Reviewer Workspace** — Certified coders approve/edit AI recommendations before final claim status
9. **Governance Audit Logging** — Complete timestamped audit trail (agent, action, input ref, output, recommendation, reviewer decision)
10. **10-Step Interactive Claims UI** — Live dashboard with step-by-step workflow, code boxes, evidence display, review controls

---

## 📂 Repository Structure

```
MedicodeAI/
├── agents/
│   ├── billing_agent/          # Phase 6 & 7: CMS-1500 Builder + NCCI Rule Validator
│   ├── coding_agent/           # Phase 4 & 5: ICD-10/CPT/HCPCS code assignment
│   ├── insurance_claims_agent/ # Phase 9: Insurance review + eligibility agent
│   ├── review_agent/           # Phase 9: Policy review decision agent
│   └── orchestrator.py         # Phase 10: Multi-agent pipeline orchestrator
├── app/
│   ├── main.py                 # Phase 12: FastAPI entrypoint + static UI router
│   └── schemas.py              # Pydantic request/response schemas
├── audit/
│   └── logger.py               # Phase 15: Governance audit logger (DB + console)
├── clinical_extractor/         # Phase 2: Clinical entity extraction engine
├── datasets/
│   ├── medical_reports/        # 30 synthetic medical reports (JSON + TXT)
│   ├── claims/                 # 30 synthetic claim records (claims.json)
│   ├── insurance_policies/     # Synthetic insurance policies (policies.json)
│   ├── cpt_hcpcs/              # CPT/HCPCS demo knowledge base
│   └── demo_cases.json         # 5 polished demo cases for presentation
├── db/
│   └── database.py             # Phase 14: SQLAlchemy ORM (SQLite + PostgreSQL)
├── denial_prediction/          # Phase 8: Random Forest denial risk predictor
├── documentation_engine/       # Phase 3: Documentation quality engine
├── frontend/
│   ├── index.html              # 10-Step Claim Processing Dashboard
│   ├── styles.css              # Glassmorphism styling
│   └── app.js                  # Frontend application + API integration
├── integrations/
│   ├── ocr/                    # OCR Model adapter (wraps OCR model repo)
│   ├── icd10/                  # ICD-10 Engine adapter (wraps icd-10 model repo)
│   ├── coding/                 # Coding workflow integration
│   ├── cpt_hcpcs/              # Procedure coder module
│   └── json_parser/            # OCR JSON output parser
├── scripts/                    # Utility and setup scripts
├── tests/
│   └── test_end_to_end.py      # 18 test cases (10 medical + 8 workflow scenarios)
├── Dockerfile
├── requirements.txt
└── README.md
```

---

## 🧪 Demonstration Cases

| Demo | Condition | ICD-10 | Key Scenario | Expected Decision |
|------|-----------|--------|-------------|-------------------|
| DEMO 1 | Dengue Fever | A90 | Complete valid claim · NS1 positive | Low Denial Risk (18%) — APPROVE |
| DEMO 2 | Type 2 Diabetes | E11.9 | HbA1c 8.8% · Metformin prescribed | Low Denial Risk (15%) — APPROVE |
| DEMO 3 | Pneumonia | J18.9 | Missing chest X-ray documentation | Quality Score 45/100 — REQUEST INFO |
| DEMO 4 | Fracture | K37 | Appendectomy billed without diagnosis | Billing Mismatch — High Risk (72%) — FLAG |
| DEMO 5 | Non-Covered | — | Treatment under expired policy | Expired Policy — High Risk (85%) — FLAG |

---

## 💻 Installation & Running

### Prerequisites
- Python 3.10+
- Tesseract OCR accessible in PATH or via binary path

### 1. Install Dependencies
```bash
py -3.10 -m pip install -r requirements.txt
```

### 2. Run End-to-End Test Suite (18 Test Cases)
```bash
py -3.10 tests/test_end_to_end.py
```

### 3. Launch FastAPI Backend + Web Dashboard
```bash
py -3.10 -m uvicorn app.main:app --reload --port 8000
```

Then open:
- **Interactive 10-Step Dashboard:** [http://127.0.0.1:8000](http://127.0.0.1:8000)
- **FastAPI OpenAPI Docs:** [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

### 4. Run via Docker
```bash
docker build -t medicodeai .
docker run -p 8000:8000 medicodeai
```

---

## 🔗 External Module Dependencies

| Module | Repo Location | Integration Point |
|--------|--------------|------------------|
| **OCR Model** | `../OCR model/` | `integrations/ocr/` → `OCRAdapter` |
| **ICD-10 Model** | `../icd-10 model/` | `integrations/icd10/` → `ICD10Adapter` |
| **Insurance Dataset** | `../MediCodeAI_10000_Medical_Insurance_Dataset/` | `denial_prediction/` training data |

---

## 🔮 Known Limitations & Future Enhancements

1. **CPT/HCPCS Coverage** — Currently powered by a synthetic demo KB; can be extended with official AMA CPT licensed database for commercial use
2. **LLM Explanations** — Integration of fine-tuned LLaMA-3 / BioMistral for natural language physician clarification queries
3. **EDI 837 Output** — Direct X12 EDI 837P claim format generation for electronic clearinghouse submission
4. **Multi-Payer Policy Engine** — Extended to handle Medicare, Medicaid, and commercial payer policy rule variations

---

## ⚠️ Disclaimer

All patient names, medical records, claims, and insurance policies used for demonstration and testing are 100% synthetic data generated for academic evaluation. MediCodeAI does **NOT** perform medical diagnosis, replace certified human medical coders, or submit insurance claims automatically without certified human review.
