"""
LLM clients for the Compliance Manager.

Uses OpenAI API via LangChain for both chat completions and embeddings.
"""
import os
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from config import OPENAI_LLM_MODEL, OPENAI_EMBEDDING_MODEL, OPENAI_API_KEY

load_dotenv()

API_KEY = OPENAI_API_KEY or os.getenv("OPENAI_API_KEY")
if not API_KEY:
    raise ValueError("OPENAI_API_KEY must be set in the environment or .env file.")

llm_main = ChatOpenAI(
    model=OPENAI_LLM_MODEL,
    api_key=API_KEY,
    temperature=0.2,
)

embedding_model = OpenAIEmbeddings(
    model=OPENAI_EMBEDDING_MODEL,
    api_key=API_KEY,
)

print("✅ OpenAI LLM and embedding clients initialized.")
