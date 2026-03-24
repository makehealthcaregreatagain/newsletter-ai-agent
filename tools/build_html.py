"""
build_html.py — Step 5 of the newsletter pipeline.

Renders the Jinja2 template, inlines CSS via premailer (Gmail compatibility),
embeds images as base64, enforces the Gmail 102KB clip limit,
appends UTM tracking to all outbound links, and generates a plain text fallback.
"""

import argparse
import base64
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode, urlparse, parse_qs, urljoin

import jinja2
import premailer
from dotenv import load_dotenv
from typing import Dict, List, Optional

load_dotenv()

GMAIL_CLIP_LIMIT_BYTES = 102 * 1024  # 102KB
TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")


def load_image_b64(path: str) -> Optional[str]:
    if not path or not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")


def add_utm(url: str, utm_source: str, utm_medium: str, utm_campaign: str) -> str:
    """Append UTM parameters to an outbound URL."""
    if not url or url.startswith("#") or url.startswith("mailto:"):
        return url
    parsed = urlparse(url)
    # Don't double-add UTM params
    if "utm_source" in url:
        return url
    params = {
        "utm_source": utm_source,
        "utm_medium": utm_medium,
        "utm_campaign": utm_campaign,
    }
    separator = "&" if parsed.query else "?"
    return url + separator + urlencode(params)


def inject_utm_into_html(html: str, utm_source: str, utm_medium: str, campaign_slug: str) -> str:
    """Find all href= attributes and append UTM params to external links."""
    def replace_href(match):
        quote = match.group(1)
        url = match.group(2)
        new_url = add_utm(url, utm_source, utm_medium, campaign_slug)
        return f'href={quote}{new_url}{quote}'

    return re.sub(r'href=(["\'])([^"\'#][^"\']*)\1', replace_href, html)


def make_slug(text: str) -> str:
    slug = re.sub(r"[^\w\s-]", "", text.lower())
    slug = re.sub(r"[\s_-]+", "-", slug)
    return slug.strip("-")[:50]


def html_to_plain_text(content: dict) -> str:
    """Generate a plain text version from the structured newsletter JSON."""
    lines = []
    lines.append(content.get("subject_line", "Newsletter").upper())
    lines.append("=" * 60)
    lines.append("")

    lines.append(content.get("hero_headline", ""))
    lines.append(content.get("hero_subhead", ""))
    lines.append("")
    lines.append(content.get("intro_paragraph", ""))
    lines.append("")

    for i, section in enumerate(content.get("sections", []), 1):
        lines.append(f"{'─' * 60}")
        lines.append(f"{i:02d}. {section.get('section_title', '')}")
        lines.append("")
        lines.append(section.get("body", ""))
        lines.append("")
        lines.append(f"► {section.get('key_takeaway', '')}")
        lines.append(f"   Source: {section.get('source_name', '')} — {section.get('source_url', '')}")
        lines.append("")

    lines.append("─" * 60)
    lines.append(content.get("closing_paragraph", ""))
    lines.append("")

    if content.get("cta_url"):
        lines.append(f"{content.get('cta_text', 'Read more')}: {content.get('cta_url', '')}")
        lines.append("")

    lines.append("─" * 60)
    lines.append("You're receiving this newsletter because you subscribed.")
    lines.append("To unsubscribe, reply with 'unsubscribe' in the subject.")
    return "\n".join(lines)


def render_html(content: dict, hero_image_b64: Optional[str], chart_image_b64: Optional[str],
                issue_date: str) -> str:
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(TEMPLATES_DIR),
        autoescape=jinja2.select_autoescape(["html"]),
    )
    template = env.get_template("newsletter.html.j2")

    return template.render(
        subject_line=content.get("subject_line", ""),
        preheader=content.get("preheader", ""),
        hero_headline=content.get("hero_headline", ""),
        hero_subhead=content.get("hero_subhead", ""),
        intro_paragraph=content.get("intro_paragraph", ""),
        sections=content.get("sections", []),
        data_point_title=content.get("data_point", {}).get("title", ""),
        closing_paragraph=content.get("closing_paragraph", ""),
        cta_text=content.get("cta_text", "Read more"),
        cta_url=content.get("cta_url", ""),
        hero_image_b64=hero_image_b64,
        chart_image_b64=chart_image_b64,
        issue_date=issue_date,
    )


def inline_css(html: str) -> str:
    """Run premailer to inline CSS for Gmail compatibility."""
    return premailer.transform(
        html,
        remove_classes=False,
        strip_important=False,
        base_url=None,
    )


def check_and_reduce_size(html: str, content: dict, images_dir: str, issue_date: str,
                           utm_source: str, utm_medium: str, campaign_slug: str) -> str:
    """If HTML exceeds Gmail's 102KB limit, progressively strip images."""
    size = len(html.encode("utf-8"))
    if size <= GMAIL_CLIP_LIMIT_BYTES:
        return html

    print(f"  HTML size {size // 1024}KB exceeds 102KB limit. Stripping hero image...")
    html_no_hero = render_html(content, None, load_image_b64(os.path.join(images_dir, "infographic_bar.png")), issue_date)
    html_no_hero = inline_css(html_no_hero)
    html_no_hero = inject_utm_into_html(html_no_hero, utm_source, utm_medium, campaign_slug)

    size = len(html_no_hero.encode("utf-8"))
    if size <= GMAIL_CLIP_LIMIT_BYTES:
        print(f"  OK after removing hero image ({size // 1024}KB).")
        return html_no_hero

    print(f"  Still {size // 1024}KB. Stripping chart image too...")
    html_no_images = render_html(content, None, None, issue_date)
    html_no_images = inline_css(html_no_images)
    html_no_images = inject_utm_into_html(html_no_images, utm_source, utm_medium, campaign_slug)

    size = len(html_no_images.encode("utf-8"))
    print(f"  Final size without images: {size // 1024}KB.")
    return html_no_images


def main():
    parser = argparse.ArgumentParser(description="Render newsletter HTML from structured content JSON.")
    parser.add_argument("--input", default=".tmp/newsletter_content.json", help="Path to newsletter_content.json")
    parser.add_argument("--images-dir", default=".tmp", help="Directory containing infographic PNGs")
    parser.add_argument("--output-dir", default=".tmp", help="Output directory")
    parser.add_argument("--utm-source", default="newsletter", help="UTM source tag")
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"ERROR: Input file not found: {args.input}", file=sys.stderr)
        sys.exit(1)

    with open(args.input) as f:
        content = json.load(f)

    topic = content.get("_meta", {}).get("topic", content.get("hero_headline", "newsletter"))
    campaign_slug = make_slug(topic)
    issue_date = datetime.utcnow().strftime("%B %d, %Y")
    date_prefix = datetime.utcnow().strftime("%Y-%m-%d")
    utm_medium = "email"

    # Load images
    hero_path = os.path.join(args.images_dir, "infographic_hero.png")
    chart_path = os.path.join(args.images_dir, "infographic_bar.png")
    hero_image_b64 = load_image_b64(hero_path)
    chart_image_b64 = load_image_b64(chart_path)

    if hero_image_b64:
        print(f"Hero image loaded ({os.path.getsize(hero_path) // 1024}KB)")
    if chart_image_b64:
        print(f"Chart image loaded ({os.path.getsize(chart_path) // 1024}KB)")

    # Render and inline CSS
    print("Rendering HTML template...")
    html = render_html(content, hero_image_b64, chart_image_b64, issue_date)

    print("Inlining CSS (premailer)...")
    html = inline_css(html)

    # Inject UTM tracking
    print("Injecting UTM parameters...")
    html = inject_utm_into_html(html, args.utm_source, utm_medium, campaign_slug)

    # Size check and reduction
    print("Checking file size...")
    html = check_and_reduce_size(html, content, args.images_dir, issue_date,
                                  args.utm_source, utm_medium, campaign_slug)

    final_size = len(html.encode("utf-8"))
    print(f"Final HTML size: {final_size // 1024}KB ({final_size:,} bytes)")

    # Write outputs
    os.makedirs(args.output_dir, exist_ok=True)
    base_name = f"newsletter_{date_prefix}_{campaign_slug}"

    html_path = os.path.join(args.output_dir, f"{base_name}.html")
    txt_path = os.path.join(args.output_dir, f"{base_name}.txt")
    meta_path = os.path.join(args.output_dir, f"{base_name}_meta.json")

    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)

    plain_text = html_to_plain_text(content)
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(plain_text)

    meta = {
        "subject_line": content.get("subject_line", ""),
        "preheader": content.get("preheader", ""),
        "topic": topic,
        "campaign_slug": campaign_slug,
        "issue_date": issue_date,
        "html_size_bytes": final_size,
        "html_size_kb": round(final_size / 1024, 1),
        "under_gmail_limit": final_size <= GMAIL_CLIP_LIMIT_BYTES,
        "section_count": len(content.get("sections", [])),
        "has_hero_image": hero_image_b64 is not None and final_size <= GMAIL_CLIP_LIMIT_BYTES,
        "has_chart": chart_image_b64 is not None,
        "generated_at": datetime.utcnow().isoformat(),
        "output_files": {
            "html": html_path,
            "txt": txt_path,
            "meta": meta_path,
        }
    }

    with open(meta_path, "w") as f:
        json.dump(meta, f, indent=2)

    print(f"\nDone!")
    print(f"  HTML  → {html_path}")
    print(f"  Text  → {txt_path}")
    print(f"  Meta  → {meta_path}")
    print(f"  Gmail clip limit: {'OK' if meta['under_gmail_limit'] else 'EXCEEDED — check output'}")


if __name__ == "__main__":
    main()
