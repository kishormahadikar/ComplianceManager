import os
import glob
from typing import List, Dict, Any

from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import Chroma

from config import INTERNAL_DIR
from llm_clients import embedding_model

try:
    from pdfminer.high_level import extract_text as pdf_extract_text
except ImportError:
    pdf_extract_text = None


# Where we expect internal policy docs to live
POLICY_DOCS_DIR = os.path.join(INTERNAL_DIR, "policy_docs")
POLICY_INDEX_DIR = os.path.join(INTERNAL_DIR, "policy_index")


def _ensure_dirs():
    os.makedirs(POLICY_DOCS_DIR, exist_ok=True)
    os.makedirs(POLICY_INDEX_DIR, exist_ok=True)


def _extract_text_from_pdf(path: str, max_pages: int = 15) -> str:
    if not pdf_extract_text:
        raise RuntimeError(
            "pdfminer.six is required for PDF extraction. Install with: pip install pdfminer.six"
        )
    # pdfminer doesn't have a simple "max_pages" parameter like some wrappers,
    # but we keep this here for parity with RBI ingestion if you adjust later.
    text = pdf_extract_text(path)
    # In practice, you might want to truncate by pages or length.
    return text


def _extract_text_from_file(path: str, max_chars: int = 100_000) -> str:
    _, ext = os.path.splitext(path.lower())
    if ext in [".pdf"]:
        return _extract_text_from_pdf(path)
    # Treat everything else as text-ish
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        content = f.read(max_chars)
    return content


def ingest_internal_policy_corpus(
    max_pages_per_pdf: int = 15,
    chunk_size: int = 1000,
    chunk_overlap: int = 200,
) -> Dict[str, Any]:
    """
    Ingest internal policy documents into a Chroma index.

    Looks under: data/internal/policy_docs/
    Writes index to: data/internal/policy_index/

    Returns a summary dict about what was indexed.
    """
    _ensure_dirs()

    # You can put PDFs, .txt, .md, etc. in POLICY_DOCS_DIR.
    patterns = [
        os.path.join(POLICY_DOCS_DIR, "*.pdf"),
        os.path.join(POLICY_DOCS_DIR, "*.txt"),
        os.path.join(POLICY_DOCS_DIR, "*.md"),
    ]
    files: List[str] = []
    for pattern in patterns:
        files.extend(glob.glob(pattern))

    if not files:
        return {
            "status": "no_files",
            "message": f"No policy documents found in {POLICY_DOCS_DIR}",
        }

    texts: List[str] = []
    metadatas: List[Dict[str, Any]] = []

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )

    for path in sorted(files):
        base_name = os.path.basename(path)
        try:
            raw_text = _extract_text_from_file(path, max_chars=500_000)
        except Exception as e:
            metadatas.append(
                {
                    "source_file": base_name,
                    "error": str(e),
                }
            )
            continue

        chunks = splitter.split_text(raw_text)
        for idx, chunk in enumerate(chunks):
            if not chunk.strip():
                continue
            texts.append(chunk)
            metadatas.append(
                {
                    "source_file": base_name,
                    "chunk_index": idx,
                    # For now, we don't auto-detect topics here; RBI mapping
                    # and prompts will steer retrieval. You can enhance later.
                    "topics": "",
                }
            )

    if not texts:
        return {
            "status": "no_chunks",
            "message": "No non-empty chunks produced from internal policy docs.",
        }

    # Build Chroma index
    Chroma.from_texts(
        texts=texts,
        embedding=embedding_model,
        metadatas=metadatas,
        persist_directory=POLICY_INDEX_DIR,
    )

    return {
        "status": "ok",
        "files_indexed": len(files),
        "chunks_indexed": len(texts),
        "index_dir": POLICY_INDEX_DIR,
    }


if __name__ == "__main__":
    summary = ingest_internal_policy_corpus()
    print(summary)











