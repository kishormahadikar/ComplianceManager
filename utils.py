"""
Helper utilities shared across the project.
"""

import re
from typing import Tuple, Optional


def clean_llm_output(text: str) -> str:
    """
    Remove markdown fences like ```python ... ``` from LLM output.
    """
    pattern = r"^```[\w]*\n|```$"
    return re.sub(pattern, "", text, flags=re.MULTILINE).strip()


def parse_clarification_and_result(text: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Parse LLM output for <question> and <result> tags (HIL pattern).
    """
    question_match = re.search(r"<question>(.*?)</question>", text, re.DOTALL)
    result_match = re.search(r"<result>(.*?)</result>", text, re.DOTALL)

    question = question_match.group(1).strip() if question_match else None
    result = result_match.group(1).strip() if result_match else None

    if not question and not result:
        return None, text

    return question, result


def sanitize_prompt(text: str) -> str:
    """
    Basic PII scrubbing before sending to LLM.
    Masks emails, phone-like patterns, and long numeric IDs.
    """
    # Emails
    text = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[EMAIL_REDACTED]", text)

    # Phone numbers (simple, India-ish patterns)
    text = re.sub(r"\b\d{10}\b", "[PHONE_REDACTED]", text)

    # Long numeric sequences (IDs, account numbers)
    text = re.sub(r"\b\d{12,16}\b", "[ID_REDACTED]", text)

    return text






	


