#!/usr/bin/env python3
"""Terminal CLI to search Google Play for 2022-2024 apps and extract listing details."""

import argparse
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

TARGET_YEARS = ("2022", "2023", "2024")
SKIP_DOMAINS = ("google.com", "gstatic.com", "ggpht.com", "youtube.com", "developer.android.com")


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
    html = fetch_html(url)

    title_m = re.search(r"<h1[^>]*><span[^>]*>(.*?)</span></h1>", html) or re.search(
        r"<title>(.*?) - Apps on Google Play</title>", html
    )
    upd_m = re.search(r"Updated on</div><div[^>]*>([^<]+)</div>", html)
    if not upd_m:
        upd_m = re.search(r"Updated on.*?([A-Z][a-z]{2} \d{1,2}, \d{4})", html)

    emails = sorted(set(re.findall(r"mailto:([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})", html)))
    links = [
        link
        for link in dict.fromkeys(re.findall(r'href="(https?://[^"]+)"', html))
        if not any(d in link for d in SKIP_DOMAINS)
    ]
    privacy_url = next((l for l in links if "privacy" in l.lower()), "")
    website_url = next((l for l in links if l != privacy_url), "")

    return {
        "package_id": package_id,
        "title": title_m.group(1).strip() if title_m else package_id,
        "url": f"https://play.google.com/store/apps/details?id={package_id}",
        "updated_on": upd_m.group(1).strip() if upd_m else "Unknown",
        "emails": ", ".join(emails) if emails else "Not found",
        "website": website_url or "Not found",
        "privacy_policy": privacy_url or "Not found",
    }


def search_play(query: str, country: str, limit: int) -> list[str]:
    q = urllib.parse.quote_plus(query)
    url = f"https://play.google.com/store/search?q={q}&c=apps&hl=en&gl={country}"
    html = fetch_html(url)
    pkgs = list(dict.fromkeys(re.findall(r"/store/apps/details\?id=([a-zA-Z0-9._]+)", html)))
    return pkgs[:limit]


def print_app(info: dict[str, str], qualified: bool) -> None:
    tag = "QUALIFIED (2022-2024)" if qualified else "INFO"
    print(f"[{tag}] {info['title']}")
    print(f"  Play Store : {info['url']}")
    print(f"  Updated on : {info['updated_on']}")
    print(f"  Email(s)   : {info['emails']}")
    print(f"  Website    : {info['website']}")
    print(f"  Privacy    : {info['privacy_policy']}")
    print()


def main() -> int:
    parser = argparse.ArgumentParser(description="Find 2022-2024 Google Play apps from the terminal.")
    parser.add_argument("--id", help="Inspect a single Google Play URL or package ID (e.g. com.locate2u.android)")
    parser.add_argument("--search", help="Search Google Play (e.g. 'Pty Ltd logistics')")
    parser.add_argument("--country", default="au", help="2-letter country code for Play Store search (default: au)")
    parser.add_argument("--limit", type=int, default=20, help="Max search results to check (default: 20)")
    parser.add_argument("--all-years", action="store_true", help="Show all results, not just 2022-2024")
    args = parser.parse_args()

    if not args.id and not args.search:
        parser.print_help()
        return 1

    if args.id:
        pkg = extract_package_id(args.id)
        try:
            info = inspect_app(pkg)
            is_legacy = any(y in info["updated_on"] for y in TARGET_YEARS)
            print_app(info, is_legacy)
            return 0
        except urllib.error.URLError as exc:
            print(f"Error fetching {pkg}: {exc}", file=sys.stderr)
            return 1

    pkgs = search_play(args.search, args.country, args.limit)
    print(f"Scanning {len(pkgs)} Play Store app(s) for '{args.search}' (gl={args.country})...\n")
    shown = 0
    for pkg in pkgs:
        try:
            info = inspect_app(pkg)
        except urllib.error.URLError:
            continue
        is_legacy = any(y in info["updated_on"] for y in TARGET_YEARS)
        if args.all_years or is_legacy:
            print_app(info, is_legacy)
            shown += 1

    if shown == 0:
        print("No 2022-2024 apps matched in this batch. Try another keyword or pass --all-years.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
