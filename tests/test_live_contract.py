"""Live contract tests for swoop-hotels — hit the real Google Travel API.

Run with ``make test-live`` or ``pytest -m live`` (deselected by default). Set
``SWOOP_LIVE_ARTIFACT_DIR`` to dump decoded summaries for inspection.
"""

from __future__ import annotations

import json
import os
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

import swoop_hotels

pytestmark = pytest.mark.live


def _future_date(days: int) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


def _record_json_artifact(name: str, payload: Any) -> None:
    artifact_dir = os.environ.get("SWOOP_LIVE_ARTIFACT_DIR")
    if not artifact_dir:
        return
    root = Path(artifact_dir)
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{name}.json").write_text(json.dumps(payload, indent=2, sort_keys=True))


class TestHotelsContract:
    def test_selected_hotel_prices_and_reviews_parseable_and_artifacted(self):
        check_in = _future_date(30)
        check_out = _future_date(32)
        transport = swoop_hotels.TransportConfig(timeout=30, retries=1)

        result = swoop_hotels.hotels(
            "HI New York City Hostel",
            check_in,
            check_out,
            transport=transport,
        )

        assert result.hotels, "Expected at least one live hotel result"
        assert result.is_complete is True

        hotel = result.hotels[0]
        assert hotel.name == "HI New York City Hostel"
        assert hotel.booking_token, "Expected selected hotel search to expose a pricing token"
        assert hotel.price is not None and hotel.price > 0

        priced = swoop_hotels.hotel_prices(
            hotel.booking_token,
            query=hotel.name,
            check_in=check_in,
            check_out=check_out,
            transport=transport,
        )
        assert priced.name == hotel.name
        assert priced.booking_token == hotel.booking_token
        assert priced.providers, "Expected at least one live hotel provider"
        assert any(provider.url for provider in priced.providers)
        assert all(provider.price is None or provider.price > 0 for provider in priced.providers)

        reviews = swoop_hotels.hotel_reviews(hotel.booking_token, transport=transport)
        assert reviews.reviews, "Expected at least one live hotel review"
        assert any(review.text for review in reviews.reviews)

        _record_json_artifact(
            "hotels_hi_new_york_city_hostel",
            {
                "query": result.query,
                "check_in": check_in,
                "check_out": check_out,
                "hotel": {
                    "name": hotel.name,
                    "hotel_id": hotel.hotel_id,
                    "price": hotel.price,
                    "total_price": hotel.total_price,
                    "currency": hotel.currency,
                    "rating": hotel.rating,
                    "review_count": hotel.review_count,
                    "has_booking_token": bool(hotel.booking_token),
                },
                "providers": [
                    {
                        "name": provider.name,
                        "price": provider.price,
                        "total_price": provider.total_price,
                        "currency": provider.currency,
                        "has_url": bool(provider.url),
                    }
                    for provider in priced.providers[:10]
                ],
                "reviews": [
                    {
                        "source": review.source,
                        "rating": review.rating,
                        "max_rating": review.max_rating,
                        "relative_date": review.relative_date,
                        "has_text": bool(review.text),
                    }
                    for review in reviews.reviews[:10]
                ],
            },
        )
