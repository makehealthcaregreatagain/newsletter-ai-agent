"""
search_topic.py — Step 1 of the newsletter pipeline.

Queries Serper (Google Search API) for a given topic, deduplicates by domain,
and writes ranked results to .tmp/search_results.json.
Also appends to .tmp/search_log.jsonl for monthly budget tracking.
"""

import argparse
import json
import os
import sys
from datetime import datetime
from urllib.parse import urlparse

import requests
from dotenv import load_dotenv
from typing import Dict, List, Optional

load_dotenv()

SERPER_API_KEY = os.getenv("SERPER_API_KEY")
SERPER_URL = "https://google.serper.dev/search"

# Domains to exclude — not useful for newsletter content
BLOCKED_DOMAINS = {
    "youtube.com", "youtu.be",
    "twitter.com", "x.com",
    "instagram.com", "facebook.com", "linkedin.com",
    "reddit.com", "tiktok.com",
    "pinterest.com", "tumblr.com",
}

BLOCKED_EXTENSIONS = {".pdf", ".ppt", ".pptx", ".doc", ".docx"}


def get_root_domain(url: str) -> str:
    try:
        parsed = urlparse(url)
        parts = parsed.netloc.lower().replace("www.", "").split(".")
        return ".".join(parts[-2:]) if len(parts) >= 2 else parsed.netloc
    except Exception:
        return url


def is_valid_url(url: str) -> bool:
    root = get_root_domain(url)
    if root in BLOCKED_DOMAINS:
        return False
    path = urlparse(url).path.lower()
    if any(path.endswith(ext) for ext in BLOCKED_EXTENSIONS):
        return False
    return True


def serper_search(query: str, num: int = 10) -> List[Dict]:
    if not SERPER_API_KEY:
        print("ERROR: SERPER_API_KEY not set in .env", file=sys.stderr)
        sys.exit(1)

    headers = {"X-API-KEY": SERPER_API_KEY, "Content-Type": "application/json"}
    payload = {"q": query, "num": num}

    response = requests.post(SERPER_URL, headers=headers, json=payload, timeout=15)
    response.raise_for_status()
    data = response.json()

    results = []
    for item in data.get("organic", []):
        results.append({
            "url": item.get("link", ""),
            "title": item.get("title", ""),
            "snippet": item.get("snippet", ""),
        })
    return results


def deduplicate_by_domain(results: List[Dict], max_per_domain: int = 2) -> List[Dict]:
    domain_counts: dict[str, int] = {}
    deduped = []
    for r in results:
        domain = get_root_domain(r["url"])
        if not is_valid_url(r["url"]):
            continue
        if domain_counts.get(domain, 0) >= max_per_domain:
            continue
        domain_counts[domain] = domain_counts.get(domain, 0) + 1
        r["domain"] = domain
        deduped.append(r)
    return deduped


def log_query(topic: str, query: str, result_count: int, log_path: str) -> None:
    entry = {
        "timestamp": datetime.utcnow().isoformat(),
        "topic": topic,
        "query": query,
        "result_count": result_count,
    }
    with open(log_path, "a") as f:
        f.write(json.dumps(entry) + "\n")


def check_budget(log_path: str, monthly_limit: int = 2400) -> None:
    if not os.path.exists(log_path):
        return
    current_month = datetime.utcnow().strftime("%Y-%m")
    count = 0
    with open(log_path) as f:
        for line in f:
            try:
                entry = json.loads(line)
                if entry.get("timestamp", "").startswith(current_month):
                    count += 1
            except json.JSONDecodeError:
                continue
    if count >= monthly_limit:
        print(f"WARNING: Serper query count this month is {count} — at or near the {monthly_limit} limit.", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description="Search for newsletter topic sources via Serper.")
    parser.add_argument("--topic", required=True, help="Newsletter topic to research")
    parser.add_argument("--num-results", type=int, default=12, help="Max results to fetch per query (default: 12)")
    parser.add_argument("--output", default=".tmp/search_results.json", help="Output file path")
    parser.add_argument("--log", default=".tmp/search_log.jsonl", help="Append-only query log path")
    args = parser.parse_args()

    os.makedirs(".tmp", exist_ok=True)
    check_budget(args.log)

    print(f"Searching Serper for: '{args.topic}'")

    # Query 1: raw topic
    results_1 = serper_search(args.topic, num=args.num_results)
    log_query(args.topic, args.topic, len(results_1), args.log)

    # Query 2: biased toward recent / research
    query_2 = f"{args.topic} research 2025"
    results_2 = serper_search(query_2, num=args.num_results)
    log_query(args.topic, query_2, len(results_2), args.log)

    # Merge, deduplicate URLs first, then by domain
    seen_urls = set()
    merged = []
    for r in results_1 + results_2:
        if r["url"] not in seen_urls:
            seen_urls.add(r["url"])
            merged.append(r)

    deduped = deduplicate_by_domain(merged, max_per_domain=2)

    if len(deduped) < 5:
        print(f"ERROR: Only {len(deduped)} valid results found for '{args.topic}'. "
              "Topic may be too niche or misspelled. Try a broader topic.", file=sys.stderr)
        sys.exit(1)

    output = {
        "topic": args.topic,
        "query_date": datetime.utcnow().strftime("%Y-%m-%d"),
        "result_count": len(deduped),
        "results": deduped,
    }

    with open(args.output, "w") as f:
        json.dump(output, f, indent=2)

    print(f"Found {len(deduped)} results. Written to {args.output}")


if __name__ == "__main__":
    main()
