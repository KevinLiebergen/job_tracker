"""Bending Spoons: custom Next.js careers site, no public ATS.

The listing page is server-rendered and embeds every open position in its
__NEXT_DATA__ JSON, so one plain HTTP request is enough (no browser needed).
"""
from .ats import AtsParser, request_text
from config.settings import HEADERS
import json
import re

BASE = "https://jobs.bendingspoons.com"
NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


class BendingSpoonsParser(AtsParser):
    name = "Bending Spoons"

    def __init__(self, driver=None):
        super().__init__(self.name, "bendingspoons", driver=driver)

    def api_url(self):
        return BASE + "/"

    def fetch(self, url, keywords=None):
        html = request_text("GET", url, headers=HEADERS)
        match = NEXT_DATA.search(html)
        if not match:
            raise ValueError("__NEXT_DATA__ not found on Bending Spoons careers page")
        return json.loads(match.group(1))

    def extract(self, payload):
        jobs = payload["props"]["pageProps"]["list"]
        return [(job.get("jobTitle"),
                 self.join_location(*(o.get("title") for o in job.get("officeLocations") or [])),
                 f"{BASE}/positions/{job['id']}")
                for job in jobs
                if job.get("status") == "active" and not job.get("isEvent")]
