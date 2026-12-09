"""
Insurance Review Agent for MediCodeAI (Phase 9) — v2 Evidence-Grounded Review
Decision-support engine performing policy eligibility, coverage, benefit,
medical necessity, authorization, and claim review analysis.

KEY BEHAVIOR CHANGES vs v1:
  - NEVER automatically returns APPROVE when authorization is missing
  - Returns structured decision: COVERED | NOT_COVERED | PENDING_DOCUMENTATION
    | PENDING_AUTHORIZATION | HUMAN_REVIEW_REQUIRED | INSUFFICIENT_INFORMATION
  - Returns full reasoning chain with individual check statuses
  - Does NOT fabricate policy approval

THIS IS NOT A MEDICAL DIAGNOSIS SYSTEM.
DOES NOT DIAGNOSE OR PRESCRIBE TREATMENT.
"""

from typing import Dict, Any, List, Optional


class InsuranceReviewAgent:
    """Insurance Review Decision-Support Agent for MediClaims (v2)."""

    # ── Decision hierarchy (lower index = higher severity / blocks approval) ──
    _DECISION_PRIORITY = [
        "NOT_COVERED",
        "PENDING_AUTHORIZATION",
        "PENDING_DOCUMENTATION",
        "HUMAN_REVIEW_REQUIRED",
        "INSUFFICIENT_INFORMATION",
        "COVERED",           # Only reachable if all checks pass
    ]

    def review_claim(
        self,
        claim_data: Dict[str, Any],
        doc_quality: Dict[str, Any],
        billing_result: Dict[str, Any],
        denial_result: Dict[str, Any],
        icd_recommendations: List[Dict[str, Any]],
        cpt_codes: List[Dict[str, Any]],
        policy_info: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Evaluates policy eligibility, benefit coverage, authorization,
        medical necessity support, and coding consistency.

        Returns structured output with individual check statuses and reasons.
        NEVER returns automatic APPROVE/COVERED without all checks passing.
        """
        policy_info = policy_info or {}
        risk_flags  = []
        reasons     = []

        # ── 1. Policy active check — evaluated against DATE OF SERVICE ─────────
        # CRITICAL: Do NOT check policy_active against today's date.
        # A policy that was active on the service date must be treated as ACTIVE for claim purposes,
        # even if it has since expired.
        policy_id = (
            policy_info.get("policy_id")
            or claim_data.get("policy_id")
        )
        policy_active = claim_data.get("policy_active", False)

        # Use the service-date-specific status when available (from orchestrator)
        policy_status_at_service = claim_data.get("policy_status_at_service_date", "CANNOT_VERIFY")
        current_policy_status    = claim_data.get("current_policy_status", "CANNOT_VERIFY")
        policy_start             = claim_data.get("policy_start")
        policy_end               = claim_data.get("policy_end")
        service_date             = claim_data.get("service_date") or claim_data.get("date_of_service")

        if not policy_id or policy_id == "NOT_EXTRACTED":
            policy_status = "UNKNOWN"
            risk_flags.append("Policy ID was not found in the source document.")
            reasons.append("Policy ID not extracted from document — cannot verify coverage.")
        elif policy_id == "POL_EXPIRED_99":
            # Sentinel for known-expired demo policy
            policy_status = "EXPIRED"
            risk_flags.append("Patient policy is confirmed expired (sentinel POL_EXPIRED_99).")
            reasons.append(f"Policy '{policy_id}' is expired — inactive during the service date.")
        elif policy_status_at_service == "INACTIVE":
            # Policy was not active on the DATE OF SERVICE
            policy_status = "EXPIRED"
            risk_flags.append(
                f"Policy '{policy_id}' was NOT active on service date {service_date}. "
                f"Coverage period: {policy_start} → {policy_end}."
            )
            reasons.append(
                f"Policy '{policy_id}' coverage period ({policy_start} → {policy_end}) "
                f"did not include service date {service_date}."
            )
        elif policy_status_at_service == "ACTIVE":
            policy_status = "ACTIVE"
            # Note: current policy may have expired AFTER the service date — this is OK for claim purposes
            if current_policy_status == "EXPIRED":
                reasons.append(
                    f"Policy '{policy_id}' was ACTIVE on service date {service_date} "
                    f"(coverage: {policy_start} → {policy_end}). "
                    f"Note: Policy has since expired, but this does NOT affect claim eligibility."
                )
            else:
                reasons.append(
                    f"Policy '{policy_id}' is active during service date {service_date} "
                    f"(coverage: {policy_start} → {policy_end})."
                )
        elif policy_active is False:
            policy_status = "EXPIRED"
            risk_flags.append("Patient policy is expired or inactive at time of service.")
            reasons.append(f"Policy '{policy_id}' is expired or inactive during the service date.")
        else:
            policy_status = "ACTIVE"
            reasons.append(f"Policy '{policy_id}' is recorded as active during the encounter period.")

        # ── 2. Coverage check ──────────────────────────────────────────────────
        covered_services  = policy_info.get("covered_services", [])
        exclusions        = policy_info.get("exclusions", [])
        primary_diag_desc = (
            icd_recommendations[0].get("description", "")
            if icd_recommendations else ""
        )

        # Exclusion check
        exclusion_match = False
        if exclusions and primary_diag_desc:
            for excl in exclusions:
                if isinstance(excl, str) and excl.lower() in primary_diag_desc.lower():
                    exclusion_match = True
                    risk_flags.append(f"Condition may match exclusion: '{excl}'.")
                    reasons.append(f"Policy exclusion '{excl}' potentially applies to diagnosed condition.")
                    break

        if exclusion_match:
            coverage_status = "EXCLUDED"
        elif covered_services and primary_diag_desc:
            covered = any(
                s.lower() in primary_diag_desc.lower()
                for s in covered_services
            )
            if covered:
                coverage_status = "POTENTIALLY_COVERED"
                reasons.append("Primary diagnosis appears within listed covered services.")
            else:
                coverage_status = "UNCERTAIN"
                risk_flags.append(f"Condition '{primary_diag_desc}' not explicitly listed under covered services.")
                reasons.append("Primary diagnosis not found in covered services list — coverage uncertain.")
        elif not icd_recommendations:
            coverage_status = "UNCERTAIN"
            risk_flags.append("No confirmed ICD-10 diagnosis — coverage cannot be determined.")
            reasons.append("No codeable diagnosis present to match against policy coverage.")
        else:
            # No covered_services list available (policy not fully loaded) — uncertain
            coverage_status = "UNCERTAIN"
            reasons.append("Policy covered services list not available — coverage assumed uncertain.")

        # ── 3. Authorization check ─────────────────────────────────────────────
        auth_required         = policy_info.get("requires_prior_authorization", False)
        auth_evidence_present = claim_data.get("prior_auth_approved")

        if auth_required:
            if auth_evidence_present is True:
                auth_status = "APPROVED"
                reasons.append("Prior authorization is required and authorization evidence is present.")
            elif auth_evidence_present is False:
                auth_status = "MISSING"
                risk_flags.append("Prior authorization is required but authorization evidence was NOT found.")
                reasons.append(
                    "Pre-authorization evidence not supplied. Policy requires prior authorization "
                    "before service can be approved."
                )
            else:
                # None = not determined
                auth_status = "UNKNOWN"
                risk_flags.append("Authorization requirement exists; authorization status could not be confirmed.")
                reasons.append("Authorization status undetermined — manual review required.")
        else:
            auth_status = "NOT_REQUIRED"
            reasons.append("Policy does not require prior authorization for this service.")

        # ── 4. Documentation status check ─────────────────────────────────────
        doc_score  = doc_quality.get("score", 0)
        doc_status_raw = doc_quality.get("status", "UNKNOWN")
        missing    = doc_quality.get("missing_information", [])

        if doc_status_raw in ("DEFICIENT",) or doc_score < 50:
            documentation_status = "INSUFFICIENT"
            risk_flags.append(f"Clinical documentation is deficient (score {doc_score}/100).")
            reasons.append(f"Documentation score {doc_score}/100 — required clinical elements are missing.")
        elif missing or doc_status_raw == "INCOMPLETE" or doc_score < 70:
            documentation_status = "PARTIAL"
            risk_flags.append(f"Clinical documentation is incomplete (score {doc_score}/100).")
            reasons.append(f"Documentation score {doc_score}/100 — some clinical elements may need clarification.")
        else:
            documentation_status = "COMPLETE"
            reasons.append(f"Clinical documentation scored {doc_score}/100 — appears complete.")

        # ── 5. Coding consistency check ────────────────────────────────────────
        billing_errors = billing_result.get("errors", [])
        has_coding_error = any(
            "Inconsistency" in str(e) or "mismatch" in str(e).lower()
            for e in billing_errors
        )
        if billing_result.get("status") == "INVALID" or has_coding_error:
            coding_status = "INCONSISTENT"
            for err in billing_errors:
                if "Inconsistency" in str(err):
                    risk_flags.append(f"Coding error: {err}")
                    reasons.append(f"Billing coding inconsistency detected: {err}")
        elif not icd_recommendations:
            coding_status = "UNCERTAIN"
            risk_flags.append("No ICD-10 recommendation available for consistency check.")
        else:
            coding_status = "CONSISTENT"
            reasons.append("Billing codes appear internally consistent.")

        # ── 6. Waiting period check ────────────────────────────────────────────
        waiting_period = policy_info.get("waiting_period")
        if waiting_period:
            waiting_status = "REQUIRES_CHECK"
            risk_flags.append(f"Policy has a waiting period: '{waiting_period}' — eligibility requires verification.")
            reasons.append(f"Waiting period '{waiting_period}' must be verified against admission date.")
        else:
            waiting_status = "NO_WAITING_PERIOD_SPECIFIED"

        # ── 7. Medical necessity check ─────────────────────────────────────────
        if icd_recommendations:
            top_rec = icd_recommendations[0]
            top_conf = top_rec.get("confidence", 0)
            if top_conf >= 0.80 and documentation_status in ("COMPLETE", "PARTIAL"):
                med_necessity_status = "SUPPORTED"
                reasons.append(
                    f"Medical necessity is supported by ICD-10 recommendation '{top_rec.get('code')}' "
                    f"(confidence {top_conf:.0%})."
                )
            else:
                med_necessity_status = "UNCERTAIN"
                risk_flags.append("Medical necessity support is uncertain — documentation or coding confidence insufficient.")
                reasons.append("Medical necessity assessment requires additional documentation.")
        else:
            med_necessity_status = "UNSUPPORTED"
            risk_flags.append("No primary ICD-10 diagnosis — medical necessity cannot be established.")
            reasons.append("Absence of a confirmed diagnosis makes medical necessity determination impossible.")

        # ── 8. Denial risk flag ────────────────────────────────────────────────
        risk_level = denial_result.get("risk_level", "LOW")
        denial_pct = denial_result.get("denial_risk", 0.0)
        if risk_level == "HIGH":
            risk_flags.append(f"High AI-predicted denial risk ({denial_pct * 100:.0f}%).")
            reasons.append(
                f"ML denial risk model predicts {denial_pct * 100:.0f}% denial probability — "
                "manual adjudication recommended."
            )

        # ── 9. Consistency issues ──────────────────────────────────────────────
        consistency_issues = claim_data.get("consistency_issues", [])
        if consistency_issues:
            for issue in consistency_issues:
                risk_flags.append(f"Consistency: {issue}")
            reasons.append(
                f"{len(consistency_issues)} source-document consistency issue(s) detected."
            )

        # ── Final Decision Logic ───────────────────────────────────────────────
        # Determine the most restrictive decision state

        if policy_status in ("EXPIRED", "EXPIRED_AT_SERVICE", "INACTIVE_AT_SERVICE"):
            final_decision = "NOT_COVERED"
            if policy_status == "INACTIVE_AT_SERVICE":
                decision_reason = (
                    f"Claim cannot be covered: policy '{policy_id}' coverage period "
                    f"({policy_start} → {policy_end}) did not include service date {service_date}."
                )
            else:
                decision_reason = "Claim cannot be covered under an expired or inactive policy."

        elif exclusion_match:
            final_decision = "NOT_COVERED"
            decision_reason = "Primary diagnosis matches a policy exclusion."

        elif coding_status == "INCONSISTENT":
            final_decision = "HUMAN_REVIEW_REQUIRED"
            decision_reason = "Coding inconsistency detected — certified reviewer must adjudicate."

        elif auth_status == "MISSING":
            final_decision = "PENDING_AUTHORIZATION"
            decision_reason = (
                "Prior authorization is required for this service but authorization evidence "
                "was not found in the submitted documentation. "
                "This does NOT automatically deny the claim — please submit authorization evidence."
            )

        elif auth_status == "UNKNOWN":
            final_decision = "HUMAN_REVIEW_REQUIRED"
            decision_reason = "Authorization status could not be determined — human review required."

        elif documentation_status == "INSUFFICIENT":
            final_decision = "PENDING_DOCUMENTATION"
            decision_reason = "Clinical documentation is insufficient to support claim adjudication."

        elif policy_status == "UNKNOWN":
            final_decision = "INSUFFICIENT_INFORMATION"
            decision_reason = "Policy information could not be extracted — claim cannot be processed automatically."

        elif (
            coverage_status in ("POTENTIALLY_COVERED",)
            and documentation_status == "COMPLETE"
            and coding_status == "CONSISTENT"
            and auth_status in ("NOT_REQUIRED", "APPROVED")
            and risk_level in ("LOW",)
            and not risk_flags
        ):
            final_decision = "COVERED"
            decision_reason = (
                "All required checks passed: policy active, coverage confirmed, "
                "authorization not required, documentation complete, coding consistent, "
                "denial risk low."
            )

        elif risk_flags or risk_level in ("MEDIUM", "HIGH"):
            final_decision = "HUMAN_REVIEW_REQUIRED"
            decision_reason = (
                f"Claim requires certified human adjudication — "
                f"{len(risk_flags)} risk indicator(s) identified."
            )

        else:
            final_decision = "HUMAN_REVIEW_REQUIRED"
            decision_reason = "Coverage could not be fully confirmed — certified human review required."


        # Map to legacy decision keys for backward compatibility
        legacy_decision = {
            "COVERED":                  "APPROVE",
            "NOT_COVERED":              "FLAG_RISK",
            "PENDING_DOCUMENTATION":    "REQUEST_INFORMATION",
            "PENDING_AUTHORIZATION":    "REQUEST_INFORMATION",
            "HUMAN_REVIEW_REQUIRED":    "FLAG_RISK",
            "INSUFFICIENT_INFORMATION": "REQUEST_INFORMATION",
        }.get(final_decision, "FLAG_RISK")

        return {
            # New structured decision fields
            "final_review_status":             final_decision,
            "decision":                        legacy_decision,   # backward compat
            "decision_reason":                 decision_reason,

            # Individual check statuses
            "policy_status":                   policy_status,
            "policy_status_at_service_date":   policy_status_at_service,
            "current_policy_status":           current_policy_status,
            "policy_start":                    policy_start,
            "policy_end":                      policy_end,
            "service_date":                    service_date,
            "coverage_status":                 coverage_status,
            "authorization_status":            auth_status,
            "documentation_status":            documentation_status,
            "coding_status":                   coding_status,
            "waiting_period_status":           waiting_status,
            "exclusion_status":                "MATCH" if exclusion_match else "NO_MATCH_FOUND",
            "medical_necessity_status":        med_necessity_status,

            # Evidence
            "risk_flags":   risk_flags,
            "reasons":      reasons,
            "evidence":     [
                e for rec in icd_recommendations
                for e in (rec.get("evidence") or [])
            ][:5],

            "disclaimer": (
                "Decision-support recommendation only. MediCodeAI does not diagnose "
                "or prescribe treatment. Final claim decision rests with certified human reviewer."
            ),
        }
