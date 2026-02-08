from typing import Any, Dict, List

import os
from langchain_community.vectorstores import Chroma

from config import POLICY_INDEX_DIR
from llm_clients import embedding_model


def _load_policy_vectordb() -> Chroma:
    """
    Load the internal policy Chroma vector index.

    The index is expected to be created by policy_ingestor.py under
    POLICY_INDEX_DIR (e.g. data/internal/policy_index).
    """
    if not os.path.exists(POLICY_INDEX_DIR):
        raise FileNotFoundError(
            f"Policy index directory not found at {POLICY_INDEX_DIR}. "
            f"Run `python policy_ingestor.py` to build it."
        )

    vectordb = Chroma(
        embedding_function=embedding_model,
        persist_directory=POLICY_INDEX_DIR,
    )
    return vectordb


def get_policy_snippets_for_topic(
    topic: str,
    query: str,
    k: int = 5,
) -> List[Dict[str, Any]]:
    """
    Retrieve internal policy snippets relevant to a topic + query.

    Returns a list of dictionaries:
      [
        {
          "text": "<chunk text>",
          "metadata": {
            "source_file": "...",
            "chunk_index": 3,
            "topics": "kyc,transaction_limits"
          }
        },
        ...
      ]

    If the index is missing or any error occurs, returns an empty list.
    """
    try:
        vectordb = _load_policy_vectordb()
    except Exception:
        return []

    search_text = f"{topic} {query}".strip()
    try:
        docs = vectordb.similarity_search(search_text, k=k)
    except Exception:
        return []

    snippets: List[Dict[str, Any]] = []
    for d in docs:
        meta = dict(d.metadata or {})
        # Normalize common metadata keys for easier use in UI / audit
        if "source" in meta and "source_file" not in meta:
            meta["source_file"] = meta["source"]
        if "file_name" in meta and "source_file" not in meta:
            meta["source_file"] = meta["file_name"]

        snippets.append(
            {
                "text": d.page_content,
                "metadata": meta,
            }
        )

    return snippets










