#!/usr/bin/env python3
"""Terminal CLI to hunt 2022-2024 commercial Google Play apps by country or package ID."""

import argparse
import csv
import html
import os
import random
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from dashboard import post_webhook
from send_outreach import find_blocked_copy, load_env, normalize

TARGET_YEARS = ("2022", "2023", "2024")
SKIP_DOMAINS = ("google.com", "gstatic.com", "ggpht.com", "youtube.com", "developer.android.com")
CSV_HEADERS = [
    "Date",
    "Hunter",
    "Country",
    "App_Name",
    "Play_Store_URL",
    "Last_Updated",
    "Legal_Entity",
    "Website",
    "Privacy_Policy_URL",
    "Contact_Email",
    "Phone",
    "Decision_Maker",
    "UI_AI_Pitch_Angle",
    "Email_Subject",
    "Email_Body",
    "Mockup_Attached",
    "Reviewed_By",
    "Sent_By",
    "Sent_At",
    "Status",
]

COUNTRY_ENTITIES = {
    "au": ["Pty Ltd", "PTY LTD", "Pty. Ltd.", "Australia"],
    "us": ["LLC", "Inc.", "Inc", "Corp"],
    "gb": ["Ltd", "Limited", "UK Ltd", "PLC"],
    "ca": ["Inc.", "Ltd", "Canada Inc", "Corp"],
    "za": ["Pty Ltd", "PTY LTD", "(Pty) Ltd", "South Africa"],
    "nz": ["Ltd", "Limited", "NZ Ltd"],
    "sg": ["Pte Ltd", "PTE. LTD.", "Singapore"],
    "ie": ["Ltd", "Limited", "Ireland"],
}

COMMERCIAL_VERTICALS = [
    "booking",
    "delivery",
    "service",
    "portal",
    "trades",
    "dispatch",
    "field service",
    "logistics",
    "fleet",
    "plumbing",
    "electrical",
    "hvac",
    "cleaning",
    "property",
    "strata",
    "real estate",
    "inspection",
    "compliance",
    "safety",
    "clinic",
    "dental",
    "veterinary",
    "automotive",
    "workshop",
    "hospitality",
    "restaurant",
    "catering",
    "warehouse",
    "inventory",
    "transport",
    "courier",
    "construction",
    "maintenance",
    "membership",
    "fitness",
    "salon",
    "accounting",
    "security",
    "agritech",
]

MAX_QUERIES_PER_RUN = 25

VERTICAL_PITCHES: list[tuple[tuple[str, ...], str, str]] = [
    (
        ("delivery", "courier", "dispatch", "logistics", "freight", "transport"),
        "Modern driver & delivery UI + AI route exception summary and status updates",
        "Refreshing the mobile flow with cleaner status updates and quick AI-assisted delivery note summaries could save operators and drivers time on the road.",
    ),
    (
        ("warehouse", "inventory", "stock"),
        "Fast barcode-first mobile UI + AI low-stock alerts and smart item lookup",
        "Updating the app with a cleaner scan-first layout and simple AI-assisted stock lookup or reorder alerts could speed up daily floor checks.",
    ),
    (
        ("property", "strata", "real estate", "tenant", "landlord"),
        "Modern tenant & owner portal UI + AI maintenance ticket intake and summary",
        "Giving the app a cleaner mobile layout and quick AI-assisted maintenance intake (photo upload with an automatic issue summary) could cut down back-and-forth.",
    ),
    (
        ("maintenance", "field", "trade", "plumb", "electr", "hvac", "fleet", "workshop", "auto", "car"),
        "Clean field-ready mobile UI + AI job sheet summary and smart checklists",
        "Refreshing the job screen for one-handed use and adding quick AI-assisted job summaries or inspection checklists could make field updates much faster.",
    ),
    (
        ("safety", "compliance", "inspection", "audit"),
        "Streamlined mobile inspection UI + AI hazard summary and report drafting",
        "Modernizing the checklist flow with offline-ready screens and quick AI-assisted incident summaries could help teams log reports in half the time.",
    ),
    (
        ("booking", "appointment", "clinic", "dental", "vet", "salon", "fitness", "gym", "wellness"),
        "Modern mobile booking UI + AI smart scheduling reminders and quick rebooking",
        "Updating the booking flow with fewer taps to reschedule and simple AI-assisted reminder prompts could help lift repeat bookings on mobile.",
    ),
]
DEFAULT_PITCH = (
    "Modern mobile UI refresh + AI smart search and workflow assistant",
    "Refreshing the core mobile screens with cleaner navigation and simple AI-assisted search or quick action summaries could make daily tasks faster for your users.",
)


def fetch_html(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def extract_package_id(value: str) -> str:
    if "id=" in value:
        parsed = urllib.parse.urlparse(value)
        qs = urllib.parse.parse_qs(parsed.query)
        if "id" in qs and qs["id"]:
            return qs["id"][0]
    return value.strip()


def inspect_app(package_id: str) -> dict[str, str]:
    url = f"https://play.google.com/store/apps/details?id={package_id}&hl=en"
    page_html = fetch_html(url)

    title_m = re.search(r"<h1[^>]*><span[^>]*>(.*?)</span></h1>", page_html) or re.search(
        r"<title>(.*?) - Apps on Google Play</title>", page_html
    )
    dev_m = re.search(r"/store/apps/(?:dev\?id=|developer\?id=)[^>]+><span[^>]*>(.*?)</span>", page_html)
    upd_m = re.search(r"Updated on</div><div[^>]*>([^<]+)</div>", page_html)
    if not upd_m:
        upd_m = re.search(r"Updated on.*?([A-Z][a-z]{2} \d{1,2}, \d{4})", page_html)

    emails = sorted(set(re.findall(r"mailto:([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})", page_html)))
    links = [
        link
        for link in dict.fromkeys(re.findall(r'href="(https?://[^"]+)"', page_html))
        if not any(d in link for d in SKIP_DOMAINS)
    ]
    privacy_url = next((l for l in links if "privacy" in l.lower()), "")
    website_url = next((l for l in links if l != privacy_url), "")

    title = html.unescape(title_m.group(1).strip()) if title_m else package_id
    legal_entity = html.unescape(dev_m.group(1).strip()) if dev_m else "Not found"

    return {
        "package_id": package_id,
        "title": title,
        "legal_entity": legal_entity,
        "url": f"https://play.google.com/store/apps/details?id={package_id}",
        "updated_on": upd_m.group(1).strip() if upd_m else "Unknown",
        "emails": ", ".join(emails) if emails else "Not found",
        "website": website_url or "Not found",
        "privacy_policy": privacy_url or "Not found",
    }


def search_play(query: str, country: str, limit: int, rng: random.Random) -> list[str]:
    q = urllib.parse.quote_plus(query)
    url = f"https://play.google.com/store/search?q={q}&c=apps&hl=en&gl={country}"
    page_html = fetch_html(url)
    pkgs = list(dict.fromkeys(re.findall(r"/store/apps/details\?id=([a-zA-Z0-9._]+)", page_html)))
    rng.shuffle(pkgs)
    return pkgs[:limit]


def build_queries(country: str, rng: random.Random) -> list[str]:
    entities = COUNTRY_ENTITIES.get(country, ["Ltd", "Inc", "LLC"])
    pool = [f"{entity} {vertical}" for entity in entities for vertical in COMMERCIAL_VERTICALS]
    rng.shuffle(pool)
    return pool[:MAX_QUERIES_PER_RUN]


def load_tracked_leads(csv_path: Path) -> tuple[set[str], list[str]]:
    existing_urls: set[str] = set()
    fieldnames = list(CSV_HEADERS)
    if csv_path.exists():
        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames:
                fieldnames = list(reader.fieldnames)
            for row in reader:
                if u := normalize(row.get("Play_Store_URL")):
                    existing_urls.add(u)
    return existing_urls, fieldnames


def print_app(info: dict[str, str], qualified: bool) -> None:
    tag = "QUALIFIED (2022-2024)" if qualified else "INFO"
    _, subject, _ = generate_pitch(info)
    print(f"[{tag}] {info['title']}")
    print(f"  Play Store : {info['url']}")
    print(f"  Developer  : {info['legal_entity']}")
    print(f"  Updated on : {info['updated_on']}")
    print(f"  Email(s)   : {info['emails']}")
    print(f"  Website    : {info['website']}")
    print(f"  Privacy    : {info['privacy_policy']}")
    print(f"  Subject    : {subject}")
    print()


def format_month_year(raw_date: str) -> str:
    cleaned = (raw_date or "").strip()
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned, fmt).strftime("%B %Y")
        except ValueError:
            continue
    return cleaned or "2023"


def clean_team_name(legal_entity: str, app_title: str) -> str:
    raw = legal_entity if legal_entity and legal_entity != "Not found" else app_title
    cleaned = re.sub(
        r"\b(pty\.?\s*ltd\.?|limited|ltd\.?|llc|inc\.?|corp\.?|co\.?|gmbh)\b",
        "",
        raw,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"[()]+", "", cleaned).strip(" ,.-")
    return cleaned or app_title


def sanitize_email_text(text: str) -> str:
    return text.replace("—", "-").replace("–", "-")


def generate_pitch(info: dict[str, str]) -> tuple[str, str, str]:
    app_name = sanitize_email_text((info.get("title") or info.get("package_id") or "your app").strip())
    legal_entity = sanitize_email_text(info.get("legal_entity") or "Not found")
    team_name = clean_team_name(legal_entity, app_name)
    updated_label = format_month_year(info.get("updated_on", ""))
    website = (info.get("website") or "").strip()
    domain = urllib.parse.urlparse(website).netloc.removeprefix("www.") if website and website != "Not found" else ""

    haystack = f"{app_name} {legal_entity}".lower()
    pitch_angle, idea_line = DEFAULT_PITCH
    for keywords, angle, idea in VERTICAL_PITCHES:
        if any(kw in haystack for kw in keywords):
            pitch_angle, idea_line = angle, idea
            break

    site_note = f" at {domain}" if domain else ""
    subject = sanitize_email_text(f"Quick UI and AI idea for {app_name}")
    body = sanitize_email_text(
        f"Hi {team_name} team, hope your week is going well.\n\n"
        f"I was checking out your business{site_note} and also looked at {app_name} on Google Play, "
        f"where I noticed it has not been updated since {updated_label}.\n\n"
        f"{idea_line}\n\n"
        f"I lead the mobile team at Infinity Soft Systems. Would you like me to send over a free "
        f"1-screen before/after UI concept for {app_name}? No call or commitment needed.\n\n"
        f"Best,\n"
        f"Arun Kumar\n"
        f"Team Lead (Mobile App) | Infinity Soft Systems\n"
        f"aruninf.github.io"
    )
    return pitch_angle, subject, body


def build_csv_row(info: dict[str, str], country: str) -> dict[str, str]:
    emails = info["emails"]
    primary_email = emails.split(",")[0].strip() if emails and emails != "Not found" else "Not found"
    hunter = os.environ.get("FROM_NAME", "Arun").split("|")[0].strip() or "Arun"
    pitch_angle, email_subject, email_body = generate_pitch(info)
    return {
        "Date": datetime.now().strftime("%Y-%m-%d"),
        "Hunter": hunter,
        "Country": country.upper() if country else "",
        "App_Name": info["title"],
        "Play_Store_URL": info["url"],
        "Last_Updated": info["updated_on"],
        "Legal_Entity": info.get("legal_entity") or "Not found",
        "Website": info["website"],
        "Privacy_Policy_URL": info["privacy_policy"],
        "Contact_Email": primary_email,
        "Phone": "Not found",
        "Decision_Maker": "Not found",
        "UI_AI_Pitch_Angle": pitch_angle,
        "Email_Subject": email_subject,
        "Email_Body": email_body,
        "Mockup_Attached": "No",
        "Reviewed_By": "",
        "Sent_By": "",
        "Sent_At": "",
        "Status": "Drafted",
    }


def backfill_csv_emails(csv_path: Path) -> int:
    if not csv_path.exists():
        print(f"CSV file not found: {csv_path}", file=sys.stderr)
        return 1
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or CSV_HEADERS)
        rows = list(reader)

    updated = 0
    for row in rows:
        has_subject = bool((row.get("Email_Subject") or "").strip())
        has_body = bool((row.get("Email_Body") or "").strip())
        if has_subject and has_body:
            continue
        info = {
            "title": row.get("App_Name", ""),
            "legal_entity": row.get("Legal_Entity", "Not found"),
            "updated_on": row.get("Last_Updated", ""),
            "website": row.get("Website", "Not found"),
            "package_id": extract_package_id(row.get("Play_Store_URL", "")),
        }
        pitch_angle, subject, body = generate_pitch(info)
        if not (row.get("UI_AI_Pitch_Angle") or "").strip():
            row["UI_AI_Pitch_Angle"] = pitch_angle
        if not has_subject:
            row["Email_Subject"] = subject
        if not has_body:
            row["Email_Body"] = body
        updated += 1

    if updated:
        with csv_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                writer.writerow({k: row.get(k, "") for k in fieldnames})

    print(f"Backfilled email pitch/subject/body on {updated} row(s) in {csv_path}.")
    return 0


def save_and_sync_leads(found: list[tuple[dict[str, str], str]]) -> None:
    if not found:
        return

    csv_path = Path(os.environ.get("TRACKER_CSV", "leads-tracker.csv"))
    existing_urls, fieldnames = load_tracked_leads(csv_path)

    new_rows: list[dict[str, str]] = []
    skipped_local = 0
    for info, country in found:
        url_key = normalize(info.get("url"))
        if url_key and url_key in existing_urls:
            skipped_local += 1
            continue
        existing_urls.add(url_key)
        new_rows.append(build_csv_row(info, country))

    if new_rows:
        write_header = not csv_path.exists() or csv_path.stat().st_size == 0
        with csv_path.open("a", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            if write_header:
                writer.writeheader()
            for row in new_rows:
                writer.writerow({k: row.get(k, "") for k in fieldnames})

    print(f"Saved {len(new_rows)} new lead(s) to {csv_path} (skipped {skipped_local} already in CSV).")

    if new_rows and os.environ.get("GOOGLE_SHEET_WEBHOOK_URL", "").strip():
        ok, result = post_webhook({"action": "append_leads", "rows": new_rows})
        if ok:
            print(
                f"Synced to Google Sheet (+{result.get('appended', 0)}, "
                f"skipped {result.get('skipped_duplicates', 0)})."
            )
        else:
            print(f"Google Sheet auto-sync failed: {result.get('error', 'Unknown error')}", file=sys.stderr)


def main() -> int:
    load_env(Path(".env"))
    parser = argparse.ArgumentParser(description="Hunt 2022-2024 Google Play apps by country from the terminal.")
    parser.add_argument("--country", default="au", help="2-letter country code: au, us, gb, ca, za, nz, sg, ie (default: au)")
    parser.add_argument("--search", help="Optional custom keyword override (defaults to randomized country entity queries)")
    parser.add_argument("--id", help="Inspect a single Google Play URL or package ID")
    parser.add_argument("--limit", type=int, default=15, help="Max apps to inspect per query (default: 15)")
    parser.add_argument("--target", type=int, default=5, help="Stop after finding N qualified 2022-2024 apps (default: 5)")
    parser.add_argument("--all-years", action="store_true", help="Show all results, not just 2022-2024")
    parser.add_argument("--include-existing", action="store_true", help="Include apps already saved in leads-tracker.csv")
    parser.add_argument("--seed", type=int, help="Optional random seed for reproducible query order")
    parser.add_argument("--backfill-emails", action="store_true", help="Fill missing Email_Subject/Email_Body in leads-tracker.csv and exit")
    parser.add_argument("--no-save", action="store_true", help="Print only; do not append to leads-tracker.csv or sync to Google Sheet")
    args = parser.parse_args()

    if args.backfill_emails:
        csv_path = Path(os.environ.get("TRACKER_CSV", "leads-tracker.csv"))
        return backfill_csv_emails(csv_path)

    if args.id:
        pkg = extract_package_id(args.id)
        try:
            info = inspect_app(pkg)
            is_legacy = any(y in info["updated_on"] for y in TARGET_YEARS)
            print_app(info, is_legacy)
            if not args.no_save and (is_legacy or args.all_years):
                save_and_sync_leads([(info, "")])
            return 0
        except urllib.error.URLError as exc:
            print(f"Error fetching {pkg}: {exc}", file=sys.stderr)
            return 1

    rng = random.Random(args.seed)
    country = args.country.lower().strip()
    queries = [args.search] if args.search else build_queries(country, rng)
    seen_pkgs: set[str] = set()
    if not args.include_existing:
        csv_path = Path(os.environ.get("TRACKER_CSV", "leads-tracker.csv"))
        existing_urls, _ = load_tracked_leads(csv_path)
        for url in existing_urls:
            if pkg := extract_package_id(url):
                seen_pkgs.add(pkg)

    found: list[tuple[dict[str, str], str]] = []
    shown = 0

    print(f"Hunting 2022-2024 commercial apps in country={country.upper()} (target: {args.target})...\n")
    for q in queries:
        try:
            pkgs = search_play(q, country, args.limit, rng)
        except urllib.error.URLError:
            continue
        for pkg in pkgs:
            if pkg in seen_pkgs:
                continue
            seen_pkgs.add(pkg)
            try:
                info = inspect_app(pkg)
            except urllib.error.URLError:
                continue
            is_legacy = any(y in info["updated_on"] for y in TARGET_YEARS)
            if args.all_years or is_legacy:
                print_app(info, is_legacy)
                found.append((info, country))
                shown += 1
                if shown >= args.target and not args.all_years:
                    if not args.no_save:
                        save_and_sync_leads(found)
                    return 0

    if shown == 0:
        print("No new 2022-2024 apps matched in this batch. Try --limit 30 or another --country (au, us, gb, ca, za).")
    elif not args.no_save:
        save_and_sync_leads(found)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
