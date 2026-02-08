import json
from typing import Any, Dict, List, Tuple

from langchain_core.messages import HumanMessage

from graph_state import GraphState
from llm_clients import llm_main
from domain_data import load_policy_yaml, load_tests_yaml, load_mapping_yaml
from rbi_retriever import get_rbi_snippets_for_change
from policy_retriever import get_policy_snippets_for_topic
from policy_engine import apply_proposal_and_run_tests
from audit_store import save_audit_record
from prompts import (
    get_change_detection_prompt,
    get_impact_analysis_prompt,
    get_implementation_prompt,
    get_deployment_summary_prompt,
)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _get_nested(d: Dict[str, Any], path: str) -> Any:
    parts = path.split(".")
    cursor: Any = d
    for p in parts:
        if isinstance(cursor, dict) and p in cursor:
            cursor = cursor[p]
        else:
            return None
    return cursor


def _extract_result_json(text: str) -> Any:
    """
    Extract JSON from an LLM answer that may contain a <result>...</result> block.
    If no such block is present, try to parse the whole content as JSON.
    """
    if not text:
        raise ValueError("Empty LLM response, cannot parse JSON.")

    start = text.find("<result>")
    end = text.rfind("</result>")

    if start != -1 and end != -1 and end > start:
        json_str = text[start + len("<result>") : end].strip()
    else:
        json_str = text.strip()

    # Strip possible code fences
    if json_str.startswith("```"):
        json_str = json_str.strip("`")
        # remove optional language hint
        first_newline = json_str.find("\n")
        if first_newline != -1:
            json_str = json_str[first_newline + 1 :].strip()

    return json.loads(json_str)


def _compute_compliance_summary(regulation_change: Any) -> Dict[str, Any]:
    """
    Compute a simple compliance summary from a regulation_change object
    that contains an "obligations" list with status fields.

    Status should be one of: "met", "partially_met", "not_met".
    """
    if not isinstance(regulation_change, dict):
        return {}

    obligations = regulation_change.get("obligations") or []
    if not isinstance(obligations, list) or not obligations:
        return {}

    total = len(obligations)
    met = sum(1 for o in obligations if o.get("status") == "met")
    partially_met = sum(1 for o in obligations if o.get("status") == "partially_met")
    not_met = sum(1 for o in obligations if o.get("status") == "not_met")

    if total == 0:
        return {}

    score = (met + 0.5 * partially_met) / float(total) * 100.0

    return {
        "total_obligations": total,
        "met": met,
        "partially_met": partially_met,
        "not_met": not_met,
        "compliance_score": score,
    }


def _build_bank_view_text(
    regulation_name: str,
    policy_yaml: Dict[str, Any],
    mapping_yaml: Dict[str, Any],
    policy_snippets: List[Dict[str, Any]],
) -> str:
    """
    Build a textual "BANK VIEW" for the change detection prompt:
      - Structured controls from policy.yaml for this topic
      - Optional narrative snippets from internal policy RAG
    """
    topics_cfg = mapping_yaml.get("topics") or {}
    topic_cfg = topics_cfg.get(regulation_name, {})
    policy_fields = topic_cfg.get("policies") or []

    controls: List[Dict[str, Any]] = []
    for path in policy_fields:
        controls.append(
            {
                "field": path,
                "value": _get_nested(policy_yaml, path),
            }
        )

    text_lines: List[str] = []
    text_lines.append(f"Topic: {regulation_name}")
    text_lines.append("")
    text_lines.append("Structured controls (from policy.yaml):")
    text_lines.append(json.dumps(controls, indent=2, ensure_ascii=False))
    text_lines.append("")
    if policy_snippets:
        text_lines.append("Internal policy / procedure excerpts (Policy-RAG):")
        for idx, snip in enumerate(policy_snippets):
            txt = snip.get("text", "")
            meta = snip.get("metadata") or {}
            src = meta.get("source_file", "unknown")
            text_lines.append(f"- [Doc: {src}] {txt}")
    else:
        text_lines.append("(No internal policy snippets available for this topic.)")

    return "\n".join(text_lines)


def _build_rbi_view_text(
    regulation_name: str,
    rbi_snippets: List[Dict[str, Any]],
) -> str:
    """
    Build a textual "RBI VIEW" for the change detection prompt based on RBI-RAG snippets.
    """
    text_lines: List[str] = []
    text_lines.append(f"Topic: {regulation_name}")
    text_lines.append("")
    text_lines.append("RBI requirements and clauses (RBI-RAG excerpts):")
    if not rbi_snippets:
        text_lines.append("(No RBI snippets found for this topic. Use general RBI obligations if known.)")
    else:
        for idx, snip in enumerate(rbi_snippets):
            txt = snip.get("text", "")
            meta = snip.get("metadata") or {}
            src = meta.get("source_file", "unknown")
            topics = meta.get("topics", "")
            text_lines.append(f"- [Doc: {src} | Topics: {topics}] {txt}")

    return "\n".join(text_lines)


def _collect_rbi_source_files(rbi_snippets: List[Dict[str, Any]]) -> List[str]:
    files: List[str] = []
    for snip in rbi_snippets:
        meta = snip.get("metadata") or {}
        src = meta.get("source_file")
        if src and src not in files:
            files.append(src)
    return files


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------


def ingestion_node(state: GraphState) -> GraphState:
    """
    In the new architecture, ingestion is lightweight:
      - Ensure regulation_name is present.
      - We no longer use data/regs/*.txt; RBI + internal RAG act as sources.
    """
    if not state.get("regulation_name"):
        state["regulation_name"] = "kyc"
    return state


def change_detection_node(state: GraphState) -> GraphState:
    """
    Compare RBI requirements vs current bank policy position.

    - BANK VIEW: policy.yaml + internal policy RAG.
    - RBI VIEW: RBI RAG snippets.
    - Output: structured regulation_change JSON with obligations/gaps.
    """
    regulation_name = state.get("regulation_name") or "kyc"

    policy_yaml = load_policy_yaml()
    mapping_yaml = load_mapping_yaml()

    # Internal policy RAG snippets
    try:
        policy_snippets = get_policy_snippets_for_topic(
            topic=regulation_name,
            query=f"{regulation_name} policy requirements",
            k=5,
        )
    except Exception:
        policy_snippets = []

    # RBI RAG snippets
    try:
        rbi_snippets = get_rbi_snippets_for_change(
            topic=regulation_name,
            query=f"{regulation_name} RBI regulatory obligations and requirements",
            k=5,
        )
    except Exception:
        rbi_snippets = []

    bank_view_text = _build_bank_view_text(
        regulation_name=regulation_name,
        policy_yaml=policy_yaml,
        mapping_yaml=mapping_yaml,
        policy_snippets=policy_snippets,
    )
    rbi_view_text = _build_rbi_view_text(
        regulation_name=regulation_name,
        rbi_snippets=rbi_snippets,
    )

    prompt = get_change_detection_prompt(
        regulation_name=regulation_name,
        old_text=bank_view_text,
        new_text=rbi_view_text,
    )

    resp = llm_main.invoke([HumanMessage(content=prompt)])
    content = resp.content if hasattr(resp, "content") else str(resp)

    try:
        reg_change = _extract_result_json(content)
    except Exception as e:
        raise ValueError(f"Failed to parse change detection JSON: {e}\nRaw content: {content}") from e

    # Attach RBI evidence to each change if a "changes" list exists
    if isinstance(reg_change, dict) and isinstance(reg_change.get("changes"), list):
        for ch in reg_change["changes"]:
            if isinstance(ch, dict):
                ch["rbi_sources"] = rbi_snippets

    # Compute compliance summary from obligations if available
    compliance_summary = _compute_compliance_summary(reg_change)
    if compliance_summary:
        state["compliance_summary"] = compliance_summary

    # Save RBI source file names for audit
    state["_rbi_source_files"] = _collect_rbi_source_files(rbi_snippets)

    # No clarification questions: we do NOT set clarification_question or agent_to_rerun.
    state["regulation_change"] = reg_change
    return state


def impact_analysis_node(state: GraphState) -> GraphState:
    """
    Take regulation_change and map it to impacted policies/tests/stakeholders.
    """
    regulation_name = state.get("regulation_name") or "kyc"
    regulation_change = state.get("regulation_change")
    if not regulation_change:
        raise ValueError("impact_analysis_node requires 'regulation_change' in state.")

    policy_yaml = load_policy_yaml()
    mapping_yaml = load_mapping_yaml()

    prompt = get_impact_analysis_prompt(
        regulation_name=regulation_name,
        regulation_change_json=regulation_change,
        policy_yaml=policy_yaml,
        mapping_yaml=mapping_yaml,
    )

    resp = llm_main.invoke([HumanMessage(content=prompt)])
    content = resp.content if hasattr(resp, "content") else str(resp)

    try:
        impact_analysis = _extract_result_json(content)
    except Exception as e:
        raise ValueError(f"Failed to parse impact analysis JSON: {e}\nRaw content: {content}") from e

    state["impact_analysis"] = impact_analysis
    return state


def implementation_node(state: GraphState) -> GraphState:
    """
    From impact analysis + current YAMLs, propose policy_diffs and test_diffs.
    """
    regulation_name = state.get("regulation_name") or "kyc"
    impact_analysis = state.get("impact_analysis")
    if not impact_analysis:
        raise ValueError("implementation_node requires 'impact_analysis' in state.")

    policy_yaml = load_policy_yaml()
    tests_yaml = load_tests_yaml()
    mapping_yaml = load_mapping_yaml()

    prompt = get_implementation_prompt(
        regulation_name=regulation_name,
        impact_analysis_json=impact_analysis,
        policy_yaml=policy_yaml,
        tests_yaml=tests_yaml,
        mapping_yaml=mapping_yaml,
    )

    resp = llm_main.invoke([HumanMessage(content=prompt)])
    content = resp.content if hasattr(resp, "content") else str(resp)

    try:
        implementation_proposal = _extract_result_json(content)
    except Exception as e:
        raise ValueError(f"Failed to parse implementation proposal JSON: {e}\nRaw content: {content}") from e

    state["implementation_proposal"] = implementation_proposal
    return state


def deployment_node(state: GraphState) -> GraphState:
    """
    Apply implementation proposal to scratch YAMLs, run tests, and compute
    optional smart remediations.
    """
    implementation_proposal = state.get("implementation_proposal")
    if not implementation_proposal:
        raise ValueError("deployment_node requires 'implementation_proposal' in state.")

    mode = state.get("mode") or "strict"
    deployment_result = apply_proposal_and_run_tests(
        implementation_proposal=implementation_proposal,
        mode=mode,
    )

    state["deployment_result"] = deployment_result
    return state


def audit_node(state: GraphState) -> GraphState:
    """
    Generate an audit-ready summary JSON via LLM and store in SQLite.
    """
    regulation_name = state.get("regulation_name") or "kyc"
    mode = state.get("mode") or "strict"

    regulation_change = state.get("regulation_change") or {}
    impact_analysis = state.get("impact_analysis") or {}
    implementation_proposal = state.get("implementation_proposal") or {}
    deployment_result = state.get("deployment_result") or {}

    prompt = get_deployment_summary_prompt(
        regulation_name=regulation_name,
        regulation_change_json=regulation_change,
        impact_analysis_json=impact_analysis,
        implementation_proposal_json=implementation_proposal,
        deployment_result_json=deployment_result,
    )

    resp = llm_main.invoke([HumanMessage(content=prompt)])
    content = resp.content if hasattr(resp, "content") else str(resp)

    try:
        audit_summary = _extract_result_json(content)
    except Exception as e:
        raise ValueError(f"Failed to parse audit summary JSON: {e}\nRaw content: {content}") from e

    # Collect RBI evidence filenames from earlier step (if any)
    rbi_source_files = state.get("_rbi_source_files") or []

    audit_id = save_audit_record(
        regulation_name=regulation_name,
        audit_data=audit_summary,
        deployment_result=deployment_result,
        mode=mode,
        rbi_source_files=rbi_source_files,
    )

    state["audit_record"] = audit_summary
    state["audit_record_id"] = audit_id
    return state


def get_human_feedback_node(state: GraphState) -> GraphState:
    """
    No-op human feedback node.

    In the previous CLI design, this node would print a question and call input().
    For the hackathon Streamlit UI, we do **not** pause the graph mid-run.
    HITL is handled only via the UI stages (implementation approval, smart fixes, promotion).

    We keep this node so the graph topology stays simple, but it does nothing.
    """
    # Clear any leftover fields just in case
    state["clarification_question"] = None
    state["human_feedback"] = None
    state["agent_to_rerun"] = None
    return state






