"""
generate_infographic.py — Step 4 of the newsletter pipeline.

Produces two visual assets:
  Part A: A data chart (matplotlib) — pixel-accurate, no hallucination risk
  Part B: A hero image (DALL-E 3) — illustrative, with fallback to typography card
"""

import argparse
import io
import json
import os
import sys
from datetime import datetime

import matplotlib
matplotlib.use("Agg")  # Non-interactive backend — must be set before importing pyplot
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import requests
from dotenv import load_dotenv

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# Brand accent color — matches the indigo in the HTML template
ACCENT_COLOR = "#6366f1"
DARK_BG = "#0f172a"
LIGHT_TEXT = "#f8fafc"
MUTED_TEXT = "#94a3b8"

CHART_WIDTH_PX = 600
CHART_HEIGHT_PX = 340
CHART_DPI = 150
CHART_WIDTH_INCHES = CHART_WIDTH_PX / CHART_DPI
CHART_HEIGHT_INCHES = CHART_HEIGHT_PX / CHART_DPI

HERO_WIDTH_PX = 1792
HERO_HEIGHT_PX = 1024


def generate_bar_chart(data_point: dict, output_path: str) -> bool:
    """Render a horizontal bar chart from the newsletter data_point field."""
    labels = data_point.get("labels", [])
    values = data_point.get("values", [])
    title = data_point.get("title", "")

    if not labels or not values or len(labels) != len(values):
        print("  Skipping chart: no valid data in data_point.", file=sys.stderr)
        return False

    # Truncate to 6 items for readability
    labels = labels[:6]
    values = values[:6]

    fig, ax = plt.subplots(figsize=(CHART_WIDTH_INCHES, CHART_HEIGHT_INCHES))
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    # Horizontal bar chart
    bars = ax.barh(range(len(labels)), values, color=ACCENT_COLOR, height=0.55, zorder=3)

    # Value labels at end of each bar
    max_val = max(values) if values else 1
    for i, (bar, val) in enumerate(zip(bars, values)):
        ax.text(
            val + max_val * 0.01,
            bar.get_y() + bar.get_height() / 2,
            f"{val:g}",
            va="center",
            ha="left",
            fontsize=9,
            color="#334155",
            fontweight="600",
        )

    ax.set_yticks(range(len(labels)))
    ax.set_yticklabels(labels, fontsize=10, color="#334155")
    ax.invert_yaxis()  # Highest value at top

    # Remove all spines and gridlines for clean look
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.xaxis.set_visible(False)
    ax.yaxis.set_tick_params(length=0)

    # Add subtle horizontal grid lines for readability
    ax.set_axisbelow(True)
    ax.xaxis.grid(False)
    ax.yaxis.grid(False)

    if title:
        ax.set_title(title, fontsize=12, fontweight="700", color="#0f172a",
                     pad=16, loc="left")

    plt.tight_layout(pad=1.2)
    plt.savefig(output_path, dpi=CHART_DPI, bbox_inches="tight", facecolor="white")
    plt.close()
    print(f"  Chart saved to {output_path} ({os.path.getsize(output_path) // 1024}KB)")
    return True


def generate_typography_hero(headline: str, topic: str, output_path: str) -> None:
    """Fallback hero: a dark typography card with the headline."""
    fig, ax = plt.subplots(figsize=(HERO_WIDTH_PX / 150, HERO_HEIGHT_PX / 150))
    fig.patch.set_facecolor(DARK_BG)
    ax.set_facecolor(DARK_BG)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    # Accent line
    ax.add_patch(mpatches.Rectangle((0.06, 0.55), 0.04, 0.004, color=ACCENT_COLOR, transform=ax.transAxes))

    # Topic label
    ax.text(0.08, 0.62, topic.upper(), transform=ax.transAxes,
            fontsize=10, color=MUTED_TEXT, fontweight="600", letter_spacing=2,
            va="center", ha="left")

    # Headline — wrap manually at ~45 chars
    words = headline.split()
    lines = []
    current = []
    for word in words:
        if len(" ".join(current + [word])) > 45:
            lines.append(" ".join(current))
            current = [word]
        else:
            current.append(word)
    if current:
        lines.append(" ".join(current))

    y_start = 0.48 + (len(lines) - 1) * 0.07
    for i, line in enumerate(lines):
        ax.text(0.08, y_start - i * 0.14, line, transform=ax.transAxes,
                fontsize=24, color=LIGHT_TEXT, fontweight="700", va="center", ha="left")

    plt.savefig(output_path, dpi=150, bbox_inches="tight", facecolor=DARK_BG)
    plt.close()
    print(f"  Typography hero saved to {output_path} ({os.path.getsize(output_path) // 1024}KB)")


def generate_dalle_hero(headline: str, topic: str, output_path: str) -> bool:
    """Call DALL-E 3 to generate a hero image. Returns True on success."""
    if not OPENAI_API_KEY:
        print("  OPENAI_API_KEY not set — skipping DALL-E, using typography fallback.", file=sys.stderr)
        return False

    prompt = (
        f"A professional, editorial-style hero image for a newsletter about: {topic}. "
        f"The image should evoke: {headline}. "
        "Style: clean, modern, high-contrast. No text in the image. "
        "Wide format, suitable as an email header banner. "
        "Color palette: dark navy and indigo with accent highlights."
    )

    try:
        from openai import OpenAI
        client = OpenAI(api_key=OPENAI_API_KEY)

        print("  Calling DALL-E 3...")
        response = client.images.generate(
            model="dall-e-3",
            prompt=prompt,
            size="1792x1024",
            quality="standard",
            n=1,
        )

        image_url = response.data[0].url
        img_response = requests.get(image_url, timeout=30)
        img_response.raise_for_status()

        with open(output_path, "wb") as f:
            f.write(img_response.content)

        print(f"  DALL-E hero saved to {output_path} ({os.path.getsize(output_path) // 1024}KB)")
        return True

    except Exception as e:
        print(f"  DALL-E failed: {e}. Using typography fallback.", file=sys.stderr)
        return False


def main():
    parser = argparse.ArgumentParser(description="Generate infographics for the newsletter.")
    parser.add_argument("--input", default=".tmp/newsletter_content.json", help="Path to newsletter_content.json")
    parser.add_argument("--output-dir", default=".tmp", help="Output directory for PNG files")
    parser.add_argument("--skip-dalle", action="store_true", help="Skip DALL-E hero image (use typography fallback)")
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"ERROR: Input file not found: {args.input}", file=sys.stderr)
        sys.exit(1)

    with open(args.input) as f:
        content = json.load(f)

    os.makedirs(args.output_dir, exist_ok=True)

    topic = content.get("_meta", {}).get("topic", "newsletter")
    headline = content.get("hero_headline", topic)
    data_point = content.get("data_point", {})
    chart_type = data_point.get("chart_type", "none")

    # ── PART A: Data chart ──
    if chart_type != "none":
        print("Generating data chart...")
        chart_path = os.path.join(args.output_dir, "infographic_bar.png")
        success = generate_bar_chart(data_point, chart_path)
        if not success:
            print("  Chart generation skipped.")
    else:
        print("No chart data in this newsletter (chart_type = none). Skipping chart.")

    # ── PART B: Hero image ──
    hero_path = os.path.join(args.output_dir, "infographic_hero.png")

    if args.skip_dalle:
        print("--skip-dalle set. Generating typography hero card...")
        generate_typography_hero(headline, topic, hero_path)
    else:
        print("Generating DALL-E 3 hero image...")
        dalle_success = generate_dalle_hero(headline, topic, hero_path)
        if not dalle_success:
            print("Falling back to typography hero card...")
            generate_typography_hero(headline, topic, hero_path)

    print("\nInfographic generation complete.")


if __name__ == "__main__":
    main()
