import os
from typing import Any, Dict

import yaml

from config import (
    DATA_DIR,
    REGS_DIR,
    POLICY_FILE,
    TESTS_FILE,
    TOPIC_MAPPING_FILE,
)


def _load_yaml(path: str) -> Dict[str, Any]:
    """
    Safely load a YAML file. Returns an empty dict if the file does not exist.
    """
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        return {}
    return data


def load_regulation_text(version_id: str) -> str:
    """
    Legacy helper to load regulation text snapshots from data/regs/{version_id}.txt.

    NOTE:
      - The new architecture uses RBI RAG + internal policy RAG and no longer
        relies on these text snapshots. This helper is kept for backwards
        compatibility and dev experiments only.
    """
    if not version_id:
        return ""
    path = os.path.join(REGS_DIR, f"{version_id}.txt")
    if not os.path.exists(path):
        return ""
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def load_policy_yaml() -> Dict[str, Any]:
    """
    Load the canonical bank policy config from POLICY_FILE.

    This is the **live** configuration that:
      - gets read by the graph nodes for current controls
      - is updated via promotion after HITL approvals
    """
    return _load_yaml(POLICY_FILE)


def load_tests_yaml() -> Dict[str, Any]:
    """
    Load the canonical compliance tests config from TESTS_FILE.
    """
    return _load_yaml(TESTS_FILE)


def load_mapping_yaml() -> Dict[str, Any]:
    """
    Load topic → policies + tests mapping config from TOPIC_MAPPING_FILE.

    Typical structure (example):

      topics:
        kyc:
          policies:
            - "kyc.required_identifiers"
            - "kyc.refresh_interval_years"
          tests:
            - "test_kyc_identifiers"
            - "test_kyc_refresh_interval"
        transaction_limits:
          policies:
            - "transaction_limits.daily_limit"
          tests:
            - "test_transaction_limit"
    """
    return _load_yaml(TOPIC_MAPPING_FILE)








