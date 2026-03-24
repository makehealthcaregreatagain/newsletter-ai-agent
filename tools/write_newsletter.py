"""
write_newsletter.py — Step 3 of the newsletter pipeline.

Sends scraped article content to Claude and gets back a structured JSON newsletter.
The JSON schema is the contract that all downstream tools (build_html, generate_infographic) depend on.
"""

import argparse
import json
import os
import sys
from datetime import datetime

import anthropic
from dotenv import load_dotenv
from typing import Dict, List, Optional

load_dotenv()

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
MODEL = "claude-sonnet-4-6"

SPAM_TRIGGER_WORDS = [
    "free", "guaranteed", "act now", "limited time", "urgent", "winner",
    "congratulations", "cash", "prize", "click here", "buy now", "order now",
    "risk free", "no obligation", "100%", "amazing", "incredible",
]

STYLE_DESCRIPTIONS = {
    "conversational": "Write like a smart friend who just did hours of research and is sharing the most interesting findings over coffee. Warm, direct, opinionated. Use 'you' and 'we'. Avoid corporate speak.",
    "analytical": "Write like a senior analyst: precise, evidence-based, structured. Use specific numbers and examples. Avoid vague claims. Tone is professional but not stuffy.",
    "executive": "Write for time-pressed executives. Every sentence earns its place. Lead with the implication, not the background. No filler, no hedging.",
}

SYSTEM_PROMPT = """You are an expert newsletter writer. You write newsletters that people actually read — clear, opinionated, and useful.

Your output must be valid JSON matching the exact schema provided. Do not include markdown code fences, explanations, or anything outside the JSON object.

Rules for subject_line:
- 40-60 characters maximum
- No ALL CAPS words
- No excessive punctuation (!!!, ???)
- Avoid these spam trigger words: {spam_words}
- Make it specific and intriguing, not vague

Rules for preheader:
- 85-100 characters
- Complement the subject line — don't repeat it
- Give the reader a reason to open

Rules for section body:
- 150-250 words each
- One concrete idea per section
- End with a clear so-what

Rules for key_takeaway:
- One sentence, maximum 20 words
- Actionable or surprising — not just a summary

Rules for data_point:
- Only include if there are real, citable numbers in the source articles
- chart_type "none" if no meaningful data to visualize
- labels and values arrays must be the same length
- Maximum 6 data points in a chart"""

USER_PROMPT_TEMPLATE = """Topic: {topic}

Writing style: {style_description}

Source articles (use these as your primary research — do not invent facts):

{articles_text}

---

Return a single JSON object with this exact schema:

{{
  "subject_line": "string (40-60 chars, no spam words)",
  "preheader": "string (85-100 chars)",
  "hero_headline": "string (compelling, 8-12 words)",
  "hero_subhead": "string (expands on headline, 15-20 words)",
  "intro_paragraph": "string (2-3 sentences, hook the reader)",
  "sections": [
    {{
      "section_title": "string",
      "body": "string (150-250 words)",
      "key_takeaway": "string (one sentence, max 20 words)",
      "source_url": "string (URL of primary source for this section)",
      "source_name": "string (publication name)"
    }}
  ],
  "data_point": {{
    "chart_type": "bar or line or none",
    "title": "string (chart title, or empty if none)",
    "labels": ["array of strings, or empty"],
    "values": [0]
  }},
  "closing_paragraph": "string (2-3 sentences, forward-looking)",
  "cta_text": "string (button label, 3-6 words)",
  "cta_url": ""
}}

Include 3-5 sections. The data_point chart_type should be "none" if no real numbers exist in the sources."""


def format_articles_for_prompt(articles: List[Dict]) -> str:
    parts = []
    for i, article in enumerate(articles, 1):
        parts.append(f"--- Article {i} ---\nSource: {article['url']}\nTitle: {article.get('title', 'Untitled')}\n\n{article['text']}\n")
    return "\n".join(parts)


def extract_json(text: str) -> dict:
    """Extract JSON from Claude's response, handling potential wrapping."""
    text = text.strip()
    # Strip markdown code fences if present
    if text.startswith("```"):
        lines = text.split("\n")
        text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
    return json.loads(text)


def validate_schema(data: dict) -> list[str]:
    """Return list of validation errors (empty = valid)."""
    errors = []
    required_top = ["subject_line", "preheader", "hero_headline", "hero_subhead",
                    "intro_paragraph", "sections", "data_point", "closing_paragraph",
                    "cta_text", "cta_url"]
    for field in required_top:
        if field not in data:
            errors.append(f"Missing field: {field}")

    if "subject_line" in data:
        sl = data["subject_line"]
        if len(sl) < 20 or len(sl) > 70:
            errors.append(f"subject_line length {len(sl)} — expected 20-70 chars")

    if "sections" in data:
        if not isinstance(data["sections"], list) or len(data["sections"]) < 2:
            errors.append("sections must be a list with at least 2 items")
        else:
            for i, s in enumerate(data["sections"]):
                for sf in ["section_title", "body", "key_takeaway", "source_url", "source_name"]:
                    if sf not in s:
                        errors.append(f"sections[{i}] missing field: {sf}")

    if "data_point" in data:
        dp = data["data_point"]
        if "chart_type" not in dp:
            errors.append("data_point missing chart_type")
        if dp.get("chart_type") != "none":
            if len(dp.get("labels", [])) != len(dp.get("values", [])):
                errors.append("data_point labels and values arrays must be same length")

    return errors


def call_claude(client: anthropic.Anthropic, topic: str, articles: List[Dict], style: str) -> dict:
    style_desc = STYLE_DESCRIPTIONS.get(style, STYLE_DESCRIPTIONS["conversational"])
    articles_text = format_articles_for_prompt(articles)

    system = SYSTEM_PROMPT.format(spam_words=", ".join(SPAM_TRIGGER_WORDS))
    user = USER_PROMPT_TEMPLATE.format(
        topic=topic,
        style_description=style_desc,
        articles_text=articles_text,
    )

    response = client.messages.create(
        model=MODEL,
        max_tokens=4096,
        system=system,
        messages=[{"role": "user", "content": user}],
    )

    raw = response.content[0].text
    return extract_json(raw)


def main():
    parser = argparse.ArgumentParser(description="Write newsletter content using Claude.")
    parser.add_argument("--topic", required=True, help="Newsletter topic")
    parser.add_argument("--input", default=".tmp/scraped_articles.json", help="Path to scraped_articles.json")
    parser.add_argument("--style", default="conversational", choices=["conversational", "analytical", "executive"])
    parser.add_argument("--output", default=".tmp/newsletter_content.json", help="Output file path")
    args = parser.parse_args()

    if not ANTHROPIC_API_KEY:
        print("ERROR: ANTHROPIC_API_KEY not set in .env", file=sys.stderr)
        sys.exit(1)

    if not os.path.exists(args.input):
        print(f"ERROR: Input file not found: {args.input}", file=sys.stderr)
        sys.exit(1)

    with open(args.input) as f:
        scrape_data = json.load(f)

    articles = scrape_data.get("articles", [])
    if not articles:
        print("ERROR: No articles found in input file.", file=sys.stderr)
        sys.exit(1)

    print(f"Writing newsletter on '{args.topic}' using {len(articles)} articles (style: {args.style})...")

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    # Try once, retry once on parse/validation failure
    newsletter = None
    for attempt in range(1, 3):
        try:
            print(f"Calling Claude (attempt {attempt})...")
            newsletter = call_claude(client, args.topic, articles, args.style)

            errors = validate_schema(newsletter)
            if errors:
                print(f"Schema validation errors on attempt {attempt}:", file=sys.stderr)
                for e in errors:
                    print(f"  - {e}", file=sys.stderr)
                if attempt == 2:
                    print("ERROR: Claude returned invalid schema after 2 attempts.", file=sys.stderr)
                    sys.exit(1)
                newsletter = None
                continue

            break

        except (json.JSONDecodeError, KeyError) as e:
            print(f"Parse error on attempt {attempt}: {e}", file=sys.stderr)
            if attempt == 2:
                print("ERROR: Could not parse Claude's response as JSON.", file=sys.stderr)
                sys.exit(1)

    # Inject metadata
    newsletter["_meta"] = {
        "topic": args.topic,
        "style": args.style,
        "generated_at": datetime.utcnow().isoformat(),
        "model": MODEL,
        "article_count": len(articles),
    }

    with open(args.output, "w") as f:
        json.dump(newsletter, f, indent=2)

    print(f"\nNewsletter written successfully.")
    print(f"  Subject: {newsletter.get('subject_line', '')}")
    print(f"  Sections: {len(newsletter.get('sections', []))}")
    chart_type = newsletter.get("data_point", {}).get("chart_type", "none")
    print(f"  Chart: {chart_type}")
    print(f"  Output: {args.output}")


if __name__ == "__main__":
    main()
