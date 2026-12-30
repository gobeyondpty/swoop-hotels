"""Frozen public API surface for swoop-hotels.

Public dataclass fields and function signatures are part of the package's
contract. Update these assertions deliberately when the surface changes.
"""

from __future__ import annotations

import dataclasses
import inspect

import pytest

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


@pytest.mark.parametrize("entry", [swoop_hotels.hotels, swoop_hotels.hotel_prices])
@pytest.mark.parametrize("bad", [
    {"check_in": "2028-03-01"}, {"check_out": "2028-02-28"},
    {"check_in": "2028-02-30"}, {"check_out": "2027-02-29"},
    {"check_in": "20280229"}, {"check_in": "2028-W09-2"},
    {"adults": True}, {"adults": 1.5}, {"adults": 0},
    {"rooms": False}, {"rooms": 1.5}, {"rooms": 0},
    {"child_ages": [True]}, {"child_ages": [1.5]}, {"child_ages": [-1]},
    {"child_ages": [18]}, {"child_ages": False},
    {"currency": None}, {"currency": "  "}, {"currency": "US"},
    {"currency": "US1"}, {"currency": "ÜSD"}, {"currency": "usdd"},
    {"currency": "u ß"},
])
def test_shared_preflight_rejects_before_transport(entry, bad):
    args = {"check_in": "2028-02-29", "check_out": "2028-03-01", **bad}
    with pytest.raises(ValueError):
        entry("Hotel", **args)


@pytest.mark.parametrize("kwargs", [
    {"min_hotel_class": True}, {"min_hotel_class": 4.5},
    {"hotel_classes": [True]}, {"hotel_classes": [4.5]},
    {"hotel_classes": 4}, {"token_enrichment_limit": False},
    {"min_rating": float("nan")}, {"min_rating": True},
    {"min_price": float("-inf")}, {"max_price": float("inf")},
    {"min_total_price": float("nan")}, {"max_total_price": True},
    {"max_price": 10**500}, {"min_price": "1"},
])
def test_search_bounds_rejected_before_transport(kwargs):
    with pytest.raises(ValueError):
        swoop_hotels.hotels("Hotel", "2028-02-29", "2028-03-01", **kwargs)


def test_whitespace_queries_rejected_before_transport():
    with pytest.raises(ValueError):
        swoop_hotels.hotels("  ", "2028-02-29", "2028-03-01")
    with pytest.raises(ValueError):
        swoop_hotels.hotel_prices("token", query="  ", check_in="2028-02-29", check_out="2028-03-01")


def test_leap_day_query_and_currency_normalization(monkeypatch):
    def capture(*args, **kwargs):
        return args, kwargs

    monkeypatch.setattr("swoop_hotels._hotels.fetch_hotels", capture)
    monkeypatch.setattr("swoop_hotels._hotels.fetch_hotel_prices", capture)
    options = dict(check_in="2028-02-29", check_out="2028-03-01", currency=" eur ")
    args, search = swoop_hotels.hotels("  München  ", **options)
    _, detail = swoop_hotels.hotel_prices("token", query="  München  ", **options)
    assert args == ("München",)
    assert detail["query"] == "München"
    assert search["currency"] == detail["currency"] == "EUR"


@pytest.mark.parametrize("model", [Hotel, HotelProvider, HotelReview, HotelReviewsResult, HotelSearchResult])
def test_public_dataclasses_are_mutable(model):
    assert dataclasses.is_dataclass(model)
    assert not model.__dataclass_params__.frozen
