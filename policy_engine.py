import os
import shutil
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List

import yaml

from config import (
    GENERATED_POLICY_FILE,
    GENERATED_TESTS_FILE,
    POLICY_FILE,
    TESTS_FILE,
)
from domain_data import (
    load_policy_yaml,
    load_tests_yaml,
)


def _ensure_generated_dir():
    gen_path = Path(GENERATED_POLICY_FILE)
    gen_dir = gen_path.parent
    os.makedirs(gen_dir, exist_ok=True)


def _load_yaml(path: Any) -> Any:
    p = Path(path)
    if not p.exists():
        return None
    with p.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _save_yaml(path: Any, data: Any):
    """
    Save YAML to the given path. Ensures parent directory exists.
    Works with both str and Path.
    """
    p = Path(path)
    os.makedirs(p.parent, exist_ok=True)
    with p.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, sort_keys=False, allow_unicode=True)


def _get_nested(d: Dict[str, Any], path: str) -> Any:
    parts = path.split(".")
    cursor: Any = d
    for p in parts:
        if isinstance(cursor, dict) and p in cursor:
            cursor = cursor[p]
        else:
            return None
    return cursor


def _set_nested(d: Dict[str, Any], path: str, value: Any):
    parts = path.split(".")
    cursor: Any = d
    for p in parts[:-1]:
        if p not in cursor or not isinstance(cursor[p], dict):
            cursor[p] = {}
        cursor = cursor[p]
    cursor[parts[-1]] = value


def _apply_policy_diffs(policy_yaml: Dict[str, Any], policy_diffs: List[Dict[str, Any]]):
    """
    Apply policy_diffs to the in-memory policy_yaml structure.

    Each diff is expected to have:
      - policy_id
      - field
      - after
    """
    for diff in policy_diffs:
        policy_id = diff.get("policy_id")
        field = diff.get("field")
        if not policy_id or not field:
            continue

        # Compose a nested path like "transaction_limits.daily_limit"
        path = f"{policy_id}.{field}" if "." not in field else field
        value = diff.get("after")
        _set_nested(policy_yaml, path, value)


def _apply_test_diffs(tests_yaml: Dict[str, Any], test_diffs: List[Dict[str, Any]]):
    """
    Apply test_diffs to the in-memory tests_yaml structure.

    Each diff is expected to have:
      - test_id
      - field
      - after
    """
    tests = tests_yaml.get("tests") or []
    tests_by_id = {t.get("id"): t for t in tests if isinstance(t, dict)}

    for diff in test_diffs:
        test_id = diff.get("test_id")
        field = diff.get("field")
        if not test_id or not field:
            continue

        test_obj = tests_by_id.get(test_id)
        if not test_obj:
            continue

        after_value = diff.get("after")
        _set_nested(test_obj, field, after_value)


def _run_compliance_tests(
    policy_yaml: Dict[str, Any],
    tests_yaml: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Run compliance tests defined in tests_yaml against policy_yaml.

    Tests support:
      - expected_contains
      - expected_min
      - expected_max
      - expected_value
    """
    results: List[Dict[str, Any]] = []
    tests = tests_yaml.get("tests") or []

    for test in tests:
        if not isinstance(test, dict):
            continue

        test_id = test.get("id", "unknown_test")
        field_path = test.get("field")
        description = test.get("description", "")

        if not field_path:
            results.append(
                {
                    "test_id": test_id,
                    "passed": False,
                    "message": f"{test_id}: missing field path for test.",
                }
            )
            continue

        value = _get_nested(policy_yaml, field_path)

        # expected_contains
        if "expected_contains" in test:
            expected_items = test.get("expected_contains") or []
            passed = True
            missing_items = []
            for item in expected_items:
                if isinstance(value, (list, tuple, set)):
                    if item not in value:
                        passed = False
                        missing_items.append(item)
                elif isinstance(value, str):
                    if str(item) not in value:
                        passed = False
                        missing_items.append(item)
                else:
                    passed = False
                    missing_items.append(item)

            if passed:
                msg = f"{test_id}: all required items present in {field_path}"
            else:
                msg = f"{test_id}: missing required items {missing_items} in {field_path}"
            results.append(
                {
                    "test_id": test_id,
                    "passed": passed,
                    "message": msg,
                }
            )
            continue

        # expected_min
        if "expected_min" in test:
            expected_min = test.get("expected_min")
            try:
                numeric_value = float(value)
                passed = numeric_value >= float(expected_min)
                if passed:
                    msg = (
                        f"{test_id}: {field_path}={value} meets minimum {expected_min}"
                    )
                else:
                    msg = (
                        f"{test_id}: {field_path}={value} below minimum {expected_min}"
                    )
            except Exception:
                passed = False
                msg = (
                    f"{test_id}: could not interpret {field_path}={value} "
                    f"as numeric for minimum check {expected_min}"
                )

            results.append(
                {
                    "test_id": test_id,
                    "passed": passed,
                    "message": msg,
                }
            )
            continue

        # expected_max
        if "expected_max" in test:
            expected_max = test.get("expected_max")
            try:
                numeric_value = float(value)
                passed = numeric_value <= float(expected_max)
                if passed:
                    msg = (
                        f"{test_id}: {field_path}={value} within maximum {expected_max}"
                    )
                else:
                    msg = (
                        f"{test_id}: {field_path}={value} exceeds maximum {expected_max}"
                    )
            except Exception:
                passed = False
                msg = (
                    f"{test_id}: could not interpret {field_path}={value} "
                    f"as numeric for maximum check {expected_max}"
                )

            results.append(
                {
                    "test_id": test_id,
                    "passed": passed,
                    "message": msg,
                }
            )
            continue

        # expected_value
        if "expected_value" in test:
            expected_value = test.get("expected_value")
            passed = value == expected_value
            msg = (
                f"{test_id}: {field_path}={value} == expected {expected_value}"
                if passed
                else f"{test_id}: {field_path}={value} != expected {expected_value} "
                f"({description or 'value mismatch'})"
            )
            results.append(
                {
                    "test_id": test_id,
                    "passed": passed,
                    "message": msg,
                }
            )
            continue

        # If no known expectation keys present
        results.append(
            {
                "test_id": test_id,
                "passed": False,
                "message": f"{test_id}: no recognized expectation keys (expected_contains/min/max/value).",
            }
        )

    passed_count = sum(1 for r in results if r.get("passed"))
    failed_count = sum(1 for r in results if not r.get("passed"))

    return {
        "passed": passed_count,
        "failed": failed_count,
        "results": results,
    }


def _compute_smart_suggestions(
    policy_yaml: Dict[str, Any],
    tests_yaml: Dict[str, Any],
    test_summary: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    Compute optional smart remediation suggestions.

    For now, this is focused on a small set of high-risk tests (e.g. explicit consent).
    Suggestions are **not** auto-applied; they are presented to HITL users.
    """
    suggestions: List[Dict[str, Any]] = []

    results = test_summary.get("results") or []
    tests = tests_yaml.get("tests") or []
    tests_by_id = {t.get("id"): t for t in tests if isinstance(t, dict)}

    for r in results:
        if r.get("passed"):
            continue

        test_id = r.get("test_id")
        test_obj = tests_by_id.get(test_id) or {}

        # Example: explicit consent test
        if test_id == "test_explicit_consent":
            field_path = test_obj.get("field") or "consent.require_explicit_consent_for_data_sharing"
            expected_value = test_obj.get("expected_value", True)
            current_value = _get_nested(policy_yaml, field_path)

            suggestions.append(
                {
                    "test_id": test_id,
                    "field": field_path,
                    "current_value": current_value,
                    "suggested_value": expected_value,
                    "reason": (
                        "RBI and good practice require explicit consent for data sharing. "
                        "Set this control to the expected value to close this high-risk gap."
                    ),
                }
            )

    return suggestions


def apply_proposal_and_run_tests(
    implementation_proposal: Dict[str, Any],
    mode: str = "strict",
) -> Dict[str, Any]:
    """
    Apply implementation_proposal (policy_diffs + test_diffs) to the base
    policy.yaml and compliance_tests.yaml, write updated versions to generated/
    and run compliance tests.
    """
    base_policy = load_policy_yaml()
    base_tests = load_tests_yaml()

    # Work on copies
    new_policy = deepcopy(base_policy)
    new_tests = deepcopy(base_tests)

    policy_diffs = implementation_proposal.get("policy_diffs") or []
    test_diffs = implementation_proposal.get("test_diffs") or []

    if policy_diffs:
        _apply_policy_diffs(new_policy, policy_diffs)
    if test_diffs:
        _apply_test_diffs(new_tests, test_diffs)

    # Run tests
    test_summary = _run_compliance_tests(new_policy, new_tests)

    # Persist to generated/ updated YAMLs
    _save_yaml(GENERATED_POLICY_FILE, new_policy)
    _save_yaml(GENERATED_TESTS_FILE, new_tests)

    success = test_summary.get("failed", 0) == 0

    # Smart mode: compute suggested remediations on top of the updated config
    suggested_remediations: List[Dict[str, Any]] = []
    if mode == "smart":
        suggested_remediations = _compute_smart_suggestions(
            new_policy,
            new_tests,
            test_summary,
        )

    return {
        "success": success,
        "updated_policy_path": str(GENERATED_POLICY_FILE),
        "updated_tests_path": str(GENERATED_TESTS_FILE),
        "test_summary": test_summary,
        "mode": mode,
        "suggested_remediations": suggested_remediations,
    }


def apply_suggested_remediations_and_rerun(
    suggestions: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Apply human-approved smart remediations to the **generated** policy/tests,
    re-run compliance tests, and save updated YAMLs back under generated/.
    """
    if not suggestions:
        return {
            "deployment_result": None,
            "applied_remediations": [],
        }

    # Load from generated YAMLs; if not present, fall back to base
    policy_yaml = _load_yaml(GENERATED_POLICY_FILE) or load_policy_yaml()
    tests_yaml = _load_yaml(GENERATED_TESTS_FILE) or load_tests_yaml()

    applied: List[Dict[str, Any]] = []

    for s in suggestions:
        test_id = s.get("test_id")
        field_path = s.get("field")
        suggested_value = s.get("suggested_value")

        if not field_path:
            continue

        previous_value = _get_nested(policy_yaml, field_path)
        _set_nested(policy_yaml, field_path, suggested_value)

        applied.append(
            {
                "test_id": test_id,
                "field": field_path,
                "previous_value": previous_value,
                "new_value": suggested_value,
            }
        )

    # Re-run tests
    test_summary = _run_compliance_tests(policy_yaml, tests_yaml)
    _save_yaml(GENERATED_POLICY_FILE, policy_yaml)
    _save_yaml(GENERATED_TESTS_FILE, tests_yaml)

    success = test_summary.get("failed", 0) == 0

    deployment_result = {
        "success": success,
        "updated_policy_path": str(GENERATED_POLICY_FILE),
        "updated_tests_path": str(GENERATED_TESTS_FILE),
        "test_summary": test_summary,
        "mode": "smart",
        "suggested_remediations": [],  # already applied
    }

    return {
        "deployment_result": deployment_result,
        "applied_remediations": applied,
    }


def promote_generated_to_canonical(backup: bool = True) -> Dict[str, Any]:
    """
    Promote the generated policy/tests (in generated/updated_*.yaml) to the
    canonical bank config in POLICY_FILE and TESTS_FILE.
    """
    gen_policy = _load_yaml(GENERATED_POLICY_FILE)
    gen_tests = _load_yaml(GENERATED_TESTS_FILE)

    if gen_policy is None or gen_tests is None:
        return {
            "status": "error",
            "message": "Generated policy/tests YAML not found. Run deployment first.",
            "policy_source": str(GENERATED_POLICY_FILE),
            "tests_source": str(GENERATED_TESTS_FILE),
        }

    actions: List[str] = []

    policy_path = Path(POLICY_FILE)
    tests_path = Path(TESTS_FILE)

    # Backup existing canonical files if requested
    if backup:
        if policy_path.exists():
            backup_path = policy_path.with_suffix(policy_path.suffix + ".bak")
            shutil.copy2(policy_path, backup_path)
            actions.append(f"Backed up {policy_path} -> {backup_path}")
        if tests_path.exists():
            backup_path = tests_path.with_suffix(tests_path.suffix + ".bak")
            shutil.copy2(tests_path, backup_path)
            actions.append(f"Backed up {tests_path} -> {backup_path}")

    # Save generated versions over canonical ones
    _save_yaml(policy_path, gen_policy)
    _save_yaml(tests_path, gen_tests)

    actions.append(f"Updated canonical policy from {GENERATED_POLICY_FILE} -> {policy_path}")
    actions.append(f"Updated canonical tests from {GENERATED_TESTS_FILE} -> {tests_path}")

    return {
        "status": "ok",
        "message": "Canonical bank policy/tests updated from generated configs.",
        "policy_source": str(GENERATED_POLICY_FILE),
        "policy_target": str(policy_path),
        "tests_source": str(GENERATED_TESTS_FILE),
        "tests_target": str(tests_path),
        "actions": actions,
    }








