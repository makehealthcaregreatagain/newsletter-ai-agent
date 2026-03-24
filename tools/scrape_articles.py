"""
scrape_articles.py — Step 2 of the newsletter pipeline.

Fetches and extracts clean article text from URLs found by search_topic.py.
Handles cross-run deduplication via SHA-256 content hashes.
"""

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime
from typing import Dict, List, Optional

import trafilatura
from dotenv import load_dotenv

load_dotenv()

MAX_WORDS = 3000
MIN_WORDS_THRESHOLD = 200  # Below this = likely paywalled or scrape failure
MAX_PAYWALLED_FRACTION = 0.5  # If >50% of articles are thin, abort


def compute_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_seen_hashes(seen_path: str) -> set:
    if not os.path.exists(seen_path):
        return set()
    seen = set()
    with open(seen_path) as f:
        for line in f:
            try:
                entry = json.loads(line)
                seen.add(entry.get("hash", ""))
            except json.JSONDecodeError:
                continue
    return seen


def append_seen_hashes(hashes: List[Dict], seen_path: str) -> None:
    with open(seen_path, "a") as f:
        for entry in hashes:
            f.write(json.dumps(entry) + "\n")


def truncate_to_words(text: str, max_words: int) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text
    return " ".join(words[:max_words]) + " [truncated]"


def scrape_url(url: str, timeout: int = 10) -> Optional[Dict]:
    try:
        downloaded = trafilatura.fetch_url(url)
        if not downloaded:
            return None

        text = trafilatura.extract(
            downloaded,
            include_comments=False,
            include_tables=True,
            no_fallback=False,
        )
        if not text:
            return None

        # Get title from metadata
        metadata = trafilatura.extract_metadata(downloaded)
        title = metadata.title if metadata and metadata.title else ""

        word_count = len(text.split())
        text = truncate_to_words(text, MAX_WORDS)

        return {
            "url": url,
            "title": title,
            "word_count": word_count,
            "text": text,
        }
    except Exception as e:
        print(f"  Failed to scrape {url}: {e}", file=sys.stderr)
        return None


def main():
    parser = argparse.ArgumentParser(description="Scrape article text from search results.")
    parser.add_argument("--input", default=".tmp/search_results.json", help="Path to search_results.json")
    parser.add_argument("--max-articles", type=int, default=8, help="Max articles to scrape (default: 8)")
    parser.add_argument("--timeout", type=int, default=10, help="Per-request timeout in seconds (default: 10)")
    parser.add_argument("--output", default=".tmp/scraped_articles.json", help="Output file path")
    parser.add_argument("--seen", default=".tmp/seen_articles.jsonl", help="Append-only content hash log")
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"ERROR: Input file not found: {args.input}", file=sys.stderr)
        sys.exit(1)

    with open(args.input) as f:
        search_data = json.load(f)

    urls = [r["url"] for r in search_data.get("results", [])]
    topic = search_data.get("topic", "")

    # Limit to max_articles
    urls = urls[:args.max_articles]

    seen_hashes = load_seen_hashes(args.seen)
    print(f"Loaded {len(seen_hashes)} previously seen content hashes.")

    articles = []
    failed_urls = []
    new_hashes = []
    skipped_duplicates = 0

    for i, url in enumerate(urls, 1):
        print(f"[{i}/{len(urls)}] Scraping: {url}")
        result = scrape_url(url, timeout=args.timeout)

        if not result:
            failed_urls.append(url)
            continue

        content_hash = compute_hash(result["text"])

        if content_hash in seen_hashes:
            print(f"  Skipped (already seen in previous newsletter run)")
            skipped_duplicates += 1
            continue

        result["content_hash"] = content_hash
        articles.append(result)
        new_hashes.append({"hash": content_hash, "url": url, "topic": topic, "date": datetime.utcnow().strftime("%Y-%m-%d")})

        word_info = f"{result['word_count']} words"
        if result['word_count'] < MIN_WORDS_THRESHOLD:
            word_info += " (thin — possibly paywalled)"
        print(f"  OK: '{result['title'][:60]}' — {word_info}")

    # Check for too many paywalled / thin articles
    thin_count = sum(1 for a in articles if a["word_count"] < MIN_WORDS_THRESHOLD)
    total_attempted = len(articles) + len(failed_urls)

    if total_attempted > 0 and (thin_count + len(failed_urls)) / total_attempted > MAX_PAYWALLED_FRACTION:
        print(
            f"\nWARNING: {thin_count + len(failed_urls)} of {total_attempted} articles are thin or failed. "
            "Many sources may be paywalled. Consider re-running search_topic.py with "
            "'site:medium.com OR site:substack.com' added to the topic.",
            file=sys.stderr,
        )
        if len(articles) < 3:
            print("ERROR: Too few usable articles to write a newsletter. Aborting.", file=sys.stderr)
            sys.exit(1)

    if skipped_duplicates > 0:
        print(f"\nSkipped {skipped_duplicates} articles already covered in previous newsletters.")

    # Append new hashes to seen log
    if new_hashes:
        append_seen_hashes(new_hashes, args.seen)
        print(f"Logged {len(new_hashes)} new content hashes to {args.seen}")

    output = {
        "topic": topic,
        "scraped_at": datetime.utcnow().isoformat(),
        "article_count": len(articles),
        "articles": articles,
        "failed_urls": failed_urls,
    }

    with open(args.output, "w") as f:
        json.dump(output, f, indent=2)

    print(f"\nDone. {len(articles)} articles scraped, {len(failed_urls)} failed. Written to {args.output}")


if __name__ == "__main__":
    main()
