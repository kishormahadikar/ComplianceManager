"""
Main entry point: builds and runs the compliance LangGraph.
"""

from langgraph.graph import StateGraph, END

from graph_state import GraphState
from graph_nodes import (
    ingestion_node,
    change_detection_node,
    impact_analysis_node,
    implementation_node,
    get_human_feedback_node,
    deployment_node,
    audit_node,
)
from graph_router import (
    route_after_generation,
    route_after_feedback,
    route_after_deployment,
)
from config import MAX_DEBUG_RETRIES


def build_graph() -> StateGraph:
    workflow = StateGraph(GraphState)

    workflow.add_node("ingestion", ingestion_node)
    workflow.add_node("change_detection", change_detection_node)
    workflow.add_node("impact_analysis", impact_analysis_node)
    workflow.add_node("implementation", implementation_node)
    workflow.add_node("get_human_feedback", get_human_feedback_node)
    workflow.add_node("deployment", deployment_node)
    workflow.add_node("audit", audit_node)

    workflow.set_entry_point("ingestion")

    # After ingestion, always go to change_detection (no HIL here yet)
    workflow.add_edge("ingestion", "change_detection")

    # HIL edges: change_detection → (get_human_feedback or impact_analysis)
    workflow.add_conditional_edges(
        "change_detection",
        route_after_generation,
        {
            "get_human_feedback": "get_human_feedback",
            "impact_analysis": "impact_analysis",
            "deployment": "deployment",  # fallback
        },
    )

    # HIL edges: impact_analysis → (get_human_feedback or implementation)
    workflow.add_conditional_edges(
        "impact_analysis",
        route_after_generation,
        {
            "get_human_feedback": "get_human_feedback",
            "implementation": "implementation",
            "deployment": "deployment",  # fallback
        },
    )

    # HIL edges: implementation → (get_human_feedback or deployment)
    workflow.add_conditional_edges(
        "implementation",
        route_after_generation,
        {
            "get_human_feedback": "get_human_feedback",
            "deployment": "deployment",
        },
    )

    # After human feedback, go back to the agent that needed it
    workflow.add_conditional_edges(
        "get_human_feedback",
        route_after_feedback,
        {
            "change_detection": "change_detection",
            "impact_analysis": "impact_analysis",
            "implementation": "implementation",
        },
    )

    # After deployment, either audit or end
    workflow.add_conditional_edges(
        "deployment",
        route_after_deployment,
        {
            "audit": "audit",
            "__end__": END,
        },
    )

    # After audit, end
    workflow.add_edge("audit", END)

    return workflow.compile()


def main():
    print("## Regulatory Compliance Auto-Updater Initialized ##")
    print("-----------------------------------------------------")

    app = build_graph()

    # initial_state relies on ingestion_node to load texts from data/regs
    initial_state: GraphState = {
        "regulation_name": "RBI_KYC",
        "old_version_id": "RBI_KYC_v1",
        "new_version_id": "RBI_KYC_v2",
        "error_count": 0,
        "max_retries": MAX_DEBUG_RETRIES,
    }

    print("\n🚀 Starting compliance workflow...\n")

    for step in app.stream(initial_state):
        node_name = list(step.keys())[0]
        print(f"--- Executed node: {node_name} ---")

    print("\n✅ Workflow finished.")


if __name__ == "__main__":
    main()






