import sys, os, pytest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from integrations.coding.validation_engine import CPTValidationEngine, MedicationCodeValidator
from agents.orchestrator import MediCodeAIOrchestrator
from clinical_extractor.governing_extractor import GoverningExtractor

@pytest.fixture(scope='module')
def cpt_engine(): return CPTValidationEngine()

@pytest.fixture(scope='module')
def med_validator(): return MedicationCodeValidator()

@pytest.fixture(scope='module')
def orchestrator(): return MediCodeAIOrchestrator()

@pytest.fixture(scope='module')
def gov_extractor(): return GoverningExtractor()

PNEUMONIA_TEXT = ('Patient presents with high fever, productive cough. Chest X-ray reveals right lower lobe consolidation. Assessment: Community-acquired pneumonia. Plan: IV antibiotics.')
NEGATED_TEXT = ('Patient presents with cough. No evidence of pneumonia. Diagnosis: Acute upper respiratory infection.')

class TestSpec01_PneumoniaICD10:
    def test_gets_j189(self, orchestrator):
        res = orchestrator.process_document_workflow(file_input=PNEUMONIA_TEXT, filename='pneu.txt')
        codes = [r['code'] for r in res['coding']['icd10_recommendations']]
        assert 'J18.9' in codes, f'Expected J18.9: {codes}'
    def test_has_evidence(self, orchestrator):
        res = orchestrator.process_document_workflow(file_input=PNEUMONIA_TEXT, filename='pneu.txt')
        recs = res['coding']['icd10_recommendations']
        top = next((r for r in recs if r['code']=='J18.9'), recs[0] if recs else {})
        assert top.get('evidence'), 'ICD-10 must have evidence'
    def test_confirmed_diagnosis_extracted(self, gov_extractor):
        dao = gov_extractor.extract(PNEUMONIA_TEXT, case_id='T01')
        codeable = [e.entity.lower() for e in dao.get_codeable_diagnoses()]
        assert any('pneumonia' in c for c in codeable), f'Not found: {codeable}'

class TestSpec02_NegatedPneumonia:
    def test_not_in_codeable(self, gov_extractor):
        dao = gov_extractor.extract(NEGATED_TEXT, case_id='T02')
        codeable = [e.entity.lower() for e in dao.get_codeable_diagnoses()]
        assert not any('pneumonia' in c for c in codeable), f'Should not be codeable: {codeable}'
    def test_in_negated(self, gov_extractor):
        dao = gov_extractor.extract(NEGATED_TEXT, case_id='T02')
        negated = [e.entity.lower() for e in dao.negated_conditions]
        assert any('pneumonia' in n for n in negated), f'Should be negated: {negated}'
    def test_j189_not_in_pipeline(self, orchestrator):
        res = orchestrator.process_document_workflow(file_input=NEGATED_TEXT, filename='neg.txt')
        codes = [r['code'] for r in res['coding']['icd10_recommendations']]
        assert 'J18.9' not in codes, f'J18.9 must not appear: {codes}'

class TestSpec03_ChestXrayCPT:
    def test_cross_family_low_confidence(self, cpt_engine):
        r = cpt_engine.validate_cpt('chest x-ray','44950','Appendectomy; for ruptured appendix','Chest X-ray performed',['pneumonia'])
        assert r['confidence'] < 90 and r['status'] in ('REJECTED','NEEDS_REVIEW','NOT_ENOUGH_EVIDENCE')
    def test_correct_radiology_validates(self, cpt_engine):
        r = cpt_engine.validate_cpt('chest x-ray','71046','Radiologic examination, chest; 2 views','Chest x-ray ordered showing consolidation',['pneumonia'])
        assert r['status'] == 'VALIDATED'
    def test_tox_code_not_validated(self, cpt_engine):
        r = cpt_engine.validate_cpt('chest x-ray','80305','Drug test, presumptive; any number of drug classes','Chest x-ray showing pneumonia',['pneumonia'])
        assert r['status'] in ('REJECTED','NEEDS_REVIEW')

class TestSpec04_IVFluidCPT:
    def test_36558_hard_reject(self, cpt_engine):
        r = cpt_engine.validate_cpt('iv fluid administration','36558','Insertion of peripherally inserted central venous catheter','IV crystalloid fluid administered',['dehydration'])
        assert r['status'] == 'REJECTED' and r.get('hard_reject') is True
    def test_36560_hard_reject(self, cpt_engine):
        r = cpt_engine.validate_cpt('iv fluid','36560','Insertion of tunneled centrally inserted central venous catheter','IV saline infusion given',['sepsis'])
        assert r['status'] == 'REJECTED' and r.get('hard_reject') is True

class TestSpec05_ObservationCPT:
    def test_80305_hard_reject(self, cpt_engine):
        r = cpt_engine.validate_cpt('observation','80305','Drug test, presumptive; any number of drug classes','Patient under clinical observation',['pneumonia'])
        assert r['status'] == 'REJECTED' and r.get('hard_reject') is True
    def test_80306_hard_reject(self, cpt_engine):
        r = cpt_engine.validate_cpt('monitoring','80306','Drug test, presumptive; read by instrument','Patient under monitoring',['dengue fever'])
        assert r['status'] == 'REJECTED' and r.get('hard_reject') is True
    def test_clinical_obs_rejected(self, cpt_engine):
        r = cpt_engine.validate_cpt('clinical observation','80305','Drug test, presumptive; any number of drug classes','Patient admitted for clinical observation',['acute kidney injury'])
        assert r['status'] == 'REJECTED'

class TestSpec06_OralParacetamolHCPCS:
    def test_oral_j_code_rejected(self, med_validator):
        r = med_validator.validate_medication_code('paracetamol','500mg','ORAL','J1455','Injection, fosaprepitant, 1 mg')
        assert r['status'] == 'REJECTED' and r['reject_category'] == 'ROUTE_MISMATCH'
    def test_po_acetaminophen_rejected(self, med_validator):
        r = med_validator.validate_medication_code('paracetamol','500mg','PO','J0131','Injection, acetaminophen, 10 mg')
        assert r['status'] == 'REJECTED' and r['reject_category'] == 'ROUTE_MISMATCH'
    def test_iv_passes_route(self, med_validator):
        r = med_validator.validate_medication_code('paracetamol','1000mg','IV','J0131','Injection, acetaminophen, 10 mg')
        assert r['reject_category'] != 'ROUTE_MISMATCH'

class TestSpec07_ActivePolicyAtServiceDate:
    def test_active_on_service(self):
        assert MediCodeAIOrchestrator._get_policy_status_at_service('2025-05-27','2026-05-27','2025-11-11') == 'ACTIVE'
    def test_not_affected_by_today(self):
        assert MediCodeAIOrchestrator._get_policy_status_at_service('2020-01-01','2021-12-31','2021-06-15') == 'ACTIVE'
    def test_dual_status_keys(self, orchestrator):
        res = orchestrator.process_document_workflow(file_input='Patient seen for hypertension. Coverage period: 2025-01-01 to 2026-12-31. Total: INR 5000.', service_date='2025-06-15')
        claim = res.get('claim_data', {})
        assert 'policy_status_at_service_date' in claim and 'current_policy_status' in claim

class TestSpec08_PolicyExpiredBeforeService:
    def test_inactive_when_expired_before_service(self):
        assert MediCodeAIOrchestrator._get_policy_status_at_service('2024-01-01','2024-12-31','2025-06-01') == 'INACTIVE'
    def test_sentinel_expired(self, orchestrator):
        res = orchestrator.process_document_workflow(file_input='Patient with gastritis. Policy ID: POL_EXPIRED_99.', policy_id='POL_EXPIRED_99', service_date='2025-11-11')
        assert res.get('insurance_review', {}).get('policy_status') in ('EXPIRED','EXPIRED_AT_SERVICE')

class TestSpec09_DualPolicyStatus:
    def test_active_at_service_expired_today(self):
        s = MediCodeAIOrchestrator._get_policy_status_at_service('2025-05-27','2026-05-27','2025-11-11')
        c = MediCodeAIOrchestrator._get_current_policy_status('2025-05-27','2026-05-27')
        assert s == 'ACTIVE' and c == 'EXPIRED'

class TestSpec10_INRPreserved:
    def test_symbol(self):
        assert MediCodeAIOrchestrator._currency_symbol('INR') == '₹'
    def test_not_converted(self, orchestrator):
        res = orchestrator.process_document_workflow(file_input='AKI patient. Total billed: INR 11,250. Coverage period: 2025-01-01 to 2027-01-01.', service_date='2025-11-11')
        assert res.get('claim_data', {}).get('currency', 'USD') == 'INR'
    def test_billing_symbol(self, orchestrator):
        res = orchestrator.process_document_workflow(file_input='Hypertension. Billing total: INR 11,250. Coverage period: 2025-01-01 to 2027-01-01.', service_date='2025-06-01')
        assert res.get('billing', {}).get('currency_symbol', '') == '₹'

class TestSpec11_MissingAuthNeedsReview:
    def test_not_auto_denied(self, orchestrator):
        res = orchestrator.process_document_workflow(file_input='Patient admitted for elective procedure. Diagnosis: Appendicitis. Pre-authorization evidence not attached. Coverage period: 2025-01-01 to 2027-01-01. Total billed: INR 25000.', service_date='2025-08-01')
        review = res.get('insurance_review', {})
        fs = review.get('final_review_status', '')
        ld = review.get('decision', '')
        assert fs != 'APPROVED'
        assert fs in ('PENDING_AUTHORIZATION','HUMAN_REVIEW_REQUIRED','PENDING_DOCUMENTATION','INSUFFICIENT_INFORMATION') or ld in ('REQUEST_INFORMATION','FLAG_RISK'), f'Got: {fs}/{ld}'
    def test_auth_not_approved(self, orchestrator):
        res = orchestrator.process_document_workflow(file_input='Patient admitted for elective surgery. Pre-authorization evidence not attached. Coverage period: 2025-01-01 to 2027-01-01.', service_date='2025-09-01')
        auth = res.get('insurance_review', {}).get('authorization_status', 'UNKNOWN')
        assert auth != 'APPROVED'

class TestSpec12_MissingInvoiceFlag:
    def test_flag_raised(self, orchestrator):
        res = orchestrator.process_document_workflow(file_input='Patient admitted with dengue fever. Assessment: Dengue fever (A90). Original invoice not supplied. Coverage period: 2025-01-01 to 2027-01-01.', service_date='2025-07-15')
        flags = (res.get('consistency_report',{}).get('issues',[]) + res.get('insurance_review',{}).get('risk_flags',[]) + res.get('denial_risk',{}).get('risk_factors',[]) + res.get('billing',{}).get('warnings',[]) + res.get('billing',{}).get('errors',[]))
        sd = res.get('documentation_quality',{}).get('supporting_documents',{})
        invoice_ok = sd.get('checks',{}).get('original_invoice', True)
        assert len(flags) > 0 or not invoice_ok

class TestSpec13_LowConfidenceNeedsReview:
    def test_no_evidence_not_validated(self, cpt_engine):
        r = cpt_engine.validate_cpt('observation','99234','Observation or inpatient hospital care, 30-74 minutes','',['pneumonia'])
        assert r['status'] in ('NOT_ENOUGH_EVIDENCE','NEEDS_REVIEW','REJECTED')
    def test_confidence_below_90_not_validated(self, cpt_engine):
        r = cpt_engine.validate_cpt('dialysis','99234','Observation or inpatient hospital care','Patient undergoing hemodialysis for AKI',['acute kidney injury'])
        if r['confidence'] < 90: assert r['status'] != 'VALIDATED'
    def test_validated_requires_90(self, cpt_engine):
        r = cpt_engine.validate_cpt('chest x-ray','71046','Radiologic examination, chest; 2 views','Chest x-ray showing consolidation ordered and performed',['pneumonia'])
        if r['status'] == 'VALIDATED': assert r['confidence'] >= 90

class TestSpec14_MissingDiagnosis:
    ND = 'Patient presents for routine follow-up. No specific complaints. All vital signs normal. No abnormal laboratory findings. No treatment initiated.'
    def test_low_confidence_if_codes(self, orchestrator):
        res = orchestrator.process_document_workflow(file_input=self.ND, filename='nd.txt')
        recs = res['coding']['icd10_recommendations']
        if recs: assert recs[0].get('confidence',0) <= 0.90
    def test_elevated_denial(self, orchestrator):
        res = orchestrator.process_document_workflow(file_input=self.ND, filename='nd.txt')
        d = res.get('denial_risk',{})
        assert d.get('risk_level') in ('MEDIUM','HIGH') or len(d.get('risk_factors',[])) > 0
    def test_returns_list(self, gov_extractor):
        dao = gov_extractor.extract(self.ND, case_id='T14')
        assert isinstance(dao.get_codeable_diagnoses(), list)

class TestSafetyDisclaimers:
    def test_disclaimer_present(self, orchestrator):
        res = orchestrator.process_document_workflow(file_input='Patient with pneumonia. Assessment confirmed. Coverage period: 2025-01-01 to 2027-01-01.', service_date='2025-06-01')
        d = res.get('insurance_review',{}).get('disclaimer','')
        assert d and ('human' in d.lower() or 'qualified' in d.lower())
    def test_honest_engine_name(self):
        from denial_prediction.model import DenialRiskPredictor
        p = DenialRiskPredictor()
        assert 'ML Denial Risk Engine' in p.ENGINE_NAME or 'Rule-Based' in p.ENGINE_NAME
    def test_not_xgboost(self):
        from denial_prediction.model import DenialRiskPredictor
        p = DenialRiskPredictor()
        assert 'xgboost' not in p.ENGINE_TYPE.lower()
    def test_final_guarded(self, orchestrator):
        res = orchestrator.process_document_workflow(file_input='Patient admitted for fever. Diagnosis: dengue fever. Coverage period: 2025-01-01 to 2025-12-31.', service_date='2025-07-01')
        if res.get('final_status','') == 'APPROVED':
            assert res.get('billing',{}).get('status') == 'VALID' and res.get('denial_risk',{}).get('risk_level') == 'LOW'