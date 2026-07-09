"""CLI tests for swoop-hotels using Click's CliRunner."""

from __future__ import annotations

import json
from datetime import date, timedelta
from unittest.mock import patch

from click.testing import CliRunner

from swoop_hotels import (
    Hotel,
    HotelProvider,
    HotelReview,
    HotelReviewsResult,
    HotelSearchResult,
)
from swoop_hotels.cli import main


def _make_hotel_result() -> HotelSearchResult:
    return HotelSearchResult(
        query="New York",
        destination_name="New York",
        currency="USD",
        is_complete=False,
        hotels=[
            Hotel(
                hotel_id="hotel-1",
                name="HI New York City Hostel",
                price=65,
                total_price=130,
                currency="USD",
                rating=4.4,
                review_count=4584,
                hotel_class=3,
                distance="3.5 mi away",
                booking_token="hotel-token-1",
            ),
            Hotel(
                hotel_id="hotel-2",
                name="Second Test Hotel",
                price=120,
                total_price=240,
                currency="USD",
            ),
        ],
    )


def _make_priced_hotel() -> Hotel:
    return Hotel(
        hotel_id="hotel-1",
        name="HI New York City Hostel",
        currency="USD",
        booking_token="hotel-token-1",
        providers=[
            HotelProvider(
                name="Booking.com",
                price=70,
                total_price=140,
                currency="USD",
                url="https://example.com/book",
                room_name="Private room",
                is_free_cancellation=True,
            )
        ],
    )


def _make_reviews_result() -> HotelReviewsResult:
    return HotelReviewsResult(
        hotel_token="hotel-token-1",
        reviews=[
            HotelReview(
                source="Google",
                author="A. Guest",
                rating=5,
                max_rating=5,
                relative_date="a month ago",
                text="Clean and close to transit.",
            )
        ],
    )


class TestMainGroup:
    def test_help_lists_hotel_commands(self):
        runner = CliRunner()
        result = runner.invoke(main, ["--help"])
        assert result.exit_code == 0
        assert "search" in result.output
        assert "prices" in result.output
        assert "reviews" in result.output

    def test_version(self):
        runner = CliRunner()
        result = runner.invoke(main, ["--version"])
        assert result.exit_code == 0
        assert "swoop-hotels" in result.output


class TestSearchCommand:
    @patch("swoop_hotels.hotels")
    def test_search_json_output_and_options(self, mock_hotels):
        mock_hotels.return_value = _make_hotel_result()
        # Use future dates so the past-date warning doesn't bleed into stdout.
        check_in = (date.today() + timedelta(days=30)).isoformat()
        check_out = (date.today() + timedelta(days=32)).isoformat()
        runner = CliRunner()
        result = runner.invoke(main, [
            "search", "New York", check_in, check_out,
            "--include-booking-tokens", "--token-enrichment-limit", "1",
            "--sort", "rating", "--min-rating", "4",
            "--max-total-price", "250", "--require-booking-token",
            "--hotel-class", "3", "--amenity", "free-wifi",
            "--property-type", "hostels", "--pool", "--free-cancellation",
            "--brand", "hyatt", "--special-offers", "--eco-certified",
            "--child-age", "9", "-o", "json", "-q",
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["query"]["text"] == "New York"
        assert data["is_complete"] is False
        assert data["hotels"][0]["booking_token"] == "hotel-token-1"
        args, kwargs = mock_hotels.call_args
        assert args == ("New York", check_in, check_out)
        assert kwargs["include_booking_tokens"] is True
        assert kwargs["token_enrichment_limit"] == 1
        assert kwargs["child_ages"] == [9]
        assert kwargs["sort_by"] == "rating"
        assert kwargs["min_rating"] == 4.0
        assert kwargs["max_total_price"] == 250
        assert kwargs["hotel_classes"] == [3]
        assert kwargs["amenities"] == ["free_wifi"]
        assert kwargs["property_types"] == ["hostels"]
        assert kwargs["brands"] == ["hyatt"]
        assert kwargs["has_pool"] is True
        assert kwargs["free_cancellation"] is True
        assert kwargs["special_offers"] is True
        assert kwargs["eco_certified"] is True
        assert kwargs["require_booking_token"] is True

    @patch("swoop_hotels.hotels")
    def test_search_brief_output(self, mock_hotels):
        mock_hotels.return_value = _make_hotel_result()
        check_in = (date.today() + timedelta(days=30)).isoformat()
        check_out = (date.today() + timedelta(days=32)).isoformat()
        runner = CliRunner()
        result = runner.invoke(main, [
            "search", "New York", check_in, check_out,
            "-o", "brief", "-q",
        ])

        assert result.exit_code == 0
        assert "$130" in result.output
        assert "HI New York City Hostel" in result.output
        assert "token" in result.output

    @patch("swoop_hotels.hotels")
    def test_search_no_results(self, mock_hotels):
        mock_hotels.return_value = HotelSearchResult(query="Nowhere", hotels=[])
        check_in = (date.today() + timedelta(days=30)).isoformat()
        check_out = (date.today() + timedelta(days=32)).isoformat()
        runner = CliRunner()
        result = runner.invoke(main, [
            "search", "Nowhere", check_in, check_out, "-q",
        ])

        assert result.exit_code == 1
        assert "No hotels found" in result.stderr


class TestPricesCommand:
    @patch("swoop_hotels.hotel_prices")
    def test_prices_json_output(self, mock_prices):
        mock_prices.return_value = _make_priced_hotel()
        runner = CliRunner()
        result = runner.invoke(main, [
            "prices", "hotel-token-1",
            "--query", "HI New York City Hostel",
            "--check-in", "2026-06-01",
            "--check-out", "2026-06-03",
            "-o", "json", "-q",
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["booking_token"] == "hotel-token-1"
        assert data["providers"][0]["name"] == "Booking.com"
        assert data["providers"][0]["total_price"] == 140
        args, kwargs = mock_prices.call_args
        assert args == ("hotel-token-1",)
        assert kwargs["query"] == "HI New York City Hostel"

    @patch("swoop_hotels.hotel_prices")
    def test_prices_brief_output(self, mock_prices):
        mock_prices.return_value = _make_priced_hotel()
        runner = CliRunner()
        result = runner.invoke(main, [
            "prices", "hotel-token-1",
            "--check-in", "2026-06-01",
            "--check-out", "2026-06-03",
            "-o", "brief", "-q",
        ])

        assert result.exit_code == 0
        assert "$140" in result.output
        assert "Booking.com" in result.output


class TestReviewsCommand:
    @patch("swoop_hotels.hotel_reviews")
    def test_reviews_json_output(self, mock_reviews):
        mock_reviews.return_value = _make_reviews_result()
        runner = CliRunner()
        result = runner.invoke(main, [
            "reviews", "hotel-token-1", "-o", "json", "-q",
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["hotel_token"] == "hotel-token-1"
        assert data["reviews"][0]["source"] == "Google"
        assert data["reviews"][0]["text"] == "Clean and close to transit."

    @patch("swoop_hotels.hotel_reviews")
    def test_reviews_no_results(self, mock_reviews):
        mock_reviews.return_value = HotelReviewsResult(hotel_token="hotel-token-1", reviews=[])
        runner = CliRunner()
        result = runner.invoke(main, [
            "reviews", "hotel-token-1", "-q",
        ])

        assert result.exit_code == 1
        assert "No hotel reviews found" in result.stderr
