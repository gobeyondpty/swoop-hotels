"""swoop-hotels — Search Google Travel Hotels programmatically.

A sibling package to `swoop-flights <https://pypi.org/project/swoop-flights/>`_.
It reuses swoop's RPC core (batchexecute encoding, ``primp`` impersonation,
country handling, defensive nested-list parsing) and adds the Google Travel
Hotels surface: :func:`hotels`, :func:`hotel_prices`, and :func:`hotel_reviews`.

Example::

    import swoop_hotels

    result = swoop_hotels.hotels("New York", "2026-06-01", "2026-06-03")
    for hotel in result.hotels:
        print(hotel.name, hotel.total_price, hotel.rating)
"""

from __future__ import annotations

import math
import re
from datetime import date
from typing import Optional

# Transport configuration comes from the swoop-flights core.
from swoop.models import TransportConfig

from .models import (
    Hotel,
    HotelProvider,
    HotelReview,
    HotelReviewsResult,
    HotelSearchResult,
)

__version__ = "0.1.0"


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _finite_number(value: object) -> bool:
    try:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    except OverflowError:
        return False


def _calendar_date(value: str, field: str) -> date:
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise ValueError(f"{field} must be a valid YYYY-MM-DD date")


def _normalize_currency(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z]{3}", value.strip()):
        raise ValueError("currency must be a three-letter code")
    return value.strip().upper()


def _validate_hotel_inputs(
    query: str,
    check_in: str,
    check_out: str,
    adults: int,
    child_ages: Optional[list[int]],
    rooms: int,
    currency: str,
) -> tuple[str, str]:
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query is required")
    arrival = _calendar_date(check_in, "check_in")
    if _calendar_date(check_out, "check_out") <= arrival:
        raise ValueError("check_out must be after check_in")
    for name, count in (("adults", adults), ("rooms", rooms)):
        if not _is_int(count) or count < 1:
            raise ValueError(f"{name} must be a positive integer")
    if child_ages is not None and (
        not isinstance(child_ages, list)
        or any(not _is_int(age) or not 0 <= age <= 17 for age in child_ages)
    ):
        raise ValueError("child ages must be integers between 0 and 17")
    return query.strip(), _normalize_currency(currency)


def hotels(
    query: str,
    check_in: str,
    check_out: str,
    *,
    adults: int = 2,
    child_ages: Optional[list[int]] = None,
    rooms: int = 1,
    currency: str = "USD",
    sort_by: str = "default",
    min_price: Optional[int] = None,
    max_price: Optional[int] = None,
    min_total_price: Optional[int] = None,
    max_total_price: Optional[int] = None,
    min_rating: Optional[float] = None,
    min_hotel_class: Optional[int] = None,
    hotel_classes: Optional[list[int]] = None,
    amenities: Optional[list[str]] = None,
    property_types: Optional[list[str]] = None,
    brands: Optional[list[str]] = None,
    has_pool: bool = False,
    free_cancellation: bool = False,
    special_offers: bool = False,
    eco_certified: bool = False,
    require_booking_token: bool = False,
    include_booking_tokens: bool = False,
    token_enrichment_limit: Optional[int] = None,
    transport: TransportConfig = TransportConfig(),
) -> HotelSearchResult:
    """Search Google Travel Hotels.

    Args:
        query: Destination or hotel query (e.g. ``"New York"``).
        check_in: Check-in date as ``YYYY-MM-DD``.
        check_out: Check-out date as ``YYYY-MM-DD``.
        adults: Adult guest count.
        child_ages: Ages for child guests. Children require ages in
            Google Hotels' occupancy payloads.
        rooms: Room count.
        currency: ISO 4217 currency code requested from Google.
        sort_by: Client-side sort for returned hotel cards. Supported values:
            ``"default"``, ``"price"``, ``"total-price"``, ``"rating"``,
            ``"most-reviewed"``, ``"class"``, and ``"name"``.
        min_price: Minimum nightly price to keep.
        max_price: Maximum nightly price to keep.
        min_total_price: Minimum total stay price to keep.
        max_total_price: Maximum total stay price to keep.
        min_rating: Minimum Google rating to keep.
        min_hotel_class: Minimum hotel class/star count to keep.
        hotel_classes: Exact hotel class/star counts to request server-side.
        amenities: Google Hotels amenities to request server-side. Supported
            values include ``"free_wifi"``, ``"free_breakfast"``,
            ``"pet_friendly"``, ``"pool"``, ``"indoor_pool"``,
            ``"outdoor_pool"``, and ``"wheelchair_accessible"``.
        property_types: Google Hotels property types to request server-side.
            Supported values include ``"hostels"``, ``"motels"``,
            ``"resorts"``, ``"boutique_hotels"``, and
            ``"apartment_hotels"``.
        brands: Google Hotels brand filters to request server-side. Supported
            values include ``"hilton_honors"``, ``"marriott_bonvoy"``,
            ``"ihg_hotels_resorts"``, and ``"hyatt"``.
        has_pool: Request hotels with a pool.
        free_cancellation: Request hotels with free cancellation offers.
        special_offers: Request hotels with special offers.
        eco_certified: Request eco-certified hotels.
        require_booking_token: Keep only hotels with provider pricing/review
            tokens. Pair with ``include_booking_tokens=True`` for broad searches.
        include_booking_tokens: Whether to run exact hotel follow-up searches
            to attach provider pricing/review tokens to broad destination cards.
        token_enrichment_limit: Maximum number of hotels to enrich. ``None``
            means all hotels when enrichment is enabled.
        transport: HTTP transport configuration.

    Returns:
        A :class:`HotelSearchResult` containing hotel cards.
    """
    query, currency = _validate_hotel_inputs(
        query, check_in, check_out, adults, child_ages, rooms, currency
    )
    from ._hotels import (
        HOTEL_AMENITY_VALUES,
        HOTEL_BRAND_VALUES,
        HOTEL_PROPERTY_TYPE_VALUES,
        HOTEL_SORT_VALUES,
    )

    if sort_by not in HOTEL_SORT_VALUES:
        raise ValueError(f"sort_by must be one of {sorted(HOTEL_SORT_VALUES)}")
    for name, value in (
        ("min_price", min_price),
        ("max_price", max_price),
        ("min_total_price", min_total_price),
        ("max_total_price", max_total_price),
    ):
        if value is not None and (not _finite_number(value) or value < 0):
            raise ValueError(f"{name} must be finite and non-negative")
    if min_price is not None and max_price is not None and min_price > max_price:
        raise ValueError("min_price cannot exceed max_price")
    if (
        min_total_price is not None
        and max_total_price is not None
        and min_total_price > max_total_price
    ):
        raise ValueError("min_total_price cannot exceed max_total_price")
    if min_rating is not None and (not _finite_number(min_rating) or not 0 <= min_rating <= 5):
        raise ValueError("min_rating must be between 0 and 5")
    if min_hotel_class is not None and (
        not _is_int(min_hotel_class) or not 0 <= min_hotel_class <= 5
    ):
        raise ValueError("min_hotel_class must be between 0 and 5")
    if hotel_classes is not None and (
        not isinstance(hotel_classes, list)
        or any(not _is_int(value) or not 2 <= value <= 5 for value in hotel_classes)
    ):
        raise ValueError("hotel_classes must contain integers between 2 and 5")
    if isinstance(amenities, str):
        raise ValueError("amenities must be a list of supported values")
    normalized_amenities = list(amenities) if amenities is not None else None
    if normalized_amenities:
        invalid_amenities = [
            value for value in normalized_amenities
            if value not in HOTEL_AMENITY_VALUES
        ]
        if invalid_amenities:
            raise ValueError(
                "amenities must contain only supported values: "
                f"{sorted(HOTEL_AMENITY_VALUES)}"
            )
    if isinstance(property_types, str):
        raise ValueError("property_types must be a list of supported values")
    normalized_property_types = list(property_types) if property_types is not None else None
    if normalized_property_types:
        invalid_property_types = [
            value for value in normalized_property_types
            if value not in HOTEL_PROPERTY_TYPE_VALUES
        ]
        if invalid_property_types:
            raise ValueError(
                "property_types must contain only supported values: "
                f"{sorted(HOTEL_PROPERTY_TYPE_VALUES)}"
            )
    if isinstance(brands, str):
        raise ValueError("brands must be a list of supported values")
    normalized_brands = list(brands) if brands is not None else None
    if normalized_brands:
        invalid_brands = [
            value for value in normalized_brands
            if value not in HOTEL_BRAND_VALUES
        ]
        if invalid_brands:
            raise ValueError(
                "brands must contain only supported values: "
                f"{sorted(HOTEL_BRAND_VALUES)}"
            )
    if token_enrichment_limit is not None and (
        not _is_int(token_enrichment_limit) or token_enrichment_limit < 0
    ):
        raise ValueError("token_enrichment_limit must be non-negative")

    from ._hotels import fetch_hotels

    return fetch_hotels(
        query,
        check_in=check_in,
        check_out=check_out,
        adults=adults,
        child_ages=child_ages,
        rooms=rooms,
        currency=currency,
        sort_by=sort_by,
        min_price=min_price,
        max_price=max_price,
        min_total_price=min_total_price,
        max_total_price=max_total_price,
        min_rating=min_rating,
        min_hotel_class=min_hotel_class,
        hotel_classes=hotel_classes,
        amenities=normalized_amenities,
        property_types=normalized_property_types,
        brands=normalized_brands,
        has_pool=has_pool,
        free_cancellation=free_cancellation,
        special_offers=special_offers,
        eco_certified=eco_certified,
        require_booking_token=require_booking_token,
        include_booking_tokens=include_booking_tokens,
        token_enrichment_limit=token_enrichment_limit,
        transport=transport,
    )


def hotel_prices(
    hotel_token: str,
    *,
    query: str = "",
    check_in: str,
    check_out: str,
    adults: int = 2,
    child_ages: Optional[list[int]] = None,
    rooms: int = 1,
    currency: str = "USD",
    transport: TransportConfig = TransportConfig(),
) -> Hotel:
    """Fetch bookable provider prices for a hotel token."""
    if not isinstance(hotel_token, str) or not hotel_token.strip():
        raise ValueError("hotel_token is required")
    _, currency = _validate_hotel_inputs(
        query if query != "" else hotel_token, check_in, check_out, adults, child_ages, rooms, currency
    )

    from ._hotels import fetch_hotel_prices

    return fetch_hotel_prices(
        hotel_token,
        query=query.strip(),
        check_in=check_in,
        check_out=check_out,
        adults=adults,
        child_ages=child_ages,
        rooms=rooms,
        currency=currency,
        transport=transport,
    )


def hotel_reviews(
    hotel_token: str,
    *,
    transport: TransportConfig = TransportConfig(),
) -> HotelReviewsResult:
    """Fetch reviews for a Google Travel hotel token."""
    if not isinstance(hotel_token, str) or not hotel_token.strip():
        raise ValueError("hotel_token is required")

    from ._hotels import fetch_hotel_reviews

    return fetch_hotel_reviews(hotel_token, transport=transport)


__all__ = [
    # Functions
    "hotels",
    "hotel_prices",
    "hotel_reviews",
    # Types
    "Hotel",
    "HotelProvider",
    "HotelReview",
    "HotelReviewsResult",
    "HotelSearchResult",
    "TransportConfig",
    "__version__",
]


def __dir__() -> list[str]:
    return sorted(__all__)
