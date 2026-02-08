import json
from datetime import datetime

import pandas as pd
import streamlit as st

from workflow_service import (
    run_regulation_update,
    apply_approved_remediations,
    get_recent_audits,
    get_audit_detail,
    promote_to_live_policy,
)
import rbi_fetcher


PAGE_TITLE = "🛡️ Regulatory Compliance Auto-Updater"


# ---------------------------------------------------------------------------
# Session state / layout helpers
# ---------------------------------------------------------------------------


def init_session_state():
    """Initialise all session_state keys used by the app."""
    defaults = {
        "last_final_state": None,
        "last_mode": None,
        "last_suggested_remediations": [],
        "last_post_approval_result": None,
        "last_rbi_fetch_summary": None,
        # Role / persona
        "current_role": "Compliance Manager",
        "current_role_name": "",
        # Implementation approval
        "implementation_approved": False,
        "implementation_approved_meta": None,
        # Live promotion
        "last_promotion_result": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def sidebar_controls():
    """Render sidebar controls and return current form values."""
    with st.sidebar:
        st.markdown("### User & Role")

        role = st.radio(
            "Current Role",
            ["Compliance Manager", "Project Delivery Manager", "Engineering Team"],
            key="role_radio",
        )
        st.session_state["current_role"] = role

        role_name = st.text_input(
            "Your name (for approvals / audit)",
            value=st.session_state.get("current_role_name", ""),
            placeholder="e.g. Ananya, Ravi",
        )
        st.session_state["current_role_name"] = role_name

        st.markdown("---")
        st.markdown("### Regulation Scope")

        regulation_name = st.selectbox(
            "RBI Topic / Bundle",
            options=[
                "kyc",
                "transaction_limits",
                "upi",
                "net_banking",
                "cards",
                "loans",
                "account_security",
            ],
            index=0,
            help="Select which regulatory topic you want to assess.",
        )

        mode_label = st.radio(
            "Execution Mode",
            [
                "Strict (only scoped changes)",
                "Smart (plus safe remediation suggestions)",
            ],
            index=0,
        )
        mode = "strict" if "Strict" in mode_label else "smart"

        st.markdown("---")
        st.markdown("### Actions")

        run_workflow_clicked = st.button("🚀 Run Compliance Assessment")
        fetch_rbi_clicked = st.button("📥 Refresh RBI Corpus (RSS)")

    return {
        "role": role,
        "role_name": role_name,
        "regulation_name": regulation_name,
        "mode": mode,
        "run_workflow_clicked": run_workflow_clicked,
        "fetch_rbi_clicked": fetch_rbi_clicked,
    }


def handle_actions(params):
    """Handle sidebar button actions: run workflow, fetch RBI PDFs."""
    role = params["role"]
    regulation_name = params["regulation_name"]
    mode = params["mode"]

    if params["run_workflow_clicked"]:
        if role != "Compliance Manager":
            st.sidebar.warning(
                "Only the **Compliance Manager** can trigger a new compliance assessment run."
            )
        else:
            # These version IDs are placeholders; RBI view is powered by RAG now.
            old_version_id = "legacy_v1"
            new_version_id = "legacy_v2"

            with st.spinner("Running RBI vs Bank assessment and tests..."):
                final_state = run_regulation_update(
                    regulation_name=regulation_name,
                    old_version_id=old_version_id,
                    new_version_id=new_version_id,
                    mode=mode,
                    raw_new_text=None,
                )

            st.session_state["last_final_state"] = final_state
            st.session_state["last_mode"] = mode

            deployment_result = (final_state or {}).get("deployment_result") or {}
            suggested = deployment_result.get("suggested_remediations") or []
            st.session_state["last_suggested_remediations"] = suggested

            # Reset downstream state when a new run happens
            st.session_state["last_post_approval_result"] = None
            st.session_state["implementation_approved"] = False
            st.session_state["implementation_approved_meta"] = None
            st.session_state["last_promotion_result"] = None

            st.success("Assessment run completed.")

    if params["fetch_rbi_clicked"]:
        with st.spinner("Fetching latest RBI notifications and circulars..."):
            summary = rbi_fetcher.fetch_and_download_from_feeds()
        st.session_state["last_rbi_fetch_summary"] = summary
        st.sidebar.success("RBI corpus refreshed.")


# ---------------------------------------------------------------------------
# Small utilities
# ---------------------------------------------------------------------------


def truncate_text(text: str, max_len: int = 280) -> str:
    if not text:
        return ""
    return text if len(text) <= max_len else text[: max_len - 3] + "..."


# ---------------------------------------------------------------------------
# Compliance score badge (right side)
# ---------------------------------------------------------------------------

def render_compliance_overview_badge():
    """Show a big, colour-coded compliance % badge on the right side."""
    final_state = st.session_state.get("last_final_state") or {}

    # 1) Try obligation-based compliance summary (from change detection)
    compliance_summary = final_state.get("compliance_summary") or {}
    score = compliance_summary.get("compliance_score", None)

    # 2) Fallback: compute from test results if obligation-based score missing
    if score is None:
        deployment_result = final_state.get("deployment_result") or {}
        test_summary = deployment_result.get("test_summary") or {}
        passed = test_summary.get("passed")
        failed = test_summary.get("failed")
        if isinstance(passed, int) and isinstance(failed, int):
            total = passed + failed
            if total > 0:
                score = (passed / float(total)) * 100.0

    st.markdown("### Compliance Score")

    if score is None:
        st.caption("Run an assessment to see the current RBI alignment percentage.")
        return

    try:
        score_float = float(score)
    except Exception:
        st.caption("Compliance score is not available in numeric form.")
        return

    # Decide colour based on score
    if score_float < 50:
        color = "#D93025"  # red
        label = "At Risk"
    elif score_float < 80:
        color = "#F9AB00"  # orange
        label = "Needs Attention"
    else:
        color = "#188038"  # green
        label = "Good"

    html = f"""
    <div style="
        border-radius: 0.75rem;
        padding: 1.25rem 1rem;
        background-color: #111827;
        border: 1px solid #374151;
        text-align: center;
    ">
        <div style="font-size: 0.85rem; color: #9CA3AF; text-transform: uppercase; letter-spacing: 0.08em; margin-bottom: 0.25rem;">
            RBI Alignment
        </div>
        <div style="font-size: 2.3rem; font-weight: 700; color: {color}; line-height: 1;">
            {score_float:.1f}%
        </div>
        <div style="font-size: 0.9rem; color: #D1D5DB; margin-top: 0.25rem;">
            {label}
        </div>
    </div>
    """
    st.markdown(html, unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Main sections
# ---------------------------------------------------------------------------


def render_top_summary(final_state):
    """Top-of-page summary cards: topic, mode, compliance score."""
    col1, col2, col3 = st.columns(3)

    regulation_name = final_state.get("regulation_name", "N/A")
    mode = final_state.get("mode") or st.session_state.get("last_mode") or "strict"

    with col1:
        st.metric("Regulatory Topic", regulation_name.upper())

    with col2:
        mode_label = "Strict" if mode == "strict" else "Smart"
        st.metric("Mode", mode_label)

    # Compliance % if available
    compliance_summary = final_state.get("compliance_summary") or {}
    score = compliance_summary.get("compliance_score")
    if score is not None:
        with col3:
            st.metric(
                "RBI Compliance Score",
                f"{score:.1f}%",
                help="Computed from how many obligations are met vs total RBI obligations identified.",
            )


def render_regulation_change_with_evidence(final_state):
    st.markdown("### Step 1 – RBI vs Bank Alignment")

    reg_change = final_state.get("regulation_change")
    if not reg_change:
        st.info("Run an assessment to view RBI vs Bank alignment.")
        return

    # Summary row under heading
    compliance_summary = final_state.get("compliance_summary") or {}
    if compliance_summary:
        met = compliance_summary.get("met", 0)
        total = compliance_summary.get("total_obligations", 0)
        partially = compliance_summary.get("partially_met", 0)
        not_met = compliance_summary.get("not_met", 0)
        st.write(
            f"- **Obligations:** {met} met, {partially} partially met, {not_met} not met "
            f"(total {total})."
        )

    with st.expander("View detailed comparison JSON", expanded=False):
        st.json(reg_change)

    st.markdown("#### RBI Evidence by Identified Change")

    # We handle both list and dict-with-changes formats
    changes = []
    if isinstance(reg_change, list):
        changes = reg_change
    elif isinstance(reg_change, dict):
        if "changes" in reg_change and isinstance(reg_change["changes"], list):
            changes = reg_change["changes"]
        else:
            changes = [
                v for v in reg_change.values() if isinstance(v, dict) and "rbi_sources" in v
            ]

    if not changes:
        st.info("No structured changes available yet. Check the JSON above for details.")
        return

    for idx, change in enumerate(changes):
        title_parts = []
        if "id" in change:
            title_parts.append(f"ID: {change['id']}")
        if "summary" in change:
            title_parts.append(f"{truncate_text(change['summary'], 120)}")
        if not title_parts and "description" in change:
            title_parts.append(truncate_text(change["description"], 120))

        st.markdown(f"**Change {idx + 1}:** " + (" — ".join(title_parts) if title_parts else ""))

        sources = change.get("rbi_sources") or []
        if not sources:
            st.caption("No RBI evidence attached for this change.")
            continue

        rows = []
        for src in sources:
            text = src.get("text", "")
            metadata = src.get("metadata") or {}
            source_file = metadata.get("source_file", "Unknown")
            topics = metadata.get("topics", "")
            rows.append(
                {
                    "RBI Excerpt": truncate_text(text),
                    "Source File": source_file,
                    "Topics": topics,
                }
            )

        df = pd.DataFrame(rows)
        st.dataframe(df, use_container_width=True)


def render_impact_analysis(final_state):
    st.markdown("### Step 2 – Impact Analysis")

    impact = final_state.get("impact_analysis")
    if not impact:
        st.info("No impact analysis available yet.")
        return

    impacts = impact.get("impacts") or []
    if impacts:
        table_rows = []
        for item in impacts:
            table_rows.append(
                {
                    "Change / Obligation": truncate_text(
                        item.get("clause_excerpt") or item.get("reason") or "", 100
                    ),
                    "Severity": item.get("severity", ""),
                    "Policies": ", ".join(item.get("impacted_policies") or []),
                    "Tests": ", ".join(item.get("impacted_tests") or []),
                    "Stakeholders": ", ".join(item.get("stakeholders") or []),
                }
            )
        st.dataframe(pd.DataFrame(table_rows), use_container_width=True)

    with st.expander("View full impact analysis JSON", expanded=False):
        st.json(impact)


def render_implementation_proposal(final_state):
    st.markdown("### Step 3 – Proposed Policy & Test Changes")

    impl = final_state.get("implementation_proposal")
    if not impl:
        st.info("No implementation proposal available yet.")
        return

    policy_diffs = impl.get("policy_diffs") or []
    test_diffs = impl.get("test_diffs") or []

    if policy_diffs:
        st.markdown("#### Proposed Control Changes")
        rows = []
        for d in policy_diffs:
            full_field = f"{d.get('policy_id')}.{d.get('field')}"
            rows.append(
                {
                    "Field": full_field,
                    "Before": json.dumps(d.get("before"), ensure_ascii=False),
                    "After": json.dumps(d.get("after"), ensure_ascii=False),
                    "Rationale": truncate_text(d.get("rationale"), 120),
                }
            )
        st.dataframe(pd.DataFrame(rows), use_container_width=True)

    if test_diffs:
        st.markdown("#### Proposed Test Adjustments")
        rows = []
        for d in test_diffs:
            rows.append(
                {
                    "Test ID": d.get("test_id"),
                    "Field": d.get("field"),
                    "Before": json.dumps(d.get("before"), ensure_ascii=False),
                    "After": json.dumps(d.get("after"), ensure_ascii=False),
                    "Rationale": truncate_text(d.get("rationale"), 120),
                }
            )
        st.dataframe(pd.DataFrame(rows), use_container_width=True)

    with st.expander("View full implementation JSON", expanded=False):
        st.json(impl)

    role = st.session_state.get("current_role", "Compliance Manager")
    role_name = st.session_state.get("current_role_name", "")

    st.markdown("#### Implementation Approval (Project Delivery Manager)")

    if role == "Project Delivery Manager":
        if st.button("✅ Approve implementation proposal", key="approve_impl_btn"):
            st.session_state["implementation_approved"] = True
            st.session_state["implementation_approved_meta"] = {
                "by_role": role,
                "by_name": role_name or None,
                "approved_at": datetime.utcnow().isoformat() + "Z",
            }
            st.success("Implementation proposal marked as approved.")
    else:
        if st.session_state.get("implementation_approved"):
            meta = st.session_state.get("implementation_approved_meta") or {}
            approved_by = meta.get("by_name") or meta.get("by_role") or "Unknown"
            st.info(f"Implementation proposal approved by: **{approved_by}**")
        else:
            st.caption(
                "Waiting for approval from **Project Delivery Manager** "
                "before changes can be applied."
            )


def render_deployment_and_tests(final_state):
    st.markdown("### Step 4 – Sandbox Deployment & Test Results")

    deployment_result = final_state.get("deployment_result") or {}
    if not deployment_result:
        st.info("Deployment result not available yet.")
        return

    success = deployment_result.get("success")
    test_summary = deployment_result.get("test_summary") or {}
    updated_policy_path = deployment_result.get("updated_policy_path")
    updated_tests_path = deployment_result.get("updated_tests_path")

    col1, col2 = st.columns(2)
    with col1:
        if success:
            st.success("Sandbox deployment successful.")
        else:
            st.error("Sandbox deployment completed with failing tests.")

    with col2:
        st.write("**Generated config files**")
        st.write(f"- Policy (sandbox): `{updated_policy_path}`")
        st.write(f"- Tests (sandbox): `{updated_tests_path}`")

    with st.expander("View detailed test summary", expanded=False):
        st.json(test_summary)

    results = test_summary.get("results") or []
    failed_test_ids = [r.get("test_id") for r in results if not r.get("passed")]

    if failed_test_ids:
        st.markdown("**Failing test cases:**")
        for t_id in failed_test_ids:
            st.markdown(f"- `{t_id}`")

    mode = final_state.get("mode") or st.session_state.get("last_mode")
    suggested_remediations = deployment_result.get("suggested_remediations") or []
    st.session_state["last_suggested_remediations"] = suggested_remediations

    if mode == "smart" and suggested_remediations:
        render_smart_remediations(suggested_remediations)


def render_smart_remediations(suggested_remediations):
    st.markdown("### Step 5 – Smart Remediation Suggestions")

    role = st.session_state.get("current_role", "Compliance Manager")
    implementation_approved = st.session_state.get("implementation_approved", False)

    if not suggested_remediations:
        st.info("No additional smart remediation suggestions for this run.")
        return

    if not implementation_approved:
        st.warning(
            "Implementation proposal must be approved by the **Project Delivery Manager** "
            "before smart remediations can be applied."
        )
        return

    for idx, s in enumerate(suggested_remediations):
        with st.expander(f"Suggestion {idx + 1}: {s.get('test_id', 'unknown_test')}", expanded=False):
            st.write(f"**Test ID:** `{s.get('test_id')}`")
            st.write(f"**Config field:** `{s.get('field')}`")
            st.write(f"**Current value:** `{s.get('current_value')}`")
            st.write(f"**Suggested value:** `{s.get('suggested_value')}`")
            st.write(f"**Reason:** {s.get('reason')}")

    if role == "Engineering Team":
        col1, col2 = st.columns(2)
        with col1:
            if st.button("✅ Apply smart fixes & re-run tests", key="approve_fixes_btn"):
                with st.spinner("Applying approved remediations and re-running tests..."):
                    post_result = apply_approved_remediations(suggested_remediations)
                st.session_state["last_post_approval_result"] = post_result
                st.success("Smart remediations applied in sandbox and tests re-run.")
        with col2:
            if st.button("❌ Ignore smart fixes", key="ignore_fixes_btn"):
                st.session_state["last_post_approval_result"] = None
                st.info("Smart remediations ignored for this run.")
    else:
        st.caption(
            "Only the **Engineering Team** can apply smart remediation suggestions "
            "and re-run sandbox tests."
        )


def render_post_approval_summary():
    post_result = st.session_state.get("last_post_approval_result")
    if not post_result:
        return

    st.markdown("### Step 6 – Post-Remediation Test Summary")

    deployment_result = post_result.get("deployment_result") or {}
    test_summary = deployment_result.get("test_summary") or {}

    with st.expander("View post-remediation test summary", expanded=True):
        st.json(test_summary)

    applied_remediations = post_result.get("applied_remediations") or []
    if applied_remediations:
        st.markdown("**Remediations applied in sandbox:**")
        for r in applied_remediations:
            st.markdown(
                f"- `{r.get('field')}`: `{r.get('previous_value')}` → "
                f"`{r.get('new_value')}` (from `{r.get('test_id')}`)"
            )


def render_apply_to_live_policy(final_state):
    st.markdown("### Step 7 – Promote to Live Bank Policy")

    role = st.session_state.get("current_role", "Compliance Manager")
    role_name = st.session_state.get("current_role_name", "")
    implementation_approved = st.session_state.get("implementation_approved", False)
    promotion_result = st.session_state.get("last_promotion_result")

    if not implementation_approved:
        st.caption(
            "Implementation proposal must be approved by the **Project Delivery Manager** "
            "before promotion to the live bank policy."
        )
        return

    if role != "Compliance Manager":
        st.caption(
            "Only the **Compliance Manager** can promote sandbox configs to the live bank policy."
        )
    else:
        if st.button("✅ Apply approved changes to live policy.yaml", key="apply_live_btn"):
            with st.spinner("Updating canonical policy.yaml and tests.yaml from sandbox configs..."):
                result = promote_to_live_policy(
                    role=role,
                    user_name=role_name or None,
                    regulation_name=final_state.get("regulation_name"),
                    audit_id=final_state.get("audit_record_id"),
                    backup=True,
                )
            st.session_state["last_promotion_result"] = result
            if result.get("status") == "ok":
                st.success("Live bank policy/tests updated. Future runs will use the new baseline.")
            else:
                st.error(f"Failed to promote to live policy: {result.get('message')}")

    if promotion_result:
        with st.expander("View last promotion details", expanded=False):
            st.json(promotion_result)


def render_initial_audit(final_state):
    st.markdown("### Audit Snapshot for This Run")

    audit_record = final_state.get("audit_record")
    audit_id = final_state.get("audit_record_id")

    if not audit_record:
        st.info("No audit record found for this run.")
        return

    st.caption(f"Audit ID: `{audit_id}`")
    with st.expander("View full audit JSON", expanded=False):
        st.json(audit_record)


def render_audit_history_sidebar():
    st.markdown("### 📜 Recent Audit History")

    try:
        records = get_recent_audits(limit=10) or []
    except Exception as e:
        st.error(f"Failed to load recent audit records: {e}")
        return

    if not records:
        st.info("No audit records stored yet.")
        return

    for rec in records:
        audit_id = rec.get("id")
        created_at = rec.get("created_at")
        regulation_name = rec.get("regulation_name", "Unknown")
        mode = rec.get("mode", "-")

        label = f"[{audit_id}] {regulation_name.upper()} — {created_at} ({mode})"
        with st.expander(label):
            try:
                detail = get_audit_detail(audit_id)
            except Exception as e:
                st.error(f"Failed to load audit detail: {e}")
                continue

            st.markdown("**Audit JSON:**")
            st.json(detail.get("audit_json_parsed") or detail.get("audit_json"))

            st.markdown("**Deployment JSON:**")
            st.json(
                detail.get("deployment_json_parsed")
                or detail.get("deployment_json")
            )


def render_rbi_fetch_summary():
    summary = st.session_state.get("last_rbi_fetch_summary")
    if not summary:
        return

    st.markdown("### RBI Corpus Refresh Summary")
    st.json(summary)


def render_current_run():
    final_state = st.session_state.get("last_final_state")
    if not final_state:
        st.info("Run a compliance assessment from the left panel to see detailed results here.")
        return

    render_top_summary(final_state)
    st.markdown("---")
    render_regulation_change_with_evidence(final_state)
    st.markdown("---")
    render_impact_analysis(final_state)
    st.markdown("---")
    render_implementation_proposal(final_state)
    st.markdown("---")
    render_deployment_and_tests(final_state)
    st.markdown("---")
    render_post_approval_summary()
    st.markdown("---")
    render_apply_to_live_policy(final_state)
    st.markdown("---")
    render_initial_audit(final_state)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main():
    st.set_page_config(page_title=PAGE_TITLE, layout="wide")
    st.title(PAGE_TITLE)
    st.caption(
        "Compare RBI requirements vs bank policy, quantify compliance, "
        "propose changes, and promote only approved controls to live configuration."
    )

    init_session_state()
    params = sidebar_controls()
    handle_actions(params)

    col_main, col_side = st.columns([2.3, 0.7])

    with col_main:
        render_current_run()
        st.markdown("---")
        render_rbi_fetch_summary()

    with col_side:
        render_compliance_overview_badge()
        st.markdown("---")
        render_audit_history_sidebar()


if __name__ == "__main__":
    main()



