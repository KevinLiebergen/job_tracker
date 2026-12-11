"""Generic parsers for companies hosted on a standard ATS.

Instead of one hand-written parser file per company, every company that publishes
its board through a known applicant tracking system is a single entry in
config/companies.py. The classes below turn a board token into a JSON endpoint
and normalise the response into the usual job dict.
"""
from .base_parser import BaseParser
from config.companies import COMPANIES
from config.settings import HEADERS
from bs4 import BeautifulSoup
from urllib.parse import urljoin
import logging
import requests
import time
import xml.etree.ElementTree as ET

logger = logging.getLogger(__name__)

TIMEOUT = 20
RETRIES = 4
BACKOFF = 3  # seconds; doubled after each failed attempt


def request_json(method, url, **kwargs):
    """requests.<method> returning parsed JSON, retrying transient failures.

    Workday (and others) answer with 429/5xx or an HTML error page when they throttle
    a client, which surfaces as 'Expecting value: line 1 column 1'. Those are retried
    with exponential backoff; other 4xx errors fail immediately.
    """
    return _request(method, url, lambda r: r.json(), **kwargs)


def request_text(method, url, **kwargs):
    """Like request_json but returns the response body, for HTML boards."""
    return _request(method, url, lambda r: r.text, **kwargs)


def _request(method, url, read, **kwargs):
    last = None
    for attempt in range(RETRIES):
        if attempt:
            time.sleep(BACKOFF * 2 ** (attempt - 1))
        try:
            response = requests.request(method, url, timeout=TIMEOUT, **kwargs)
            if response.status_code == 429 or response.status_code >= 500:
                last = requests.HTTPError(f"{response.status_code} for {url}")
                continue
            response.raise_for_status()
            return read(response)
        except (requests.ConnectionError, requests.Timeout, ValueError) as e:
            last = e
    raise last


class AtsParser(BaseParser):
    """Base for API-backed boards. Subclasses provide api_url() and extract()."""

    ats = "ats"

    def __init__(self, name, token, extra=None, driver=None):
        super().__init__(driver)
        self.name = name
        self.token = token
        self.extra = extra or {}

    def build_urls(self, keywords):
        # The board API returns every posting at once, so keywords are applied
        # after fetching rather than as a query parameter.
        return [self.api_url()]

    def api_url(self):
        raise NotImplementedError

    def fetch(self, url, keywords=None):
        # Most boards return every posting in one response, so keywords are unused
        # here and applied by parse(). WorkdayParser overrides this.
        return request_json("GET", url, headers=HEADERS)

    def extract(self, payload):
        """Return a list of (title, location, link) tuples."""
        raise NotImplementedError

    def parse(self, url: str, keywords, driver=None, should_quit=False) -> list:
        payload = self.fetch(url, keywords)

        jobs = []
        for title, location, link in self.extract(payload):
            if not title or not link:
                continue
            if not self.matches(title, keywords):
                continue

            jobs.append({
                "title": title,
                "company": self.name,
                "location": location or "N/A",
                "link": link,
            })

        return jobs

    @staticmethod
    def matches(title, keywords):
        if not keywords:
            return True
        title = title.lower()
        return any(kw.lower() in title for kw in keywords)

    @staticmethod
    def strip_query(link):
        # Query parameters make the same posting hash differently on every run.
        return link.split("?")[0] if link else link

    @staticmethod
    def join_location(*parts):
        return ", ".join(p for p in parts if p) or "N/A"


class GreenhouseParser(AtsParser):
    ats = "greenhouse"

    def api_url(self):
        return f"https://boards-api.greenhouse.io/v1/boards/{self.token}/jobs/"

    def extract(self, payload):
        return [(job.get("title"),
                 (job.get("location") or {}).get("name"),
                 self.strip_query(job.get("absolute_url")))
                for job in payload.get("jobs", [])]


class LeverParser(AtsParser):
    ats = "lever"

    def api_url(self):
        return f"https://api.lever.co/v0/postings/{self.token}?mode=json"

    def extract(self, payload):
        jobs = []
        for job in payload:
            categories = job.get("categories") or {}
            jobs.append((job.get("text"),
                         categories.get("location"),
                         self.strip_query(job.get("hostedUrl"))))
        return jobs


class AshbyParser(AtsParser):
    ats = "ashby"

    def api_url(self):
        return f"https://api.ashbyhq.com/posting-api/job-board/{self.token}"

    def extract(self, payload):
        return [(job.get("title"), job.get("location"), self.strip_query(job.get("jobUrl")))
                for job in payload.get("jobs", [])]


class SmartRecruitersParser(AtsParser):
    ats = "smartrecruiters"

    def api_url(self):
        return f"https://api.smartrecruiters.com/v1/companies/{self.token}/postings?limit=100"

    def extract(self, payload):
        jobs = []
        for job in payload.get("content", []):
            location = job.get("location") or {}
            jobs.append((job.get("name"),
                         self.join_location(location.get("city"), location.get("country")),
                         f"https://jobs.smartrecruiters.com/{self.token}/{job.get('id')}"))
        return jobs


class WorkableParser(AtsParser):
    ats = "workable"

    def api_url(self):
        return f"https://apply.workable.com/api/v1/widget/accounts/{self.token}?details=true"

    def extract(self, payload):
        jobs = []
        for job in payload.get("jobs", []):
            jobs.append((job.get("title"),
                         self.join_location(job.get("city"), job.get("country")),
                         self.strip_query(job.get("url") or job.get("shortlink"))))
        return jobs


class RecruiteeParser(AtsParser):
    ats = "recruitee"

    def api_url(self):
        return f"https://{self.token}.recruitee.com/api/offers/"

    def extract(self, payload):
        jobs = []
        for job in payload.get("offers", []):
            jobs.append((job.get("title"),
                         job.get("location") or self.join_location(job.get("city"),
                                                                   job.get("country")),
                         self.strip_query(job.get("careers_url") or job.get("careers_apply_url"))))
        return jobs


class BreezyParser(AtsParser):
    ats = "breezy"

    def api_url(self):
        return f"https://{self.token}.breezy.hr/json"

    def extract(self, payload):
        jobs = []
        for job in payload:
            names = [loc.get("name") for loc in job.get("locations") or []]
            jobs.append((job.get("name"),
                         self.join_location(*names) if names
                         else (job.get("location") or {}).get("name"),
                         self.strip_query(job.get("url"))))
        return jobs


class TeamtailorParser(AtsParser):
    ats = "teamtailor"
    TT = "{https://teamtailor.com/locations}"

    def api_url(self):
        return f"https://{self.token}.teamtailor.com/jobs.rss"

    def fetch(self, url, keywords=None):
        return request_text("GET", url, headers=HEADERS)

    def extract(self, payload):
        jobs = []
        for item in ET.fromstring(payload).iter("item"):
            places = []
            for loc in item.iter(f"{self.TT}location"):
                city = (loc.findtext(f"{self.TT}city") or "").strip()
                country = (loc.findtext(f"{self.TT}country") or "").strip()
                place = self.join_location(city, country)
                if place != "N/A" and place not in places:
                    places.append(place)
            jobs.append((item.findtext("title"),
                         "; ".join(places) or None,
                         self.strip_query(item.findtext("link"))))
        return jobs


class PersonioParser(AtsParser):
    """Personio only exposes an XML feed, no JSON API."""

    ats = "personio"

    def api_url(self):
        return f"https://{self.token}.jobs.personio.de/xml"

    def fetch(self, url):
        response = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        response.raise_for_status()
        return ET.fromstring(response.content)

    def extract(self, payload):
        jobs = []
        for position in payload.iter("position"):
            def text(tag):
                node = position.find(tag)
                return node.text.strip() if node is not None and node.text else None

            job_id = text("id")
            link = text("jobDescriptionUrl") or (
                f"https://{self.token}.jobs.personio.de/job/{job_id}" if job_id else None)
            jobs.append((text("name"), text("office"), self.strip_query(link)))
        return jobs


class ComeetParser(AtsParser):
    """Comeet needs the company id alongside the board token.

    Both are embedded in the careers page: the id looks like '91.001' and the token is
    a long hex string on the widget's script tag or data-uid attribute.
    """

    ats = "comeet"

    def api_url(self):
        return (f"https://www.comeet.co/careers-api/2.0/company/{self.extra.get('company')}"
                f"/positions?token={self.token}&details=true")

    def extract(self, payload):
        jobs = []
        for job in payload:
            location = job.get("location") or {}
            jobs.append((job.get("name"),
                         location.get("name") or self.join_location(location.get("city"),
                                                                    location.get("country")),
                         self.strip_query(job.get("url_comeet_hosted_page")
                                          or job.get("url_active_page"))))
        return jobs


class WorkdayParser(AtsParser):
    """Workday's job list is a POST endpoint, paginated 20 at a time."""

    ats = "workday"
    PAGE_SIZE = 20
    MAX_PAGES = 10
    PAGE_DELAY = 2  # seconds between requests, to stay under Workday's throttling
    TENANT_DELAY = 5  # extra pause when moving on to another Workday company
    _last_request = 0.0  # shared by all instances so the pacing spans companies
    _last_tenant = None

    @property
    def host(self):
        return f"https://{self.token}.{self.extra.get('wd', 'wd1')}.myworkdayjobs.com"

    @property
    def site(self):
        return self.extra.get("site")

    def api_url(self):
        return f"{self.host}/wday/cxs/{self.token}/{self.site}/jobs"

    def fetch(self, url, keywords=None):
        """Search once per keyword.

        Workday hands out 20 postings at a time, and some tenants here are whole
        corporate boards with a thousand openings. Letting Workday do the keyword
        search server-side keeps that to a few pages instead of fifty.
        """
        postings, seen = [], set()

        for term in (keywords or [""]):
            fetched, total = 0, None
            for page in range(self.MAX_PAGES):
                self._wait_turn()
                payload = request_json(
                    "POST", url,
                    headers={**HEADERS, "Content-Type": "application/json",
                             "Accept": "application/json"},
                    json={"appliedFacets": {}, "limit": self.PAGE_SIZE,
                          "offset": page * self.PAGE_SIZE, "searchText": term},
                )

                # Only the first page reports the result count; later pages send total=0.
                if total is None:
                    total = payload.get("total") or 0

                batch = payload.get("jobPostings", [])
                fetched += len(batch)
                for job in batch:
                    path = job.get("externalPath")
                    if path and path not in seen:
                        seen.add(path)
                        postings.append(job)

                if len(batch) < self.PAGE_SIZE or fetched >= total:
                    break

        return postings

    def _wait_turn(self):
        """Space requests out across every Workday company, not just within one."""
        cls = WorkdayParser
        delay = self.PAGE_DELAY
        if cls._last_tenant not in (None, self.host):
            delay = self.TENANT_DELAY
        wait = cls._last_request + delay - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        cls._last_tenant = self.host
        cls._last_request = time.monotonic()

    def extract(self, payload):
        jobs = []
        for job in payload:
            path = job.get("externalPath")
            link = f"{self.host}/{self.site}{self.strip_query(path)}" if path else None
            jobs.append((job.get("title"), job.get("locationsText"), link))
        return jobs


class DayforceParser(AtsParser):
    """Dayforce candidate portals: a Next.js app whose search API wants a CSRF token.

    The token is the client namespace ('twh' in jobs.dayforcehcm.com/twh/CANDIDATEPORTAL)
    and "site" is the job board code. The API rejects POSTs without the next-auth CSRF
    token echoed back in X-CSRF-TOKEN, so each fetch opens a session first.
    """

    ats = "dayforce"
    BASE = "https://jobs.dayforcehcm.com"
    PAGE_SIZE = 25
    MAX_PAGES = 20

    @property
    def site(self):
        return self.extra.get("site", "CANDIDATEPORTAL")

    def api_url(self):
        return f"{self.BASE}/api/geo/{self.token}/jobposting/search"

    def fetch(self, url, keywords=None):
        portal = f"{self.BASE}/{self.token}/{self.site}"
        session = requests.Session()
        session.headers.update(HEADERS)
        session.get(portal, timeout=TIMEOUT)
        csrf = session.get(f"{self.BASE}/api/auth/csrf", timeout=TIMEOUT).json()["csrfToken"]
        headers = {"Origin": self.BASE, "Referer": portal, "Accept": "application/json",
                   "X-CSRF-TOKEN": csrf}

        postings = []
        for page in range(self.MAX_PAGES):
            payload = request_json(
                "POST", url, headers=headers, cookies=session.cookies,
                json={"clientNamespace": self.token, "jobBoardCode": self.site,
                      "cultureCode": "en-US", "paginationStart": page * self.PAGE_SIZE},
            )
            batch = payload.get("jobPostings", [])
            postings.extend(batch)
            if len(batch) < self.PAGE_SIZE or len(postings) >= payload.get("maxCount", 0):
                break
        return postings

    def extract(self, payload):
        jobs = []
        for job in payload:
            locations = [loc.get("formattedAddress") for loc in job.get("postingLocations") or []]
            link = f"{self.BASE}/en-US/{self.token}/{self.site}/jobs/{job.get('jobPostingId')}"
            jobs.append((job.get("jobTitle"), self.join_location(*locations), link))
        return jobs


class EightfoldParser(AtsParser):
    """Eightfold careers sites (PCSX search API), e.g. careers.qualcomm.com.

    The token is the careers host and "domain" the employer domain Eightfold knows it
    by (defaults to the host without its first label). The API caps pages at 10 and
    rate-limits quickly (429), so like Workday it searches once per keyword and only
    reads the first MAX_PAGES pages of each, which come back ordered by relevance.
    """

    ats = "eightfold"
    PAGE_SIZE = 10
    MAX_PAGES = 4
    PAGE_DELAY = 3  # seconds between requests

    @property
    def domain(self):
        return self.extra.get("domain") or self.token.split(".", 1)[-1]

    def api_url(self):
        return f"https://{self.token}/api/pcsx/search"

    def fetch(self, url, keywords=None):
        postings, seen = [], set()
        first = True
        for term in (keywords or [""]):
            for page in range(self.MAX_PAGES):
                if not first:
                    time.sleep(self.PAGE_DELAY)
                first = False
                payload = request_json(
                    "GET", url, headers={**HEADERS, "Accept": "application/json"},
                    params={"domain": self.domain, "query": term,
                            "start": page * self.PAGE_SIZE, "num": self.PAGE_SIZE},
                )
                data = payload.get("data") or {}
                batch = data.get("positions", [])
                for job in batch:
                    if job["id"] not in seen:
                        seen.add(job["id"])
                        postings.append(job)
                if len(batch) < self.PAGE_SIZE or (page + 1) * self.PAGE_SIZE >= data.get("count", 0):
                    break
        return postings

    def extract(self, payload):
        return [(job.get("name"), self.join_location(*(job.get("locations") or [])[:3]),
                 f"https://{self.token}{job.get('positionUrl') or '/careers/job/' + str(job['id'])}")
                for job in payload]


class BambooHRParser(AtsParser):
    """BambooHR careers pages: token is the subdomain ('intel471' -> intel471.bamboohr.com).

    /careers/list only answers JSON when asked with an Accept header. Generic
    'Talent Pool' placeholders are dropped since they are not real openings.
    """

    ats = "bamboohr"

    def api_url(self):
        return f"https://{self.token}.bamboohr.com/careers/list"

    def fetch(self, url, keywords=None):
        return request_json("GET", url, headers={**HEADERS, "Accept": "application/json"})

    def extract(self, payload):
        jobs = []
        for job in payload.get("result", []):
            title = job.get("jobOpeningName") or ""
            if "talent pool" in title.lower():
                continue
            loc = job.get("location") or {}
            ats_loc = job.get("atsLocation") or {}
            location = self.join_location(
                loc.get("city") or ats_loc.get("city"),
                loc.get("state") or ats_loc.get("state"),
                ats_loc.get("country"),
                "Remote" if job.get("isRemote") else None,
            )
            jobs.append((title, location, f"https://{self.token}.bamboohr.com/careers/{job.get('id')}"))
        return jobs


class SuccessFactorsParser(AtsParser):
    """SAP SuccessFactors Career Site Builder portals (server-rendered HTML).

    The token is the portal host, e.g. 'jobs.telefonica.com'. The search page lists 15
    postings per page and is paged with ?startrow=N; a page past the end has no rows.
    """

    ats = "successfactors"
    PAGE_SIZE = 15
    MAX_PAGES = 100

    def api_url(self):
        return f"https://{self.token}/search/?q="

    def fetch(self, url, keywords=None):
        pages, seen = [], set()
        for page in range(self.MAX_PAGES):
            html = request_text("GET", f"{url}&startrow={page * self.PAGE_SIZE}", headers=HEADERS)
            rows = BeautifulSoup(html, "html.parser").select("tr.data-row")
            links = {row.select_one("a.jobTitle-link")["href"] for row in rows
                     if row.select_one("a.jobTitle-link")}
            if not links or links <= seen:
                break
            seen |= links
            pages.append(html)
            if len(rows) < self.PAGE_SIZE:
                break
        return pages

    def extract(self, payload):
        jobs = []
        for html in payload:
            for row in BeautifulSoup(html, "html.parser").select("tr.data-row"):
                anchor = row.select_one("a.jobTitle-link")
                if not anchor:
                    continue
                location = row.select_one("span.jobLocation")
                link = self.strip_query(urljoin(f"https://{self.token}/", anchor["href"]))
                jobs.append((anchor.get_text(strip=True),
                             location.get_text(strip=True) if location else None, link))
        return jobs


PARSERS_BY_ATS = {cls.ats: cls for cls in (
    GreenhouseParser, LeverParser, AshbyParser, SmartRecruitersParser, WorkableParser,
    RecruiteeParser, PersonioParser, ComeetParser, WorkdayParser, DayforceParser,
    SuccessFactorsParser, BambooHRParser, EightfoldParser, BreezyParser,
    TeamtailorParser,
)}


def load_ats_parsers(companies=COMPANIES):
    """Build a parser instance for every company listed in config/companies.py."""
    parsers = []
    for company in companies:
        ats = company.get("ats")
        parser_cls = PARSERS_BY_ATS.get(ats)
        if parser_cls is None:
            logger.warning(f"⚠️ Unknown ATS '{ats}' for {company.get('name')}, skipping")
            continue

        extra = {k: v for k, v in company.items() if k not in ("name", "ats", "token")}
        parsers.append(parser_cls(company["name"], company["token"], extra))

    logger.info(f"🗂 Loaded {len(parsers)} ATS-backed companies")
    return parsers
