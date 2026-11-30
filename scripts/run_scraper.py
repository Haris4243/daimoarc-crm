#!/usr/bin/env python3
"""
Scraper runner for DaimoArc.
Wraps google-maps-scraper Go binary, parses JSON output, normalizes and deduplicates data.
"""

import os
import sys
import csv
import json
import uuid
import shutil
import subprocess
import phonenumbers
import re
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any
from dataclasses import dataclass
from urllib.parse import urlparse

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from apps.api.models import (
    Base, Company, City, ScrapeJob, ScrapeJobStatus, NicheCategory,
    WebsiteType, WebsiteStatus, CompanyStatus, CompanySize
)
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

# Configuration
SCRAPER_BINARY = os.getenv("GOOGLE_MAPS_SCRAPER_BINARY", "google-maps-scraper")
OUTPUT_DIR = Path("tmp/scraper_output")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Database - use same path as apps/api/database.py
from pathlib import Path
DB_PATH = Path(__file__).parent.parent / "daimo.db"
_DEFAULT_DB_URL = f"sqlite:///{DB_PATH.as_posix()}?check_same_thread=False"
_db_url = os.getenv("DATABASE_URL", "")
# Use default URL if env var is not set or is an invalid async dialect
DATABASE_URL = _DEFAULT_DB_URL if not _db_url or "aiosqlite" not in _db_url else _db_url
engine = create_engine(DATABASE_URL, echo=False)

# Italian phone regex (simplified - we use phonenumbers library)
ITALY_COUNTRY_CODE = "IT"


@dataclass
class ScrapedPlace:
    """Normalized scraped place data."""
    name: str
    address: str
    phone: Optional[str]
    website: Optional[str]
    rating: Optional[float] = None
    review_count: Optional[int] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    place_id: Optional[str] = None
    category: Optional[str] = None
    maps_url: Optional[str] = None
    price_level: Optional[int] = None
    opening_hours: Optional[List[str]] = None


def normalize_phone(phone: Optional[str]) -> Optional[str]:
    """Normalize phone to E.164 format (+39XXXXXXXXXX)."""
    if not phone:
        return None
    try:
        parsed = phonenumbers.parse(phone, ITALY_COUNTRY_CODE)
        if phonenumbers.is_valid_number(parsed):
            return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    except phonenumbers.NumberParseException:
        pass
    return None


def normalize_website(url: Optional[str]) -> Optional[str]:
    """Normalize website URL - strip tracking params, ensure scheme."""
    if not url:
        return None
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    try:
        parsed = urlparse(url)
        # Remove common tracking params
        clean_query = "&".join(
            p for p in parsed.query.split("&")
            if not p.startswith(("utm_", "fbclid", "gclid", "ref", "source"))
        )
        normalized = parsed._replace(query=clean_query, fragment="").geturl()
        # Remove trailing slash for consistency
        if normalized.endswith("/"):
            normalized = normalized[:-1]
        return normalized.lower()
    except Exception:
        return url.lower()


def normalize_address(address: str, city: str, province: str) -> str:
    """Normalize address - basic cleaning."""
    if not address:
        return ""
    # Remove extra whitespace, standardize
    addr = " ".join(address.split())
    # Add city/province if not present (basic heuristic)
    city_present = city.lower() in addr.lower()
    # Check for province as whole word (abbreviation like "MI", "RM", "NA")
    province_present = bool(re.search(rf'\b{re.escape(province.lower())}\b', addr.lower()))
    if not city_present and not province_present:
        addr = f"{addr}, {city} ({province})"
    elif city_present and not province_present:
        addr = f"{addr} ({province})"
    return addr


def detect_website_type(website: Optional[str], social_urls: Dict[str, Optional[str]]) -> tuple[str, str]:
    """Detect website type and status per BRIEF logic."""
    if not website:
        # Check social only
        has_social = any(social_urls.values())
        if has_social:
            return "social_only", "none"
        return "none", "none"

    domain = urlparse(website).netloc.lower()

    # Builder sites
    builder_domains = [
        "wixsite.com", "wix.com", "squarespace.com", "weebly.com",
        "wordpress.com", "webflow.io", "carrd.co", "strikingly.com",
        "site123.com", "jimdo.com", "googlesites.com", "sites.google.com"
    ]
    if any(b in domain for b in builder_domains):
        return "builder_site", "weak"

    # Booking platforms
    booking_domains = [
        "facebook.com", "instagram.com", "linkedin.com",
        "treatwell.it", "booksy.com", "fresha.com", "planity.com",
        "miodottore.it", "doctolib.it", "prenotaonline.it",
        "justeat.it", "deliveroo.it", "glovoapp.com",
        "thefork.it", "quandoo.it", "opentable.it"
    ]
    if any(b in domain for b in booking_domains):
        return "booking_platform_only", "weak"

    # Has own domain
    return "own_site", "ok"  # Will be refined by audit later


def extract_social_urls(row: Dict[str, str]) -> Dict[str, Optional[str]]:
    """Extract social media URLs from row."""
    social = {}
    for platform in ["facebook", "instagram", "linkedin", "twitter", "youtube", "tiktok"]:
        val = row.get(f"{platform}_url") or row.get(f"{platform}") or row.get(platform)
        social[platform] = normalize_website(val) if val else None
    return social


def parse_json_item(item: Dict, city_name: str, province: str, niche: str) -> Optional[ScrapedPlace]:
    """Parse and normalize a single item from google-maps-scraper JSON output.

    Handles both gosom/google-maps-scraper format and fallback formats.
    gosom format: title, web_site, phone, category (array), review_rating, review_count, cids, link, latitude, longitude
    Standard format: name, website, phone, category (string), rating, review_count, place_id, maps_url, latitude, longitude
    """
    # Required fields - handle different field names
    name = item.get("title", "").strip() if isinstance(item.get("title"), str) else ""
    if not name:
        name = item.get("name", "").strip() if isinstance(item.get("name"), str) else ""
    if not name:
        return None

    address = item.get("address", "").strip() if isinstance(item.get("address"), str) else ""

    # Phone - handle various formats
    phone_raw = item.get("phone")
    if phone_raw is not None:
        phone = str(phone_raw).strip() if not isinstance(phone_raw, str) else phone_raw.strip()
        phone = phone if phone.startswith("+39") or phone.startswith("39") else f"+39{phone}" if phone else None
    else:
        phone = None

    # Website - handle web_site (gosom) vs website
    website_raw = item.get("web_site") or item.get("website")
    website = website_raw.strip() if isinstance(website_raw, str) else None
    if website and not website.startswith(("http://", "https://")):
        website = "https://" + website

    # Rating - handle review_rating (gosom) vs rating
    rating = None
    if "review_rating" in item:
        try:
            rating = float(item["review_rating"])
        except (ValueError, TypeError):
            pass
    elif "rating" in item:
        try:
            rating = float(item["rating"])
        except (ValueError, TypeError):
            pass

    # Review count
    review_count = None
    rc = item.get("review_count") or item.get("reviews")
    if rc is not None:
        try:
            review_count = int(rc)
        except (ValueError, TypeError):
            pass

    # Latitude/longitude
    latitude = None
    if "latitude" in item and item["latitude"] is not None:
        try:
            latitude = float(item["latitude"])
        except (ValueError, TypeError):
            pass

    longitude = None
    if "longitude" in item and item["longitude"] is not None:
        try:
            longitude = float(item["longitude"])
        except (ValueError, TypeError):
            pass
    # Handle potential typo in gosom output
    elif "longtitude" in item and item["longtitude"] is not None:
        try:
            longitude = float(item["longtitude"])
        except (ValueError, TypeError):
            pass

    # Place ID - gosom uses cids field
    place_id = item.get("cid", "").strip() if isinstance(item.get("cid"), str) else None
    if not place_id:
        place_id = item.get("place_id", "").strip() if isinstance(item.get("place_id"), str) else None
    if place_id == "":
        place_id = None

    # Category - gosom returns array, handle both
    category_raw = item.get("category")
    if isinstance(category_raw, list) and category_raw:
        category = category_raw[0] if category_raw else None
        if isinstance(category, str):
            category = category.strip()
    elif isinstance(category_raw, str):
        category = category_raw.strip()
    else:
        category = None

    # Maps URL - gosom uses 'link' field
    maps_url = item.get("link", "").strip() or item.get("maps_url", "").strip() or item.get("url", "").strip() or None

    price_level = item.get("price_level")

    # Opening hours
    opening_hours_raw = item.get("open_hours") or item.get("opening_hours") or item.get("hours")
    opening_hours = None
    if opening_hours_raw:
        if isinstance(opening_hours_raw, list):
            opening_hours = opening_hours_raw
        elif isinstance(opening_hours_raw, str):
            try:
                opening_hours = json.loads(opening_hours_raw)
            except json.JSONDecodeError:
                opening_hours = [h.strip() for h in opening_hours_raw.split(";") if h.strip()]

    # Normalize
    phone_e164 = normalize_phone(phone) if phone else None
    website_norm = normalize_website(website) if website else None
    address_norm = normalize_address(address, city_name, province)

    return ScrapedPlace(
        name=name,
        address=address_norm,
        phone=phone_e164,
        website=website_norm,
        rating=rating,
        review_count=review_count,
        latitude=latitude,
        longitude=longitude,
        place_id=place_id,
        category=category,
        maps_url=maps_url,
        price_level=price_level,
        opening_hours=opening_hours,
    )


def dedupe_key(place: ScrapedPlace) -> str:
    """Generate deduplication key for a place."""
    # Priority: place_id > phone > domain > name+address
    if place.place_id:
        return f"place_id:{place.place_id}"
    if place.phone:
        return f"phone:{place.phone}"
    if place.website:
        domain = urlparse(place.website).netloc.lower()
        return f"domain:{domain}"
    # Fallback: normalized name + address
    name_norm = re.sub(r"[^a-z0-9]", "", place.name.lower())
    addr_norm = re.sub(r"[^a-z0-9]", "", place.address.lower())
    return f"name_addr:{name_norm}:{addr_norm}"


def company_exists(session: Session, place: ScrapedPlace) -> Optional[Company]:
    """Check if company already exists using dedupe keys."""
    # Check place_id
    if place.place_id:
        existing = session.execute(
            select(Company).where(Company.google_place_id == place.place_id)
        ).scalar_one_or_none()
        if existing:
            return existing

    # Check phone
    if place.phone:
        existing = session.execute(
            select(Company).where(Company.phone_e164 == place.phone)
        ).scalar_one_or_none()
        if existing:
            return existing

    # Check domain
    if place.website:
        domain = urlparse(place.website).netloc.lower()
        existing = session.execute(
            select(Company).where(Company.domain == domain)
        ).scalar_one_or_none()
        if existing:
            return existing

    return None


def upsert_company(session: Session, place: ScrapedPlace, city: City, niche: NicheCategory,
                   scrape_job: ScrapeJob, source_query: str) -> Company:
    """Insert or update company from scraped data."""
    existing = company_exists(session, place)

    if existing:
        # Update existing
        existing.updated_at = datetime.utcnow()
        existing.scraped_at = datetime.utcnow()
        existing.scrape_job_id = scrape_job.id
        existing.source_query = source_query
        # Update fields if we have better data
        if place.rating and (not existing.google_rating or place.rating > existing.google_rating):
            existing.google_rating = place.rating
        if place.review_count and (not existing.google_review_count or place.review_count > existing.google_review_count):
            existing.google_review_count = place.review_count
        if place.price_level:
            existing.price_level = place.price_level
        if place.opening_hours:
            existing.opening_hours_json = {"hours": place.opening_hours}
        if place.website:
            existing.website_url = place.website
        if place.maps_url:
            existing.maps_url = place.maps_url
        if place.latitude and place.longitude:
            existing.lat = place.latitude
            existing.lng = place.longitude
        if place.category:
            existing.maps_category = place.category
        session.flush()
        return existing

    # Create new company
    website_type, website_status = detect_website_type(place.website, {})

    # Extract social URLs
    social_urls = {}
    if place.website and "facebook.com" in place.website:
        social_urls["facebook"] = place.website
    elif place.website and "instagram.com" in place.website:
        social_urls["instagram"] = place.website
    elif place.website and "linkedin.com" in place.website:
        social_urls["linkedin"] = place.website

    # Estimate size from review count
    if place.review_count is None:
        size = "solo"
    elif place.review_count < 50:
        size = "solo"
    elif place.review_count < 200:
        size = "micro"
    else:
        size = "small"

    company = Company(
        business_name=place.name,
        address=place.address,
        city=city.name,
        province=city.province,
        region=city.region,
        lat=place.latitude,
        lng=place.longitude,
        phone_e164=place.phone,
        website_url=place.website,
        website_type=WebsiteType(website_type),
        website_status=WebsiteStatus(website_status),
        google_place_id=place.place_id,
        maps_url=place.maps_url,
        domain=urlparse(place.website).netloc.lower() if place.website else None,
        google_rating=place.rating,
        google_review_count=place.review_count,
        price_level=place.price_level,
        opening_hours_json={"hours": place.opening_hours} if place.opening_hours else None,
        maps_category=place.category,
        maps_status="active",
        niche=niche,
        size_estimate=CompanySize(size),
        source="google_maps",
        source_query=source_query,
        scrape_job_id=scrape_job.id,
        scraped_at=datetime.utcnow(),
        facebook_url=social_urls.get("facebook"),
        instagram_url=social_urls.get("instagram"),
        linkedin_url=social_urls.get("linkedin"),
        status=CompanyStatus.NEW,
    )

    session.add(company)
    session.flush()
    return company


def create_queries_file(queries: List[str], queries_file: Path) -> None:
    """Create a queries.txt file for gosom binary input."""
    with open(queries_file, 'w', encoding='utf-8') as f:
        for query in queries:
            f.write(f"{query}\n")


def run_scraper_binary(query: str, city: str, output_file: Path, max_results: int = 20) -> bool:
    """Run the google-maps-scraper Go binary.

    GOSOM CLI usage:
    ./google-maps-scraper -input queries.txt -results results.jsonl -json -depth 1 -exit-on-inactivity 3m

    The binary outputs JSON Lines format (one business per line) with -json flag.

    Args:
        query: Search query (e.g., "idraulico")
        city: City name (e.g., "Milano")
        output_file: Path to save output JSON Lines
        max_results: Maximum results to return

    Returns:
        True if output file was created successfully
    """
    queries_file = None
    try:
        # Combined query format: "query city" for gosom
        combined_query = f"{query} {city}"

        # Create temporary queries file
        queries_file = output_file.parent / f"queries_{output_file.stem}.txt"
        create_queries_file([combined_query], queries_file)

        # Output file path - gosom expects the path to the output file
        output_path = str(output_file)

        cmd = [
            SCRAPER_BINARY,
            "-input", str(queries_file),
            "-results", output_path,
            "-json",
            "-depth", "1",
            "-exit-on-inactivity", "3m",
        ]

        print(f"Running: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)

        if result.returncode != 0:
            print(f"Scraper error (code {result.returncode}): {result.stderr}")
            return False

        print(f"Scraper stdout: {result.stdout[:500] if result.stdout else '(empty)'}")

        # Check if output file was created
        success = output_file.exists() and output_file.stat().st_size > 0
        if success:
            print(f"Scraper output saved to: {output_file}")
            print(f"Output size: {output_file.stat().st_size} bytes")
        else:
            print(f"Output file not created or empty")
        return success

    except subprocess.TimeoutExpired:
        print("Scraper timed out")
        return False
    except FileNotFoundError:
        print(f"Scraper binary not found: {SCRAPER_BINARY}")
        print("Download ARM64 binary from: https://github.com/gosom/google-maps-scraper/releases")
        return False
    except Exception as e:
        print(f"Scraper error: {e}")
        return False
    finally:
        # Clean up queries file
        if queries_file and queries_file.exists():
            try:
                queries_file.unlink()
            except Exception:
                pass


def load_cities_from_yaml() -> List[City]:
    """Load cities from config/cities.yaml."""
    import yaml
    cities_path = Path(__file__).parent.parent / "config" / "cities.yaml"
    with open(cities_path) as f:
        data = yaml.safe_load(f)

    cities = []
    for c in data.get("cities", []):
        city = City(
            id=str(uuid.uuid4()),
            name=c["name"],
            province=c["province"],
            region=c["region"],
            population=c["population"],
            lat=c["lat"],
            lng=c["lng"],
            priority_rank=c["priority_rank"],
        )
        cities.append(city)
    return cities


def load_keywords_from_yaml() -> Dict:
    """Load niche keywords from config/keywords.yaml."""
    import yaml
    keywords_path = Path(__file__).parent.parent / "config" / "keywords.yaml"
    with open(keywords_path) as f:
        return yaml.safe_load(f)


def seed_cities(session: Session) -> int:
    """Seed cities table if empty."""
    existing = session.execute(select(City)).first()
    if existing:
        print("Cities already seeded")
        return 0

    cities = load_cities_from_yaml()
    session.add_all(cities)
    session.commit()
    print(f"Seeded {len(cities)} cities")
    return len(cities)


def create_scrape_jobs(session: Session, city: City, niche: NicheCategory, queries: List[str]) -> List[ScrapeJob]:
    """Create scrape jobs for city × niche × query combinations."""
    jobs = []
    for query in queries:
        # Check if job already exists
        existing = session.execute(
            select(ScrapeJob).where(
                ScrapeJob.city == city.name,
                ScrapeJob.niche == niche,
                ScrapeJob.query_text == query
            )
        ).scalar_one_or_none()

        if existing:
            if existing.status in (ScrapeJobStatus.PENDING, ScrapeJobStatus.FAILED):
                jobs.append(existing)
            continue

        job = ScrapeJob(
            city=city.name,
            niche=niche,
            query_text=query,
            status=ScrapeJobStatus.PENDING,
        )
        session.add(job)
        jobs.append(job)

    session.flush()
    return jobs


def process_scrape_job(session: Session, job: ScrapeJob, city: City, max_results: int = 20) -> int:
    """Process a single scrape job."""
    print(f"\nProcessing job: {city.name} × {job.niche.value} × '{job.query_text}'")

    job.status = ScrapeJobStatus.RUNNING
    job.started_at = datetime.utcnow()
    job.attempts += 1
    session.commit()

    output_file = OUTPUT_DIR / f"{job.id}.json"

    success = run_scraper_binary(job.query_text, city.name, output_file, max_results)

    if not success:
        job.status = ScrapeJobStatus.FAILED
        job.finished_at = datetime.utcnow()
        job.error = "Scraper binary failed or produced no output"
        session.commit()
        return 0

    # Parse JSON Lines output (binary outputs JSON Lines format, one object per line)
    new_leads = 0
    total_rows = 0

    try:
        items = []
        with open(output_file, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        items.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue

        if not items:
            print("  No valid JSON objects found in output")
            job.status = ScrapeJobStatus.FAILED
            job.finished_at = datetime.utcnow()
            job.error = "No valid JSON objects in scraper output"
            session.commit()
            return 0

        for item in items:
            total_rows += 1
            place = parse_json_item(item, city.name, city.province, job.niche.value)
            if not place:
                continue

            # Detect website type and social URLs
            social_urls = extract_social_urls(item)
            website_type, website_status = detect_website_type(place.website, social_urls)

            company = upsert_company(session, place, city, job.niche, job, job.query_text)
            if company:
                new_leads += 1

        job.results_count = total_rows
        job.new_leads_count = new_leads
        job.status = ScrapeJobStatus.DONE
        job.finished_at = datetime.utcnow()
        session.commit()

        print(f"  Parsed {total_rows} items, {new_leads} new leads")
        return new_leads

    except json.JSONDecodeError as e:
        job.status = ScrapeJobStatus.FAILED
        job.finished_at = datetime.utcnow()
        job.error = f"JSON parse error: {e}"
        session.commit()
        print(f"  Error parsing JSON: {e}")
        return 0
    except Exception as e:
        job.status = ScrapeJobStatus.FAILED
        job.finished_at = datetime.utcnow()
        job.error = str(e)
        session.commit()
        print(f"  Error processing output: {e}")
        return 0


def main():
    """Main entry point for scraper runner."""
    import argparse

    parser = argparse.ArgumentParser(description="Run Google Maps scraper for DaimoArc")
    parser.add_argument("--city", help="Specific city to scrape (default: all priority cities)")
    parser.add_argument("--niche", help="Specific niche to scrape (default: all)")
    parser.add_argument("--max-results", type=int, default=20, help="Max results per query")
    parser.add_argument("--priority-limit", type=int, default=10, help="Only top N priority cities")
    parser.add_argument("--seed-only", action="store_true", help="Only seed cities, don't scrape")
    parser.add_argument("--list-jobs", action="store_true", help="List pending jobs")
    args = parser.parse_args()

    with Session(engine) as session:
        # Seed cities
        seed_cities(session)

        if args.seed_only:
            return

        # Load keywords
        keywords = load_keywords_from_yaml()
        niche_keywords = keywords.get("niche_keywords", {})

        # Determine which niches to scrape
        niches_to_scrape = []
        if args.niche:
            try:
                niches_to_scrape = [NicheCategory(args.niche)]
            except ValueError:
                print(f"Invalid niche: {args.niche}")
                return
        else:
            niches_to_scrape = list(NicheCategory)

        # Get cities
        query = select(City).order_by(City.priority_rank)
        if args.priority_limit:
            query = query.limit(args.priority_limit)
        if args.city:
            query = query.where(City.name == args.city)

        cities = session.execute(query).scalars().all()

        if args.list_jobs:
            # List pending/failed jobs
            for city in cities:
                for niche in niches_to_scrape:
                    jobs = session.execute(
                        select(ScrapeJob).where(
                            ScrapeJob.city == city.name,
                            ScrapeJob.niche == niche,
                            ScrapeJob.status.in_([ScrapeJobStatus.PENDING, ScrapeJobStatus.FAILED])
                        )
                    ).scalars().all()
                    for job in jobs:
                        print(f"  {city.name} ({city.province}) × {niche.value} × '{job.query_text}' [{job.status.value}]")
            return

        # Create and process jobs
        total_new = 0
        for city in cities:
            for niche in niches_to_scrape:
                niche_data = niche_keywords.get(niche.value, {})
                queries = niche_data.get("queries", [niche.value])

                jobs = create_scrape_jobs(session, city, niche, queries)

                for job in jobs:
                    if job.status in (ScrapeJobStatus.PENDING, ScrapeJobStatus.FAILED):
                        new_leads = process_scrape_job(session, job, city, args.max_results)
                        total_new += new_leads

        print(f"\n=== Done ===")
        print(f"Total new leads: {total_new}")


if __name__ == "__main__":
    main()