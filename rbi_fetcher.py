"""
RBI document fetcher.

Uses RBI RSS feeds to:
- Discover latest notifications / press releases / publications / speeches / tenders
- Visit each entry page and look for a PDF link
- Download the PDF into RBI_DOWNLOAD_DIR

This module is used for:
- Populating a local RBI corpus for RAG
- Demonstrating auto-fetch of real regulatory documents
"""

import os
import re
from typing import Dict, List

import feedparser
import requests
from bs4 import BeautifulSoup

from config import RBI_DOWNLOAD_DIR, RBI_RSS_FEEDS


os.makedirs(RBI_DOWNLOAD_DIR, exist_ok=True)


def clean_filename(text: str) -> str:
    """
    Sanitize a string for use as a filename.
    """
    text = re.sub(r'[\\/*?:"<>|]', "", text)
    return text.strip().replace(" ", "_")[:100]


def extract_pdf_from_html(url: str) -> str | None:
    """
    Given an RBI page URL, try to find the first PDF link on the page.
    Returns the absolute PDF URL or None if not found.
    """
    try:
        resp = requests.get(url, timeout=10)
        if resp.status_code != 200:
            print("Error fetching page:", url, "status:", resp.status_code)
            return None

        html = resp.text
        soup = BeautifulSoup(html, "html.parser")

        pdf_link = None
        for link in soup.find_all("a", href=True):
            href = link["href"]
            if ".pdf" in href.lower():
                pdf_link = href
                break

        if not pdf_link:
            return None

        if pdf_link.startswith("/"):
            pdf_link = "https://www.rbi.org.in" + pdf_link

        return pdf_link

    except Exception as e:
        print("Error parsing page:", url, "err:", e)
        return None


def download_file(url: str, filename: str) -> str | None:
    """
    Download a file from url and save it as filename in RBI_DOWNLOAD_DIR.
    Returns the full path if successful, else None.
    """
    try:
        response = requests.get(url, timeout=15)
        if response.status_code == 200:
            filepath = os.path.join(RBI_DOWNLOAD_DIR, filename)
            with open(filepath, "wb") as f:
                f.write(response.content)
            print("Downloaded:", filepath)
            return filepath
        else:
            print("Failed to download:", url, "status:", response.status_code)
            return None
    except Exception as e:
        print("Download error:", e, "url:", url)
        return None


def fetch_and_download_from_feeds(max_entries_per_feed: int = 20) -> Dict[str, List[str]]:
    """
    Fetch latest entries from RBI RSS feeds, locate PDFs, and download them.

    Returns a dict:
    {
      "downloaded": [filepaths...],
      "skipped_no_pdf": [page_urls...],
      "errors": [page_urls...]
    }
    """
    downloaded: List[str] = []
    skipped_no_pdf: List[str] = []
    errors: List[str] = []

    for name, feed_url in RBI_RSS_FEEDS.items():
        print(f"\nChecking feed: {name} -> {feed_url}")
        try:
            feed = feedparser.parse(feed_url)
        except Exception as e:
            print("Error parsing feed:", feed_url, "err:", e)
            errors.append(feed_url)
            continue

        entries = feed.entries[:max_entries_per_feed]

        for entry in entries:
            title = clean_filename(entry.get("title", "Untitled"))
            page_link = entry.get("link")

            if not page_link:
                continue

            print("Entry:", title)
            print("Page:", page_link)

            # Get actual PDF link
            pdf_link = extract_pdf_from_html(page_link)
            if not pdf_link:
                print("❌ No PDF found in:", page_link)
                skipped_no_pdf.append(page_link)
                continue

            # Construct filename and download
            filename = f"{name}_{title}.pdf"
            path = download_file(pdf_link, filename)
            if path:
                downloaded.append(path)
            else:
                errors.append(pdf_link)

    return {
        "downloaded": downloaded,
        "skipped_no_pdf": skipped_no_pdf,
        "errors": errors,
    }


if __name__ == "__main__":
    summary = fetch_and_download_from_feeds()
    print("\n=== RBI Fetch Summary ===")
    print("Downloaded:", len(summary["downloaded"]))
    print("No PDF:", len(summary["skipped_no_pdf"]))
    print("Errors:", len(summary["errors"]))










