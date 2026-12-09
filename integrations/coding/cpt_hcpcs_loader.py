r"""
CPT/HCPCS Dataset Loader - Loads directly from local parquet files at:
D:\Final Year project\HCPCS&CPT\train-00000-of-00001.parquet
D:\Final Year project\HCPCS&CPT\test-00000-of-00001.parquet

Falls back to HuggingFace if parquet not found, then to JSON cache, then to synthetic fallback.
"""

import os
import re
import json
from typing import Dict, Any, List, Optional, Tuple
from pathlib import Path

# Local parquet dataset paths
LOCAL_PARQUET_DIR = Path(r"D:\Final Year project\HCPCS&CPT")
TRAIN_PARQUET = LOCAL_PARQUET_DIR / "train-00000-of-00001.parquet"
TEST_PARQUET  = LOCAL_PARQUET_DIR / "test-00000-of-00001.parquet"

DATASETS_DIR = Path(__file__).resolve().parent.parent.parent / "datasets" / "cpt_hcpcs"
CACHE_FILE   = DATASETS_DIR / "hf_cpt_hcpcs_cache.json"

DATASET_NAME = os.environ.get("CPT_HCPCS_DATASET", "Vishnu1186/cpt-hcpcs-codes")


class CPTHCPCSDatasetLoader:
    """Loader and search engine for CPT/HCPCS codes. Prioritises local parquet files."""

    def __init__(self, dataset_name: str = DATASET_NAME):
        self.dataset_name  = dataset_name
        self.records:       List[Dict[str, Any]]      = []
        self.code_index:    Dict[str, Dict[str, Any]] = {}
        self.cpt_records:   List[Dict[str, Any]]      = []
        self.hcpcs_records: List[Dict[str, Any]]      = []
        self.schema_info:   Dict[str, Any]            = {}
        self._load_and_index()

    # ------------------------------------------------------------------
    # Internal: load  → index
    # ------------------------------------------------------------------
    def _load_and_index(self):
        DATASETS_DIR.mkdir(parents=True, exist_ok=True)

        # 1. Try local parquet files first (fastest, no network)
        if TRAIN_PARQUET.exists() or TEST_PARQUET.exists():
            self._load_from_parquet()

        # 2. Fallback: JSON disk cache
        if not self.records and CACHE_FILE.exists():
            try:
                with open(CACHE_FILE, "r", encoding="utf-8") as f:
                    cached = json.load(f)
                    self.records     = cached.get("records", [])
                    self.schema_info = cached.get("schema_info", {})
                    print(f"[CPTHCPCSLoader] Loaded {len(self.records)} records from JSON cache.")
            except Exception as e:
                print(f"[CPTHCPCSLoader] Cache read error: {e}")

        # 3. Fallback: HuggingFace
        if not self.records:
            self._fetch_from_huggingface()

        # 4. Last-resort synthetic fallback
        if not self.records:
            self._build_fallback_records()

        # Build indexes
        for rec in self.records:
            code = rec.get("code", "").strip()
            if code:
                self.code_index[code.upper()] = rec
                t = rec.get("code_type", "").upper()
                if t in ("CPT",):
                    self.cpt_records.append(rec)
                else:          # HCPCS / HCPS / any other
                    self.hcpcs_records.append(rec)

        print(f"[CPTHCPCSLoader] Index ready: {len(self.cpt_records)} CPT, "
              f"{len(self.hcpcs_records)} HCPCS records.")

    # ------------------------------------------------------------------
    # Load from local parquet  (primary path)
    # ------------------------------------------------------------------
    def _load_from_parquet(self):
        try:
            import pandas as pd

            frames = []
            for pq in (TRAIN_PARQUET, TEST_PARQUET):
                if pq.exists():
                    frames.append(pd.read_parquet(pq))
            if not frames:
                return

            df = pd.concat(frames, ignore_index=True)

            self.schema_info = {
                "source":       "local_parquet",
                "parquet_dir":  str(LOCAL_PARQUET_DIR),
                "total_rows":   len(df),
                "columns":      df.columns.tolist(),
            }

            records = []
            for _, row in df.iterrows():
                raw_code  = str(row.get("code",        "")).strip().strip('"')
                raw_title = str(row.get("title",       "")).strip().strip('"')
                raw_cat   = str(row.get("category",    "")).strip().strip('"')
                raw_desc  = str(row.get("description", "")).strip().strip('"')
                raw_type  = str(row.get("type",        "CPT")).strip().upper().strip('"')

                if not raw_code:
                    continue

                # Normalise type: "HCPS" → "HCPCS"
                if raw_type.startswith("HCPS"):
                    code_type = "HCPCS"
                else:
                    code_type = "CPT"

                records.append({
                    "code":              raw_code,
                    "code_type":         code_type,
                    "title":             raw_title,
                    "category":          raw_cat,
                    "short_description": raw_title or raw_desc[:120],
                    "long_description":  raw_desc,
                    "source":            f"Local Parquet ({LOCAL_PARQUET_DIR.name})",
                    "demo_flag":         False,
                })

            self.records = records
            print(f"[CPTHCPCSLoader] Loaded {len(self.records)} records from local parquet files.")

            # Write JSON cache so offline fallback works next time
            try:
                with open(CACHE_FILE, "w", encoding="utf-8") as f:
                    json.dump({"schema_info": self.schema_info, "records": self.records}, f)
                print(f"[CPTHCPCSLoader] Cache written → {CACHE_FILE}")
            except Exception as e:
                print(f"[CPTHCPCSLoader] Cache write skipped: {e}")

        except Exception as e:
            print(f"[CPTHCPCSLoader] Parquet load failed: {e}")

    # ------------------------------------------------------------------
    # Fetch from HuggingFace (secondary path)
    # ------------------------------------------------------------------
    def _fetch_from_huggingface(self):
        try:
            print(f"[CPTHCPCSLoader] Fetching '{self.dataset_name}' from Hugging Face …")
            from datasets import load_dataset
            ds = load_dataset(self.dataset_name)

            split_name = "train" if "train" in ds else list(ds.keys())[0]
            split      = ds[split_name]
            cols       = split.column_names
            num_rows   = len(split)

            self.schema_info = {
                "dataset_name": self.dataset_name,
                "splits": list(ds.keys()),
                "active_split": split_name,
                "column_names": cols,
                "num_rows": num_rows,
            }

            records = []
            for item in split:
                raw_code  = str(item.get("code",        "")).strip().strip('"')
                raw_title = str(item.get("title",       "")).strip().strip('"')
                raw_cat   = str(item.get("category",    "")).strip().strip('"')
                raw_desc  = str(item.get("description", "")).strip().strip('"')
                raw_type  = str(item.get("type",        "CPT")).strip().upper().strip('"')
                if not raw_code:
                    continue
                code_type = "HCPCS" if raw_type.startswith("HCPS") else "CPT"
                records.append({
                    "code":              raw_code,
                    "code_type":         code_type,
                    "title":             raw_title,
                    "category":          raw_cat,
                    "short_description": raw_title or raw_desc[:120],
                    "long_description":  raw_desc,
                    "source":            f"HuggingFace ({self.dataset_name})",
                    "demo_flag":         False,
                })
            self.records = records
            try:
                with open(CACHE_FILE, "w", encoding="utf-8") as f:
                    json.dump({"schema_info": self.schema_info, "records": self.records}, f)
            except Exception:
                pass
        except Exception as e:
            print(f"[CPTHCPCSLoader] HuggingFace fetch failed: {e}")

    # ------------------------------------------------------------------
    # Synthetic fallback
    # ------------------------------------------------------------------
    def _build_fallback_records(self):
        self.schema_info = {"source": "synthetic_fallback"}
        self.records = [
            {"code": "44950",  "code_type": "CPT",   "title": "Appendectomy",            "category": "Surgery",     "short_description": "Appendectomy; laparoscopic or open",                     "long_description": "The provider performs appendectomy procedure for acute appendicitis.",              "source": "Synthetic Fallback", "demo_flag": True},
            {"code": "44970",  "code_type": "CPT",   "title": "Laparoscopic Appendectomy", "category": "Surgery",   "short_description": "Laparoscopy, surgical; appendectomy",                    "long_description": "Laparoscopy, surgical; appendectomy for acute appendicitis.",                        "source": "Synthetic Fallback", "demo_flag": False},
            {"code": "71046",  "code_type": "CPT",   "title": "Chest X-Ray",             "category": "Radiology",   "short_description": "Radiologic examination, chest; 2 views",                 "long_description": "Radiologic examination of chest in 2 views.",                                     "source": "Synthetic Fallback", "demo_flag": True},
            {"code": "25607",  "code_type": "CPT",   "title": "Fracture Repair Radius",  "category": "Orthopedics", "short_description": "Open treatment of distal radial fracture",               "long_description": "Open treatment of distal radial fracture with internal fixation.",                  "source": "Synthetic Fallback", "demo_flag": True},
            {"code": "99214",  "code_type": "CPT",   "title": "Office Outpatient Visit", "category": "E/M",         "short_description": "Office outpatient visit, level 4",                       "long_description": "Office or other outpatient visit for evaluation and management.",                   "source": "Synthetic Fallback", "demo_flag": True},
            {"code": "J7613",  "code_type": "HCPCS", "title": "Albuterol Inhalation",   "category": "Medication",  "short_description": "Albuterol, inhalation solution, 1 mg",                   "long_description": "Albuterol inhalation solution unit dose 1 mg.",                                     "source": "Synthetic Fallback", "demo_flag": True},
            {"code": "J0696",  "code_type": "HCPCS", "title": "Ceftriaxone Injection",  "category": "Medication",  "short_description": "Injection, ceftriaxone sodium, 250 mg",                  "long_description": "Injection, ceftriaxone sodium per 250 mg.",                                         "source": "Synthetic Fallback", "demo_flag": True},
        ]

    # ------------------------------------------------------------------
    # Public search API
    # ------------------------------------------------------------------
    def search_by_code(self, code: str) -> Optional[Dict[str, Any]]:
        return self.code_index.get(code.strip().upper())

    def search_candidates(
        self,
        query: str,
        code_type: str = "CPT",
        top_k: int = 5,
    ) -> List[Tuple[Dict[str, Any], float]]:
        """
        Keyword + description similarity search with clinical synonym expansion.
        Returns [(record, confidence_score), …]
        """
        if not query or not query.strip():
            return []

        synonyms_map: Dict[str, List[str]] = {
            "chest x-ray":               ["71045", "71046", "71047", "71048", "chest radiograph", "radiologic examination, chest", "radiography of the chest"],
            "chest xray":                ["71045", "71046", "71047", "71048", "chest radiograph", "radiologic examination, chest"],
            "nebulizer treatment":       ["94640", "inhalation treatment", "nebulizer", "bronchodilator", "albuterol"],
            "nebulizer":                 ["94640", "inhalation treatment", "nebulizer", "bronchodilator", "albuterol"],
            "iv fluid administration":   ["96360", "96361", "hydration infusion", "intravenous infusion", "infusion hydration"],
            "iv fluids":                 ["96360", "96361", "hydration infusion", "intravenous infusion", "infusion hydration"],
            "azithromycin":              ["j0456", "q0144", "azithromycin", "zithromax", "injection azithromycin"],
            "ceftriaxone":               ["j0696", "ceftriaxone", "rocephin", "injection ceftriaxone"],
            "paracetamol":               ["j0131", "acetaminophen", "paracetamol", "tylenol"],
            "acetaminophen":             ["j0131", "acetaminophen", "paracetamol", "tylenol"],
            "salbutamol":                ["j7613", "j7611", "albuterol", "salbutamol", "ventolin"],
            "appendectomy":              ["appendix", "appendicitis", "excision of appendix", "laparoscopy", "laparoscopic appendectomy", "44970", "44950"],
            "laparoscopic appendectomy": ["appendix", "appendicitis", "appendectomy", "laparoscopy", "surgical appendectomy", "44970"],
            "appendicitis":              ["appendix", "appendectomy", "inflamed appendix", "laparoscopy"],
            "cholecystectomy":   ["gallbladder", "cholecystitis", "excision of gallbladder"],
            "x-ray":             ["radiologic", "radiography", "chest", "view", "imaging"],
            "xray":              ["radiologic", "radiography", "chest", "view"],
            "chest":             ["radiologic", "chest", "lungs", "71045", "71046"],
            "fracture":          ["fracture", "fixation", "open treatment", "closed treatment", "radius", "femur", "bone"],
            "hypertension":      ["blood pressure", "vascular", "cardiovascular", "hypertensive"],
            "diabetes":          ["glucose", "diabetic", "endocrinology", "metabolic"],
            "pneumonia":         ["respiratory", "lung", "pulmonary", "bronchus"],
            "asthma":            ["bronchospasm", "inhalation", "albuterol", "respiratory"],
            "blood test":        ["laboratory", "blood count", "venipuncture", "assay", "panel"],
            "consultation":      ["office visit", "evaluation", "outpatient", "encounter"],
            "encounter":         ["office visit", "evaluation", "outpatient"],
            "albuterol":         ["inhalation", "bronchodilator", "solution", "j7613"],
            "metformin":         ["diabetes", "hypoglycemic", "oral antidiabetic"],
            "blood count":       ["cbc", "complete blood count", "hematology", "j0698"],
            "ultrasound":        ["76700", "76705", "ultrasound", "abdominal ultrasound", "echography", "diagnostic ultrasound"],
            "ultrasound abdomen": ["76700", "76705", "ultrasound, abdominal", "diagnostic ultrasound", "echography", "abdominal ultrasound"],
            "ct abdomen":        ["74150", "74160", "74170", "74176", "74177", "computed tomography, abdomen", "ct scan", "computed tomography abdomen"],
        }

        query_lower     = query.lower().strip()
        query_terms     = set(re.findall(r"\w+", query_lower))
        expanded_terms  = set(query_terms)

        for term in list(query_terms):
            for syn in synonyms_map.get(term, []):
                expanded_terms.update(re.findall(r"\w+", syn.lower()))

        stop_words         = {"an", "a", "the", "on", "of", "for", "in", "and", "or", "to", "with", "by", "at"}
        core_terms         = {t for t in expanded_terms if t not in stop_words and len(t) > 1}
        synonyms_list      = [s.lower() for s in synonyms_map.get(query_lower, [])]

        # Select pool
        if code_type.upper() == "CPT":
            pool = self.cpt_records
        else:
            pool = self.hcpcs_records

        # If query matches an explicit code directly, check code index first
        explicit_codes = re.findall(r"\b([0-9]{4,5}|[A-Z][0-9]{4})\b", query_lower.upper())
        exact_matches = []
        for ec in explicit_codes:
            rec_direct = self.search_by_code(ec)
            if rec_direct and rec_direct.get("code_type", "").upper() == code_type.upper():
                exact_matches.append((rec_direct, 0.99))
        if exact_matches:
            return exact_matches[:top_k]

        scored: List[Tuple[Dict[str, Any], float]] = []
        for rec in pool:
            rec_code = str(rec.get("code", "")).lower()
            combined = " ".join([
                rec.get("title", ""),
                rec.get("long_description", ""),
                rec.get("category", ""),
            ]).lower()

            score = 0.0

            # Exact code match or mapped code in synonyms
            if rec_code and (rec_code == query_lower or rec_code in query_terms or rec_code in synonyms_list):
                score += 0.90

            # Direct phrase / synonym match
            if query_lower in combined or any(s in combined for s in synonyms_list):
                score += 0.55

            # Core-term overlap
            if core_terms:
                hit = sum(1 for t in core_terms if t in combined)
                score += (hit / len(core_terms)) * 0.40

            if score > 0.12:
                scored.append((rec, round(min(0.96, score), 2)))

        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]
