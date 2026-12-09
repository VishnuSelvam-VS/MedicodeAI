import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CASE_1_TEXT = """
case_id: CASE-20261001-0001
patient: PAT-2026-0001
provider / plan: MediShield Gold
policy_id: POL-2026-2000
coverage_start: 2026-01-01
coverage_end: 2026-12-31
admission_date: 2026-02-01
authorization_status: OBTAINED
authorization_reference: AUTH-2026-901
covered_services: "Inpatient hospitalization and medically necessary diagnostic and therapeutic services."
exclusions: "Routine wellness screening and services not medically necessary for the documented condition."
claim_total: USD 11,400.00

Itemized charges:
Consultation: 800.00
Laboratory investigations: 1600.00
Imaging / diagnostic service: 1500.00
Medicines: 2500.00
Inpatient / service charges: 5000.00

Pre-authorization was obtained for the planned admission. AUTH-2026-901.
Diagnosis: Community-acquired pneumonia.
"""

from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)

res1 = client.post(
    "/api/v1/analyze",
    files={"file": ("case1.txt", CASE_1_TEXT, "text/plain")},
    data={"case_id": "CASE-20261001-0001"}
).json()

print("CASE 1 BILLING RESULT:")
print("Insurance Billing:", res1.get("insurance", {}).get("billing"))
print("Insurance Authorization:", res1.get("insurance", {}).get("authorization"))
print("Review Result Authorization:", res1.get("insurance_review", {}).get("authorization_validation"))
print("Line items in claim data:", res1.get("claim_data", {}).get("line_items"))
