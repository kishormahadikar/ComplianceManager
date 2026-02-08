import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from .env
load_dotenv()

# ---------------------------------------------------------------------------
# OpenAI LLM configuration
# ---------------------------------------------------------------------------

OPENAI_LLM_MODEL = "gpt-4o"  # Options: "gpt-4o", "gpt-4-turbo", "gpt-3.5-turbo"
OPENAI_EMBEDDING_MODEL = "text-embedding-3-small"  # Options: "text-embedding-3-small", "text-embedding-3-large"

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

# ---------------------------------------------------------------------------
# Data directories
# ---------------------------------------------------------------------------

# Project root is wherever this file lives
PROJECT_ROOT = Path(__file__).resolve().parent

DATA_DIR = PROJECT_ROOT / "data"
REGS_DIR = DATA_DIR / "regs"
INTERNAL_DIR = DATA_DIR / "internal"

# Internal policy/test/mapping YAMLs (canonical bank config)
POLICY_FILE = INTERNAL_DIR / "policy.yaml"
TESTS_FILE = INTERNAL_DIR / "compliance_tests.yaml"
TOPIC_MAPPING_FILE = INTERNAL_DIR / "mapping.yaml"

# ---------------------------------------------------------------------------
# Generated artefacts (scratch / sandbox)
# ---------------------------------------------------------------------------

GENERATED_DIR = PROJECT_ROOT / "generated"
GENERATED_POLICY_FILE = GENERATED_DIR / "updated_policy.yaml"
GENERATED_TESTS_FILE = GENERATED_DIR / "updated_tests.yaml"
AUDIT_DB_FILE = GENERATED_DIR / "audit.db"

# ---------------------------------------------------------------------------
# RBI corpus & RAG
# ---------------------------------------------------------------------------

# Where RBI PDFs are stored
RBI_DOWNLOAD_DIR = DATA_DIR / "rbi_documents"

# Chroma index for RBI documents
RBI_INDEX_DIR = DATA_DIR / "rbi_index"

# RBI RSS feeds for different content types (example structure)
RBI_RSS_FEEDS = {
    "notifications": "https://rbi.org.in/rss/Notifications.xml",
    "press_releases": "https://rbi.org.in/rss/PressReleases.xml",
    "publications": "https://rbi.org.in/rss/Publications.xml",
    "speeches": "https://rbi.org.in/rss/Speeches.xml",
    "tenders": "https://rbi.org.in/rss/Tenders.xml",
}

# Topics we care about when filtering RBI chunks
RBI_TOPIC_KEYWORDS = [
    "kyc",
    "know your customer",
    "customer due diligence",
    "upi",
    "net banking",
    "internet banking",
    "cards",
    "credit card",
    "debit card",
    "atm",
    "pin",
    "loans",
    "lending",
    "account",
    "account opening",
    "account closure",
    "security",
    "fraud",
    "transaction limit",
    "limits",
]

# ---------------------------------------------------------------------------
# Internal policy corpus & RAG (for unstructured docs)
# ---------------------------------------------------------------------------

# Folder where you can drop internal policy PDFs / text files
POLICY_DOCS_DIR = INTERNAL_DIR / "policy_docs"

# Chroma index for internal policy corpus
POLICY_INDEX_DIR = INTERNAL_DIR / "policy_index"


# ---------------------------------------------------------------------------
# Helpers to ensure directories exist when needed
# ---------------------------------------------------------------------------

def ensure_dirs():
    """Ensure core directories exist."""
    for p in [
        DATA_DIR,
        REGS_DIR,
        INTERNAL_DIR,
        GENERATED_DIR,
        RBI_DOWNLOAD_DIR,
        Path(RBI_INDEX_DIR),
        Path(POLICY_DOCS_DIR),
        Path(POLICY_INDEX_DIR),
    ]:
        os.makedirs(p, exist_ok=True)


# Create basic structure on import (safe no-op if already exists)
ensure_dirs()
