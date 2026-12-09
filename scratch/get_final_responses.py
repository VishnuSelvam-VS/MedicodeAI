import os
import sys
import json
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

CASE_2_TEXT = """
case_id: CASE-20261001-0002
patient: SYN-0002
provider / plan: HealthSecure Plus
policy_id: POL-2026-2001
coverage_start: 2026-01-01
coverage_end: 2026-12-31
admission_date: 2026-02-05
authorization_status: OBTAINED
authorization_reference: AUTH-260205-1001
covered_services: "Inpatient hospitalization and medically necessary diagnostic and therapeutic services."
exclusions: "Routine wellness screening and services not medically necessary for the documented condition."
claim_total: 12550.00

Itemized charges:
Consultation: 900.00
Laboratory investigations: 1950.00
Imaging / diagnostic service: 1800.00
Medicines: 2450.00
Inpatient / service charges: 5450.00

Pre-authorization was obtained for the planned admission. AUTH-260205-1001.
Diagnosis: Acute gastroenteritis with dehydration.
"""

from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)

res1 = client.post(
    "/api/v1/analyze",
    files={"file": ("case1.txt", CASE_1_TEXT, "text/plain")},
    data={"case_id": "CASE-20261001-0001"}
).json()

res2 = client.post(
    "/api/v1/analyze",
    files={"file": ("case2.txt", CASE_2_TEXT, "text/plain")},
    data={"case_id": "CASE-20261001-0002"}
).json()

ins1 = client.get("/api/claims/CASE-20261001-0001/insurance").json()
ins2 = client.get("/api/claims/CASE-20261001-0002/insurance").json()

print("=== CASE 1 INSURANCE JSON ===")
print(json.dumps(ins1, indent=2))

print("\n=== CASE 2 INSURANCE JSON ===")
print(json.dumps(ins2, indent=2))
