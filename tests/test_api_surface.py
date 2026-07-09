"""Frozen public API surface for swoop-hotels.

Public dataclass fields and function signatures are part of the package's
contract. Update these assertions deliberately when the surface changes.
"""

from __future__ import annotations

import dataclasses
import inspect

import swoop_hotels
from swoop_hotels import (
    Hotel,
    HotelProvider,
    HotelReview,
    HotelReviewsResult,
    HotelSearchResult,
)


class TestPublicExports:
    def test_all_exports(self):
        expected = {
            "hotels", "hotel_prices", "hotel_reviews",
            "Hotel", "HotelProvider", "HotelReview",
            "HotelReviewsResult", "HotelSearchResult",
            "TransportConfig", "__version__",
        }
        assert set(swoop_hotels.__all__) == expected

    def test_callables_present(self):
        assert callable(swoop_hotels.hotels)
        assert callable(swoop_hotels.hotel_prices)
        assert callable(swoop_hotels.hotel_reviews)


class TestModelFields:
    @staticmethod
    def _field_names(cls) -> set:
        return {f.name for f in dataclasses.fields(cls)}

    def test_hotel_provider_fields(self):
        expected = {
            "name", "price", "total_price", "currency", "url", "logo_url",
            "provider_id", "room_name", "is_free_cancellation",
        }
        assert self._field_names(HotelProvider) == expected

    def test_hotel_fields(self):
        expected = {
            "hotel_id", "name", "price", "total_price", "currency",
            "rating", "review_count", "hotel_class", "hotel_class_label",
            "latitude", "longitude", "address", "image_url", "distance",
            "booking_token", "price_token", "place_id", "entity_id",
            "providers",
        }
        assert self._field_names(Hotel) == expected

    def test_hotel_search_result_fields(self):
        expected = {"hotels", "query", "destination_name", "currency", "is_complete"}
        assert self._field_names(HotelSearchResult) == expected

    def test_hotel_review_fields(self):
        expected = {
            "source", "author", "rating", "max_rating",
            "relative_date", "text", "url",
        }
        assert self._field_names(HotelReview) == expected

    def test_hotel_reviews_result_fields(self):
        expected = {"reviews", "hotel_token"}
        assert self._field_names(HotelReviewsResult) == expected


class TestFunctionSignatures:
    def test_hotels_params(self):
        sig = inspect.signature(swoop_hotels.hotels)
        expected = [
            "query", "check_in", "check_out",
            "adults", "child_ages", "rooms", "currency",
            "sort_by", "min_price", "max_price",
            "min_total_price", "max_total_price",
            "min_rating", "min_hotel_class", "hotel_classes", "amenities", "property_types", "brands",
            "has_pool", "free_cancellation", "special_offers", "eco_certified",
            "require_booking_token",
            "include_booking_tokens", "token_enrichment_limit", "transport",
        ]
        assert list(sig.parameters.keys()) == expected

    def test_hotel_prices_params(self):
        sig = inspect.signature(swoop_hotels.hotel_prices)
        expected = [
            "hotel_token", "query", "check_in", "check_out",
            "adults", "child_ages", "rooms", "currency", "transport",
        ]
        assert list(sig.parameters.keys()) == expected

    def test_hotel_reviews_params(self):
        sig = inspect.signature(swoop_hotels.hotel_reviews)
        expected = ["hotel_token", "transport"]
        assert list(sig.parameters.keys()) == expected
