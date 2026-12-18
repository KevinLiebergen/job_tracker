"""Kudelski Security: its careers page just links to the Kudelski Group board.

careers.nagra.com lists every Group vacancy (Nagravision, IoT, ...) in one static
HTML table; the Division column tells them apart, so only "Kudelski Security" rows
are kept.
"""
from .ats import AtsParser, request_text
from config.settings import HEADERS
from bs4 import BeautifulSoup

BASE = "https://careers.nagra.com/"
DIVISION = "Kudelski Security"


class KudelskiParser(AtsParser):
    name = "Kudelski Security"

    def __init__(self, driver=None):
        super().__init__(self.name, "kudelski", driver=driver)

    def api_url(self):
        return BASE + "?page=advertisement&lng=en"

    def fetch(self, url, keywords=None):
        return request_text("GET", url, headers=HEADERS)

    def extract(self, html):
        soup = BeautifulSoup(html, "html.parser")
        jobs = []
        for row in soup.select("table tr"):
            cells = row.find_all("td")
            link = row.find("a", href=lambda h: h and "advertisement_display" in h)
            if len(cells) < 6 or not link:
                continue
            if cells[5].get_text(strip=True) != DIVISION:
                continue
            title = link.get_text(strip=True).rstrip(".").strip()
            jobs.append((title, cells[4].get_text(strip=True), BASE + link["href"]))
        return jobs
