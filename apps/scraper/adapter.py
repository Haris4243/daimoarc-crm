"""Scraper adapter - simulates Google Maps scraping for local development."""
import asyncio
import csv
import json
import os
import random
import time
from pathlib import Path
from typing import BinaryIO, Optional
from datetime import datetime


class ScraperAdapter:
    """Wrapper around Google Maps scraper binary (Linux only)."""

    def __init__(
        self,
        binary_path: str = "/usr/local/bin/google-maps-scraper",
        results_dir: str = "tmp/scraper-results",
    ):
        self.binary_path = binary_path
        self.results_dir = Path(results_dir)
        self.results_dir.mkdir(parents=True, exist_ok=True)

        # Check if binary exists on Linux
        if os.path.exists(binary_path):
            self.binary_exists = True
        else:
            self.binary_exists = False
            print(f"[WARNING] Scraper binary not found at {binary_path}")
            print(f"   Run: curl -L -o google-maps-scraper https://github.com/gosom/google-maps-scraper/releases/download/v1.30.1/google_maps_scraper-1.30.1-linux-amd64")
            print(f"   sudo cp google-maps-scraper /usr/local/bin/")
            print(f"   Run scraping on Linux/WSL or Oracle VM for real results")

    async def scrape_locations(
        self,
        locations: list[dict],
        output_file: Optional[str] = None,
        delay: float = 0.5,
        use_advanced_search: bool = True,
    ) -> BinaryIO:
        """
        Scrape locations using Google Maps scraper.

        For local Windows dev, this returns mock data simulating scratchpad/mock results.
        For Linux/WSL, this just calls the binary.
        """
        # On Windows → return mock data
        if os.name == "nt" or not self.binary_exists:
            return await self._scrape_mock(locations, output_file)

        # On Linux → call actual binary
        if not output_file:
            output_file = self.results_dir / f"scrape_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        else:
            output_file = Path(output_file)

        return await self._scrape_binary(locations, str(output_file), delay)

    async def _scrape_mock(
        self,
        locations: list[dict],
        output_file: Optional[Path],
    ) -> BinaryIO:
        """Generate mock scraping results for Windows development.

        Output format: JSON Lines (one business per line) matching gosom/google-maps-scraper.
        """
        mock_places = []
        for i, loc in enumerate(locations):
            city = loc["city"]
            niche = loc["niche"]
            # Generate realistic Italian business names
            business_names = {
                "home_trades": ["Ferrari", "Bianchi", "Rossi", "Verdi", "Marroni"],
                "beauty": ["Glamour", "Beauty", "Style", "Charm", "Lusso"],
                "restaurants": ["Da Mario", "La Trattoria", "Osteria", "Pizzeria", "Ristorante"],
                "shops": ["Moda", "Arte", "Casa", "Design", "Express"],
                "clinics": ["Sanità", "Medicina", "Centro", "Studio", "Clinico"],
            }
            owner = random.choice(business_names.get(niche, ["Daimo", "Rossi", "Bianchi", "Verdi"]))

            mock_places.append({
                "name": f"{owner} {city} {niche.replace('_', ' ').title()}",
                "title": f"{owner} {city} {niche.replace('_', ' ').title()}",
                "address": f"Via Roma {i + 1}, {city}, Italy",
                "phone": f"+39 {random.randint(3, 9)}{random.randint(100, 999)} {random.randint(100000, 999999)}",
                "website": f"https://www.{owner.lower()}{city.lower()}{i}.it",
                "web_site": f"https://www.{owner.lower()}{city.lower()}{i}.it",
                "rating": round(random.uniform(3.5, 5.0), 1),
                "review_count": random.randint(15, 300),
                "category": [niche.replace('_', ' ')],
                "price_level": random.randint(1, 3),
                "place_id": f"test_place_{i}_{city.lower()}",
                "link": f"https://maps.google.com/place/test_{i}_{city.lower()}",
                "maps_url": f"https://maps.google.com/place/test_{i}_{city.lower()}",
                "source": "google_maps/mock",
            })

        if not mock_places:
            raise ValueError("No valid locations to scrape")

        # Write as JSON Lines (matches gosom output format)
        output_file = output_file or self.results_dir / f"mock_scrape_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(output_file, "w", encoding="utf-8") as f:
            for place in mock_places:
                f.write(json.dumps(place, ensure_ascii=False) + "\n")

        print(f"[OK] Generated {len(mock_places)} mock places: {output_file.name}")
        return open(output_file, "rb")

    async def _scrape_binary(
        self,
        locations: list[dict],
        output_file: str,
        delay: float,
    ) -> BinaryIO:
        """Call actual Google Maps scraper binary for Linux."""
        cmd = [self.binary_path, "-run-file"]

        # Build locations file
        locations_path = self.results_dir / f"locations_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        with open(locations_path, "w", encoding="utf-8") as f:
            for loc in locations:
                f.write(f"{loc['query']}\n")

        cmd.extend([str(locations_path), output_file])

        print(f"[RUNNING] Scraper: {' '.join(cmd)}")

        # Run binary
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        stdout, stderr = await process.communicate()

        if process.returncode != 0:
            print(f"[FAILED] Scraper error: {stderr.decode('utf-8')}")
            raise RuntimeError(f"Scraper returned {process.returncode}")

        print(f"[OK] Scraper completed: {output_file}")

        # Wait between batches (respect rate limits)
        time.sleep(delay)

        return open(output_file, "rb")

    def get_supported_niches(self) -> list[str]:
        """Return list of supported niche types."""
        return [
            "home_trades",
            "beauty",
            "restaurants",
            "shops",
            "clinics",
            "gyms",
            "insurance",
        ]

    def get_supported_cities(self) -> list[str]:
        """Return list of supported Italian cities."""
        return [
            "milan",
            "rome",
            "turin",
            "naples",
            "bologna",
            "florida",
            "palermo",
            "genoa",
            "venice",
            "verona",
            "florence",
            "parma",
            "lugano",
            "brescia",
            "catania",
        ]

    def validate_location(self, location: dict) -> tuple[bool, Optional[str]]:
        """
        Validate location format.
        Returns (is_valid, error_message).
        """
        required_fields = ["city", "niche", "query"]

        for field in required_fields:
            if field not in location or not location[field]:
                return False, f"Missing required field: {field}"

        if location["city"].lower() not in self.get_supported_cities():
            return False, f"City '{location['city']}' not supported"

        if location["niche"].lower() not in self.get_supported_niches():
            return False, f"Niche '{location['niche']}' not supported"

        return True, None


# Global singleton
_scraper_adapter: Optional[ScraperAdapter] = None


def get_scraper_adapter() -> ScraperAdapter:
    """Get or create ScraperAdapter instance."""
    global _scraper_adapter
    if _scraper_adapter is None:
        _scraper_adapter = ScraperAdapter()
    return _scraper_adapter