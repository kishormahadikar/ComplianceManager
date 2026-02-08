import os
from typing import Any, Dict, List, Optional

from pdfminer.high_level import extract_text
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import Chroma

from config import RBI_DOWNLOAD_DIR, RBI_INDEX_DIR, RBI_TOPIC_KEYWORDS
from llm_clients import embedding_model


def _detect_topics_for_chunk(text: str) -> List[str]:
    """
    Detect which RBI topics are mentioned in a chunk of text.

    Supports two shapes of RBI_TOPIC_KEYWORDS from config:

    1) List of keywords (simpler):
       RBI_TOPIC_KEYWORDS = [
           "kyc", "upi", "net banking", ...
       ]
       -> returns those keywords that appear in the text (case-insensitive)

    2) Dict of topic → keywords:
       RBI_TOPIC_KEYWORDS = {
           "kyc": ["kyc", "know your customer"],
           "transaction_limits": ["transaction limit", "daily limit"],
           ...
       }
       -> returns the topic keys whose keyword list matches.
    """
    if not text:
        return []

    found: List[str] = []
    lower = text.lower()

    # Case 1: dict of topic -> [keywords...]
    if isinstance(RBI_TOPIC_KEYWORDS, dict):
        for topic, keywords in RBI_TOPIC_KEYWORDS.items():
            if not isinstance(keywords, (list, tuple)):
                keywords = [keywords]
            for kw in keywords:
                if kw and isinstance(kw, str) and kw.lower() in lower:
                    found.append(topic)
                    break

    # Case 2: simple list of keywords
    elif isinstance(RBI_TOPIC_KEYWORDS, (list, tuple)):
        for kw in RBI_TOPIC_KEYWORDS:
            if kw and isinstance(kw, str) and kw.lower() in lower:
                found.append(kw)

    # Deduplicate
    return sorted(set(found))


def _extract_text_from_pdf(path: str, max_pages: int = 5) -> str:
    try:
        return extract_text(path, maxpages=max_pages) or ""
    except Exception:
        return ""


def build_rbi_index(
    limit_pdfs: Optional[int] = None,
    max_pages_per_pdf: int = 5,
) -> Dict[str, Any]:
    """
    Build / rebuild the RBI Chroma index from PDFs under RBI_DOWNLOAD_DIR.

    - Reads up to `limit_pdfs` PDFs (if None, uses all).
    - Extracts first `max_pages_per_pdf` pages from each PDF.
    - Splits into chunks.
    - Filters chunks using _detect_topics_for_chunk.
    - Persists a Chroma index under RBI_INDEX_DIR.
    """
    pdf_dir = str(RBI_DOWNLOAD_DIR)
    index_dir = str(RBI_INDEX_DIR)

    if not os.path.exists(pdf_dir):
        return {
            "pdfs_seen": 0,
            "chunks_indexed": 0,
            "skipped_pdfs": 0,
            "message": f"RBI download directory not found at {pdf_dir}",
        }

    files = [
        os.path.join(pdf_dir, f)
        for f in os.listdir(pdf_dir)
        if f.lower().endswith(".pdf")
    ]
    files.sort()
    total_pdfs = len(files)

    if limit_pdfs is not None:
        files = files[:limit_pdfs]

    print(f"Found PDF files: {total_pdfs}")
    if not files:
        return {
            "pdfs_seen": 0,
            "chunks_indexed": 0,
            "skipped_pdfs": 0,
            "message": "No PDF files found in RBI download directory.",
        }

    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200,
    )

    texts: List[str] = []
    metadatas: List[Dict[str, Any]] = []

    pdfs_seen = 0
    chunks_indexed = 0
    skipped_pdfs = 0

    for path in files:
        pdfs_seen += 1
        print(f"Processing PDF (first {max_pages_per_pdf} pages): {path}")

        raw_text = _extract_text_from_pdf(path, max_pages=max_pages_per_pdf)
        if not raw_text.strip():
            skipped_pdfs += 1
            continue

        chunks = text_splitter.split_text(raw_text)
        base_name = os.path.basename(path)

        for idx, chunk in enumerate(chunks):
            topics = _detect_topics_for_chunk(chunk)
            if not topics:
                continue

            texts.append(chunk)
            metadatas.append(
                {
                    "source_file": base_name,
                    "chunk_index": idx,
                    "topics": ",".join(topics),
                }
            )
            chunks_indexed += 1

    if not texts:
        # Even if no chunks matched topics, we should clean up any old index
        if os.path.exists(index_dir):
            try:
                import shutil

                shutil.rmtree(index_dir)
            except Exception:
                pass

        return {
            "pdfs_seen": pdfs_seen,
            "chunks_indexed": 0,
            "skipped_pdfs": skipped_pdfs,
            "message": "No RBI chunks matched configured topics. Index not created.",
        }

    print(f"Indexing chunks: {len(texts)}")

    # Build / overwrite Chroma index
    vectordb = Chroma.from_texts(
        texts=texts,
        embedding=embedding_model,
        metadatas=metadatas,
        persist_directory=index_dir,
    )
    vectordb.persist()

    print(f"RBI index built at: {index_dir}")
    print("\n=== RBI Index Summary ===")
    print(f"PDFs seen: {pdfs_seen}")
    print(f"Chunks indexed: {chunks_indexed}")
    print(f"Skipped PDFs: {skipped_pdfs}")

    return {
        "pdfs_seen": pdfs_seen,
        "chunks_indexed": chunks_indexed,
        "skipped_pdfs": skipped_pdfs,
        "index_dir": index_dir,
    }


if __name__ == "__main__":
    # Example: index up to 20 PDFs, first 5 pages each
    summary = build_rbi_index(limit_pdfs=20, max_pages_per_pdf=5)
    print(summary)









