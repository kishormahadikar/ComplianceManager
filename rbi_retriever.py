"""
RBI retriever.

Loads the Chroma index built by rbi_ingestor.py and provides
a helper to get relevant RBI snippets for a given topic/change.
"""

from typing import List, Dict, Any

from langchain_community.vectorstores import Chroma

from config import RBI_INDEX_DIR
from llm_clients import embedding_model


def get_rbi_snippets_for_change(
    topic: str | None,
    query: str | None,
    k: int = 3,
) -> List[Dict[str, Any]]:
    """
    Retrieve up to k RBI chunks relevant to this change.

    topic:
      coarse topic like "upi", "cards", "loans" etc. (may be None)
    query:
      free-text query, e.g. the changed clause text

    Returns:
    [
      {
        "text": "...chunk text...",
        "metadata": { "source_file": "...", "chunk_index": int, "topics": [...] }
      }
    ]

    If index is missing or retrieval fails, returns [].
    """
    try:
        vectordb = Chroma(
            persist_directory=RBI_INDEX_DIR,
            embedding_function=embedding_model,
        )
    except Exception as e:
        print("RBI retriever: could not load index:", e)
        return []

    # Build a search query combining topic + clause text
    parts = []
    if topic:
        parts.append(str(topic))
    if query:
        parts.append(str(query))
    if not parts:
        parts.append("rbi regulation")

    search_query = " | ".join(parts)

    try:
        docs = vectordb.similarity_search(search_query, k=k)
    except Exception as e:
        print("RBI retriever: similarity_search failed:", e)
        return []

    results: List[Dict[str, Any]] = []
    for d in docs:
        results.append(
            {
                "text": d.page_content,
                "metadata": d.metadata or {},
            }
        )
    return results





