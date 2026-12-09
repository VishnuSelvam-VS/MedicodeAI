"""
Clinical Information Extractor Engine for MediCodeAI
Integrates MedCodeAI Extraction Engine (OCR typo correction, disease normalization,
symptom lexicon, multi-disease partitioning) and expands extraction across 12 clinical elements.
"""

import re
from typing import Dict, Any, List, Tuple
from .schemas import ClinicalInformation, ClinicalEntity


# 1. MedCodeAI Medical Ontology & Normalization Dictionary
DISEASE_NORMALIZATION_MAP = {
    # OCR Typos / Common variations -> Standard Normalized Name
    "dengu": "dengue",
    "dengue fever": "dengue",
    "dengue": "dengue",
    "diabtes": "diabetes mellitus",
    "diabete": "diabetes mellitus",
    "diabetes": "diabetes mellitus",
    "diabetes mellitus": "diabetes mellitus",
    "type 2 diabetes": "type 2 diabetes mellitus",
    "type 1 diabetes": "type 1 diabetes mellitus",
    "hypertensun": "hypertension",
    "hypertension": "hypertension",
    "essential hypertension": "hypertension",
    "high blood pressure": "hypertension",
    "pneumona": "pneumonia",
    "pneumonia": "pneumonia",
    "bacterial pneumonia": "pneumonia",
    "tuberculosis": "tuberculosis",
    "tb": "tuberculosis",
    "covid": "COVID-19",
    "covid-19": "COVID-19",
    "covid19": "COVID-19",
    "sars-cov-2": "COVID-19",
    "malaria": "malaria",
    "maleria": "malaria",
    "asthma": "asthma",
    "bronchial asthma": "asthma",
    "migraine": "migraine",
    "migrane": "migraine",
    "stroke": "ischemic stroke",
    "ischemic stroke": "ischemic stroke",
    "gastritis": "gastritis",
    "acute gastritis": "gastritis",
    "appendicitis": "appendicitis",
    "acute appendicitis": "appendicitis",
    "anemia": "anemia",
    "iron deficiency anemia": "iron deficiency anemia",
    "arthritis": "arthritis",
    "rheumatoid arthritis": "rheumatoid arthritis",
    "osteoarthritis": "osteoarthritis",
    "bronchitis": "bronchitis",
    "acute bronchitis": "bronchitis",
    "influenza": "influenza",
    "flu": "influenza",
    "psoriasis": "psoriasis",
    "chronic kidney disease": "chronic kidney disease",
    "ckd": "chronic kidney disease",
    "myocardial infarction": "myocardial infarction",
    "heart attack": "myocardial infarction",
    "urinary tract infection": "urinary tract infection",
    "uti": "urinary tract infection",
    "hypothyroidism": "hypothyroidism",
    "hyperthyroidism": "hyperthyroidism",
    "gastroenteritis": "gastroenteritis",
    "sepsis": "sepsis",
    "tonsillitis": "tonsillitis",
    "pharyngitis": "pharyngitis",
    "fracture": "fracture of radius",
    "fracture of radius": "fracture of radius",
    "fracture of right radius": "fracture of radius",
    "kidney stone": "kidney stone",
    "low back pain": "low back pain",
    "sinusitis": "sinusitis",
    "otitis media": "otitis media",
    "gerd": "GERD"
}

# 2. MedCodeAI Symptom & Indication Lexicon
SYMPTOM_LEXICON = [
    "high fever", "fever", "body pain", "body ache", "excessive thirst", "frequent urination",
    "polyuria", "polydipsia", "headache", "retro-orbital pain", "shortness of breath", "dyspnea",
    "cough", "productive cough", "dry cough", "chest pain", "nausea", "vomiting", "joint pain",
    "arthralgia", "fatigue", "tiredness", "chills", "skin rash", "rash", "loss of taste",
    "loss of smell", "anosmia", "elevated blood pressure", "high blood pressure", "abdominal pain",
    "stomach pain", "right lower quadrant pain", "epigastric pain", "dizziness", "lightheadedness",
    "weight loss", "unexplained weight loss", "night sweats", "wheezing", "pale skin",
    "hemoptysis", "coughing blood", "sweating", "diarrhea", "watery diarrhea", "sore throat",
    "muscle aches", "myalgia", "loss of appetite", "anorexia", "swollen lymph nodes",
    "swollen tonsils", "burning urination", "dysuria", "blurry vision", "blurred vision",
    "confusion", "stiff neck", "palpitations", "flank pain"
]


class ClinicalExtractor:
    """Integrated Clinical Information Extractor implementing MedCodeAI extraction engine."""

    # Extended Pattern Dictionary across 12 clinical elements
    PROCEDURE_PATTERNS = [
        r"(?:procedure|surgery|operative procedure|intervention|treatment performed):\s*([^\.\n;]+)",
        r"\b(appendectomy|laparoscopic appendectomy|cholecystectomy|cesarean section|c-section|catheterization|endoscopy|upper gastrointestinal endoscopy|colonoscopy|bronchoscopy|dialysis|lumbar puncture|biopsy|intubation|open reduction|internal fixation|orif|debridement|suturing|chest tube insertion|fluid resuscitation|nasal endoscopy|spirometry|ECG|electrocardiogram)\b",
    ]

    MEDICATION_PATTERNS = [
        r"(?:medications?|rx|prescriptions?|discharge medications?):\s*([^\.\n;]+)",
        r"\b(paracetamol|acetaminophen|ibuprofen|amoxicillin|azithromycin|ciprofloxacin|ceftriaxone|metformin|insulin|amlodipine|lisinopril|losartan|atorvastatin|pantoprazole|omeprazole|salbutamol|albuterol|dexamethasone|prednisolone|tramadol|enoxaparin|heparin|aspirin|clopidogrel|oseltamivir|ferrous sulfate|naproxen|ondansetron|tamsulosin)\b(?:\s+\d+(?:mg|g|mcg|ml|units))?",
    ]

    LAB_PATTERNS = [
        r"(?:lab results|laboratory|lab findings|blood work|labs):\s*([^\.\n;]+)",
        r"\b(wbc|platelets?|platelet count|hemoglobin|hgb|hematocrit|ns1(?:\s+antigen)?|dengue ns1|crp|c-reactive protein|esr|hba1c|serum creatinine|blood urea|bun|troponin|alt|ast|bilirubin|urine culture|blood culture|fasting blood sugar|blood glucose)\b\s*[:=\-]?\s*([0-9\.\,]+\s*[a-zA-Z/%]*|positive|negative|normal|elevated)?",
    ]

    IMAGING_PATTERNS = [
        r"(?:imaging|radiology|x-ray|chest x-ray|ct scan|mri|ultrasound|usg):\s*([^\.\n;]+)",
        r"\b(chest x-ray|ct abdomen|ct head|brain mri|ultrasound abdomen|usg abdomen|echocardiogram|echo|radiograph|wrist radiograph|x-ray)\b\s*[:\-]?\s*([^\.\n;]+)?",
    ]

    VITAL_PATTERNS = [
        r"\b(bp|blood pressure|hr|heart rate|pulse|temp|temperature|spo2|oxygen saturation)\b\s*[:=\-]?\s*([0-9\/\.\°\%\sA-Za-z]+)",
    ]

    HISTORY_PATTERNS = [
        r"(?:past medical history|pmh|history of|known case of|k/c/o):\s*([^\.\n;]+)",
        r"\b(?:history of|k/c/o)\s+([a-zA-Z\s]+)",
    ]

    DATE_PATTERNS = [
        r"\b\d{1,2}[\/\-\.]\d{1,2}[\/\-\.]\d{2,4}\b",
        r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{1,2},? \d{4}\b",
    ]

    def correct_ocr_text(self, text: str) -> str:
        """Fix known OCR typos and normalize medical terms using MedCodeAI mapping."""
        if not text:
            return ""
        normalized = text
        for typo, standard in DISEASE_NORMALIZATION_MAP.items():
            pattern = r'\b' + re.escape(typo) + r'\b'
            normalized = re.sub(pattern, standard, normalized, flags=re.IGNORECASE)
        return normalized

    def extract_medcode_records(self, clean_text: str) -> List[Dict[str, str]]:
        """
        Executes MedCodeAI deterministic disease-symptom partitioning algorithm.
        Returns list of dicts: [{"Disease name": "...", "Indication/Effects": "..."}]
        """
        if not clean_text or not clean_text.strip():
            return [{"Disease name": "Not mentioned", "Indication/Effects": "Not mentioned"}]

        lower_text = clean_text.lower()
        detected_diseases = []

        for typo, standard_name in DISEASE_NORMALIZATION_MAP.items():
            pattern = r'\b' + re.escape(standard_name) + r'\b'
            match = re.search(pattern, lower_text)
            if match:
                if not any(d["name"] == standard_name for d in detected_diseases):
                    detected_diseases.append({
                        "name": standard_name,
                        "pos": match.start()
                    })

        detected_diseases.sort(key=lambda x: x["pos"])

        if not detected_diseases:
            all_symptoms = self._extract_symptoms_from_segment(clean_text)
            symptoms_str = ", ".join(all_symptoms) if all_symptoms else "Not mentioned"
            return [{"Disease name": "Not mentioned", "Indication/Effects": symptoms_str}]

        if len(detected_diseases) == 1:
            disease_name = detected_diseases[0]["name"]
            symptoms = self._extract_symptoms_from_segment(clean_text)
            symptoms_str = ", ".join(symptoms) if symptoms else "Not mentioned"
            return [{"Disease name": disease_name, "Indication/Effects": symptoms_str}]

        # Multi-disease sentence partitioning
        records = []
        sentences = re.split(r'\.|\b(?:patient also|also diagnosed with|and complains of|and was diagnosed with)\b', clean_text, flags=re.IGNORECASE)

        for i, d in enumerate(detected_diseases):
            disease_name = d["name"]
            matching_sentences = [s for s in sentences if disease_name in s.lower()]
            if matching_sentences:
                segment = ". ".join(matching_sentences)
            else:
                start_idx = d["pos"]
                end_idx = detected_diseases[i+1]["pos"] if i+1 < len(detected_diseases) else len(clean_text)
                prev_pos = detected_diseases[i-1]["pos"] if i > 0 else 0
                segment = clean_text[max(prev_pos, start_idx):end_idx]

            symptoms = self._extract_symptoms_from_segment(segment)
            symptoms_str = ", ".join(symptoms) if symptoms else "Not mentioned"
            records.append({"Disease name": disease_name, "Indication/Effects": symptoms_str})

        return records

    def _extract_symptoms_from_segment(self, segment: str) -> List[str]:
        found_matches = []
        lower_segment = segment.lower()
        sorted_lexicon = sorted(SYMPTOM_LEXICON, key=len, reverse=True)

        for symptom in sorted_lexicon:
            pos = lower_segment.find(symptom)
            if pos != -1:
                if not any(symptom in existing["text"] and symptom != existing["text"] for existing in found_matches):
                    found_matches.append({"text": symptom, "pos": pos})

        found_matches.sort(key=lambda x: x["pos"])
        return [m["text"] for m in found_matches]

    def extract(self, text: str) -> ClinicalInformation:
        """
        Parses clinical text and produces expanded 12-element ClinicalInformation object.
        """
        if not text:
            return ClinicalInformation()

        # Step 1: Fix OCR typos and normalize
        clean_text = self.correct_ocr_text(text)

        # Step 2: Run MedCodeAI disease-symptom partitioning
        medcode_records = self.extract_medcode_records(clean_text)

        # Step 3: Extract Diagnoses & Symptoms from MedCodeAI records
        diagnoses = [r["Disease name"] for r in medcode_records if r["Disease name"] != "Not mentioned"]

        symptoms = []
        for r in medcode_records:
            effects = r.get("Indication/Effects", "")
            if effects and effects != "Not mentioned":
                for s in effects.split(", "):
                    if s.strip() and s.strip() not in symptoms:
                        symptoms.append(s.strip())

        # Also run pattern-based fallback for symptoms
        pattern_symptoms = self._extract_by_patterns(text, text.lower(), [r"\b(" + "|".join(SYMPTOM_LEXICON) + r")\b"])
        for ps in pattern_symptoms:
            if ps not in symptoms:
                symptoms.append(ps)

        # Step 4: Extract Procedures, Medications, Labs, Imaging, Vitals, History, Dates
        procedures = self._extract_by_patterns(text, text.lower(), self.PROCEDURE_PATTERNS)
        medications = self._extract_by_patterns(text, text.lower(), self.MEDICATION_PATTERNS)
        lab_findings = self._extract_by_patterns(text, text.lower(), self.LAB_PATTERNS)
        imaging_findings = self._extract_by_patterns(text, text.lower(), self.IMAGING_PATTERNS)
        vital_signs = self._extract_by_patterns(text, text.lower(), self.VITAL_PATTERNS)
        medical_history = self._extract_by_patterns(text, text.lower(), self.HISTORY_PATTERNS)

        dates = []
        for pat in self.DATE_PATTERNS:
            found = re.findall(pat, text, re.IGNORECASE)
            dates.extend(found)
        dates = list(dict.fromkeys(dates))

        # Treatments = procedures + medications
        treatments = list(dict.fromkeys(procedures + medications))

        # Extract Evidence Sentences
        sentences = [s.strip() for s in re.split(r'[\.\n;]', clean_text) if s.strip()]
        evidence = []
        for sentence in sentences:
            if any(term.lower() in sentence.lower() for term in diagnoses + symptoms + lab_findings):
                evidence.append(sentence)
        evidence = list(dict.fromkeys(evidence))[:8]

        # Extract Physician Notes / Impression
        physician_notes = []
        notes_match = re.search(r"(?:physician notes|physician clinical evidence & notes|impression|assessment):\s*([^\n]+)", text, re.IGNORECASE)
        if notes_match:
            physician_notes.append(notes_match.group(1).strip())
        elif evidence:
            physician_notes.append(f"Clinical impression supports {diagnoses[0] if diagnoses else 'symptomatic condition'}.")

        # Raw entities
        raw_entities = []
        for d in diagnoses: raw_entities.append(ClinicalEntity(name=d, category="diagnosis", confidence=0.95))
        for s in symptoms: raw_entities.append(ClinicalEntity(name=s, category="symptom", confidence=0.90))
        for p in procedures: raw_entities.append(ClinicalEntity(name=p, category="procedure", confidence=0.92))
        for m in medications: raw_entities.append(ClinicalEntity(name=m, category="medication", confidence=0.91))
        for l in lab_findings: raw_entities.append(ClinicalEntity(name=l, category="lab_finding", confidence=0.88))

        return ClinicalInformation(
            diagnoses=diagnoses,
            symptoms=symptoms,
            procedures=procedures,
            medications=medications,
            treatments=treatments,
            lab_findings=lab_findings,
            imaging_findings=imaging_findings,
            vital_signs=vital_signs,
            clinical_evidence=evidence,
            medical_history=medical_history,
            dates=dates,
            physician_notes=physician_notes,
            medcode_records=medcode_records,
            raw_entities=raw_entities
        )

    def _extract_by_patterns(self, text: str, text_lower: str, patterns: List[str]) -> List[str]:
        results = []
        for pat in patterns:
            matches = re.findall(pat, text, re.IGNORECASE)
            for m in matches:
                if isinstance(m, tuple):
                    m = " ".join([item for item in m if item]).strip()
                cleaned = str(m).strip()
                if cleaned and len(cleaned) > 2 and cleaned not in results:
                    results.append(cleaned)
        return results
