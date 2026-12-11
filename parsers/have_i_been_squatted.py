"""Have I Been Squatted: tiny custom careers page, no ATS.

/careers is static HTML with one <a href="/careers/<slug>"> card per open role:
title, a one-line summary, then the work arrangement/location.
"""
from .ats import AtsParser, request_text
from config.settings import HEADERS
from bs4 import BeautifulSoup

BASE = "https://haveibeensquatted.com"


class HaveIBeenSquattedParser(AtsParser):
    name = "Have I Been Squatted"

    def __init__(self, driver=None):
        super().__init__(self.name, "haveibeensquatted", driver=driver)

    def api_url(self):
        return BASE + "/careers"

    def fetch(self, url, keywords=None):
        return request_text("GET", url, headers=HEADERS)

    def extract(self, html):
        soup = BeautifulSoup(html, "html.parser")
        jobs = []
        seen = set()
        for card in soup.select('a[href^="/careers/"]'):
            href = card["href"].split("?")[0].rstrip("/")
            if href in seen or href == "/careers":
                continue
            seen.add(href)
            # strings: title, summary, then location/arrangement fragments
            texts = list(card.stripped_strings)
            if not texts:
                continue
            location = " ".join(texts[2:]) if len(texts) > 2 else None
            jobs.append((texts[0], location, BASE + href))
        return jobs
