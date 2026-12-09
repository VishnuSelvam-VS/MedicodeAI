import json
from pathlib import Path
from agents.orchestrator import MediCodeAIOrchestrator

def test_all_cases():
    print("Initializing Orchestrator...")
    orchestrator = MediCodeAIOrchestrator()
    
    cases = [
        ("datasets/medical_reports/test_case_flag_risk.txt", "2026-09-21"),
        ("datasets/medical_reports/test_case_request_info.txt", "2026-09-22")
    ]
    
    for file_path, service_date in cases:
        print("\n" + "="*80)
        print(f"PROCESSING: {file_path}")
        print("="*80)
        
        path = Path(file_path)
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
            
        res = orchestrator.process_document_workflow(
            file_input=text, 
            filename=path.name,
            service_date=service_date
        )
        
        print(f"\nFinal System Status: {res.get('final_status')}")
        print("Insurance Claims Agent Output (JSON):")
        print(json.dumps(res.get("insurance_review"), indent=2))
        
if __name__ == "__main__":
    test_all_cases()
