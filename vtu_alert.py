"""Telegram alerts for new listings on the VTU internship portal.

Runs once and exits; GitHub Actions starts it on a schedule.
Needs Python 3.9+ and no extra packages.
"""
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ---------------- SETTINGS: change these to suit you ----------------

# Internships you have to PAY for ("Paid" on this portal) come in their own
# message, separate from the free and stipend ones.
# None = show all of them, 10000 = only those up to Rs 10,000, 0 = no paid message.
MAX_FEE = 4000

# The title must contain one of these. Use [] to be alerted about every field.
KEYWORDS = [
    "software", "developer", "web development", "full stack", "fullstack",
    "backend", "back end", "frontend", "front end", "python", "java",
    "javascript", "react", "mern", "node", "app development", "flutter",
    "android", "devops", "dev ops", "cloud", "aws", "data science",
    "data analytics", "data analyst", "data engineer", "machine learning",
    "ml", "ai", "genai", "llm", "artificial intelligence", "cyber security",
    "cybersecurity", "programming", "sde", "computer vision", "html",
    "mlops", "llmops",
]

# Skip the listing if the title contains one of these.
EXCLUDE = ["incubation selects only", "civil", "mechanical", "bim", "autocad"]

# Leave as [] for any. Portal values: "Remote", "Hybrid", "Onsite".
WORK_MODES = ["Hybrid", "Onsite"]
# Leave as [] for any. Example: ["Bengaluru Urban", "Bangalore Rural"].
# Listings with no city (often remote ones) always pass.
CITIES = ["Bengaluru Urban"]

# --------------------------------------------------------------------

API = "https://vtuapi.internyet.in/api/v2/internships?page={}"
LISTING = "https://vtu.internyet.in/internships/{}"
STATE = Path(__file__).with_name("seen.json")
QUICK_PAGES = 8              # newest ~140 listings, checked on every run
FULL_SCAN_EVERY = 12 * 3600  # catches older listings that get published late
PAUSE = 0.5                  # seconds between requests, to go easy on the portal


def get_page(page):
    request = urllib.request.Request(
        API.format(page),
        headers={"User-Agent": "Mozilla/5.0 (personal internship alert)",
                 "Accept": "application/json"},
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                body = json.load(response)
            return body["data"], body["meta"]["pagination"]["last_page"]
        except (OSError, ValueError, KeyError, TypeError) as error:
            if attempt == 2:
                raise RuntimeError(f"Could not read portal page {page}: {error!r}")
            time.sleep(5 * (attempt + 1))


def fetch(full):
    listings, page, last = {}, 1, 1
    while page <= last:
        rows, last_page = get_page(page)
        last = last_page if full else min(QUICK_PAGES, last_page)
        for row in rows:
            listings[row["id"]] = row
        page += 1
        if page <= last:
            time.sleep(PAUSE)
    if not listings:
        raise RuntimeError("The portal returned no listings; its API may have changed.")
    return listings


def has_word(text, words):
    return any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text, re.I) for w in words)


def fee_of(row):
    """Fee in rupees. A 'Paid' listing that hides its fee counts as infinite."""
    try:
        fee = float(str(row.get("fee") or 0).replace(",", ""))
    except ValueError:
        fee = 0
    if fee <= 0 and str(row.get("type") or "").lower().startswith("paid"):
        return float("inf")
    return fee


def city_of(row):
    return (row.get("city") or {}).get("name") or ""


def can_apply(row):
    """False if the company is under scrutiny or closed, or the deadline is over."""
    company = row.get("company") or {}
    if company.get("is_under_scrutiny") or company.get("is_application_enabled") is False:
        return False
    today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()
    return not row.get("deadline") or str(row["deadline"])[:10] >= today


def matches_field(row):
    title = row.get("title") or ""
    if has_word(title, EXCLUDE) or (KEYWORDS and not has_word(title, KEYWORDS)):
        return False
    if WORK_MODES and row.get("work_mode") not in WORK_MODES:
        return False
    return not (CITIES and city_of(row) and city_of(row) not in CITIES)


def describe(rows):
    """One alert entry. Identical re-posts by a company share an entry."""
    row, company = rows[0], rows[0].get("company") or {}
    esc = lambda value: html.escape(str(value), quote=True)
    fee = fee_of(row)
    if row.get("stipend"):
        money = f"Stipend: ₹{row['stipend']}"
    else:
        money = "Free, no stipend listed"
    if fee:
        money = ("Fee not stated" if fee == float("inf") else f"You pay ₹{fee:,.0f}") + (
            f" | {money}" if row.get("stipend") else "")
    duration = str(row.get("duration") or "?")
    if duration.isdigit():
        duration += " month"
    link = LISTING.format(urllib.parse.quote(str(row["slug"]), safe="-+"))
    lines = [
        f'<b><a href="{esc(link)}">{esc(row["title"])}</a></b>'
        + (f" (x{len(rows)} posts)" if len(rows) > 1 else ""),
        esc(company.get("name") or "Company not stated"),
        esc(f"{money} | {row.get('work_mode') or '?'} | {city_of(row) or 'No city'} | {duration}"),
        esc(f"Apply by {row.get('deadline') or 'not stated'}"),
    ]
    if row.get("total_positions"):
        lines.append(esc(f"Positions: {row['total_positions']}"))
    return "\n".join(lines)


def build_messages(heading, rows):
    groups = {}
    for row in sorted(rows, key=lambda r: (not r.get("stipend"), -r["id"])):
        key = ((row.get("company") or {}).get("name"), row.get("title"),
               row.get("fee"), row.get("stipend"))
        groups.setdefault(key, []).append(row)
    messages, current = [], heading
    for part in map(describe, groups.values()):
        if len(current) + len(part) > 3800:  # Telegram's limit is 4096
            messages.append(current)
            current = part
        else:
            current += "\n\n" + part
    return messages + [current]


def send_to(chat, text):
    """Send to one chat. Returns an error description, or None if it worked."""
    data = urllib.parse.urlencode({
        "chat_id": chat, "text": text, "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }).encode()
    url = f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/sendMessage"
    for attempt in range(2):
        try:
            urllib.request.urlopen(url, data=data, timeout=30).close()
            return None
        except urllib.error.HTTPError as error:
            problem = error.read().decode(errors="replace")
        except OSError as error:
            problem = repr(error)
        if attempt == 0:
            time.sleep(5)
    return problem


def send(text):
    """Send to everyone in TELEGRAM_CHAT_ID (IDs separated by commas)."""
    chats = [c.strip() for c in os.environ["TELEGRAM_CHAT_ID"].split(",") if c.strip()]
    problems = []
    for number, chat in enumerate(chats, 1):
        problem = send_to(chat, text)
        if problem:
            # Position only, not the ID: logs of a public repository are public.
            problems.append(f"Telegram failed for chat ID number {number}: {problem}")
    if len(problems) == len(chats):
        raise RuntimeError("; ".join(problems) or "TELEGRAM_CHAT_ID has no IDs in it")
    for problem in problems:
        print(f"::warning::{problem}")
    time.sleep(1)


def main():
    for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        if not os.environ.get(name):
            sys.exit(f"Missing secret: {name}")

    state = json.loads(STATE.read_text()) if STATE.exists() else None
    now = int(time.time())
    full = state is None or now - state["last_full"] >= FULL_SCAN_EVERY
    # Listings you can't apply to are not remembered, so if a company is
    # cleared later you still get the alert then.
    listings = {id_: row for id_, row in fetch(full).items() if can_apply(row)}
    seen = set(state["seen"]) if state else set()
    new = [row for id_, row in listings.items() if id_ not in seen]
    in_field = [row for row in new if matches_field(row)]
    free = [row for row in in_field if fee_of(row) == 0]
    paid = [row for row in in_field
            if fee_of(row) > 0 and (MAX_FEE is None or fee_of(row) <= MAX_FEE)]

    messages = []
    for rows, icon, kind in ((free, "🟢", "free / stipend"), (paid, "💰", "paid (you pay a fee)")):
        if state is None:
            # First run: show only the newest matches, not all of them.
            newest = sorted(rows, key=lambda r: -r["id"])[:10]
            if newest or kind.startswith("free"):
                messages += build_messages(
                    f"✅ <b>VTU alerts are on: {kind}</b>\n{len(rows)} open now match "
                    f"your filters. The newest {len(newest)}:", newest)
        elif rows:
            messages += build_messages(f"{icon} <b>{len(rows)} new: {kind}</b>", rows)

    for message in messages:
        send(message)

    # Saved only after sending, so a failed send is retried on the next run.
    if new or full:
        STATE.write_text(json.dumps({
            "last_full": now if full else state["last_full"],
            "seen": sorted(seen | set(listings)),
        }))
    print(f"{'Full' if full else 'Quick'} scan: {len(listings)} read, {len(new)} new, "
          f"{len(free)} free/stipend and {len(paid)} paid matches.")


if __name__ == "__main__":
    main()