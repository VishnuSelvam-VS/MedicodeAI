import json
from pathlib import Path
from agents.orchestrator import MediCodeAIOrchestrator
from agents.insurance_claims_agent.agent import InsuranceClaimsAgent

def test_approve_case():
    print("Initializing Orchestrator and Insurance Claims Agent...")
    orchestrator = MediCodeAIOrchestrator()
    claims_agent = InsuranceClaimsAgent()
    
    file_path = Path("datasets/medical_reports/test_case_approve.txt")
    print(f"\nProcessing document: {file_path}")
    
    # Run through the pipeline up to the review stage
    with open(file_path, "r", encoding="utf-8") as f:
        text = f.read()
        
    print("\nRunning extraction and upstream agents...")
    res = orchestrator.process_document_workflow(
        file_input=text, 
        filename="test_case_approve.txt",
        service_date="2026-09-20"
    )
    
    print("\nPreparing inputs for Insurance Claims Agent...")
    claim_data = res.get("claim_data", {})
    # Map fields for the claims agent
    claim_data["diagnosis_codes"] = claim_data.get("diagnosis_codes", [])
    claim_data["procedure_codes"] = claim_data.get("procedure_codes", [])
    claim_data["total_charge"] = claim_data.get("total_billed_amount", 0)
    
    # We create line items from procedure codes if missing
    if "line_items" not in claim_data:
        claim_data["line_items"] = [{"code": c} for c in claim_data["procedure_codes"]]
    
    policy_id = claim_data.get("policy_id")
    policy_info = {}
    if policy_id:
        policy_info = next((p for p in orchestrator.policies_db if p.get("policy_id") == policy_id), {})
        
    clinical_doc = res.get("document_analysis", {})
    
    coding_output = {
        "icd10_codes": res.get("coding", {}).get("icd10_recommendations", []),
        "cpt_hcpcs_codes": res.get("coding", {}).get("cpt_recommendations", [])
    }
    
    auth_info = {
        "status": "APPROVED" if claim_data.get("prior_auth_approved") else "UNKNOWN"
    }

    print("\nRunning Insurance Claims Agent validate_claim()...")
    final_decision = claims_agent.validate_claim(
        claim_data=claim_data,
        policy_info=policy_info,
        clinical_doc=clinical_doc,
        authorization_info=auth_info,
        coding_output=coding_output
    )
    
    print("\n" + "="*60)
    print("INSURANCE CLAIMS AGENT OUTPUT (JSON)")
    print("="*60)
    print(json.dumps(final_decision, indent=2))
    print("="*60)

if __name__ == "__main__":
    test_approve_case()
