"""UBS: IBM BrassRing "Talent Gateway" board.

The public search page issues XHR calls that need the session cookies and the
anti-forgery token (sent back as the RFT header) that the home page hands out.
ProcessSortAndShowMoreJobs pages through the whole board (50 per page), keyword
filtering is then done on the title like every other parser.
"""
from .ats import AtsParser, request_json, _request
from config.settings import HEADERS
import html
import re
import requests
import time

BASE = "https://jobs.ubs.com"
PARTNER, SITE = "25008", "5155"
HOME = f"{BASE}/TGNewUI/Search/Home/Home?partnerid={PARTNER}&siteid={SITE}"
SEARCH = f"{BASE}/TgNewUI/Search/Ajax/ProcessSortAndShowMoreJobs"
TOKEN = re.compile(r'__RequestVerificationToken[^>]*value="([^"]+)"')
COUNTRY = "switzerland"  # only Swiss postings are tracked
MAX_PAGES = 40  # safety stop; the board has ~13 pages of 50


class UbsParser(AtsParser):
    name = "UBS"

    def __init__(self, driver=None):
        super().__init__(self.name, "ubs", driver=driver)

    def api_url(self):
        return HOME

    @staticmethod
    def _body(page):
        return {
            "partnerId": PARTNER, "siteId": SITE, "keyword": "", "location": "",
            "keywordCustomSolrFields": "FORMTEXT3,AutoReq,Department,JobTitle",
            "locationCustomSolrFields": "FORMTEXT25,FORMTEXT23",
            "linkId": "", "Latitude": 0, "Longitude": 0,
            "facetfilterfields": {"Facet": []},
            "powersearchoptions": {"PowerSearchOption": []},
            "SortType": "LastUpdated", "sortField": "", "sortDirection": "",
            "pageNumber": page, "encryptedSessionValue": "",
        }

    def fetch(self, url, keywords=None):
        session = requests.Session()
        page = _request("GET", url, lambda r: r, headers=HEADERS)  # sets cookies
        session.cookies.update(page.cookies)
        match = TOKEN.search(page.text)
        if not match:
            raise ValueError("UBS BrassRing anti-forgery token not found")

        headers = {**HEADERS, "RFT": match.group(1), "Referer": url,
                   "X-Requested-With": "XMLHttpRequest", "Accept": "application/json",
                   "Content-Type": "application/json;charset=UTF-8"}
        jobs, seen = [], set()
        for number in range(1, MAX_PAGES + 1):
            data = request_json("POST", SEARCH, json=self._body(number), headers=headers,
                                cookies=session.cookies)
            batch = [j for j in (data.get("Jobs") or {}).get("Job") or []]
            fresh = []
            for job in batch:
                fields = {q["QuestionName"]: q["Value"] for q in job.get("Questions", [])}
                if fields.get("reqid") not in seen:
                    seen.add(fields.get("reqid"))
                    fresh.append((fields, job.get("Link")))
            if not fresh:
                break
            jobs.extend(fresh)
            time.sleep(0.5)
        return jobs

    def extract(self, jobs):
        # The link already carries the job id in its query string: keep it intact.
        return [(html.unescape(fields.get("jobtitle", "")).strip(),
                 (fields.get("formtext23") or "").strip() or None,
                 link)
                for fields, link in jobs
                if COUNTRY in (fields.get("formtext23") or "").lower()]
