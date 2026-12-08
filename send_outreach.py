#!/usr/bin/env python3
"""Review-gated Microsoft 365 SMTP outreach sender with CSV deduplication."""

import argparse
import csv
import os
import re
import smtplib
import sys
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

ALREADY_CONTACTED_STATUSES = {"sent", "followed up", "replied", "handed to bd"}
BLOCKED_PATTERNS = [
    (re.compile(r"[—–]"), "em/en dash"),
    (re.compile(r"\b30k\+", re.IGNORECASE), "30k+ users"),
    (re.compile(r"\b100\+", re.IGNORECASE), "100+ apps"),
]


def find_blocked_copy(subject: str, body: str) -> list[str]:
    """Return reasons if subject/body contains banned dashes or vanity stats."""
    text = f"{subject}\n{body}"
    return [label for pattern, label in BLOCKED_PATTERNS if pattern.search(text)]


def load_env(env_path: Path) -> None:
    """Load key=value pairs from a .env file into os.environ if not already set."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def normalize(value: str | None) -> str:
    return (value or "").strip().lower()


def collect_contacted_keys(rows: list[dict[str, str]]) -> tuple[set[str], set[str]]:
    """Return Play Store URLs and emails already contacted so we never double-pitch."""
    urls: set[str] = set()
    emails: set[str] = set()
    for row in rows:
        if normalize(row.get("Status")) in ALREADY_CONTACTED_STATUSES:
            if url := normalize(row.get("Play_Store_URL")):
                urls.add(url)
            if email := normalize(row.get("Contact_Email")):
                emails.add(email)
    return urls, emails


def build_message(row: dict[str, str], from_name: str, from_email: str, reply_to: str) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = row["Email_Subject"].strip()
    msg["From"] = f"{from_name} <{from_email}>" if from_name else from_email
    msg["To"] = row["Contact_Email"].strip()
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(row["Email_Body"].strip())
    return msg


def main() -> int:
    parser = argparse.ArgumentParser(description="Send Approved outreach emails via Microsoft 365 SMTP.")
    parser.add_argument("--csv", default=None, help="Path to leads-tracker.csv (defaults to TRACKER_CSV or leads-tracker.csv)")
    parser.add_argument("--send", action="store_true", help="Actually send emails. Without this flag, runs in dry-run preview mode.")
    parser.add_argument("--limit", type=int, default=20, help="Max emails to send in one run (default: 20)")
    args = parser.parse_args()

    load_env(Path(".env"))
    csv_path = Path(args.csv or os.environ.get("TRACKER_CSV", "leads-tracker.csv"))
    if not csv_path.exists():
        print(f"Error: CSV file not found: {csv_path}", file=sys.stderr)
        return 1

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        rows = list(reader)

    contacted_urls, contacted_emails = collect_contacted_keys(rows)
    from_name = os.environ.get("FROM_NAME", "")
    from_email = os.environ.get("FROM_EMAIL", os.environ.get("SMTP_USER", ""))
    reply_to = os.environ.get("REPLY_TO", from_email)

    candidates: list[tuple[int, dict[str, str]]] = []
    for idx, row in enumerate(rows):
        if normalize(row.get("Status")) != "approved":
            continue
        email = normalize(row.get("Contact_Email"))
        url = normalize(row.get("Play_Store_URL"))
        if not email or email == "not found":
            print(f"[SKIP] Row {idx + 2} ({row.get('App_Name')}): missing Contact_Email")
            continue
        if not row.get("Email_Subject", "").strip() or not row.get("Email_Body", "").strip():
            print(f"[SKIP] Row {idx + 2} ({row.get('App_Name')}): missing Email_Subject or Email_Body")
            continue
        if blocked := find_blocked_copy(row.get("Email_Subject", ""), row.get("Email_Body", "")):
            print(f"[BLOCKED] Row {idx + 2} ({row.get('App_Name')}): contains {', '.join(blocked)}")
            continue
        if email in contacted_emails or (url and url in contacted_urls):
            print(f"[DUPLICATE] Row {idx + 2} ({row.get('App_Name')} / {email}): already contacted, skipping.")
            continue
        candidates.append((idx, row))

    if not candidates:
        print("No eligible 'Approved' rows found to send.")
        return 0

    candidates = candidates[: args.limit]
    print(f"Found {len(candidates)} approved lead(s) ready {'to SEND' if args.send else 'for DRY-RUN preview'}:")

    if not args.send:
        for idx, row in candidates:
            print("-" * 60)
            print(f"Row {idx + 2} | {row.get('App_Name')} -> {row.get('Contact_Email')}")
            print(f"Subject: {row.get('Email_Subject')}")
            print(f"Body:\n{row.get('Email_Body')}")
        print("-" * 60)
        print("Dry-run complete. Re-run with --send to actually deliver these emails.")
        return 0

    smtp_host = os.environ.get("SMTP_HOST", "smtp.office365.com")
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
    smtp_user = os.environ.get("SMTP_USER", "")
    smtp_pass = os.environ.get("SMTP_PASS", "")
    if not smtp_user or not smtp_pass:
        print("Error: SMTP_USER and SMTP_PASS must be set in .env", file=sys.stderr)
        return 1

    sent_count = 0
    with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
        server.starttls()
        server.login(smtp_user, smtp_pass)
        for idx, row in candidates:
            msg = build_message(row, from_name, from_email, reply_to)
            server.send_message(msg)
            now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            rows[idx]["Status"] = "Sent"
            if "Sent_By" in fieldnames:
                rows[idx]["Sent_By"] = from_email
            if "Sent_At" in fieldnames:
                rows[idx]["Sent_At"] = now_iso
            contacted_emails.add(normalize(row.get("Contact_Email")))
            if url := normalize(row.get("Play_Store_URL")):
                contacted_urls.add(url)
            sent_count += 1
            print(f"[SENT] {row.get('App_Name')} -> {row.get('Contact_Email')} ({now_iso})")

    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Done. Sent {sent_count} email(s) and updated {csv_path}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
