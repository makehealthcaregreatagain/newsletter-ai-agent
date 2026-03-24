"""
publish_newsletter.py — Step 6 of the newsletter pipeline.

Deploys the newsletter HTML to Netlify via their API and returns a public URL.
"""

import argparse
import glob
import json
import os
import sys
import time
import zipfile
import io

import requests
from dotenv import load_dotenv

load_dotenv()

NETLIFY_TOKEN = os.getenv("NETLIFY_TOKEN")
NETLIFY_SITE_NAME = os.getenv("NETLIFY_SITE_NAME")
NETLIFY_API = "https://api.netlify.com/api/v1"


def get_site_id(site_name: str, headers: dict) -> str:
    """Look up the site ID from the site name/slug."""
    response = requests.get(f"{NETLIFY_API}/sites", headers=headers, timeout=15)
    response.raise_for_status()
    sites = response.json()
    for site in sites:
        if site.get("name") == site_name or site.get("id") == site_name:
            return site["id"]
    # If not found by name, try using the value directly as an ID
    return site_name


def deploy_html(site_id: str, html_path: str, headers: dict) -> str:
    """Deploy HTML file to Netlify, returns the deploy URL."""
    # Create a zip containing index.html
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(html_path, "index.html")
        # Force correct content-type so browsers render HTML instead of showing source
        headers_content = "/index.html\n  Content-Type: text/html; charset=UTF-8\n"
        zf.writestr("_headers", headers_content)
    zip_buffer.seek(0)

    deploy_headers = {**headers, "Content-Type": "application/zip"}
    response = requests.post(
        f"{NETLIFY_API}/sites/{site_id}/deploys",
        headers=deploy_headers,
        data=zip_buffer.read(),
        timeout=60,
    )
    response.raise_for_status()
    deploy_data = response.json()

    deploy_id = deploy_data["id"]
    print(f"  Deploy ID: {deploy_id}")

    # Poll until deploy is ready (up to 60 seconds)
    print("  Waiting for deploy to go live", end="", flush=True)
    for _ in range(30):
        time.sleep(2)
        print(".", end="", flush=True)
        poll = requests.get(f"{NETLIFY_API}/deploys/{deploy_id}", headers=headers, timeout=15)
        poll.raise_for_status()
        state = poll.json().get("state", "")
        if state == "ready":
            print(" ready!")
            ssl_url = poll.json().get("ssl_url") or poll.json().get("url", "")
            return ssl_url
        elif state == "error":
            print(f" error!")
            print(f"  Deploy error: {poll.json().get('error_message', 'unknown')}", file=sys.stderr)
            sys.exit(1)

    print(" timed out")
    # Return the URL anyway — it may still go live shortly
    ssl_url = deploy_data.get("ssl_url") or deploy_data.get("url", "")
    return ssl_url


def find_latest_html(output_dir: str) -> str:
    """Find the most recently created newsletter HTML file."""
    pattern = os.path.join(output_dir, "newsletter_*.html")
    files = glob.glob(pattern)
    if not files:
        return ""
    return max(files, key=os.path.getmtime)


def main():
    parser = argparse.ArgumentParser(description="Publish newsletter HTML to Netlify.")
    parser.add_argument("--input", default="", help="Path to newsletter HTML file (auto-detects latest if not set)")
    parser.add_argument("--output-dir", default=".tmp", help="Directory to search for latest newsletter")
    parser.add_argument("--meta-output", default=".tmp/publish_meta.json", help="Where to write the published URL")
    args = parser.parse_args()

    if not NETLIFY_TOKEN:
        print("ERROR: NETLIFY_TOKEN not set in .env", file=sys.stderr)
        sys.exit(1)

    if not NETLIFY_SITE_NAME:
        print("ERROR: NETLIFY_SITE_NAME not set in .env", file=sys.stderr)
        sys.exit(1)

    # Find HTML file
    html_path = args.input
    if not html_path:
        html_path = find_latest_html(args.output_dir)
    if not html_path or not os.path.exists(html_path):
        print(f"ERROR: No newsletter HTML file found.", file=sys.stderr)
        sys.exit(1)

    print(f"Publishing: {os.path.basename(html_path)}")
    print(f"Site: {NETLIFY_SITE_NAME}")

    headers = {
        "Authorization": f"Bearer {NETLIFY_TOKEN}",
    }

    print("Looking up site ID...")
    site_id = get_site_id(NETLIFY_SITE_NAME, headers)
    print(f"  Site ID: {site_id}")

    print("Deploying to Netlify...")
    url = deploy_html(site_id, html_path, headers)

    if not url:
        print("ERROR: Deploy succeeded but no URL returned.", file=sys.stderr)
        sys.exit(1)

    print(f"\nLive URL: {url}")

    # Write URL to meta file for the notify tool to pick up
    meta = {
        "url": url,
        "html_file": os.path.basename(html_path),
        "site_name": NETLIFY_SITE_NAME,
    }
    with open(args.meta_output, "w") as f:
        json.dump(meta, f, indent=2)

    print(f"URL saved to {args.meta_output}")
    return url


if __name__ == "__main__":
    main()
