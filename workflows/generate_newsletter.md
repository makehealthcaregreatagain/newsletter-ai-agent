# Workflow: Generate Newsletter

## Objective

Given a topic, produce a complete, ready-to-send HTML newsletter with infographics. Output is an HTML file + plain text fallback, ready for any email platform.

---

## Inputs Required

Before starting, confirm these with the user if not provided:

| Input | Description | Default |
|---|---|---|
| `TOPIC` | The newsletter topic (be specific — "AI agents replacing SaaS" is better than "AI") | Required |
| `STYLE` | Writing tone | `conversational` |
| `CTA_URL` | The call-to-action button URL | Optional — leave blank if none |
| `UTM_SOURCE` | Where the newsletter will be sent | `newsletter` |
| `SKIP_DALLE` | Set to `true` to skip DALL-E and use a typography hero instead | `false` |

**Styles:**
- `conversational` — smart friend sharing research over coffee. Use for general audiences.
- `analytical` — evidence-based, specific numbers. Use for technical or professional audiences.
- `executive` — no filler, lead with implications. Use for C-suite or investor audiences.

---

## Pre-flight Checks

Before running any tools:

1. **Verify `.env` keys are set:**
   ```
   ANTHROPIC_API_KEY=...
   OPENAI_API_KEY=...   (only needed if SKIP_DALLE is false)
   SERPER_API_KEY=...
   ```

2. **Check Serper budget** — read `.tmp/search_log.jsonl` (if it exists) and count entries from the current month. Warn the user if approaching 2,400 queries.

3. **Check `.tmp/` exists** — create it if not: `mkdir -p .tmp`

---

## Tool Sequence

Run each step in order. Each step must succeed before proceeding.

### Step 1 — Search

```bash
python3 tools/search_topic.py --topic "<TOPIC>" --num-results 12
```

**Success:** `.tmp/search_results.json` exists with ≥5 results.

**If <5 results:** The topic may be too niche or misspelled. Ask the user to rephrase or broaden the topic. Do NOT proceed with fewer than 5 sources.

**Output:** `.tmp/search_results.json`

---

### Step 2 — Scrape

```bash
python3 tools/scrape_articles.py --input .tmp/search_results.json --max-articles 8
```

**Success:** `.tmp/scraped_articles.json` exists with ≥3 articles.

**If too many paywalled sources:** The tool will warn you. Retry Step 1 with the topic modified to include `site:medium.com OR site:substack.com` appended — e.g., `"AI agents replacing SaaS site:medium.com OR site:substack.com"`.

**Note on deduplication:** Articles that appeared in previous newsletter runs are automatically skipped. If this causes too few articles to be collected, consider adjusting the topic to find fresh angles.

**Output:** `.tmp/scraped_articles.json`

---

### Step 3 — Write

```bash
python3 tools/write_newsletter.py --topic "<TOPIC>" --input .tmp/scraped_articles.json --style <STYLE>
```

**Success:** `.tmp/newsletter_content.json` exists with all required fields (subject_line, preheader, hero_headline, sections, etc.).

**If Claude returns invalid JSON:** The tool automatically retries once. If it fails twice, check the error message — it usually indicates an unusually complex topic or a very long article set. Try reducing `--max-articles` to 5 and re-running Step 2 + Step 3.

**After this step:** Open `.tmp/newsletter_content.json` and review:
- `subject_line` — is it compelling and under 60 chars?
- `sections` — are there 3-5 sections?
- `data_point.chart_type` — is it "none" or does it have real data?

If the CTA URL needs to be filled in, edit `newsletter_content.json` directly:
```json
"cta_url": "https://yoursite.com/article"
```

**Output:** `.tmp/newsletter_content.json`

---

### Step 4 — Generate Infographics (conditional)

```bash
# With DALL-E hero image:
python3 tools/generate_infographic.py --input .tmp/newsletter_content.json

# Without DALL-E (saves ~$0.04, faster, useful for testing):
python3 tools/generate_infographic.py --input .tmp/newsletter_content.json --skip-dalle
```

**Skip this step entirely if:** You don't want any images in this newsletter. `build_html.py` handles missing image files gracefully.

**If DALL-E fails** (content policy block, rate limit, quota): The tool automatically falls back to a typography hero card. Check `.tmp/infographic_hero.png` to confirm it looks acceptable.

**Output:** `.tmp/infographic_hero.png`, `.tmp/infographic_bar.png` (only if `data_point.chart_type != "none"`)

---

### Step 5 — Build HTML

```bash
python3 tools/build_html.py --input .tmp/newsletter_content.json --utm-source <UTM_SOURCE>
```

**Success:** Three files created in `.tmp/`:
- `newsletter_YYYY-MM-DD_<slug>.html` — the deliverable
- `newsletter_YYYY-MM-DD_<slug>.txt` — plain text fallback
- `newsletter_YYYY-MM-DD_<slug>_meta.json` — metadata (subject, preheader, file size)

**Check `_meta.json` for:**
```json
"under_gmail_limit": true   ← must be true
"html_size_kb": 87.4        ← must be under 102
```

If `under_gmail_limit` is false, the tool already stripped images to reduce size. Check the HTML to confirm it still looks good.

**Output:** `.tmp/newsletter_<date>_<slug>.html` + `.txt` + `_meta.json`

---

## Verification

After completing all steps:

1. Open the `.html` file in a browser — check layout, images, section styling
2. Check the subject line and preheader in `_meta.json`
3. Confirm `html_size_kb < 102` in `_meta.json`
4. For thorough testing: paste the HTML into [Mail Tester](https://www.mail-tester.com) (checks spam score) or [Litmus](https://litmus.com) (checks rendering across clients)

---

## Outputs Summary

```
.tmp/
├── search_results.json              ← Step 1 output
├── search_log.jsonl                 ← Append-only Serper budget log
├── scraped_articles.json            ← Step 2 output
├── seen_articles.jsonl              ← Append-only deduplication hash log
├── newsletter_content.json          ← Step 3 output (edit cta_url here if needed)
├── infographic_hero.png             ← Step 4 output
├── infographic_bar.png              ← Step 4 output (only if chart data exists)
├── newsletter_YYYY-MM-DD_<slug>.html  ← DELIVERABLE
├── newsletter_YYYY-MM-DD_<slug>.txt   ← plain text fallback
└── newsletter_YYYY-MM-DD_<slug>_meta.json  ← subject line, preheader, size
```

---

## Known Constraints

| Constraint | Detail |
|---|---|
| Serper free tier | 2,500 queries/month. Each run uses 2. |
| DALL-E 3 cost | ~$0.04 per hero image (standard quality). Use `--skip-dalle` for test runs. |
| Claude Sonnet cost | ~$0.04 per newsletter (varies with article length). |
| Gmail 102KB clip | `build_html.py` handles this automatically via progressive image stripping. |
| trafilatura scraping | Cannot scrape paywalled content. Retry with open-access source domains if needed. |
| DALL-E content policy | Technical/abstract topics usually pass. Very specific real-person or controversial topics may be blocked. The typography fallback activates automatically. |

---

## Edge Cases

*(Populate this section after real runs — document what actually broke and how you fixed it.)*

---

## Sending the Newsletter

This workflow produces the HTML file. To actually send it:

1. **Mailchimp / Beehiiv / Substack:** Paste HTML into the custom HTML editor. Upload the plain text version too.
2. **SendGrid / Postmark / Resend (transactional):** Use the API — set `html_body` to the `.html` file contents and `text_body` to the `.txt` file contents. Always send both parts.
3. **Deliverability note:** Ensure your sending domain has SPF, DKIM, and DMARC DNS records configured. Without these, newsletters land in spam regardless of content quality. This is a one-time DNS setup, not part of this workflow.
