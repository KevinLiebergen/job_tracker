import argparse
import os

# Silence webdriver_manager logs
os.environ['WDM_LOG'] = '0'

from src.crawler import crawl
from src.notifier import send_new_jobs
from src.database import init_db, get_latest_jobs
from src.driver_factory import get_driver

from parsers.google import GoogleParser
from parsers.google_deep_mind import GoogleDeepMindParser
from parsers.amazon import AmazonParser
from parsers.cloudflare import CloudflareParser
from parsers.microsoft import MicrosoftParser
from parsers.brave import BraveParser
from parsers.censys import CensysParser
from parsers.meta import MetaParser
from parsers.paypal import PayPalParser
from parsers.palo_alto import PaloAltoParser
from parsers.netflix import NetflixParser
from parsers.spotify import SpotifyParser
from parsers.bending_spoons import BendingSpoonsParser
from parsers.have_i_been_squatted import HaveIBeenSquattedParser
from parsers.infoguard import InfoGuardParser
from parsers.kudelski import KudelskiParser
from parsers.ubs import UbsParser
from parsers.cisco import CiscoParser
from parsers.anthropic import AnthropicParser
from parsers.datadog import DatadogParser
from parsers.ats import load_ats_parsers


import logging

def main(keywords, exclude=None, verbose=False, list_jobs=None, company=None, location=None):
    init_db()

    if list_jobs:
        jobs = get_latest_jobs(list_jobs, company, location)
        print(f"📋 Last {len(jobs)} jobs found:\n")
        for job in jobs:
            title, company, location, link, date = job
            print(f"🔹 {title} | {company}")
            print(f"   📍 {location}")
            print(f"   🔗 {link}")
            print(f"   📅 {date}\n")
        return

    # Configure logging
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    logger = logging.getLogger(__name__)

    # Silence httpx logger
    logging.getLogger("httpx").setLevel(logging.INFO)

    parsers = [
        GoogleParser(),
        GoogleDeepMindParser(),
        AmazonParser(),
        CloudflareParser(),
        MicrosoftParser(),
        BraveParser(),
        CensysParser(),
        MetaParser(),
        PayPalParser(),
        PaloAltoParser(),
        NetflixParser(),
        SpotifyParser(),
        CiscoParser(),
        AnthropicParser(),
        DatadogParser(),
        BendingSpoonsParser(),
        HaveIBeenSquattedParser(),
        InfoGuardParser(),
        KudelskiParser(),
        UbsParser(),
    ]

    # Companies on a standard ATS come from config/companies.py
    parsers.extend(load_ats_parsers())

    logger.info("🌍 Starting shared browser session...")
    driver = None
    try:
        driver = get_driver(headless=True)
        new_jobs = crawl(parsers, keywords, exclude, driver=driver)
    except Exception as e:
        logger.error(f"❌ Error initializing or using driver: {e}")
        # potential fallback or raise
        new_jobs = [] 
    finally:
        if driver:
            logger.info("🛑 Closing shared browser session...")
            driver.quit()

    if new_jobs:
        logger.info(f"📨 Sending {len(new_jobs)} new jobs to Telegram…")
        send_new_jobs(new_jobs)
    else:
        logger.info("✔ No new jobs today.\n")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Job tracker script")
    parser.add_argument("--keywords","-k",
                        nargs="+",  # Allows passing keywords splited by space
                        help="Keyword list to search",
                        default=["security research",
                                 "PhD",
                                 "cybercrime",
                                 "threat intelligence",
                                 "threat hunting",
                                 "threat research",
                                 "threat researcher",
                                 "threat analyst",
                                 "cyber threat",
                                 "red team",
                                 "researcher",
                                 "detection"]
                        )
    parser.add_argument("--exclude", "-e",
                        nargs="+",
                        help="Keywords to exclude from results",
                        default=["Senior",
                                 "Sr.",
                                 "Director",
                                 "Manager",
                                 "Staff",
                                 "Lead",
                                 "Coordinator"])
    parser.add_argument("--verbose", "-v",
                        action="store_true",
                        help="Enable verbose logging")
    parser.add_argument("--list", "-l",
                        default=None,
                        help="List last n jobs found (default=10)")
    parser.add_argument("--location", "-L",
                        default=None,
                        help="List jobs of this location (default=None)")
    parser.add_argument("--company", "-c",
                        default=None,
                        help="List jobs of this company (default=None)")
    args = parser.parse_args()
    main(args.keywords, args.exclude, args.verbose, args.list, args.company, args.location)
