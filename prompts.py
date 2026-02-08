import json
from typing import Any, Dict


def _pretty_json(data: Any) -> str:
    try:
        return json.dumps(data, indent=2, ensure_ascii=False)
    except Exception:
        return str(data)


# --------- 1. Change Detection (RBI vs Bank) ---------


def get_change_detection_prompt(
    regulation_name: str,
    old_text: str,
    new_text: str,
) -> str:
    """
    Prompt to compare current bank stance vs RBI requirements.

    old_text: bank view (internal controls + internal policy excerpts)
    new_text: RBI requirements view (from RBI RAG)
    """
    return f"""
You are a senior regulatory compliance analyst for an Indian bank.

We are comparing:

- BANK VIEW (current internal policy + controls)
- RBI VIEW (regulatory requirements from RBI documents)

Your task is to:

1. Identify **RBI obligations** on this topic.
2. For each obligation, decide if the bank is:
   - "met"
   - "partially_met"
   - "not_met"
3. Explain briefly why.
4. Optionally, group obligations into **changes** for downstream agents.

IMPORTANT:
- The bank view is the "old" baseline.
- The RBI view is the "new" ground truth.
- Be specific and concrete.
- **Do not ask clarification questions.** Make reasonable assumptions and proceed.
- **Do not output any <question> blocks.**
- Return a single JSON object in a <result> block.

Topic / regulation: {regulation_name}

--------------------
[BANK VIEW - CURRENT CONTROLS + INTERNAL POLICY]
--------------------
{old_text}

--------------------
[RBI VIEW - REQUIREMENTS FROM RBI DOCUMENTS]
--------------------
{new_text}

--------------------
OUTPUT FORMAT (JSON inside <result>):

<result>
{{
  "summary": "High-level summary of how aligned the bank is with RBI on this topic.",
  "obligations": [
    {{
      "id": "obl_1",
      "description": "Clear description of an RBI obligation in plain language.",
      "topic": "kyc | transaction_limits | upi | ...",
      "status": "met | partially_met | not_met",
      "rationale": "Why you chose this status.",
      "rbi_refs": [
        {{
          "type": "text",
          "snippet": "Short RBI excerpt explaining this obligation."
        }}
      ],
      "internal_refs": [
        {{
          "type": "text",
          "snippet": "Short internal policy excerpt, if any, showing how the bank currently handles this."
        }}
      ]
    }}
  ],
  "changes": [
    {{
      "id": "chg_1",
      "type": "added | modified | removed",
      "topic": "transaction_limits",
      "severity": "low | medium | high",
      "summary": "Short summary of the change/gap.",
      "explanation": "More detailed explanation in 1-3 sentences.",
      "related_obligation_ids": ["obl_1", "obl_2"]
    }}
  ]
}}
</result>

Notes:
- The "obligations" list is the most important part.
- "changes" is for additional structure; you can leave it empty if unnecessary.
- Status must be exactly one of: "met", "partially_met", "not_met".
"""


# --------- 2. Impact Analysis ---------


def get_impact_analysis_prompt(
    regulation_name: str,
    regulation_change_json: Any,
    policy_yaml: Dict[str, Any],
    mapping_yaml: Dict[str, Any],
) -> str:
    """
    Prompt to analyse impact of the identified obligations/gaps on internal policies,
    tests, and stakeholders.
    """
    regulation_change_str = _pretty_json(regulation_change_json)
    policy_str = _pretty_json(policy_yaml)
    mapping_str = _pretty_json(mapping_yaml)

    return f"""
You are a senior compliance and risk analyst at an Indian bank.

We have already compared RBI requirements against our current controls, and obtained
a structured "regulation_change" object. Your job now is to perform **impact analysis**.

Topic / regulation: {regulation_name}

--------------------
[REGULATION CHANGE JSON]
--------------------
{regulation_change_str}

--------------------
[CURRENT POLICY.YAML (STRUCTURED CONTROLS)]
--------------------
{policy_str}

--------------------
[MAPPING.YAML (TOPICS → POLICIES + TESTS)]
--------------------
{mapping_str}

--------------------
YOUR TASK:

For each **gap** or partially met obligation:
- Identify which internal policy fields are impacted.
- Identify which compliance tests (from mapping.yaml) are relevant.
- Identify impacted stakeholders (e.g. retail customers, operations, IT, risk, etc.).
- Provide a qualitative risk/urgency label.

Return a single JSON object inside a <result> block, following this schema:

<result>
{{
  "impacts": [
    {{
      "change_id": "chg_1",                     // link back to regulation_change.changes[].id if present
      "obligation_id": "obl_1",                 // link back to an obligation if possible
      "topic": "transaction_limits",
      "severity": "low | medium | high",
      "clause_excerpt": "Short RBI clause or obligation description.",
      "impacted_policies": [
        "transaction_limits.daily_limit",
        "kyc.refresh_interval_years"
      ],
      "impacted_tests": [
        "test_transaction_limit",
        "test_kyc_refresh_interval"
      ],
      "stakeholders": [
        "Retail customers",
        "Operations team",
        "Core banking IT"
      ],
      "reason": "Why these policies/tests/stakeholders are impacted.",
      "risk_notes": "Short commentary on risk and urgency (1–3 sentences)."
    }}
  ]
}}
</result>
"""


# --------- 3. Implementation Proposal (Policy & Test Diffs) ---------


def get_implementation_prompt(
    regulation_name: str,
    impact_analysis_json: Any,
    policy_yaml: Dict[str, Any],
    tests_yaml: Dict[str, Any],
    mapping_yaml: Dict[str, Any],
) -> str:
    """
    Prompt to propose concrete policy_diffs and test_diffs based on the impact analysis.
    """
    impact_str = _pretty_json(impact_analysis_json)
    policy_str = _pretty_json(policy_yaml)
    tests_str = _pretty_json(tests_yaml)
    mapping_str = _pretty_json(mapping_yaml)

    return f"""
You are a controls engineer for a large Indian bank.

You will propose concrete changes to our **structured controls** (policy.yaml)
and **compliance tests** (compliance_tests.yaml) in order to close identified gaps.

Topic / regulation: {regulation_name}

--------------------
[IMPACT ANALYSIS JSON]
--------------------
{impact_str}

--------------------
[CURRENT POLICY.YAML]
--------------------
{policy_str}

--------------------
[CURRENT COMPLIANCE_TESTS.YAML]
--------------------
{tests_str}

--------------------
[MAPPING.YAML (TOPICS → POLICIES + TESTS)]
--------------------
{mapping_str}

--------------------
RULES:

- ONLY propose changes that are:
  - clearly required by RBI obligations, AND
  - clearly implementable via the existing policy.yaml fields and tests.yaml structure.
- Prefer minimal, scoped updates (change specific fields; do not invent large new structures).
- For **new policy fields** that are clearly needed, you may add them under a relevant section.

--------------------
OUTPUT FORMAT:

Return a single JSON object in a <result> block:

<result>
{{
  "policy_diffs": [
    {{
      "policy_id": "transaction_limits",
      "field": "daily_limit",
      "before": null,
      "after": 2000,
      "rationale": "Why this change is needed.",
      "confidence": 0.9
    }}
  ],
  "test_diffs": [
    {{
      "test_id": "test_transaction_limit",
      "field": "expected_max",
      "before": 250000,
      "after": 2000,
      "rationale": "Update test to match the new daily limit.",
      "confidence": 0.9
    }}
  ]
}}
</result>
"""


# --------- 4. Deployment Summary (Audit) ---------


def get_deployment_summary_prompt(
    regulation_name: str,
    regulation_change_json: Any,
    impact_analysis_json: Any,
    implementation_proposal_json: Any,
    deployment_result_json: Any,
) -> str:
    """
    Prompt to generate a concise audit-ready deployment summary.

    This is used to build the audit record saved to SQLite.
    """
    reg_change_str = _pretty_json(regulation_change_json)
    impact_str = _pretty_json(impact_analysis_json)
    impl_str = _pretty_json(implementation_proposal_json)
    deploy_str = _pretty_json(deployment_result_json)

    return f"""
You are preparing an **audit-ready summary** for a regulatory compliance update
pipeline for an Indian bank.

You are given the key JSON artefacts from the run:

Topic / regulation: {regulation_name}

--------------------
[REGULATION CHANGE JSON]
--------------------
{reg_change_str}

--------------------
[IMPACT ANALYSIS JSON]
--------------------
{impact_str}

--------------------
[IMPLEMENTATION PROPOSAL JSON]
--------------------
{impl_str}

--------------------
[DEPLOYMENT RESULT JSON]
--------------------
{deploy_str}

--------------------
YOUR TASK:

Produce a **concise JSON object** that can be stored as an audit record. It should contain:

- High-level summary of:
  - What RBI requires on this topic.
  - How aligned the bank was initially (e.g. compliance % if available).
  - What main gaps were identified.
  - What changes were proposed (controls & tests).
  - Whether deployment/tests succeeded and any remaining issues.

- Key fields to include:
  - "regulation_name"
  - "overall_summary"
  - "key_obligations" (list of short bullet points)
  - "key_gaps" (list of short bullet points)
  - "controls_changed" (list of fields that changed)
  - "tests_affected" (list of test IDs)
  - "test_outcome_summary" (pass/fail breakdown)
  - "residual_risks" (if any)
  - "notes_for_auditor" (1-3 sentences; plain English)

--------------------
OUTPUT FORMAT:

Return just one JSON object, inside a <result> block:

<result>
{{
  "regulation_name": "...",
  "overall_summary": "...",
  "key_obligations": ["...", "..."],
  "key_gaps": ["...", "..."],
  "controls_changed": ["transaction_limits.daily_limit", "kyc.refresh_interval_years"],
  "tests_affected": ["test_transaction_limit", "test_kyc_refresh_interval"],
  "test_outcome_summary": {{
    "total": 6,
    "passed": 5,
    "failed": 1
  }},
  "residual_risks": [
    "Explicit consent still not enabled for data sharing in some channels."
  ],
  "notes_for_auditor": "Short paragraph summarising the run for an auditor."
}}
</result>
"""










