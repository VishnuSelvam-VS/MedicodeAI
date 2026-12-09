"""
Synthetic Medical Dataset Generator for MediCodeAI (Phase 2, 3, 4, 6)
Generates 30 realistic, fully synthetic medical reports, claims, insurance policies, and expected outputs.
ALL DATA IS STRICTLY SYNTHETIC / DEMO DATA FOR ACADEMIC EVALUATION.
"""

import os
import json
from pathlib import Path

DATASETS_DIR = Path("datasets")
REPORTS_DIR = DATASETS_DIR / "medical_reports"
CLAIMS_DIR = DATASETS_DIR / "claims"
POLICIES_DIR = DATASETS_DIR / "insurance_policies"
EXPECTED_DIR = DATASETS_DIR / "expected_outputs"

for d in [REPORTS_DIR, CLAIMS_DIR, POLICIES_DIR, EXPECTED_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# 30 Synthetic Case Definitions
SYNTHETIC_CASES = [
    {
        "case_id": "CASE_001",
        "condition": "Dengue",
        "patient_name": "John Doe (SYNTHETIC)",
        "age": 34, "gender": "Male",
        "chief_complaint": "High fever, retro-orbital pain, severe joint body aches for 3 days.",
        "diagnosis": "Dengue fever",
        "procedures": ["Intravenous fluid resuscitation", "Complete blood count monitoring"],
        "medications": ["Paracetamol 500mg IV", "Isotonic Saline IV"],
        "labs": "Positive Dengue NS1 antigen, Platelet count 68,000/mcL (Low), Hematocrit 46%.",
        "evidence": "Positive Dengue NS1 antigen test and acute thrombocytopenia with high fever.",
        "charge_proc": 450, "charge_med": 180, "charge_lab": 320,
        "policy_id": "POL_GOLD_01"
    },
    {
        "case_id": "CASE_002",
        "condition": "Type 2 Diabetes",
        "patient_name": "Jane Smith (SYNTHETIC)",
        "age": 52, "gender": "Female",
        "chief_complaint": "Increased thirst, frequent urination, fatigue over past 2 months.",
        "diagnosis": "Type 2 diabetes mellitus without complications",
        "procedures": ["Fasting blood glucose panel", "HbA1c assay"],
        "medications": ["Metformin 500mg PO BID"],
        "labs": "Fasting Blood Glucose 195 mg/dL, HbA1c 8.8%.",
        "evidence": "Elevated HbA1c of 8.8% and fasting blood sugar of 195 mg/dL.",
        "charge_proc": 200, "charge_med": 120, "charge_lab": 250,
        "policy_id": "POL_GOLD_01"
    },
    {
        "case_id": "CASE_003",
        "condition": "Hypertension",
        "patient_name": "Robert Johnson (SYNTHETIC)",
        "age": 61, "gender": "Male",
        "chief_complaint": "Occasional occipital headache, routine blood pressure monitoring.",
        "diagnosis": "Essential primary hypertension",
        "procedures": ["12-lead Electrocardiogram (ECG)", "Blood pressure monitoring"],
        "medications": ["Amlodipine 5mg PO daily"],
        "labs": "Blood pressure 158/96 mmHg, Serum creatinine 1.0 mg/dL.",
        "evidence": "Consistently elevated resting blood pressure of 158/96 mmHg.",
        "charge_proc": 180, "charge_med": 90, "charge_lab": 140,
        "policy_id": "POL_SILVER_02"
    },
    {
        "case_id": "CASE_004",
        "condition": "Pneumonia",
        "patient_name": "Emily Davis (SYNTHETIC)",
        "age": 45, "gender": "Female",
        "chief_complaint": "High fever, chills, productive cough with rusty sputum, dyspnea.",
        "diagnosis": "Pneumonia, unspecified organism",
        "procedures": ["Chest X-ray 2 views", "Sputum culture"],
        "medications": ["Ceftriaxone 1g IV daily", "Azithromycin 500mg PO"],
        "labs": "Chest X-ray confirms right lower lobe opacity consolidation. WBC 15,800/mcL.",
        "evidence": "Chest radiograph showing lobar consolidation with fever and leukocytosis.",
        "charge_proc": 550, "charge_med": 340, "charge_lab": 290,
        "policy_id": "POL_GOLD_01"
    },
    {
        "case_id": "CASE_005",
        "condition": "Asthma",
        "patient_name": "Michael Brown (SYNTHETIC)",
        "age": 28, "gender": "Male",
        "chief_complaint": "Acute shortness of breath, wheezing, chest tightness following viral illness.",
        "diagnosis": "Unspecified asthma, uncomplicated",
        "procedures": ["Spirometry pulmonary function test", "Nebulizer therapy"],
        "medications": ["Salbutamol inhaler 100mcg", "Budesonide inhaler"],
        "labs": "Physical exam reveals bilateral expiratory wheezing. Peak flow 62% predicted.",
        "evidence": "Bilateral expiratory wheezing on auscultation and reduced peak flow rate.",
        "charge_proc": 320, "charge_med": 150, "charge_lab": 110,
        "policy_id": "POL_SILVER_02"
    },
    {
        "case_id": "CASE_006",
        "condition": "Radius Fracture",
        "patient_name": "Sarah Wilson (SYNTHETIC)",
        "age": 29, "gender": "Female",
        "chief_complaint": "Severe right wrist pain and deformity after slipping on ice.",
        "diagnosis": "Fracture of right radius",
        "procedures": ["Open reduction internal fixation (ORIF) right radius", "Wrist Radiograph"],
        "medications": ["Paracetamol 500mg", "Tramadol 50mg"],
        "labs": "X-ray confirms distal radial fracture with dorsal displacement.",
        "evidence": "Radiographic verification of distal radial fracture requiring ORIF alignment.",
        "charge_proc": 2800, "charge_med": 210, "charge_lab": 400,
        "policy_id": "POL_GOLD_01"
    },
    {
        "case_id": "CASE_007",
        "condition": "Acute Appendicitis",
        "patient_name": "David Taylor (SYNTHETIC)",
        "age": 22, "gender": "Male",
        "chief_complaint": "Acute right lower quadrant abdominal pain, nausea, low-grade fever.",
        "diagnosis": "Unspecified acute appendicitis",
        "procedures": ["Laparoscopic appendectomy", "Ultrasound abdomen"],
        "medications": ["Cefazolin 1g IV", "Metronidazole 500mg IV"],
        "labs": "Ultrasound reveals non-compressible dilated appendix 9mm. WBC 14,200/mcL.",
        "evidence": "Sonographic evidence of acute appendicitis and RLQ tenderness.",
        "charge_proc": 4500, "charge_med": 420, "charge_lab": 380,
        "policy_id": "POL_GOLD_01"
    },
    {
        "case_id": "CASE_008",
        "condition": "Urinary Tract Infection",
        "patient_name": "Amanda White (SYNTHETIC)",
        "age": 37, "gender": "Female",
        "chief_complaint": "Dysuria, urinary frequency, urgency, suprapubic pain for 2 days.",
        "diagnosis": "Urinary tract infection, site not specified",
        "procedures": ["Urine dipstick analysis", "Urine culture and sensitivity"],
        "medications": ["Ciprofloxacin 500mg PO BID"],
        "labs": "Urine dipstick positive for nitrites and leukocyte esterase. WBC > 50/HPF.",
        "evidence": "Positive leukocyte esterase and nitrites in urine analysis.",
        "charge_proc": 150, "charge_med": 85, "charge_lab": 160,
        "policy_id": "POL_SILVER_02"
    },
    {
        "case_id": "CASE_009",
        "condition": "Migraine",
        "patient_name": "James Harris (SYNTHETIC)",
        "age": 31, "gender": "Male",
        "chief_complaint": "Throbbing unilateral headache, nausea, photophobia lasting 12 hours.",
        "diagnosis": "Migraine, unspecified",
        "procedures": ["Neurological evaluation", "CT Head non-contrast"],
        "medications": ["Sumatriptan 50mg PO", "Paracetamol 500mg"],
        "labs": "CT Head normal with no hemorrhage or space-occupying lesion.",
        "evidence": "Unilateral pulsatile headache with photophobia and normal CT scan.",
        "charge_proc": 650, "charge_med": 140, "charge_lab": 120,
        "policy_id": "POL_SILVER_02"
    },
    {
        "case_id": "CASE_010",
        "condition": "Gastritis",
        "patient_name": "Jessica Martin (SYNTHETIC)",
        "age": 41, "gender": "Female",
        "chief_complaint": "Epigastric burning pain, postprandial fullness, nausea after meals.",
        "diagnosis": "Gastritis, unspecified",
        "procedures": ["Upper gastrointestinal endoscopy"],
        "medications": ["Pantoprazole 40mg PO daily"],
        "labs": "Endoscopy reveals diffuse gastric mucosal erythema without active bleeding.",
        "evidence": "Endoscopic visualization of erythematous gastric mucosa.",
        "charge_proc": 1200, "charge_med": 160, "charge_lab": 220,
        "policy_id": "POL_GOLD_01"
    },
    # Cases 11-20: Additional Medical Conditions
    {
        "case_id": "CASE_011",
        "condition": "Influenza",
        "patient_name": "Daniel Clark (SYNTHETIC)",
        "age": 26, "gender": "Male",
        "chief_complaint": "Sudden onset high fever, severe myalgia, dry cough, sore throat.",
        "diagnosis": "Influenza",
        "procedures": ["Rapid influenza swab test"],
        "medications": ["Oseltamivir 75mg PO BID", "Paracetamol 500mg"],
        "labs": "Rapid Influenza A swab test POSITIVE.",
        "evidence": "Positive rapid antigen swab for Influenza A.",
        "charge_proc": 140, "charge_med": 180, "charge_lab": 150,
        "policy_id": "POL_SILVER_02"
    },
    {
        "case_id": "CASE_012",
        "condition": "Anemia",
        "patient_name": "Laura Lewis (SYNTHETIC)",
        "age": 48, "gender": "Female",
        "chief_complaint": "Progressive fatigue, pallor, exertional dyspnea for 3 weeks.",
        "diagnosis": "Anemia, unspecified",
        "procedures": ["Complete Blood Count (CBC)", "Iron profile panel"],
        "medications": ["Ferrous Sulfate 325mg PO BID"],
        "labs": "Hemoglobin 8.2 g/dL (Low), Serum Ferritin 12 ng/mL (Low).",
        "evidence": "Marked reduction in hemoglobin (8.2 g/dL) and depleted serum ferritin.",
        "charge_proc": 160, "charge_med": 60, "charge_lab": 280,
        "policy_id": "POL_SILVER_02"
    },
    {
        "case_id": "CASE_013",
        "condition": "GERD",
        "patient_name": "Kevin Walker (SYNTHETIC)",
        "age": 54, "gender": "Male",
        "chief_complaint": "Heartburn, acid regurgitation worsening when lying down.",
        "diagnosis": "GERD",
        "procedures": ["Esophagogram Barium swallow"],
        "medications": ["Omeprazole 20mg PO daily"],
        "labs": "Barium swallow shows mild gastroesophageal reflux.",
        "evidence": "Documented acid regurgitation relieved by proton pump inhibitor.",
        "charge_proc": 420, "charge_med": 110, "charge_lab": 180,
        "policy_id": "POL_SILVER_02"
    },
    {
        "case_id": "CASE_014",
        "condition": "Osteoarthritis",
        "patient_name": "Barbara Hall (SYNTHETIC)",
        "age": 67, "gender": "Female",
        "chief_complaint": "Chronic bilateral knee pain, stiffness worsening with weight bearing.",
        "diagnosis": "Osteoarthritis",
        "procedures": ["Knee X-ray bilateral weight-bearing"],
        "medications": ["Ibuprofen 400mg PO TID"],
        "labs": "X-ray shows joint space narrowing and subchondral sclerosis.",
        "evidence": "Radiographic evidence of knee joint space narrowing and osteophytes.",
        "charge_proc": 380, "charge_med": 70, "charge_lab": 130,
        "policy_id": "POL_GOLD_01"
    },
    {
        "case_id": "CASE_015",
        "condition": "Acute Bronchitis",
        "patient_name": "Matthew Young (SYNTHETIC)",
        "age": 33, "gender": "Male",
        "chief_complaint": "Persistent cough with clear sputum, chest soreness following cold.",
        "diagnosis": "Acute bronchitis",
        "procedures": ["Chest examination", "Pulse oximetry"],
        "medications": ["Salbutamol inhaler", "Dextromethorphan syrup"],
        "labs": "SpO2 98% room air. Lungs clear without focal consolidation.",
        "evidence": "Persistent bronchial cough post-viral URI without radiologic infiltrate.",
        "charge_proc": 150, "charge_med": 85, "charge_lab": 90,
        "policy_id": "POL_SILVER_02"
    },
    {
        "case_id": "CASE_016",
        "condition": "Sinusitis",
        "patient_name": "Elizabeth Allen (SYNTHETIC)",
        "age": 39, "gender": "Female",
        "chief_complaint": "Facial pressure, purulent nasal discharge, nasal congestion for 10 days.",
        "diagnosis": "Sinusitis",
        "procedures": ["Nasal endoscopy diagnostic"],
        "medications": ["Amoxicillin-Clavulanate 875mg PO BID", "Fluticasone nasal spray"],
        "labs": "Purulent middle meatus drainage noted on nasal speculum exam.",
        "evidence": "Purulent sinonasal drainage with maxillary facial pain.",
        "charge_proc": 290, "charge_med": 140, "charge_lab": 110,
        "policy_id": "POL_SILVER_02"
    },
    {
        "case_id": "CASE_017",
        "condition": "Kidney Stone",
        "patient_name": "Christopher King (SYNTHETIC)",
        "age": 42, "gender": "Male",
        "chief_complaint": "Severe acute left flank pain radiating to groin, hematuria.",
        "diagnosis": "Kidney stone",
        "procedures": ["CT Abdomen Pelvis non-contrast"],
        "medications": ["Tamsulosin 0.4mg PO", "Ketorolac 30mg IV"],
        "labs": "Non-contrast CT confirms 4mm calculus in left proximal ureter. Urinalysis RBC +++.",
        "evidence": "CT identification of 4mm ureteral calculus with severe colicky flank pain.",
        "charge_proc": 1400, "charge_med": 190, "charge_lab": 240,
        "policy_id": "POL_GOLD_01"
    },
    {
        "case_id": "CASE_018",
        "condition": "Low Back Pain",
        "patient_name": "Nancy Wright (SYNTHETIC)",
        "age": 50, "gender": "Female",
        "chief_complaint": "Lower lumbar back ache after heavy lifting, no radicular symptoms.",
        "diagnosis": "Low back pain",
        "procedures": ["Lumbar spine X-ray 2 views", "Physical therapy evaluation"],
        "medications": ["Naproxen 500mg PO BID"],
        "labs": "X-ray shows mild age-appropriate lumbar spondylosis without fracture.",
        "evidence": "Lumbar paraspinal muscle tenderness without neurological deficit.",
        "charge_proc": 310, "charge_med": 65, "charge_lab": 140,
        "policy_id": "POL_SILVER_02"
    },
    {
        "case_id": "CASE_019",
        "condition": "Otitis Media",
        "patient_name": "Joshua Scott (SYNTHETIC)",
        "age": 19, "gender": "Male",
        "chief_complaint": "Right earache, feeling of fullness, decreased hearing.",
        "diagnosis": "Otitis media",
        "procedures": ["Otoscopic examination"],
        "medications": ["Amoxicillin 500mg PO TID"],
        "labs": "Otoscopy reveals erythematous, bulging right tympanic membrane.",
        "evidence": "Erythematous and bulging tympanic membrane on otoscopic exam.",
        "charge_proc": 130, "charge_med": 55, "charge_lab": 70,
        "policy_id": "POL_SILVER_02"
    },
    {
        "case_id": "CASE_020",
        "condition": "Gastroenteritis",
        "patient_name": "Karen Green (SYNTHETIC)",
        "age": 35, "gender": "Female",
        "chief_complaint": "Watery diarrhea, vomiting, abdominal cramping for 24 hours.",
        "diagnosis": "Gastroenteritis",
        "procedures": ["Oral rehydration protocol"],
        "medications": ["Ondansetron 4mg PO", "Oral Rehydration Salts"],
        "labs": "Stool exam negative for occult blood. Electrolytes normal.",
        "evidence": "Acute non-bloody watery diarrhea with hyperactive bowel sounds.",
        "charge_proc": 210, "charge_med": 95, "charge_lab": 150,
        "policy_id": "POL_SILVER_02"
    },
    # Cases 21-30: Edge Cases & Workflow Rule Testing
    {
        "case_id": "CASE_021",
        "condition": "Complete Valid Case (Dengue)",
        "patient_name": "Brian Adams (SYNTHETIC)",
        "age": 30, "gender": "Male",
        "chief_complaint": "High fever, chills, severe retro-orbital headache.",
        "diagnosis": "Dengue fever",
        "procedures": ["IV Fluid protocol"],
        "medications": ["Paracetamol 500mg"],
        "labs": "Positive NS1 antigen test. Platelets 75,000/mcL.",
        "evidence": "Positive Dengue NS1 test with documented high fever.",
        "charge_proc": 400, "charge_med": 150, "charge_lab": 280,
        "policy_id": "POL_GOLD_01"
    },
    {
        "case_id": "CASE_022",
        "condition": "Missing Diagnosis Case",
        "patient_name": "Helen Baker (SYNTHETIC)",
        "age": 44, "gender": "Female",
        "chief_complaint": "Patient evaluated for non-specific lethargy and tiredness.",
        "diagnosis": "",
        "procedures": ["General physical exam"],
        "medications": ["Vitamin D supplement"],
        "labs": "Routine blood panel within normal limits.",
        "evidence": "No explicit diagnosis keyword specified in chart.",
        "charge_proc": 150, "charge_med": 40, "charge_lab": 120,
        "policy_id": "POL_SILVER_02"
    },
    {
        "case_id": "CASE_023",
        "condition": "Missing Evidence Case",
        "patient_name": "Edward Gonzalez (SYNTHETIC)",
        "age": 58, "gender": "Male",
        "chief_complaint": "Patient claims to have pneumonia.",
        "diagnosis": "Pneumonia",
        "procedures": [],
        "medications": [],
        "labs": "No chest X-ray or laboratory tests conducted.",
        "evidence": "",
        "charge_proc": 300, "charge_med": 0, "charge_lab": 0,
        "policy_id": "POL_BRONZE_03"
    },
    {
        "case_id": "CASE_024",
        "condition": "Missing Procedure Doc",
        "patient_name": "Dorothy Nelson (SYNTHETIC)",
        "age": 63, "gender": "Female",
        "chief_complaint": "Right wrist fracture noted on chart.",
        "diagnosis": "Fracture of right radius",
        "procedures": [],
        "medications": ["Paracetamol"],
        "labs": "No operative procedure note attached.",
        "evidence": "Fracture diagnosed but no surgery procedure note in chart.",
        "charge_proc": 2500, "charge_med": 80, "charge_lab": 200,
        "policy_id": "POL_SILVER_02"
    },
    {
        "case_id": "CASE_025",
        "condition": "Contradictory Clinical Info",
        "patient_name": "George Carter (SYNTHETIC)",
        "age": 51, "gender": "Male",
        "chief_complaint": "Patient denies chest pain. Severe chest pain noted.",
        "diagnosis": "Hypertension",
        "procedures": ["ECG"],
        "medications": ["Amlodipine"],
        "labs": "ECG shows sinus rhythm.",
        "evidence": "Chart states 'denies chest pain' and 'severe chest pain' simultaneously.",
        "charge_proc": 250, "charge_med": 90, "charge_lab": 140,
        "policy_id": "POL_SILVER_02"
    },
    {
        "case_id": "CASE_026",
        "condition": "Coding Inconsistency (Appendectomy without appendicitis)",
        "patient_name": "Ronald Mitchell (SYNTHETIC)",
        "age": 27, "gender": "Male",
        "chief_complaint": "Elective procedure review.",
        "diagnosis": "Essential primary hypertension",
        "procedures": ["Laparoscopic appendectomy"],
        "medications": ["Pain relief"],
        "labs": "Normal blood work.",
        "evidence": "Billed appendectomy CPT 44950 without matching appendicitis diagnosis.",
        "charge_proc": 4200, "charge_med": 300, "charge_lab": 250,
        "policy_id": "POL_GOLD_01"
    },
    {
        "case_id": "CASE_027",
        "condition": "Missing Insurance Info",
        "patient_name": "Carol Roberts (SYNTHETIC)",
        "age": 36, "gender": "Female",
        "chief_complaint": "Acute gastritis symptoms.",
        "diagnosis": "Gastritis, unspecified",
        "procedures": ["Endoscopy"],
        "medications": ["Pantoprazole"],
        "labs": "Mucosal erythema.",
        "evidence": "Documented gastritis.",
        "charge_proc": 1100, "charge_med": 140, "charge_lab": 200,
        "policy_id": "POL_EXPIRED_99"
    },
    {
        "case_id": "CASE_028",
        "condition": "High-Risk Claim",
        "patient_name": "Kenneth Perez (SYNTHETIC)",
        "age": 71, "gender": "Male",
        "chief_complaint": "Complex multi-symptom encounter with missing records.",
        "diagnosis": "Unspecified illness",
        "procedures": [],
        "medications": [],
        "labs": "No lab records.",
        "evidence": "High denial risk indicators across missing fields and quality score.",
        "charge_proc": 5000, "charge_med": 800, "charge_lab": 900,
        "policy_id": "POL_BRONZE_03"
    },
    {
        "case_id": "CASE_029",
        "condition": "Duplicate Claim Case",
        "patient_name": "John Doe (SYNTHETIC)",
        "age": 34, "gender": "Male",
        "chief_complaint": "High fever, retro-orbital pain, severe joint body aches for 3 days.",
        "diagnosis": "Dengue fever",
        "procedures": ["Intravenous fluid resuscitation"],
        "medications": ["Paracetamol 500mg IV"],
        "labs": "Positive Dengue NS1 antigen.",
        "evidence": "Duplicate claim submission for CASE_001.",
        "charge_proc": 450, "charge_med": 180, "charge_lab": 320,
        "policy_id": "POL_GOLD_01"
    },
    {
        "case_id": "CASE_030",
        "condition": "Incomplete Claim Case",
        "patient_name": "Sharon Turner (SYNTHETIC)",
        "age": 46, "gender": "Female",
        "chief_complaint": "Shortness of breath.",
        "diagnosis": "Unspecified asthma, uncomplicated",
        "procedures": [],
        "medications": [],
        "labs": "",
        "evidence": "Incomplete documentation without provider signature or service date.",
        "charge_proc": 0, "charge_med": 0, "charge_lab": 0,
        "policy_id": "POL_SILVER_02"
    }
]

# Generate Medical Reports (JSON and TXT)
reports_json = []
claims_json = []

for case in SYNTHETIC_CASES:
    report_data = {
        "notice": "SYNTHETIC / DEMO DATA FOR ACADEMIC EVALUATION",
        "case_id": case["case_id"],
        "patient_id": f"PAT_{case['case_id'].split('_')[1]}",
        "patient_name": case["patient_name"],
        "age": case["age"],
        "gender": case["gender"],
        "date_of_service": "2026-09-25",
        "chief_complaint": case["chief_complaint"],
        "history_of_present_illness": case["chief_complaint"],
        "medical_history": "No known drug allergies. Non-smoker.",
        "vital_signs": "BP 120/80, HR 78, Temp 38.5C, SpO2 98%",
        "physical_examination": f"Patient presents with {case['chief_complaint'].lower()}",
        "laboratory_results": case["labs"],
        "imaging_results": case.get("labs", "Normal"),
        "diagnosis": case["diagnosis"],
        "procedures": case["procedures"],
        "medications": case["medications"],
        "treatment": ", ".join(case["procedures"] + case["medications"]),
        "physician_notes": f"Clinical assessment supports {case['diagnosis'] if case['diagnosis'] else 'symptomatic condition'}.",
        "supporting_evidence": case["evidence"]
    }
    reports_json.append(report_data)

    # Write JSON report file
    with open(REPORTS_DIR / f"{case['case_id'].lower()}.json", "w", encoding="utf-8") as f:
        json.dump(report_data, f, indent=2)

    # Write Plain Text report file for OCR Ingestion
    txt_content = f"""[SYNTHETIC / DEMO MEDICAL REPORT]
Case ID: {case['case_id']}
Patient ID: PAT_{case['case_id'].split('_')[1]}
Patient Name: {case['patient_name']}
Age: {case['age']} | Gender: {case['gender']}
Date of Service: 2026-09-25

CHIEF COMPLAINT:
{case['chief_complaint']}

LABORATORY & IMAGING FINDINGS:
{case['labs']}

DIAGNOSIS:
{case['diagnosis']}

PROCEDURES & INTERVENTIONS:
{', '.join(case['procedures'])}

PRESCRIBED MEDICATIONS & TREATMENT:
{', '.join(case['medications'])}

PHYSICIAN CLINICAL EVIDENCE & NOTES:
{case['evidence']}
"""
    with open(REPORTS_DIR / f"{case['case_id'].lower()}.txt", "w", encoding="utf-8") as f:
        f.write(txt_content)

    # Generate Claim Data (Phase 4)
    total_billed = case["charge_proc"] + case["charge_med"] + case["charge_lab"] + 150 # 150 consultation
    patient_resp = round(total_billed * 0.20, 2)
    ins_amount = round(total_billed * 0.80, 2)

    claim_item = {
        "notice": "SYNTHETIC / DEMO DATA FOR ACADEMIC EVALUATION",
        "claim_id": f"CLM_{case['case_id']}",
        "case_id": case["case_id"],
        "patient_id": f"PAT_{case['case_id'].split('_')[1]}",
        "provider_id": "PROV_METRO_HOSPITAL",
        "provider_name": "Metro General Health System (SYNTHETIC)",
        "insurance_provider": "Apex Health Plan (SYNTHETIC)",
        "policy_id": case["policy_id"],
        "date_of_service": "2026-09-25",
        "diagnosis_codes": [case["diagnosis"]] if case["diagnosis"] else [],
        "procedure_codes": case["procedures"],
        "charges": {
            "consultation": 150,
            "laboratory": case["charge_lab"],
            "procedure": case["charge_proc"],
            "medication": case["charge_med"]
        },
        "total_billed_amount": total_billed,
        "patient_responsibility": patient_resp,
        "insurance_amount": ins_amount
    }
    claims_json.append(claim_item)

# Save Master Claims File
with open(CLAIMS_DIR / "claims.json", "w", encoding="utf-8") as f:
    json.dump(claims_json, f, indent=2)

# Save Master Policies File (Phase 6)
policies_data = [
    {
        "notice": "SYNTHETIC / DEMO DATA FOR ACADEMIC EVALUATION",
        "policy_id": "POL_GOLD_01",
        "insurance_provider": "Apex Health Plan (Gold Comprehensive)",
        "covered_services": ["Dengue fever", "Type 2 diabetes", "Pneumonia", "Radius Fracture", "Acute Appendicitis", "Gastritis", "Kidney stone", "Osteoarthritis"],
        "excluded_services": ["Cosmetic procedures", "Experimental therapies"],
        "requires_prior_authorization": False,
        "documentation_required": ["Primary Diagnosis", "Lab/Imaging Evidence", "Procedure Note"],
        "coverage_limit": 50000,
        "remaining_coverage": 48200
    },
    {
        "notice": "SYNTHETIC / DEMO DATA FOR ACADEMIC EVALUATION",
        "policy_id": "POL_SILVER_02",
        "insurance_provider": "Apex Health Plan (Silver Standard)",
        "covered_services": ["Hypertension", "Asthma", "Urinary tract infection", "Migraine", "Influenza", "Anemia", "GERD", "Acute bronchitis", "Sinusitis", "Low back pain", "Otitis media", "Gastroenteritis"],
        "excluded_services": ["Elective cosmetic surgery"],
        "requires_prior_authorization": False,
        "documentation_required": ["Primary Diagnosis", "Prescription record"],
        "coverage_limit": 25000,
        "remaining_coverage": 22100
    },
    {
        "notice": "SYNTHETIC / DEMO DATA FOR ACADEMIC EVALUATION",
        "policy_id": "POL_BRONZE_03",
        "insurance_provider": "Apex Health Plan (Bronze Basic)",
        "covered_services": ["Emergency care"],
        "excluded_services": ["Non-emergency procedures"],
        "requires_prior_authorization": True,
        "documentation_required": ["Prior Authorization Approval", "Physician Attestation"],
        "coverage_limit": 10000,
        "remaining_coverage": 1500
    },
    {
        "notice": "SYNTHETIC / DEMO DATA FOR ACADEMIC EVALUATION",
        "policy_id": "POL_EXPIRED_99",
        "insurance_provider": "Apex Health Plan (Expired Plan)",
        "covered_services": [],
        "excluded_services": ["All services"],
        "requires_prior_authorization": True,
        "documentation_required": [],
        "coverage_limit": 0,
        "remaining_coverage": 0
    }
]

with open(POLICIES_DIR / "policies.json", "w", encoding="utf-8") as f:
    json.dump(policies_data, f, indent=2)

print("==================================================")
print(f"SUCCESSFULLY GENERATED {len(SYNTHETIC_CASES)} SYNTHETIC MEDICAL REPORTS & CLAIMS!")
print(f"Directory: {DATASETS_DIR.resolve()}")
print("==================================================")
