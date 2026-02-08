from __future__ import annotations

from typing import Literal

from graph_state import GraphState


def route_after_generation(state: GraphState) -> Literal[
    "get_human_feedback",
    "change_detection",
    "impact_analysis",
    "implementation",
    "deployment",
]:
    """
    Decide which node to run next after a generation step.

    Rules:
      - If there is a clarification_question, go to get_human_feedback.
      - Else, if we don't yet have regulation_change, go to change_detection.
      - Else, if we don't yet have impact_analysis, go to impact_analysis.
      - Else, if we don't yet have implementation_proposal, go to implementation.
      - Else, go to deployment.
    """
    # Human clarification takes precedence
    if state.get("clarification_question"):
        return "get_human_feedback"

    # Progressively fill the pipeline
    if not state.get("regulation_change"):
        return "change_detection"

    if not state.get("impact_analysis"):
        return "impact_analysis"

    if not state.get("implementation_proposal"):
        return "implementation"

    return "deployment"


def route_after_feedback(state: GraphState) -> str:
    """
    Decide which node to re-run after getting human_feedback.

    We try to return to `agent_to_rerun` if present; otherwise, fall back
    to change_detection.
    """
    agent = state.get("agent_to_rerun")
    if agent:
        return agent
    return "change_detection"


def route_after_deployment(state: GraphState) -> str:
    """
    Decide what to do after deployment.

    If deployment_result is present, go to audit; otherwise, end the graph.
    """
    if state.get("deployment_result"):
        return "audit"
    # LangGraph convention: "__end__" means stop.
    return "__end__"







