"""
Audit Logging System for MediCodeAI (Step 19)
Maintains complete governance audit trails for agent actions, coding decisions, and human reviewer modifications.
"""

import json
import datetime
from typing import Optional, Dict, Any
from sqlalchemy.orm import Session
from db.database import AuditLogDB, SessionLocal


class AuditLogger:
    """Governance Audit Logger for MediCodeAI workflow pipeline."""

    @staticmethod
    def log_event(
        agent: str,
        action: str,
        input_reference: Optional[str] = None,
        output_data: Optional[Any] = None,
        recommendation: Optional[str] = None,
        reviewer_decision: Optional[str] = None,
        db: Optional[Session] = None
    ) -> Dict[str, Any]:
        """Logs audit record to database and formatted stdout stream."""
        timestamp = datetime.datetime.utcnow()
        output_str = json.dumps(output_data) if isinstance(output_data, (dict, list)) else str(output_data or "")

        should_close = False
        if db is None:
            db = SessionLocal()
            should_close = True

        try:
            log_entry = AuditLogDB(
                agent=agent,
                action=action,
                timestamp=timestamp,
                input_reference=input_reference,
                output_summary=output_str[:1000] if output_str else None,
                recommendation=recommendation,
                reviewer_decision=reviewer_decision
            )
            db.add(log_entry)
            db.commit()
            db.refresh(log_entry)
            entry_id = log_entry.id
        except Exception as e:
            print(f"[AuditLogger Error] Failed to write DB audit log: {e}")
            entry_id = -1
        finally:
            if should_close:
                db.close()

        log_payload = {
            "id": entry_id,
            "agent": agent,
            "action": action,
            "timestamp": timestamp.isoformat(),
            "input_reference": input_reference,
            "recommendation": recommendation,
            "reviewer_decision": reviewer_decision
        }

        print(f"[AUDIT LOG] [{timestamp.strftime('%Y-%m-%d %H:%M:%S')}] Agent: {agent} | Action: {action} | Ref: {input_reference}")
        return log_payload

    @staticmethod
    def log_coding_decision(
        case_id: str,
        code_system: str,
        recommended_code: str,
        description: str,
        confidence: float,
        evidence: str,
        source: str = "Vishnu1186/cpt-hcpcs-codes",
        model_version: str = "CDC FY2027 / HF v1.0",
        human_override: bool = False,
        final_code: Optional[str] = None,
        review_status: str = "validated",
        db: Optional[Session] = None
    ) -> Dict[str, Any]:
        """Specific coding decision audit logger complying with Step 19 governance specifications."""
        output_data = {
            "case_id": case_id,
            "code_system": code_system, # ICD10, CPT, HCPCS
            "recommended_code": recommended_code,
            "description": description,
            "confidence": round(confidence, 2),
            "evidence": evidence,
            "source": source,
            "model_version": model_version,
            "human_override": human_override,
            "final_code": final_code or recommended_code,
            "review_status": review_status
        }
        return AuditLogger.log_event(
            agent=f"Coding Agent ({code_system})",
            action=f"Assign {code_system} Code: {recommended_code}",
            input_reference=case_id,
            output_data=output_data,
            recommendation=f"{recommended_code} ({description})",
            db=db
        )
