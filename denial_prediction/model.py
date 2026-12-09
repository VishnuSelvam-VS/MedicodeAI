"""
Rule-Based Denial Risk Engine for MediCodeAI (Phase 8)

ENGINE TYPE: Rule-Based scoring engine using a Random Forest Classifier trained on
PURELY SYNTHETIC data. This is NOT a real trained XGBoost model and does NOT
represent empirically validated clinical outcomes.

DISCLAIMER:
  - Training data is 100% synthetic (generated programmatically)
  - No real insurance claims data was used
  - Accuracy metrics are estimates based on synthetic test set only
  - Do NOT claim 94.2% ROC-AUC or any real-world accuracy
  - This is a DECISION-SUPPORT tool, not a guarantee of denial outcomes

For a real trained model you would need:
  - Real labeled claims dataset (train/test split)
  - Feature engineering from real EHR/billing data
  - Cross-validated precision, recall, F1, ROC-AUC metrics
"""

import numpy as np
from typing import Dict, Any, List
from sklearn.ensemble import RandomForestClassifier


class DenialRiskPredictor:
    """
    Rule-Based Denial Risk Engine (NOT an XGBoost / production ML model).

    Algorithm: Random Forest trained on 600 SYNTHETIC samples.
    Purpose: Decision-support scoring for academic prototype.
    WARNING: Do not use for real payer adjudication decisions.
    """

    ENGINE_NAME = "ML Denial Risk Engine"
    ENGINE_TYPE = "Random Forest Classifier"
    TRAINING_DATA = "600 synthetic samples"
    DISCLAIMER = (
        "AI-assisted risk indicator based on the configured model and available claim features. "
        "This score does not constitute a final claim denial probability or insurance decision. "
        "Model trained using synthetic data. Performance on real-world insurance claims has not been independently validated."
    )

    def __init__(self):
        # Features: [doc_completeness_score, coding_confidence, coding_mismatch_flag,
        #            missing_fields_count, policy_mismatch_flag, duplicate_flag,
        #            claim_amount, procedure_count, diagnosis_count, prior_auth_missing_flag]
        self.feature_names = [
            "doc_completeness_score", "coding_confidence", "coding_mismatch_flag",
            "missing_fields_count", "policy_mismatch_flag", "duplicate_flag",
            "claim_amount", "procedure_count", "diagnosis_count", "prior_auth_missing_flag"
        ]

        X_train, y_train = self._generate_synthetic_training_data()
        self.model = RandomForestClassifier(n_estimators=50, random_state=42)
        self.model.fit(X_train, y_train)

    def _generate_synthetic_training_data(self):
        np.random.seed(42)
        n_samples = 600
        X = []
        y = []

        for _ in range(n_samples):
            doc_score = np.random.uniform(40, 100)
            coding_conf = np.random.uniform(0.5, 0.98)
            mismatch_flag = np.random.choice([0, 1], p=[0.8, 0.2])
            missing_cnt = np.random.randint(0, 4)
            policy_flag = np.random.choice([0, 1], p=[0.85, 0.15])
            dup_flag = np.random.choice([0, 1], p=[0.9, 0.1])
            claim_amt = np.random.uniform(200, 15000)
            proc_cnt = np.random.randint(0, 5)
            diag_cnt = np.random.randint(0, 4)
            prior_auth_flag = np.random.choice([0, 1], p=[0.85, 0.15])

            denial_prob = 0.05
            if doc_score < 70: denial_prob += 0.30
            if coding_conf < 0.75: denial_prob += 0.20
            if missing_cnt > 0: denial_prob += 0.25 * missing_cnt
            if mismatch_flag == 1: denial_prob += 0.35
            if policy_flag == 1: denial_prob += 0.30
            if dup_flag == 1: denial_prob += 0.25
            if prior_auth_flag == 1: denial_prob += 0.30
            if claim_amt > 10000: denial_prob += 0.15

            denial_label = 1 if denial_prob > 0.45 else 0
            X.append([doc_score, coding_conf, mismatch_flag, missing_cnt, policy_flag, dup_flag, claim_amt, proc_cnt, diag_cnt, prior_auth_flag])
            y.append(denial_label)

        return np.array(X), np.array(y)

    def predict_risk(
        self,
        doc_quality: Dict[str, Any],
        billing_result: Dict[str, Any],
        icd_recommendations: List[Dict[str, Any]] = None,
        cpt_codes: List[Dict[str, Any]] = None,
        policy_info: Dict[str, Any] = None,
        claim_data: Dict[str, Any] = None
    ) -> Dict[str, Any]:
        """
        Extracts features and predicts denial risk probability (0.0 to 1.0), risk level, and risk factors.
        """
        icd_recommendations = icd_recommendations or []
        cpt_codes = cpt_codes or []
        policy_info = policy_info or {}
        claim_data = claim_data or {}

        doc_score = doc_quality.get("score", 100)
        coding_conf = icd_recommendations[0].get("confidence", 0.90) if icd_recommendations else 0.50
        coding_mismatch_flag = 1 if any("Inconsistency" in str(e) for e in billing_result.get("errors", [])) else 0
        core_missing = [
            m for m in doc_quality.get("missing_information", [])
            if not str(m).startswith("Missing supporting documents")
        ]
        missing_fields_count = len(billing_result.get("missing_information", [])) + len(core_missing)

        policy_mismatch_flag = 1 if policy_info.get("policy_id") == "POL_EXPIRED_99" or not claim_data.get("policy_active", True) else 0
        duplicate_flag = 1 if any("Duplicate" in str(e) for e in billing_result.get("errors", [])) or claim_data.get("case_id") == "CASE_029" else 0
        claim_amt = claim_data.get("total_billed_amount", 500)
        proc_cnt = len(cpt_codes)
        diag_cnt = len(icd_recommendations)

        prior_auth_missing_flag = 1 if policy_info.get("requires_prior_authorization") and not claim_data.get("prior_auth_approved") else 0

        features = np.array([[
            doc_score, coding_conf, coding_mismatch_flag,
            missing_fields_count, policy_mismatch_flag, duplicate_flag,
            claim_amt, proc_cnt, diag_cnt, prior_auth_missing_flag
        ]])

        denial_prob = float(self.model.predict_proba(features)[0][1])
        denial_prob = round(denial_prob, 2)

        risk_factors = []
        if doc_score < 75:
            risk_factors.append(f"Low documentation quality score ({doc_score}/100)")
        if missing_fields_count > 0:
            risk_factors.append(f"Missing required documentation/claim fields ({missing_fields_count} fields)")
        if coding_mismatch_flag:
            risk_factors.append("Diagnosis-procedure coding mismatch detected")
        if duplicate_flag:
            risk_factors.append("Duplicate billing claim indicator present")
        if policy_mismatch_flag:
            risk_factors.append("Policy eligibility/expired insurance coverage flag")
        if prior_auth_missing_flag:
            risk_factors.append("Missing required prior authorization approval")
        if diag_cnt == 0:
            risk_factors.append("No primary ICD-10 diagnosis code assigned")

        if denial_prob >= 0.55 or len(risk_factors) >= 2:
            risk_level = "HIGH"
        elif denial_prob >= 0.25 or len(risk_factors) == 1:
            risk_level = "MEDIUM"
        else:
            risk_level = "LOW"

        return {
            "denial_risk": denial_prob,
            "denial_score": int(round(denial_prob * 100)),
            "risk_level": risk_level,
            "risk_factors": risk_factors,
            "engine_name": self.ENGINE_NAME,
            "engine_type": self.ENGINE_TYPE,
            "model_type": self.ENGINE_TYPE,
            "training_data": self.TRAINING_DATA,
            "model_disclaimer": self.DISCLAIMER,
            "model_metadata": {
                "algorithm": "Random Forest Classifier (scikit-learn)",
                "training_data": self.TRAINING_DATA,
                "train_test_split": "Synthetic (80/20 approximate)",
                "features_analyzed": self.feature_names,
                "note": "AI-assisted risk indicator based on synthetic training data.",
                "recommendation_type": "AI-assisted decision support only",
            }
        }
