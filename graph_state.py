from typing import TypedDict, Optional, Dict, Any


class GraphState(TypedDict, total=False):
    """
    State object passed between LangGraph nodes.
    """

    # Core identifiers
    regulation_name: str                     # e.g. "RBI_KYC"
    old_version_id: Optional[str]           # e.g. "RBI_KYC_v1"
    new_version_id: Optional[str]           # e.g. "RBI_KYC_v2"

    # Core artifacts (can be dicts/JSON strings)
    raw_old_text: Optional[str]
    raw_new_text: Optional[str]
    regulation_change: Optional[Dict[str, Any]]      # structured diff
    impact_analysis: Optional[Dict[str, Any]]        # impacted policies/tests
    implementation_proposal: Optional[Dict[str, Any]]
    deployment_result: Optional[Dict[str, Any]]
    audit_record: Optional[Dict[str, Any]]

    # Human-in-the-loop
    clarification_question: Optional[str]
    human_feedback: Optional[str]
    agent_to_rerun: Optional[str]

    # Mode control
    # "strict"  -> only address current change scope
    # "smart"   -> may also remediate known high-risk failures (e.g. explicit consent)
    mode: str

    # Self-healing / retries
    error_count: int
    max_retries: int






