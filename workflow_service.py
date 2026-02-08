from __future__ import annotations

from typing import Any, Dict, Optional

from langgraph.graph import StateGraph, END

from graph_state import GraphState
from graph_nodes import (
    ingestion_node,
    change_detection_node,
    impact_analysis_node,
    implementation_node,
    deployment_node,
    audit_node,
    get_human_feedback_node,
)
from graph_router import (
    route_after_generation,
    route_after_feedback,
    route_after_deployment,
)
from policy_engine import (
    apply_suggested_remediations_and_rerun,
    apply_proposal_and_run_tests,
    promote_generated_to_canonical,
)
from audit_store import (
    list_audit_records,
    get_audit_record,
    record_approval,
)


# Max retries for JSON parsing or similar issues
MAX_DEBUG_RETRIES = 2

_app = None  # type: ignore[var-annotated]


def _build_app():
    """
    Build and compile the LangGraph state machine.

    Nodes:
      - ingestion
      - change_detection
      - impact_analysis
      - implementation
      - deployment
      - audit
      - get_human_feedback
    """
    workflow = StateGraph(GraphState)

    # Register nodes
    workflow.add_node("ingestion", ingestion_node)
    workflow.add_node("change_detection", change_detection_node)
    workflow.add_node("impact_analysis", impact_analysis_node)
    workflow.add_node("implementation", implementation_node)
    workflow.add_node("deployment", deployment_node)
    workflow.add_node("audit", audit_node)
    workflow.add_node("get_human_feedback", get_human_feedback_node)

    # Entry point
    workflow.set_entry_point("ingestion")

    # Basic linear edges
    workflow.add_edge("ingestion", "change_detection")

    # Conditional edges driven by router functions
    workflow.add_conditional_edges(
        "change_detection",
        route_after_generation,
        {
            "get_human_feedback": "get_human_feedback",
            "change_detection": "change_detection",      # in case we re-run
            "impact_analysis": "impact_analysis",
            "implementation": "implementation",
            "deployment": "deployment",
        },
    )

    workflow.add_conditional_edges(
        "impact_analysis",
        route_after_generation,
        {
            "get_human_feedback": "get_human_feedback",
            "change_detection": "change_detection",
            "impact_analysis": "impact_analysis",
            "implementation": "implementation",
            "deployment": "deployment",
        },
    )

    workflow.add_conditional_edges(
        "implementation",
        route_after_generation,
        {
            "get_human_feedback": "get_human_feedback",
            "change_detection": "change_detection",
            "impact_analysis": "impact_analysis",
            "implementation": "implementation",
            "deployment": "deployment",
        },
    )

    workflow.add_conditional_edges(
        "deployment",
        route_after_deployment,
        {
            "audit": "audit",
            "__end__": END,
        },
    )

    workflow.add_edge("audit", END)

    # Feedback loop: after get_human_feedback, route back to appropriate node
    workflow.add_conditional_edges(
        "get_human_feedback",
        route_after_feedback,
        {
            "change_detection": "change_detection",
            "impact_analysis": "impact_analysis",
            "implementation": "implementation",
            "deployment": "deployment",
        },
    )

    return workflow.compile()


def _get_app():
    global _app
    if _app is None:
        _app = _build_app()
    return _app


def run_regulation_update(
    regulation_name: str,
    old_version_id: str,
    new_version_id: str,
    mode: str = "strict",
    raw_old_text: Optional[str] = None,
    raw_new_text: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Run the full end-to-end regulation update workflow.

    NOTE:
      - old_version_id / new_version_id / raw_*_text are kept for backwards
        compatibility, but the current nodes use RBI-RAG + internal policy RAG
        and YAML as ground truth, not data/regs/*.txt.
    """
    if mode not in ("strict", "smart"):
        raise ValueError("mode must be 'strict' or 'smart'")

    initial_state: GraphState = {
        "regulation_name": regulation_name,
        "old_version_id": old_version_id,
        "new_version_id": new_version_id,
        "raw_old_text": raw_old_text or "",
        "raw_new_text": raw_new_text or "",
        "mode": mode,
        "error_count": 0,
        "max_retries": MAX_DEBUG_RETRIES,
    }

    app = _get_app()
    final_state: Dict[str, Any] = app.invoke(initial_state)
    return final_state


def apply_approved_remediations(suggestions: Any) -> Dict[str, Any]:
    """
    Apply human-approved smart remediations and re-run tests.

    Delegates to policy_engine.apply_suggested_remediations_and_rerun.
    """
    return apply_suggested_remediations_and_rerun(suggestions)


def get_recent_audits(limit: int = 20):
    """Return a summary list of recent audit records."""
    return list_audit_records(limit=limit)


def get_audit_detail(audit_id: int):
    """Return full detail for a given audit record ID."""
    return get_audit_record(audit_id)


def promote_to_live_policy(
    role: str,
    user_name: Optional[str] = None,
    regulation_name: Optional[str] = None,
    audit_id: Optional[int] = None,
    backup: bool = True,
) -> Dict[str, Any]:
    """
    Promote the generated policy/tests (in generated/*.yaml) to the canonical
    bank config files, and record this as an approval event.

    Intended to be triggered by a final HITL step (e.g. Compliance Manager).
    """
    # First, actually promote the YAMLs
    result = promote_generated_to_canonical(backup=backup)

    # Record approval metadata (best-effort; don't block on errors)
    try:
        notes = {
            "promotion_result": result,
        }
        record_approval(
            stage="promotion",
            role=role,
            user_name=user_name,
            regulation_name=regulation_name,
            audit_id=audit_id,
            mode=None,
            notes=notes,
        )
    except Exception:
        # We deliberately swallow errors here so promotion still succeeds
        pass

    return result


#data/internal/policy_docs/kyc_policy.txt
Acme Bank – KYC and Customer Due Diligence Policy (Internal Extract)

1. Customer Identification
The bank shall collect and verify at least the following officially valid documents
for all new retail customer onboarding:
- Permanent Account Number (PAN)
- Aadhaar number, where voluntarily provided by the customer

Additional documents such as passport, voter ID card, and driving licence may be
obtained depending on the risk profile and regulatory guidance.

2. Periodic KYC Refresh
For standard-risk customers, KYC information shall be refreshed at least once every
5 years. For high-risk customers, KYC information shall be refreshed at least once
every 12 months, or at more frequent intervals as required by internal risk
assessment or regulatory expectations.

3. CKYC and Central Registries
Where applicable, the bank shall upload KYC records to the Central KYC Registry
(CKYCR) in accordance with applicable RBI instructions and ensure that CKYC
identifiers are referenced in the core banking system.

4. Customer Consent and Data Sharing
Customer data shall only be shared with third parties where there is a valid legal
basis. The default position is that explicit, informed consent is obtained from
the customer for any non-mandatory data sharing. Channels where explicit
consent is not technically enforced shall be tracked as gaps for remediation.

#data/internal/policy_docs/transaction_limits_policy.txt
Acme Bank – Digital Channel Transaction Limits (Internal Extract)

1. Overall Limits
The bank maintains an internal daily transaction limit per retail customer which
is currently configured at INR 250,000 across all digital channels combined
(UPI, net banking, cards, and ATM withdrawals).

2. UPI Limit
The standard per transaction limit for UPI is INR 100,000 per transaction, in
line with prevailing NPCI and RBI guidance for most retail use cases, unless a
lower limit is required based on risk assessment.

3. Net Banking Limit
For retail internet banking, the default per transaction limit is INR 200,000.
Higher or lower limits may be configured for specific customer segments based
on internal risk criteria and product design.

4. ATM Withdrawal Limit
Daily cash withdrawal through ATMs is capped at INR 50,000 per day per card,
subject to card type and network rules.

5. Monitoring and Exception Handling
Breaches of configured limits triggered by system defects or manual overrides
must be logged and reported to the operations and risk teams, with periodic
review of root causes and corrective actions.

#data/internal/compliance_tests.yaml

tests:
- id: test_kyc_identifiers
  description: API enforces required KYC identifiers
  field: kyc.required_identifiers
  expected_contains:
  - PAN
  - Aadhaar
  - OVD
- id: test_kyc_refresh_interval
  description: KYC refresh interval matches RBI requirements (2y high-risk, 10y low-risk)
  field: kyc.refresh_interval_years
  expected_max:
    high_risk: 2
    medium_risk: 8
    default: 10
- id: test_high_risk_review
  description: High-risk KYC review at least annually
  field: kyc.high_risk_review_months
  expected_max: 6
- id: test_data_retention_period
  description: Customer data retained at least RBI-minimum after closure
  field: data_retention.customer_data_years_after_closure
  expected_min: 3
- id: test_explicit_consent
  description: Explicit consent required for data sharing
  field: consent.require_explicit_consent_for_data_sharing
  expected_value: true
- id: test_transaction_limit
  description: Daily transaction limit within RBI cap
  field: transaction_limits.daily_limit
  expected_max: 250000
- id: test_upi_per_txn_limit
  description: UPI per transaction limit within RBI cap
  field: transaction_limits.upi_per_txn_limit
  expected_max: 100000
- id: test_net_banking_password_length
  description: Net banking passwords have minimum length
  field: net_banking.min_password_length
  expected_min: 8
- id: test_card_pin_retry_limit
  description: Card PIN retry limit reasonable
  field: cards.pin_retry_limit
  expected_max: 5
- id: test_account_lockout_threshold
  description: Account lockout enabled after failed attempts
  field: account_security.failed_login_lockout_threshold
  expected_max: 10

#data/internal/mapping.yaml
topics:
  kyc:
    policies:
      - "kyc.required_identifiers"
      - "kyc.refresh_interval_years"
      - "kyc.high_risk_review_months"
      - "consent.require_explicit_consent_for_data_sharing"
    tests:
      - "test_kyc_identifiers"
      - "test_kyc_refresh_interval"
      - "test_high_risk_review"
      - "test_explicit_consent"

  transaction_limits:
    policies:
      - "transaction_limits.daily_limit"
      - "transaction_limits.upi_per_txn_limit"
      - "transaction_limits.net_banking_per_txn_limit"
      - "transaction_limits.atm_withdrawal_daily_limit"
    tests:
      - "test_transaction_limit"
      - "test_upi_per_txn_limit"

  upi:
    policies:
      - "upi.allowed_channels"
      - "transaction_limits.upi_per_txn_limit"
    tests:
      - "test_upi_per_txn_limit"

  net_banking:
    policies:
      - "net_banking.min_password_length"
      - "net_banking.password_rotation_days"
      - "transaction_limits.net_banking_per_txn_limit"
    tests:
      - "test_net_banking_password_length"

  cards:
    policies:
      - "cards.pin_retry_limit"
      - "cards.international_usage_default_disabled"
      - "cards.contactless_default_limit"
    tests:
      - "test_card_pin_retry_limit"

  loans:
    policies:
      - "loans.kfs_mandatory"
      - "loans.cooling_off_days_personal_loans"
      - "loans.aml_screening_before_disbursement"
    tests: []

  account_security:
    policies:
      - "account_security.failed_login_lockout_threshold"
      - "account_security.lockout_duration_minutes"
      - "account_security.sms_alerts_enabled"
      - "account_security.email_alerts_enabled"
    tests:
      - "test_account_lockout_threshold"

#data/internal/policy.yaml
kyc:
  required_identifiers:
  - PAN
  - Aadhaar
  - OVD
  refresh_interval_years:
    default: 10
    high_risk: 2
  high_risk_review_months: 6
  video_kyc_enabled: true
  ckyc_upload_enabled: true
transaction_limits:
  daily_limit: 250000
  upi_per_txn_limit: 100000
  net_banking_per_txn_limit: 200000
  atm_withdrawal_daily_limit: 50000
upi:
  allowed_channels:
  - mobile_app
  risk_based_authentication: true
  max_pending_collect_requests: 10
net_banking:
  min_password_length: 8
  password_rotation_days: 90
  device_binding_enabled: true
cards:
  pin_retry_limit: 3
  international_usage_default_disabled: true
  contactless_default_limit: 5000
loans:
  kfs_mandatory: true
  cooling_off_days_personal_loans: 3
  aml_screening_before_disbursement: true
account_security:
  failed_login_lockout_threshold: 5
  lockout_duration_minutes: 30
  sms_alerts_enabled: true
  email_alerts_enabled: true
data_retention:
  customer_data_years_after_closure: 3
consent:
  require_explicit_consent_for_data_sharing: true
refresh_interval_years:
  medium_risk: 8

#generated/updated_policy.yaml
kyc:
  required_identifiers:
  - PAN
  - Aadhaar
  - OVD
  refresh_interval_years:
    default: 10
    high_risk: 2
    medium_risk: 8
  high_risk_review_months: 6
  video_kyc_enabled: true
  ckyc_upload_enabled: true
transaction_limits:
  daily_limit: 250000
  upi_per_txn_limit: 100000
  net_banking_per_txn_limit: 200000
  atm_withdrawal_daily_limit: 50000
upi:
  allowed_channels:
  - mobile_app
  risk_based_authentication: true
  max_pending_collect_requests: 10
net_banking:
  min_password_length: 8
  password_rotation_days: 90
  device_binding_enabled: true
cards:
  pin_retry_limit: 3
  international_usage_default_disabled: true
  contactless_default_limit: 5000
loans:
  kfs_mandatory: true
  cooling_off_days_personal_loans: 3
  aml_screening_before_disbursement: true
account_security:
  failed_login_lockout_threshold: 5
  lockout_duration_minutes: 30
  sms_alerts_enabled: true
  email_alerts_enabled: true
data_retention:
  customer_data_years_after_closure: 3
consent:
  require_explicit_consent_for_data_sharing: true
refresh_interval_years:
  medium_risk: 8

#generated/updated_tests.yaml
tests:
- id: test_kyc_identifiers
  description: API enforces required KYC identifiers
  field: kyc.required_identifiers
  expected_contains:
  - PAN
  - Aadhaar
  - OVD
- id: test_kyc_refresh_interval
  description: KYC refresh interval matches RBI requirements (2y high-risk, 10y low-risk)
  field: kyc.refresh_interval_years
  expected_max:
    high_risk: 2
    medium_risk: 8
    default: 10
- id: test_high_risk_review
  description: High-risk KYC review at least annually
  field: kyc.high_risk_review_months
  expected_max: 6
- id: test_data_retention_period
  description: Customer data retained at least RBI-minimum after closure
  field: data_retention.customer_data_years_after_closure
  expected_min: 3
- id: test_explicit_consent
  description: Explicit consent required for data sharing
  field: consent.require_explicit_consent_for_data_sharing
  expected_value: true
- id: test_transaction_limit
  description: Daily transaction limit within RBI cap
  field: transaction_limits.daily_limit
  expected_max: 250000
- id: test_upi_per_txn_limit
  description: UPI per transaction limit within RBI cap
  field: transaction_limits.upi_per_txn_limit
  expected_max: 100000
- id: test_net_banking_password_length
  description: Net banking passwords have minimum length
  field: net_banking.min_password_length
  expected_min: 8
- id: test_card_pin_retry_limit
  description: Card PIN retry limit reasonable
  field: cards.pin_retry_limit
  expected_max: 5
- id: test_account_lockout_threshold
  description: Account lockout enabled after failed attempts
  field: account_security.failed_login_lockout_threshold
  expected_max: 10