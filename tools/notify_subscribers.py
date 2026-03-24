"""
notify_subscribers.py — Step 7 of the newsletter pipeline.

Texts the newsletter link to all contacts in tools/contacts.json via Twilio.
"""

import argparse
import json
import os
import sys

from dotenv import load_dotenv
from twilio.rest import Client

load_dotenv()

TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER")

CONTACTS_FILE = os.path.join(os.path.dirname(__file__), "contacts.json")


def load_contacts() -> list:
    if not os.path.exists(CONTACTS_FILE):
        print(f"ERROR: contacts file not found at {CONTACTS_FILE}", file=sys.stderr)
        sys.exit(1)
    with open(CONTACTS_FILE) as f:
        return json.load(f)


def main():
    parser = argparse.ArgumentParser(description="Text newsletter link to contacts via Twilio.")
    parser.add_argument("--url", default="", help="Newsletter URL to share (auto-reads from publish_meta.json if not set)")
    parser.add_argument("--subject", default="", help="Newsletter subject line for the message")
    parser.add_argument("--publish-meta", default=".tmp/publish_meta.json", help="Path to publish_meta.json")
    args = parser.parse_args()

    for key, name in [
        (TWILIO_ACCOUNT_SID, "TWILIO_ACCOUNT_SID"),
        (TWILIO_AUTH_TOKEN, "TWILIO_AUTH_TOKEN"),
        (TWILIO_FROM_NUMBER, "TWILIO_FROM_NUMBER"),
    ]:
        if not key:
            print(f"ERROR: {name} not set in .env", file=sys.stderr)
            sys.exit(1)

    # Get URL
    url = args.url
    subject = args.subject
    if not url and os.path.exists(args.publish_meta):
        with open(args.publish_meta) as f:
            meta = json.load(f)
            url = meta.get("url", "")

    if not url:
        print("ERROR: No URL provided. Pass --url or run publish_newsletter.py first.", file=sys.stderr)
        sys.exit(1)

    # Get subject from newsletter content if not provided
    if not subject:
        content_path = ".tmp/newsletter_content.json"
        if os.path.exists(content_path):
            with open(content_path) as f:
                content = json.load(f)
                subject = content.get("subject_line", "New newsletter")

    contacts = load_contacts()
    client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)

    message_body = f"Hey! Check out this newsletter: \"{subject}\"\n\n{url}"

    print(f"Sending to {len(contacts)} contact(s)...")
    print(f"Message: {message_body}\n")

    success = 0
    for contact in contacts:
        name = contact.get("name", "")
        phone = contact.get("phone", "")
        if not phone:
            print(f"  Skipped {name} — no phone number")
            continue
        try:
            msg = client.messages.create(
                body=message_body,
                from_=TWILIO_FROM_NUMBER,
                to=phone,
            )
            print(f"  Sent to {name} ({phone}) — SID: {msg.sid}")
            success += 1
        except Exception as e:
            print(f"  Failed to send to {name} ({phone}): {e}", file=sys.stderr)

    print(f"\nDone. {success}/{len(contacts)} messages sent.")


if __name__ == "__main__":
    main()
