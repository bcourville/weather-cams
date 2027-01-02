"""Collect open and total trail counts from the Colorado snow report."""
from datetime import datetime
from html.parser import HTMLParser
import re
from zoneinfo import ZoneInfo

import requests


URL = "https://www.skicentral.com/colorado-skireport.html"
MAX_AGE_SECONDS = 36 * 3600
CHECK_INTERVAL_SECONDS = 30 * 60
RESORTS = {
    "monarch": "Monarch",
    "loveland": "Loveland Ski Area",
    "breckenridge": "Breckenridge Resort",
    "crested-butte": "Crested Butte Mountain Resort",
    "winter-park": "Winter Park",
    "copper-mountain": "Copper Mountain Resort",
    "ski-cooper": "Ski Cooper",
    "wolf-creek": "Wolf Creek",
    "purgatory": "Purgatory Resort",
}


class ColoradoReport(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cards = {}
        self.card = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "div" and attrs.get("data-category") == "resortitem":
            self.card = None
            if "data-runsopen" in attrs:
                self.card = (attrs["data-runsopen"], [])
                self.cards[attrs.get("data-name")] = self.card

    def handle_data(self, data):
        if self.card:
            self.card[1].append(data)


def parse_reports(html):
    page = ColoradoReport()
    page.feed(html)
    reports = {}
    for key, name in RESORTS.items():
        count, lines = page.cards.get(name, ("", []))
        text = " ".join(lines)
        total = re.search(r"\b(\d+)\s+trails?\b", text)
        updated = re.search(r"Last updated (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", text)
        if not count.isdecimal() or not total or not updated:
            continue
        opened, available = int(count), int(total[1])
        if available <= 0 or opened > available:
            continue
        stamp = datetime.fromisoformat(updated[1]).replace(tzinfo=ZoneInfo("America/Denver"))
        reports[key] = {"open": opened, "total": available, "reported": int(stamp.timestamp())}
    return reports


def update_reports(previous, places, now):
    # One request covers all resorts. Keep the original report time on failures.
    ids = {place["id"] for place in places if place["id"] in RESORTS}
    reports = {key: value for key, value in previous.get("reports", {}).items()
               if key in ids and now - value["reported"] <= MAX_AGE_SECONDS}
    checked = previous.get("checked", 0)
    if ids and now - checked >= CHECK_INTERVAL_SECONDS:
        checked = now
        try:
            response = requests.get(URL, timeout=12)
            response.raise_for_status()
            for key, report in parse_reports(response.text).items():
                if key not in ids or now - report["reported"] > MAX_AGE_SECONDS:
                    continue
                if report["reported"] >= reports.get(key, {}).get("reported", 0):
                    reports[key] = report
        except (requests.RequestException, ValueError) as error:
            print(f"Trail report unavailable: {error}")
    return {"checked": checked, "reports": reports}
