"""InfoGuard: custom careers site (the apply flow lives on onlyfy, but the open
positions are only listed on infoguard.ch itself).

/en/career is server-rendered: each vacancy is an <a href=".../karriere/<slug>">
wrapping a "_job-row" div with the category, title and a location/workload tag.
The CSS class names carry a build hash, so they are matched by prefix.
"""
from .ats import AtsParser, request_text
from config.settings import HEADERS
from bs4 import BeautifulSoup

BASE = "https://www.infoguard.ch"


class InfoGuardParser(AtsParser):
    name = "InfoGuard"

    def __init__(self, driver=None):
        super().__init__(self.name, "infoguard", driver=driver)

    def api_url(self):
        return BASE + "/en/career"

    def fetch(self, url, keywords=None):
        return request_text("GET", url, headers=HEADERS)

    @staticmethod
    def _by_class(node, prefix):
        return node.find(class_=lambda c: c and any(x.startswith(prefix) for x in c.split()))

    def extract(self, html):
        soup = BeautifulSoup(html, "html.parser")
        jobs = []
        seen = set()
        for link in soup.find_all("a", href=True):
            row = self._by_class(link, "_job-row_")
            title_tag = self._by_class(link, "_job-row__title")
            if not row or not title_tag or link["href"] in seen:
                continue
            seen.add(link["href"])
            # first tag is the place (outline label), the others are workload etc.
            tags = self._by_class(link, "_job-row__tags")
            outline = tags.find(class_=lambda c: c and any("--outline" in x for x in c.split())) if tags else None
            location = outline.get_text(strip=True) if outline else None
            country = (row.get("data-country") or "").title()
            jobs.append((title_tag.get_text(strip=True),
                         self.join_location(location, country),
                         link["href"]))
        return jobs
