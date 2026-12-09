#!/usr/bin/env python3
"""Local Dashboard GUI server backed by Google Sheets CSV export and Microsoft 365 SMTP."""

import argparse
import csv
import io
import json
import os
import smtplib
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from send_outreach import (
    ALREADY_CONTACTED_STATUSES,
    build_message,
    find_blocked_copy,
    load_env,
    normalize,
)

DEFAULT_SHEET_ID = "1qtm3df3cuoiliio15QTT60eF9CTN_RqGS5Ue0_UUZCg"
DEFAULT_SHEET_GID = "121702264"
SENT_LOG_PATH = Path(".sent_log.json")
HTML_PATH = Path(__file__).with_name("dashboard.html")
VIDEO_PATH = Path(__file__).with_name("Play Store Guide.mp4")
TERMINAL_IMG_PATH = Path(__file__).with_name("assets") / "terminal-hunt-preview.svg"


def get_sheet_urls() -> tuple[str, str]:
    sheet_id = os.environ.get("GOOGLE_SHEET_ID", DEFAULT_SHEET_ID).strip() or DEFAULT_SHEET_ID
    sheet_gid = os.environ.get("GOOGLE_SHEET_GID", DEFAULT_SHEET_GID).strip() or DEFAULT_SHEET_GID
    csv_url = os.environ.get(
        "GOOGLE_SHEET_CSV_URL",
        f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={sheet_gid}",
    ).strip()
    edit_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit?gid={sheet_gid}#gid={sheet_gid}"
    return csv_url, edit_url


def load_sent_log() -> dict[str, dict[str, str]]:
    if not SENT_LOG_PATH.exists():
        return {}
    try:
        return json.loads(SENT_LOG_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def save_sent_log(data: dict[str, dict[str, str]]) -> None:
    SENT_LOG_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def sync_local_csv_row(
    play_store_url: str,
    email: str,
    status: str,
    subject: str,
    body: str,
    sent_by: str,
    sent_at: str,
) -> None:
    """Update matching row in local TRACKER_CSV when an email is sent/resent/followed up."""
    local_csv = Path(os.environ.get("TRACKER_CSV", "leads-tracker.csv"))
    if not local_csv.exists():
        return
    with local_csv.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        rows = list(reader)

    target_url = normalize(play_store_url)
    target_email = normalize(email)
    updated = False
    for row in rows:
        if (target_url and normalize(row.get("Play_Store_URL")) == target_url) or (
            target_email and normalize(row.get("Contact_Email")) == target_email
        ):
            row["Status"] = status
            row["Email_Subject"] = subject
            row["Email_Body"] = body
            if "Sent_By" in fieldnames:
                row["Sent_By"] = sent_by
            if "Sent_At" in fieldnames:
                row["Sent_At"] = sent_at
            updated = True

    if updated and fieldnames:
        with local_csv.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)


def fetch_sheet_rows() -> tuple[list[dict[str, str]], list[str], str]:
    csv_url, _ = get_sheet_urls()
    sep = "&" if "?" in csv_url else "?"
    req = urllib.request.Request(
        f"{csv_url}{sep}_ts={int(datetime.now(timezone.utc).timestamp())}",
        headers={"User-Agent": "LegacyAppLeadHunter/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            text = resp.read().decode("utf-8-sig", errors="replace")
        source = "google_sheet"
    except urllib.error.URLError:
        local_csv = Path(os.environ.get("TRACKER_CSV", "leads-tracker.csv"))
        if not local_csv.exists():
            return [], [], "unavailable"
        text = local_csv.read_text(encoding="utf-8-sig")
        source = "local_fallback"

    if not text.strip():
        return [], [], source

    reader = csv.DictReader(io.StringIO(text))
    columns = [(c or "").strip() for c in (reader.fieldnames or []) if c is not None and c.strip()]
    rows = []
    for idx, row in enumerate(reader):
        cleaned = {(k or "").strip(): (v or "").strip() for k, v in row.items() if k is not None}
        if not any(cleaned.values()):
            continue
        cleaned["_row_number"] = str(idx + 2)
        rows.append(cleaned)
    return rows, columns, source


def load_local_csv_index() -> dict[str, dict[str, str]]:
    """Index local TRACKER_CSV rows by Play_Store_URL and Contact_Email."""
    local_csv = Path(os.environ.get("TRACKER_CSV", "leads-tracker.csv"))
    index: dict[str, dict[str, str]] = {}
    if not local_csv.exists():
        return index
    with local_csv.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            u = normalize(row.get("Play_Store_URL"))
            e = normalize(row.get("Contact_Email"))
            if u:
                index[f"url:{u}"] = row
            if e and e != "not found":
                index[f"email:{e}"] = row
    return index


def enrich_rows(rows: list[dict[str, str]]) -> dict:
    sent_log = load_sent_log()
    local_index = load_local_csv_index()
    url_counts: dict[str, int] = {}
    email_counts: dict[str, int] = {}

    for row in rows:
        u = normalize(row.get("Play_Store_URL"))
        e = normalize(row.get("Contact_Email"))
        if u:
            url_counts[u] = url_counts.get(u, 0) + 1
        if e and e != "not found":
            email_counts[e] = email_counts.get(e, 0) + 1

    contacted_urls: set[str] = set()
    contacted_emails: set[str] = set()
    for row in rows:
        u = normalize(row.get("Play_Store_URL"))
        e = normalize(row.get("Contact_Email"))
        local_match = local_index.get(f"url:{u}") or local_index.get(f"email:{e}")
        if local_match:
            for field in ("UI_AI_Pitch_Angle", "Email_Subject", "Email_Body"):
                if not (row.get(field) or "").strip() and (local_match.get(field) or "").strip():
                    row[field] = local_match[field].strip()
        key = f"{u}|{e}"
        if key in sent_log:
            row["Status"] = sent_log[key].get("status", "Sent")
            row["Sent_By"] = sent_log[key].get("sent_by", row.get("Sent_By", ""))
            row["Sent_At"] = sent_log[key].get("sent_at", row.get("Sent_At", ""))
        if normalize(row.get("Status")) in ALREADY_CONTACTED_STATUSES:
            if u:
                contacted_urls.add(u)
            if e:
                contacted_emails.add(e)

    counts = {
        "total": len(rows),
        "pending_review": 0,
        "approved": 0,
        "sent": 0,
        "replied": 0,
        "duplicates": 0,
    }

    for row in rows:
        u = normalize(row.get("Play_Store_URL"))
        e = normalize(row.get("Contact_Email"))
        is_dup = (u and url_counts.get(u, 0) > 1) or (e and email_counts.get(e, 0) > 1)
        row["_is_duplicate"] = is_dup
        if is_dup:
            counts["duplicates"] += 1

        st = normalize(row.get("Status"))
        if st in {"drafted", "mockup ready", ""}:
            counts["pending_review"] += 1
        elif st == "approved":
            counts["approved"] += 1
        elif st in {"sent", "followed up"}:
            counts["sent"] += 1
        elif st in {"replied", "handed to bd"}:
            counts["replied"] += 1

        row["_already_contacted"] = (u in contacted_urls or e in contacted_emails) and st == "approved"

    _, edit_url = get_sheet_urls()
    smtp_ready = bool(os.environ.get("SMTP_USER") and os.environ.get("SMTP_PASS"))
    webhook_ready = bool(os.environ.get("GOOGLE_SHEET_WEBHOOK_URL", "").strip())
    return {
        "leads": rows,
        "counts": counts,
        "sheet_edit_url": edit_url,
        "smtp_configured": smtp_ready,
        "webhook_configured": webhook_ready,
        "from_email": os.environ.get("FROM_EMAIL", os.environ.get("SMTP_USER", "")),
    }


def post_webhook(payload: dict) -> tuple[bool, dict]:
    webhook_url = os.environ.get("GOOGLE_SHEET_WEBHOOK_URL", "").strip()
    if not webhook_url:
        return False, {"error": "GOOGLE_SHEET_WEBHOOK_URL is not configured in .env"}
    payload.setdefault("gid", os.environ.get("GOOGLE_SHEET_GID", DEFAULT_SHEET_GID))
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
            return bool(body.get("ok", True)), body
    except (urllib.error.URLError, json.JSONDecodeError) as exc:
        return False, {"error": str(exc)}


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def send_json(self, status: int, body: dict) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/":
            html = HTML_PATH.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        if path == "/media/play-store-guide.mp4" and VIDEO_PATH.exists():
            data = VIDEO_PATH.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            self.wfile.write(data)
            return

        if path == "/assets/terminal-hunt-preview.svg" and TERMINAL_IMG_PATH.exists():
            data = TERMINAL_IMG_PATH.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if path == "/api/leads":
            rows, columns, source = fetch_sheet_rows()
            payload = enrich_rows(rows)
            payload["columns"] = columns
            payload["source"] = source
            self.send_json(HTTPStatus.OK, payload)
            return

        self.send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        if path not in {"/api/send", "/api/approve", "/api/update-email", "/api/sync-csv"}:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return

        length = int(self.headers.get("Content-Length", "0"))
        try:
            req_data = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        except json.JSONDecodeError:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON"})
            return

        if path == "/api/sync-csv":
            csv_path = Path(os.environ.get("TRACKER_CSV", "leads-tracker.csv"))
            if not csv_path.exists():
                self.send_json(HTTPStatus.NOT_FOUND, {"error": f"{csv_path} not found"})
                return
            with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
                local_rows = list(csv.DictReader(f))
            if not local_rows:
                self.send_json(HTTPStatus.BAD_REQUEST, {"error": "No rows in local CSV to sync"})
                return
            ok, result = post_webhook({"action": "append_leads", "rows": local_rows})
            if ok:
                sheet_rows, _, _ = fetch_sheet_rows()
                local_index = load_local_csv_index()
                for srow in sheet_rows:
                    if normalize(srow.get("Status")) not in {"drafted", "mockup ready", ""}:
                        continue
                    u = normalize(srow.get("Play_Store_URL"))
                    e = normalize(srow.get("Contact_Email"))
                    lrow = local_index.get(f"url:{u}") or local_index.get(f"email:{e}")
                    if not lrow:
                        continue
                    lsub = (lrow.get("Email_Subject") or "").strip()
                    lbody = (lrow.get("Email_Body") or "").strip()
                    if lsub and lbody and (lsub != (srow.get("Email_Subject") or "").strip() or lbody != (srow.get("Email_Body") or "").strip()):
                        post_webhook({
                            "action": "update_status",
                            "row_number": srow.get("_row_number", ""),
                            "email_subject": lsub,
                            "email_body": lbody,
                        })
            self.send_json(HTTPStatus.OK if ok else HTTPStatus.BAD_GATEWAY, result)
            return

        if path == "/api/update-email":
            row_number = str(req_data.get("row_number", "")).strip()
            ok, result = post_webhook({
                "action": "update_status",
                "row_number": row_number,
                "email_subject": str(req_data.get("email_subject", "")).strip(),
                "email_body": str(req_data.get("email_body", "")).strip(),
            })
            self.send_json(HTTPStatus.OK if ok else HTTPStatus.BAD_GATEWAY, result)
            return

        if path == "/api/approve":
            row_number = str(req_data.get("row_number", "")).strip()
            reviewer = os.environ.get("FROM_NAME", "Arun").split("|")[0].strip()
            ok, result = post_webhook({
                "action": "update_status",
                "row_number": row_number,
                "status": "Approved",
                "reviewed_by": reviewer,
            })
            self.send_json(HTTPStatus.OK if ok else HTTPStatus.BAD_GATEWAY, result)
            return

        mode = str(req_data.get("mode", "send")).strip().lower()
        if mode not in {"send", "resend", "followup"}:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid send mode: {mode}"})
            return

        row_number = str(req_data.get("row_number", "")).strip()
        rows, _, _ = fetch_sheet_rows()
        enriched = enrich_rows(rows)
        target = next((r for r in enriched["leads"] if r.get("_row_number") == row_number), None)

        if not target:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Lead row not found in sheet"})
            return
        current_status = normalize(target.get("Status"))
        if mode == "send":
            if current_status in {"sent", "followed up", "replied", "handed to bd"}:
                self.send_json(HTTPStatus.CONFLICT, {"error": "Already sent. Use Resend Email or Send Follow-Up."})
                return
            if target.get("_already_contacted"):
                self.send_json(HTTPStatus.CONFLICT, {"error": "Duplicate protection: this app or email was already contacted."})
                return
        elif current_status not in {"sent", "followed up"} and not target.get("Sent_At"):
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Send the initial email before resending or following up."})
            return

        email = target.get("Contact_Email", "").strip()
        subject = (req_data.get("email_subject") or target.get("Email_Subject") or "").strip()
        body = (req_data.get("email_body") or target.get("Email_Body") or "").strip()
        if not email or normalize(email) == "not found" or not subject or not body:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing Contact_Email, Email_Subject, or Email_Body."})
            return
        if blocked := find_blocked_copy(subject, body):
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": f"Blocked copy ({', '.join(blocked)}). Remove em-dashes and vanity stats before sending."})
            return
        target["Email_Subject"] = subject
        target["Email_Body"] = body

        smtp_host = os.environ.get("SMTP_HOST", "smtp.office365.com")
        smtp_port = int(os.environ.get("SMTP_PORT", "587"))
        smtp_user = os.environ.get("SMTP_USER", "")
        smtp_pass = os.environ.get("SMTP_PASS", "")
        from_name = os.environ.get("FROM_NAME", "")
        from_email = os.environ.get("FROM_EMAIL", smtp_user)
        reply_to = os.environ.get("REPLY_TO", from_email)

        if not smtp_user or not smtp_pass:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "SMTP_USER and SMTP_PASS are not configured in .env."})
            return

        try:
            msg = build_message(target, from_name, from_email, reply_to)
            with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
                server.starttls()
                server.login(smtp_user, smtp_pass)
                server.send_message(msg)
        except Exception as exc:
            self.send_json(HTTPStatus.BAD_GATEWAY, {"error": f"SMTP send failed: {exc}"})
            return

        new_status = "Followed Up" if mode == "followup" else "Sent"
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        sent_log = load_sent_log()
        key = f"{normalize(target.get('Play_Store_URL'))}|{normalize(email)}"
        sent_log[key] = {"status": new_status, "sent_by": from_email, "sent_at": now_iso}
        save_sent_log(sent_log)
        sync_local_csv_row(target.get("Play_Store_URL", ""), email, new_status, subject, body, from_email, now_iso)
        post_webhook({
            "action": "update_status",
            "row_number": row_number,
            "status": new_status,
            "email_subject": subject,
            "email_body": body,
            "sent_by": from_email,
            "sent_at": now_iso,
        })

        self.send_json(HTTPStatus.OK, {"ok": True, "status": new_status, "sent_to": email, "sent_at": now_iso})


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Legacy App Lead Hunter Dashboard GUI.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8787, help="Bind port (default: 8787)")
    args = parser.parse_args()

    load_env(Path(".env"))
    server = ThreadingHTTPServer((args.host, args.port), DashboardHandler)
    print(f"Lead Hunter Dashboard running at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down dashboard.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
