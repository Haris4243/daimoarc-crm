#!/usr/bin/env python3
"""
Google Maps Search Scraper for DaimoArc.
Scrapes Google Maps search results for local businesses.
"""

import csv
import json
import re
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any
from urllib.parse import urlparse

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout
from apps.api.models import (
    Base, Company, City, ScrapeJob, ScrapeJobStatus, NicheCategory,
    WebsiteType, WebsiteStatus, CompanyStatus, CompanySize
)
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

# Database setup
DATABASE_URL = "sqlite:///data/daimoarc.db?check_same_thread=False"
engine = create_engine(DATABASE_URL, echo=False)

# Output directory
OUTPUT_DIR = Path("tmp/scraper_output")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def generate_search_url(query: str, city: str) -> str:
    """Generate Google Maps search URL."""
    encoded_query = f"{query} {city}".replace(" ", "+")
    return f"https://www.google.com/maps/search/?api=1&query={encoded_query}"


def scrape_search_results(url: str, max_results: int = 20) -> List[Dict[str, Any]]:
    """Scrape Google Maps search results using Playwright."""
    results = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1280, "height": 720}
        )
        page = context.new_page()

        try:
            # Navigate to search URL
            page.goto(url, wait_until="networkidle", timeout=30000)

            # Wait for results to load
            page.wait_for_selector("div[role='article']", timeout=10000)

            # Scroll to load more results
            for _ in range(3):
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                page.wait_for_timeout(1000)

            # Extract place cards
            place_cards = page.query_selector_all("div[role='article']")

            for card in place_cards[:max_results]:
                try:
                    # Get place name
                    name_elem = card.query_selector(".fontBodyStrong span")
                    name = name_elem.inner_text().strip() if name_elem else ""

                    if not name:
                        continue

                    # Get place URL
                    link_elem = card.query_selector("a[href^='https://www.google.com/maps/place/']")
                    place_url = link_elem.get_attribute("href") if link_elem else None

                    # Get rating and reviews
                    rating = None
                    review_count = None
                    rating_elem = card.query_selector(".d78Mab span[aria-hidden='true']")
                    if rating_elem:
                        rating_text = rating_elem.inner_text().strip()
                        try:
                            rating = float(rating_text)
                        except ValueError:
                            pass

                    # Get place details from tooltip/hover
                    result = {
                        "name": name,
                        "url": place_url,
                        "rating": rating,
                        "review_count": review_count,
                        "address": "",
                        "phone": "",
                        "website": "",
                        "category": "",
                        "place_id": "",
                    }
                    results.append(result)

                except Exception as e:
                    continue

        except PlaywrightTimeout:
            print(f"  Timeout loading page")
        finally:
            browser.close()

    return results


def scrape_place_details(place_url: str) -> Dict[str, Any]:
    """Scrape individual place details from its page."""
    details = {
        "address": "",
        "phone": "",
        "website": "",
        "category": "",
        "place_id": "",
    }

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 720})
        page = context.new_page()

        try:
            page.goto(place_url, wait_until="networkidle", timeout=30000)

            # Click to open details if collapsed
            try:
                page.wait_for_selector("button[aria-label*='Info']", timeout=5000)
                info_btns = page.query_selector_all("button[aria-label*='Info']")
                for btn in info_btns:
                    try:
                        btn.click()
                        page.wait_for_timeout(500)
                    except:
                        pass
            except:
                pass

            # Extract details
            detail_rows = page.query_selector_all(".LkNJgb div[role='button']")
            for row in detail_rows:
                text = row.inner_text().strip()
                if "·" in text:
                    parts = text.split("·")
                    if len(parts) >= 2:
                        label = parts[0].strip()
                        value = parts[1].strip()
                        if label.lower() == "indirizzo":
                            details["address"] = value
                        elif label.lower() == "telefono":
                            details["phone"] = value
                        elif label.lower() == "sito web":
                            details["website"] = value
                        elif label.lower() == "categoria":
                            details["category"] = value

            # Get place ID from URL
            if place_url:
                match = re.search(r'place/([^/]+)', place_url)
                if match:
                    details["place_id"] = match.group(1).split("?")[0]

        except PlaywrightTimeout:
            print(f"  Timeout loading place page")
        except Exception as e:
            print(f"  Error scraping place: {e}")
        finally:
            browser.close()

    return details


def run_search_job(city: City, niche: NicheCategory, queries: List[str],
                   max_results: int = 10) -> int:
    """Run a search job for a city × niche combination."""

    # Create scrape job record
    with Session(engine) as session:
        job = ScrapeJob(
            city_id=city.id,
            niche=niche,
            query_text=f"{queries[0]} {city.name}",
            status=ScrapeJobStatus.PENDING,
        )
        session.add(job)
        session.commit()
        job_id = job.job_id

    print(f"\nScraping: {city.name} × {niche.value} ({queries[0]})")

    # Update job status
    with Session(engine) as session:
        job = session.execute(select(ScrapeJob).where(ScrapeJob.job_id == job_id)).scalar_one()
        job.status = ScrapeJobStatus.RUNNING
        job.started_at = datetime.utcnow()
        session.commit()

    # Run scraping
    all_results = []
    for query in queries[:1]:  # Start with one query
        url = generate_search_url(query, city.name)
        print(f"  Search URL: {url}")
        results = scrape_search_results(url, max_results)
        all_results.extend(results)

    # Process results
    new_leads = 0
    output_file = OUTPUT_DIR / f"{job_id}.json"

    with Session(engine) as session:
        for result in all_results:
            if result.get("url"):
                details = scrape_place_details(result["url"])
                result.update(details)

        # Save results
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(all_results, f, ensure_ascii=False, indent=2)

        # Create companies
        for result in all_results:
            if not result.get("name"):
                continue

            # Check for duplicates
            existing = session.execute(
                select(Company).where(
                    Company.google_place_id == result.get("place_id") if result.get("place_id") else False
                )
            ).scalar_one_or_none()

            if existing:
                continue

            # Create new company
            website_type, website_status = "own_site", "ok"
            if result.get("website"):
                domain = urlparse(result["website"]).netloc.lower()
                if any(b in domain for b in ["wixsite.com", "wordpress.com", "squarespace.com"]):
                    website_type, website_status = "builder_site", "weak"

            company = Company(
                id=str(uuid.uuid4()),
                business_name=result["name"],
                address=result.get("address", ""),
                city=city.name,
                province=city.province,
                region=city.region,
                phone_e164=result.get("phone", ""),
                website_url=result.get("website"),
                website_type=WebsiteType(website_type),
                website_status=WebsiteStatus(website_status),
                google_place_id=result.get("place_id"),
                google_rating=result.get("rating"),
                google_review_count=result.get("review_count"),
                maps_category=result.get("category"),
                maps_status="active",
                niche=niche,
                source="google_maps",
                source_query=queries[0],
                scrape_job_id=job.job_id,
                scraped_at=datetime.utcnow(),
                status=CompanyStatus.NEW,
            )
            session.add(company)
            new_leads += 1

        session.commit()

    # Update job status
    with Session(engine) as session:
        job = session.execute(select(ScrapeJob).where(ScrapeJob.job_id == job_id)).scalar_one()
        job.results_count = len(all_results)
        job.new_leads_count = new_leads
        job.status = ScrapeJobStatus.DONE
        job.finished_at = datetime.utcnow()
        session.commit()

    print(f"  Found {len(all_results)} results, {new_leads} new leads")
    return new_leads


def main():
    """Run Milan idraulico test scrape."""
    import yaml

    # Load city data
    with Session(engine) as session:
        milan = session.execute(
            select(City).where(City.name == "Milano")
        ).scalar_one_or_none()

        if not milan:
            print("Milan not found in database. Seeding cities...")
            from scripts.run_scraper import seed_cities
            seed_cities(session)
            milan = session.execute(
                select(City).where(City.name == "Milano")
            ).scalar_one()

    # Run test scrape
    niche = NicheCategory.TRADES
    queries = ["idraulico"]

    new_leads = run_search_job(milan, niche, queries, max_results=5)

    print(f"\n=== Done ===")
    print(f"Total new leads: {new_leads}")


if __name__ == "__main__":
    main()