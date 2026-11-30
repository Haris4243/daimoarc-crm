#!/usr/bin/env python3
"""
Unit tests for scraper JSON parser, normalization, and dedupe logic.
Run with: python -m pytest tests/test_scraper.py -v
"""

import pytest
import csv
import tempfile
from pathlib import Path
from scripts.run_scraper import (
    normalize_phone,
    normalize_website,
    normalize_address,
    detect_website_type,
    parse_json_item,
    dedupe_key,
    ScrapedPlace,
)


class TestPhoneNormalization:
    """Tests for phone number normalization to E.164 format."""

    def test_valid_italian_mobile(self):
        """Test valid Italian mobile number."""
        result = normalize_phone("+39 3XX XXXXXXX")
        assert result is not None
        assert result.startswith("+39")

    def test_valid_italian_landline(self):
        """Test valid Italian landline."""
        result = normalize_phone("02 12345678")
        assert result is not None
        assert result.startswith("+39")

    def test_invalid_phone_returns_none(self):
        """Test invalid phone returns None."""
        result = normalize_phone("not-a-phone")
        assert result is None

    def test_none_returns_none(self):
        """Test None input returns None."""
        result = normalize_phone(None)
        assert result is None

    def test_empty_string_returns_none(self):
        """Test empty string returns None."""
        result = normalize_phone("")
        assert result is None

    def test_italian_mobile_with_spaces(self):
        """Test Italian mobile with various spacing formats."""
        # Use valid Italian mobile format: 3XX XXXXXXX (but with real digits)
        result = normalize_phone("347 1234567")
        assert result is not None
        assert result.startswith("+39")

    def test_italian_with_country_code_prefix(self):
        """Test number already with +39 prefix."""
        result = normalize_phone("+39 02 12345678")
        assert result == "+390212345678"


class TestWebsiteNormalization:
    """Tests for website URL normalization."""

    def test_adds_https_scheme(self):
        """Test that missing scheme gets https:// added."""
        result = normalize_website("example.com")
        assert result == "https://example.com"

    def test_keeps_existing_https(self):
        """Test that https:// is preserved."""
        result = normalize_website("https://example.com")
        assert result == "https://example.com"

    def test_keeps_existing_http(self):
        """Test that http:// is preserved."""
        result = normalize_website("http://example.com")
        assert result == "http://example.com"

    def test_strips_tracking_params(self):
        """Test UTM and tracking parameters are stripped."""
        result = normalize_website("https://example.com/?utm_source=google&fbclid=123&ref=test")
        assert "utm_source" not in result
        assert "fbclid" not in result
        assert "ref" not in result

    def test_strips_fragment(self):
        """Test URL fragments are stripped."""
        result = normalize_website("https://example.com/page#section")
        assert "#" not in result

    def test_removes_trailing_slash(self):
        """Test trailing slash is removed for consistency."""
        result = normalize_website("https://example.com/")
        assert result == "https://example.com"

    def test_lowercases_domain(self):
        """Test domain is lowercased."""
        result = normalize_website("https://Example.COM/Path")
        assert "example.com" in result

    def test_none_returns_none(self):
        """Test None input returns None."""
        result = normalize_website(None)
        assert result is None


class TestAddressNormalization:
    """Tests for address normalization."""

    def test_basic_cleaning(self):
        """Test extra whitespace is removed."""
        result = normalize_address("  Via Roma  123  ", "Milano", "MI")
        assert "Via Roma 123" in result

    def test_adds_city_when_missing(self):
        """Test city is added when not in address."""
        result = normalize_address("Via Roma 123", "Milano", "MI")
        assert "Milano" in result

    def test_adds_province_when_missing(self):
        """Test province is added when not in address."""
        result = normalize_address("Via Roma 123, Milano", "Milano", "MI")
        assert "MI" in result

    def test_does_not_duplicate_city(self):
        """Test city is not duplicated if already present."""
        result = normalize_address("Via Roma 123, Milano", "Milano", "MI")
        assert result.count("Milano") == 1

    def test_empty_address(self):
        """Test empty address returns empty string."""
        result = normalize_address("", "Milano", "MI")
        assert result == ""


class TestWebsiteTypeDetection:
    """Tests for website type and status detection."""

    def test_no_website_no_social(self):
        """Test no website and no social returns 'none'."""
        wtype, wstatus = detect_website_type(None, {})
        assert wtype == "none"
        assert wstatus == "none"

    def test_social_only(self):
        """Test social media only returns 'social_only'."""
        wtype, wstatus = detect_website_type(None, {"facebook": "https://facebook.com/biz"})
        assert wtype == "social_only"
        assert wstatus == "none"

    def test_builder_site_wix(self):
        """Test Wix site detected as builder."""
        wtype, wstatus = detect_website_type("https://business.wixsite.com/site", {})
        assert wtype == "builder_site"
        assert wstatus == "weak"

    def test_builder_site_squarespace(self):
        """Test Squarespace site detected as builder."""
        wtype, wstatus = detect_website_type("https://business.squarespace.com", {})
        assert wtype == "builder_site"
        assert wstatus == "weak"

    def test_builder_site_wordpress_com(self):
        """Test WordPress.com site detected as builder."""
        wtype, wstatus = detect_website_type("https://business.wordpress.com", {})
        assert wtype == "builder_site"
        assert wstatus == "weak"

    def test_booking_platform_facebook(self):
        """Test Facebook page detected as booking platform."""
        wtype, wstatus = detect_website_type("https://facebook.com/business", {})
        assert wtype == "booking_platform_only"
        assert wstatus == "weak"

    def test_booking_platform_instagram(self):
        """Test Instagram page detected as booking platform."""
        wtype, wstatus = detect_website_type("https://instagram.com/business", {})
        assert wtype == "booking_platform_only"
        assert wstatus == "weak"

    def test_own_domain(self):
        """Test custom domain returns own_site."""
        wtype, wstatus = detect_website_type("https://mybusiness.it", {})
        assert wtype == "own_site"
        assert wstatus == "ok"

    def test_italian_booking_platforms(self):
        """Test Italian-specific booking platforms."""
        for domain in [
            "treatwell.it", "booksy.com", "fresha.com", "planity.com",
            "miodottore.it", "doctolib.it", "justeat.it", "deliveroo.it",
            "thefork.it", "quandoo.it", "opentable.it"
        ]:
            wtype, wstatus = detect_website_type(f"https://{domain}/biz", {})
            assert wtype == "booking_platform_only", f"Failed for {domain}"
            assert wstatus == "weak", f"Failed for {domain}"


class TestJsonItemParsing:
    """Tests for JSON item parsing and normalization."""

    def test_parse_minimal_item(self):
        """Test parsing item with minimal required fields."""
        item = {
            "name": "Test Business",
            "address": "Via Roma 123",
            "phone": "+39 02 12345678",
            "website": "https://test.it",
        }
        result = parse_json_item(item, "Milano", "MI", "trades")
        assert result is not None
        assert result.name == "Test Business"
        assert result.phone == "+390212345678"
        assert result.website == "https://test.it"

    def test_parse_full_item(self):
        """Test parsing item with all fields."""
        item = {
            "name": "Full Business",
            "address": "Via Roma 123, Milano",
            "phone": "+39 02 12345678",
            "website": "https://full.it",
            "rating": 4.5,
            "review_count": 100,
            "latitude": 45.4642,
            "longitude": 9.1900,
            "place_id": "ChIJ...",
            "category": "Plumber",
            "maps_url": "https://maps.google.com/...",
            "price_level": 2,
            "opening_hours": ["Mon: 9-18", "Tue: 9-18"],
        }
        result = parse_json_item(item, "Milano", "MI", "trades")
        assert result is not None
        assert result.rating == 4.5
        assert result.review_count == 100
        assert result.latitude == 45.4642
        assert result.longitude == 9.1900
        assert result.place_id == "ChIJ..."
        assert result.category == "Plumber"
        assert result.price_level == 2
        assert result.opening_hours == ["Mon: 9-18", "Tue: 9-18"]

    def test_parse_missing_name_returns_none(self):
        """Test item without name returns None."""
        item = {"address": "Via Roma 123", "phone": "+39 02 12345678"}
        result = parse_json_item(item, "Milano", "MI", "trades")
        assert result is None

    def test_gosom_format_fields(self):
        """Test parsing gosom format with alternate field names."""
        item = {
            "title": "Gosom Business",  # Uses 'title' instead of 'name'
            "address": "Via Torino 15, 20123 Milano",
            "phone": "025555555",
            "web_site": "https://gosom.it",  # Uses 'web_site' instead of 'website'
            "category": ["Plumber"],  # Category is array in gosom
            "review_rating": 4.8,  # Uses 'review_rating' instead of 'rating'
            "review_count": 124,
            "cid": "pid123",  # Uses 'cid' instead of 'place_id'
            "link": "https://maps.google.com/maps?place=1",  # Uses 'link' instead of 'maps_url'
        }
        result = parse_json_item(item, "Milano", "MI", "trades")
        assert result is not None
        assert result.name == "Gosom Business"
        assert result.phone == "+39025555555"  # Normalized with country code
        assert result.website == "https://gosom.it"
        assert result.rating == 4.8
        assert result.review_count == 124
        assert result.place_id == "pid123"
        assert result.maps_url == "https://maps.google.com/maps?place=1"
        assert result.category == "Plumber"  # First element of array

    def test_phone_normalization_in_parse(self):
        """Test phone is normalized during parsing."""
        item = {"name": "Test", "phone": "02 12345678"}
        result = parse_json_item(item, "Milano", "MI", "trades")
        assert result is not None
        assert result.phone == "+390212345678"

    def test_website_normalization_in_parse(self):
        """Test website is normalized during parsing."""
        item = {"name": "Test", "website": "test.it"}
        result = parse_json_item(item, "Milano", "MI", "trades")
        assert result is not None
        assert result.website == "https://test.it"


class TestDedupeKey:
    """Tests for deduplication key generation."""

    def test_place_id_priority(self):
        """Test place_id is highest priority for dedupe key."""
        place = ScrapedPlace(
            name="Test", address="Via Roma", phone="+390212345678",
            website="https://test.it", place_id="ChIJ123"
        )
        key = dedupe_key(place)
        assert key == "place_id:ChIJ123"

    def test_phone_priority(self):
        """Test phone is second priority."""
        place = ScrapedPlace(
            name="Test", address="Via Roma", phone="+390212345678",
            website="https://test.it", place_id=None
        )
        key = dedupe_key(place)
        assert key == "phone:+390212345678"

    def test_domain_priority(self):
        """Test domain is third priority."""
        place = ScrapedPlace(
            name="Test", address="Via Roma", phone=None,
            website="https://test.it", place_id=None
        )
        key = dedupe_key(place)
        assert key == "domain:test.it"

    def test_name_address_fallback(self):
        """Test name+address fallback when no other keys."""
        place = ScrapedPlace(
            name="Test Business", address="Via Roma 123, Milano",
            phone=None, website=None, place_id=None
        )
        key = dedupe_key(place)
        assert key.startswith("name_addr:")
        assert "testbusiness" in key
        assert "viaroma123milano" in key

    def test_special_chars_stripped_in_fallback(self):
        """Test special characters are stripped in fallback key."""
        place = ScrapedPlace(
            name="Test & Co.", address="Via Roma, 123 (Milano)",
            phone=None, website=None, place_id=None
        )
        key = dedupe_key(place)
        assert "&" not in key
        assert "," not in key
        assert "(" not in key
        assert ")" not in key


class TestJsonLinesFileParsing:
    """Integration tests for parsing JSON Lines files from gosom scraper."""

    def test_parse_jsonl_file_with_multiple_rows(self):
        """Test parsing a JSON Lines file with multiple rows."""
        jsonl_content = '''\
{"name":"Business 1","address":"Via Roma 1","phone":"+39 02 1111111","website":"https://biz1.it","rating":4.0,"review_count":50,"latitude":45.4642,"longitude":9.1900,"place_id":"ChIJ1","category":"Plumber","maps_url":"https://maps.google.com/...","price_level":2}
{"name":"Business 2","address":"Via Roma 2","phone":"+39 02 2222222","website":"https://biz2.it","rating":4.5,"review_count":100,"latitude":45.4643,"longitude":9.1901,"place_id":"ChIJ2","category":"Electrician","maps_url":"https://maps.google.com/...","price_level":3}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.jsonl', delete=False) as f:
            f.write(jsonl_content)
            f.flush()
            jsonl_path = Path(f.name)

        try:
            import json
            results = []
            with open(jsonl_path, encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line:
                        item = json.loads(line)
                        place = parse_json_item(item, "Milano", "MI", "trades")
                        if place:
                            results.append(place)

            assert len(results) == 2
            assert results[0].name == "Business 1"
            assert results[1].name == "Business 2"
            assert results[0].phone == "+39021111111"
            assert results[1].phone == "+39022222222"
        finally:
            jsonl_path.unlink()

    def test_parse_jsonl_with_gosom_format_fields(self):
        """Test parsing JSONL with gosom format field names."""
        jsonl_content = '''\
{"title":"Idraulico Milano Centro","address":"Via Torino 15, 20123 Milano","phone":"025555555","web_site":"https://idraulico.it","category":["Plumber"],"review_rating":4.8,"review_count":124,"cid":"pid123","link":"https://maps.google.com/maps?place=1","latitude":45.4642,"longitude":9.1900}
{"title":"Aquapluz Idraulico","address":"Via Brescia 87, 20144 Milano","phone":"027654321","web_site":"https://aquapluz.it","category":["Plumber"],"review_rating":4.6,"review_count":89,"cid":"pid456","link":"https://maps.google.com/maps?place=2","latitude":45.4642,"longitude":9.1900}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.jsonl', delete=False) as f:
            f.write(jsonl_content)
            f.flush()
            jsonl_path = Path(f.name)

        try:
            import json
            results = []
            with open(jsonl_path, encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line:
                        item = json.loads(line)
                        place = parse_json_item(item, "Milano", "MI", "trades")
                        if place:
                            results.append(place)

            assert len(results) == 2
            assert results[0].name == "Idraulico Milano Centro"
            assert results[1].name == "Aquapluz Idraulico"
            assert results[0].phone == "+39025555555"  # Normalized with country code
            assert results[0].rating == 4.8
            assert results[0].place_id == "pid123"
            assert results[0].category == "Plumber"  # First element of array
        finally:
            jsonl_path.unlink()

    def test_parse_jsonl_with_missing_optional_fields(self):
        """Test parsing JSONL where optional fields are missing."""
        jsonl_content = '''\
{"name":"Business 1","address":"Via Roma 1"}
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.jsonl', delete=False) as f:
            f.write(jsonl_content)
            f.flush()
            jsonl_path = Path(f.name)

        try:
            import json
            results = []
            with open(jsonl_path, encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line:
                        item = json.loads(line)
                        place = parse_json_item(item, "Milano", "MI", "trades")
                        if place:
                            results.append(place)

            assert len(results) == 1
            assert results[0].name == "Business 1"
            assert results[0].phone is None
            assert results[0].website is None
            assert results[0].rating is None
        finally:
            jsonl_path.unlink()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])