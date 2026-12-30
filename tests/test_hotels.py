"""Tests for the Google Travel Hotels feature."""

from __future__ import annotations

import json
import urllib.parse
from types import SimpleNamespace

import primp
import pytest

import swoop_hotels

from swoop.exceptions import (
    SwoopHTTPError, SwoopParseError, SwoopRateLimitError, SwoopTransportError, SwoopUpstreamError,
)
from swoop_hotels._hotels import (
    HOTEL_RESULTS_RPC,
    HOTEL_REVIEWS_RPC,
    UNIVERSAL_SEARCH_RPC,
    _build_hotel_detail_payload,
    _build_filtered_universal_search_payload,
    _build_hotels_results_payload,
    _build_reviews_payload,
    _build_universal_search_payload,
    _encode_travel_f_req,
    _extract_context_from_universal,
    _extract_af_init_data,
    _filter_and_sort_hotels,
    _merge_seed_hotel,
    _parse_batchexecute_response,
    _parse_hotels_page_html,
    _price_value,
    parse_hotel_prices_payload,
    parse_hotel_reviews_payload,
    parse_hotels_payload,
    fetch_hotels,
)
from swoop_hotels.models import Hotel, HotelSearchResult


def _batchexecute(rpc_id: str, inner: list[object]) -> str:
    payload = [["wrb.fr", rpc_id, json.dumps(inner), None, None, [], "generic"]]
    line = json.dumps(payload)
    return f")]}}'\n\n{len(line)}\n{line}\n"


def _error_batchexecute(grpc_code: int = 13, *, product: str = "hotels") -> str:
    """A batchexecute response carrying a Google ErrorResponse envelope.

    Mirrors Google's rejection shape: a ``wrb.fr`` frame with a null rpc_id and
    a ``[grpc_code, null, [[type_url]]]`` error block instead of a payload.
    """
    type_url = f"type.googleapis.com/travel.frontend.{product}.ErrorResponse"
    frame = ["wrb.fr", None, None, None, None, [grpc_code, None, [[type_url]]]]
    line = json.dumps([frame])
    return f")]}}'\n\n{len(line)}\n{line}\n"


def _af_init_data(key: str, payload: list[object]) -> str:
    return (
        "<script>AF_initDataCallback({key: "
        f"{key!r}, hash: '1', data:{json.dumps(payload)}, sideChannel: {{}}}});</script>"
    )


def _price(label: str, amount: int) -> list[object]:
    return [label, None, float(amount), None, amount]


def _raw_hotel() -> list[object]:
    record: list[object] = [None] * 24
    record[1] = "HI New York City Hostel"
    location: list[object] = [None] * 17
    location[0] = [40.798663, -73.966588]
    location[1] = [[["891 Amsterdam Ave, New York, NY 10025, United States"]]]
    location[16] = "3.5 mi away"
    record[2] = location
    record[3] = ["3-star hotel", 3]
    record[5] = [None, [[None, ["https://lh3.example/hotel.jpg", 192, 287]]]]
    price_info: list[object] = [None] * 9
    price_info[1] = _price("$65", 65)
    price_info[8] = _price("$130", 130)
    record[6] = [None, None, price_info, "LWMQBd"]
    record[7] = [[4.4, 4584]]
    record[9] = "0x89c2f6246837073b:0xc9dcfc4023c86664"
    record[13] = ["https://lh3.example/thumb.jpg", 150, 92]
    record[18] = "ChgI5MyhnoKIv-7JARoLL2cvMXdrN3J0MmIQAQ"
    record[22] = "5960741009900747244"
    record[23] = [1, None, None, None, "ChIJOwc3aCT2wokRZGbII0D83Mk"]
    return record


def _raw_hotel_without_token(
    name: str,
    entity_id: str,
    *,
    nightly: int = 65,
    total: int = 130,
    rating: float = 4.4,
    hotel_class: int = 3,
) -> list[object]:
    record = _raw_hotel()
    record[1] = name
    record[9] = entity_id
    record[18] = None
    record[22] = entity_id
    record[3] = [f"{hotel_class}-star hotel", hotel_class]
    record[6][2][1] = _price(f"${nightly}", nightly)
    record[6][2][8] = _price(f"${total}", total)
    record[7] = [[rating, 1000]]
    return record


def _context() -> list[object]:
    context: list[object] = [None] * 19
    context[3] = "USD"
    context[4] = [[2026, 6, 1], [2026, 6, 3], 2, 1]
    context[16] = [[40.59, -74.21], [40.83, -73.80]]
    context[18] = ["/m/02_286", "New York", "0x89c24fa5d33f083b:0xc80b8f06e177fe62"]
    return context


def _universal_payload() -> list[object]:
    root: list[object] = [None] * 8
    root[1] = "New York"
    root[2] = [None, None, None, None, None, "ChgI5MyhnoKIv-7JARoLL2cvMXdrN3J0MmIQAQ", 13]
    root[5] = ["/m/02_286", None, None, None, None, "0x89c24fa5d33f083b:0xc80b8f06e177fe62"]
    root[7] = {
        "404340221": [_context()],
        "441552390": _raw_hotel(),
    }
    return [None, root, None]


def _broad_universal_payload() -> list[object]:
    root: list[object] = [None] * 8
    root[1] = "New York"
    root[5] = ["/m/02_286", None, None, None, None, "0x89c24fa5d33f083b:0xc80b8f06e177fe62"]
    root[7] = {
        "404340221": [_context()],
        "hotel_a": _raw_hotel_without_token(
            "HI New York City Hostel",
            "0x89c2f6246837073b:0xc9dcfc4023c86664",
        ),
        "hotel_b": _raw_hotel_without_token(
            "Second Test Hotel",
            "0x89c2f6246837073b:0x0000000000000002",
            nightly=120,
            total=240,
            rating=3.8,
            hotel_class=4,
        ),
    }
    return [None, root, None]


def _filtered_class_payload() -> list[object]:
    root: list[object] = [None] * 8
    root[1] = "New York"
    root[5] = ["/m/02_286", None, None, None, None, "0x89c24fa5d33f083b:0xc80b8f06e177fe62"]
    root[7] = {
        "404340221": [_context()],
        "hotel_b": _raw_hotel_without_token(
            "Second Test Hotel",
            "0x89c2f6246837073b:0x0000000000000002",
            nightly=120,
            total=240,
            rating=3.8,
            hotel_class=4,
        ),
    }
    return [None, root, None]


def test_encode_travel_f_req_roundtrips():
    encoded = _encode_travel_f_req(UNIVERSAL_SEARCH_RPC, ["New York"])
    outer = json.loads(urllib.parse.unquote(encoded))
    assert outer[0][0][0] == UNIVERSAL_SEARCH_RPC
    assert json.loads(outer[0][0][1]) == ["New York"]
    assert outer[0][0][3] == "generic"


def test_parse_batchexecute_response_extracts_inner_payload():
    inner = _universal_payload()
    assert _parse_batchexecute_response(_batchexecute(UNIVERSAL_SEARCH_RPC, inner), UNIVERSAL_SEARCH_RPC) == inner


def test_parse_batchexecute_response_raises_upstream_error_on_error_envelope():
    # A Google ErrorResponse envelope must surface as SwoopUpstreamError (with
    # its gRPC code), not be masked as a parse failure or a silent empty result.
    with pytest.raises(SwoopUpstreamError) as excinfo:
        _parse_batchexecute_response(_error_batchexecute(13), UNIVERSAL_SEARCH_RPC)
    assert excinfo.value.grpc_code == 13


def test_parse_batchexecute_response_missing_payload_stays_parse_error():
    # A response with neither a matching payload nor an error envelope is a
    # genuine parse failure — it must not be misreported as an upstream error.
    missing = _batchexecute("SomeOtherRpc", _universal_payload())
    with pytest.raises(SwoopParseError):
        _parse_batchexecute_response(missing, UNIVERSAL_SEARCH_RPC)


def test_build_universal_search_payload_includes_dates_currency_and_occupancy():
    payload = _build_universal_search_payload(
        "New York",
        check_in="2026-06-01",
        check_out="2026-06-03",
        adults=2,
        child_ages=[12],
        rooms=1,
        currency="USD",
    )
    assert payload[0] == "New York"
    assert payload[1][1] == [[[3], [3], [2, 12]], 1]
    assert payload[1][2][1][1] == [[2026, 6, 1], [2026, 6, 3], 2]
    assert payload[1][4][0][6] == "USD"


def test_extract_context_and_build_results_payload():
    context = _extract_context_from_universal(_universal_payload())
    assert context["destination_name"] == "New York"
    assert context["place_id"] == "/m/02_286"
    assert context["hotel_token"] == "ChgI5MyhnoKIv-7JARoLL2cvMXdrN3J0MmIQAQ"

    payload = _build_hotels_results_payload(
        context,
        check_in="2026-06-01",
        check_out="2026-06-03",
        adults=2,
        rooms=1,
        currency="USD",
    )
    assert payload is not None
    assert payload[1][3] == "USD"
    assert payload[1][4] == [[2026, 6, 1], [2026, 6, 3], 2, 1]
    assert payload[1][18][1] == "New York"


def test_build_filtered_universal_search_payload_uses_captured_filter_slots():
    context = _extract_context_from_universal(_broad_universal_payload())

    payload = _build_filtered_universal_search_payload(
        "New York",
        context,
        check_in="2026-06-01",
        check_out="2026-06-03",
        adults=2,
        rooms=1,
        currency="USD",
        min_price=100,
        max_price=150,
        min_rating=4,
        min_hotel_class=4,
        hotel_classes=[2, 4],
        amenities=["free_wifi", "fitness_center"],
        property_types=["hostels", "motels"],
        brands=["hilton_honors"],
        has_pool=True,
        free_cancellation=True,
        special_offers=True,
        eco_certified=True,
    )

    assert payload is not None
    assert payload[1][2][0][1][0][0] == "/m/02_286"
    assert payload[1][2][1][1] == [[2026, 6, 1], [2026, 6, 3], 1]
    filter_block = payload[1][4]
    assert filter_block[0][0] == [35, 7, 6]
    assert filter_block[0][1] == [2, 4]
    assert filter_block[0][3] == 1
    assert filter_block[0][6] == "USD"
    assert filter_block[0][7] == [[28, [7, 151, 81, 88, 115, 71, 95, 54, 36, 77, 295, 285, 286, 41]]]
    assert filter_block[0][9] == 1
    assert filter_block[0][10] == [14, 16]
    assert filter_block[1] is None
    assert filter_block[2] == []
    assert filter_block[3] == [[None, 100], [None, 150], 1]
    assert filter_block[4] == 8
    assert filter_block[5] == 1
    assert payload[2] == [1, None, None, None, None, None, 13, None, 0]


def test_build_filtered_universal_search_payload_omits_price_block_when_unneeded():
    context = _extract_context_from_universal(_broad_universal_payload())

    payload = _build_filtered_universal_search_payload(
        "New York",
        context,
        check_in="2026-06-01",
        check_out="2026-06-03",
        currency="USD",
        hotel_classes=[2, 3],
        property_types=["resorts"],
        free_cancellation=True,
        eco_certified=True,
    )

    assert payload is not None
    assert payload[1][4] == [
        [None, [2, 3], None, 1, None, None, "USD", None, None, 1, [17]],
        None,
        [],
    ]


def test_build_filtered_universal_search_payload_uses_captured_rating_thresholds():
    context = _extract_context_from_universal(_broad_universal_payload())

    payload_35 = _build_filtered_universal_search_payload(
        "New York",
        context,
        check_in="2026-06-01",
        check_out="2026-06-03",
        currency="USD",
        min_rating=3.5,
    )
    payload_45 = _build_filtered_universal_search_payload(
        "New York",
        context,
        check_in="2026-06-01",
        check_out="2026-06-03",
        currency="USD",
        min_rating=4.5,
    )

    assert payload_35 is not None
    assert payload_45 is not None
    assert payload_35[1][4] == [[None, None, None, None, None, None, "USD"], None, [], None, 7]
    assert payload_45[1][4] == [[None, None, None, None, None, None, "USD"], None, [], None, 9]


def test_build_filtered_universal_search_payload_uses_captured_sort_slots():
    context = _extract_context_from_universal(_broad_universal_payload())

    price_payload = _build_filtered_universal_search_payload(
        "New York",
        context,
        check_in="2026-06-01",
        check_out="2026-06-03",
        currency="USD",
        sort_by="price",
    )
    rating_payload = _build_filtered_universal_search_payload(
        "New York",
        context,
        check_in="2026-06-01",
        check_out="2026-06-03",
        currency="USD",
        sort_by="rating",
    )
    reviewed_payload = _build_filtered_universal_search_payload(
        "New York",
        context,
        check_in="2026-06-01",
        check_out="2026-06-03",
        currency="USD",
        sort_by="most-reviewed",
    )

    assert price_payload is not None
    assert rating_payload is not None
    assert reviewed_payload is not None
    assert price_payload[1][4][0][4] == 3
    assert rating_payload[1][4][0][4] == 8
    assert reviewed_payload[1][4][0][4] == 13


def test_parse_hotels_payload_extracts_hotel_cards():
    payload = [None, None, None, None, None, [None] * 10]
    payload[5][9] = [[1, {"179305178": _raw_hotel()}]]

    result = parse_hotels_payload(payload, query="New York", currency="USD", destination_name="New York")

    assert result.query == "New York"
    assert result.destination_name == "New York"
    assert len(result.hotels) == 1
    hotel = result.hotels[0]
    assert hotel.name == "HI New York City Hostel"
    assert hotel.price == 65
    assert hotel.total_price == 130
    assert hotel.rating == 4.4
    assert hotel.review_count == 4584
    assert hotel.hotel_class == 3
    assert hotel.latitude == 40.798663
    assert hotel.longitude == -73.966588
    assert hotel.address == "891 Amsterdam Ave, New York, NY 10025, United States"
    assert hotel.booking_token == "ChgI5MyhnoKIv-7JARoLL2cvMXdrN3J0MmIQAQ"
    assert hotel.place_id == "ChIJOwc3aCT2wokRZGbII0D83Mk"


def test_parse_hotels_payload_attaches_selected_hotel_token_to_single_result():
    result = parse_hotels_payload(_universal_payload(), query="HI New York City Hostel", currency="USD")

    assert len(result.hotels) == 1
    assert result.hotels[0].booking_token == "ChgI5MyhnoKIv-7JARoLL2cvMXdrN3J0MmIQAQ"


def test_extract_af_init_data_extracts_server_rendered_payloads():
    html = _af_init_data("ds:0", _broad_universal_payload())

    blocks = _extract_af_init_data(html)

    assert blocks == [("ds:0", _broad_universal_payload())]


def test_parse_hotels_page_html_requires_matching_dates_and_currency():
    html = _af_init_data("ds:0", _broad_universal_payload())

    result = _parse_hotels_page_html(
        html,
        query="New York",
        check_in="2026-06-01",
        check_out="2026-06-03",
        currency="USD",
    )
    stale_result = _parse_hotels_page_html(
        html,
        query="New York",
        check_in="2026-06-02",
        check_out="2026-06-04",
        currency="USD",
    )

    assert result is not None
    assert result.is_complete is False
    assert [hotel.name for hotel in result.hotels] == [
        "HI New York City Hostel",
        "Second Test Hotel",
    ]
    assert stale_result is None


def test_build_hotel_detail_payload_uses_token_and_entity_filter():
    context = _extract_context_from_universal(_universal_payload())
    payload = _build_hotel_detail_payload(
        context,
        "hotel-token",
        check_in="2026-06-01",
        check_out="2026-06-03",
        hotel_entity_id="0xhotel",
    )
    assert payload is not None
    assert payload[3] == "hotel-token"
    assert payload[4][13] == ["0xhotel"]
    assert payload[6] == 2


def test_parse_hotel_prices_payload_extracts_providers():
    nightly = _price("$73", 73)
    total = _price("$147", 147)
    provider_row: list[object] = [None] * 19
    provider_row[0] = ["Hostelworld", 100372930, "/aclk?sa=l", ["//www.gstatic.com/icon.png"]]
    provider_row[7] = [["Basic 10 Bed Male Dorm", None, [[None, [1], [False], None, nightly, total, None, None, True]]]]
    price_container: list[object] = [None] * 14
    price_container[4] = nightly
    price_container[5] = total
    provider_row[12] = price_container
    detail = [None, [None, None, None, "USD"], [None, _price("$65", 65), [provider_row]]]

    hotel = parse_hotel_prices_payload(detail)

    assert hotel.price == 65
    assert len(hotel.providers) == 1
    provider = hotel.providers[0]
    assert provider.name == "Hostelworld"
    assert provider.provider_id == "100372930"
    assert provider.url == "https://www.google.com/aclk?sa=l"
    assert provider.logo_url == "https://www.gstatic.com/icon.png"
    assert provider.room_name == "Basic 10 Bed Male Dorm"
    assert provider.price == 73
    assert provider.total_price == 147
    assert provider.is_free_cancellation is True


def test_merge_seed_hotel_preserves_detail_prices_and_fills_identity():
    seed_hotel = parse_hotels_payload(_universal_payload(), currency="USD").hotels[0]
    detail = Hotel(hotel_id="", name="", price=147, currency="USD")
    merged = _merge_seed_hotel(
        detail,
        seed_hotel,
        hotel_token="ChgI5MyhnoKIv-7JARoLL2cvMXdrN3J0MmIQAQ",
        same_stay=True,
    )

    assert merged.hotel_id == "5960741009900747244"
    assert merged.name == "HI New York City Hostel"
    assert merged.price == 147
    assert merged.total_price == 130
    assert merged.rating == 4.4
    assert merged.booking_token == "ChgI5MyhnoKIv-7JARoLL2cvMXdrN3J0MmIQAQ"


def test_fetch_hotels_single_selected_hotel_returns_complete_without_results_rpc(monkeypatch):
    class Response:
        def __init__(self, text: str):
            self.status_code = 200
            self.text = text

    class Client:
        def __init__(self):
            self.posts = []

        def get(self, *args, **kwargs):
            return Response('"cfb2h":"bl-test","FdrFJe":"sid-test"')

        def post(self, url, *, content, headers, timeout):
            self.posts.append((url, content))
            return Response(_batchexecute(UNIVERSAL_SEARCH_RPC, _universal_payload()))

    client = Client()
    monkeypatch.setattr("swoop_hotels._hotels._get_client", lambda *args: client)

    result = fetch_hotels(
        "HI New York City Hostel",
        check_in="2026-06-01",
        check_out="2026-06-03",
    )

    assert result.is_complete is True
    assert len(result.hotels) == 1
    assert result.hotels[0].booking_token == "ChgI5MyhnoKIv-7JARoLL2cvMXdrN3J0MmIQAQ"
    assert len(client.posts) == 1


def test_fetch_hotels_can_enrich_broad_results_with_booking_tokens(monkeypatch):
    class Response:
        def __init__(self, text: str):
            self.status_code = 200
            self.text = text

    class Client:
        def __init__(self):
            self.queries = []

        def get(self, *args, **kwargs):
            return Response('"cfb2h":"bl-test","FdrFJe":"sid-test"')

        def post(self, url, *, content, headers, timeout):
            parsed = urllib.parse.parse_qs(content.decode())
            outer = json.loads(parsed["f.req"][0])
            rpc_id = outer[0][0][0]
            payload = json.loads(outer[0][0][1])
            if rpc_id == UNIVERSAL_SEARCH_RPC:
                self.queries.append(payload[0])
                if payload[0] == "HI New York City Hostel":
                    return Response(_batchexecute(UNIVERSAL_SEARCH_RPC, _universal_payload()))
                return Response(_batchexecute(UNIVERSAL_SEARCH_RPC, _broad_universal_payload()))
            return Response(_batchexecute(HOTEL_RESULTS_RPC, [None]))

    client = Client()
    monkeypatch.setattr("swoop_hotels._hotels._get_client", lambda *args: client)

    result = fetch_hotels(
        "New York",
        check_in="2026-06-01",
        check_out="2026-06-03",
        include_booking_tokens=True,
        token_enrichment_limit=1,
    )

    assert len(result.hotels) == 2
    assert result.hotels[0].booking_token == "ChgI5MyhnoKIv-7JARoLL2cvMXdrN3J0MmIQAQ"
    assert result.hotels[1].booking_token is None
    assert client.queries == ["New York", "HI New York City Hostel"]


def test_fetch_hotels_raises_when_primary_search_rejected(monkeypatch):
    # The initial universal search is a single-shot primary call: a Google
    # ErrorResponse must propagate as SwoopUpstreamError, not a silent empty
    # result (v0.7.0 error-handling contract).
    class Response:
        def __init__(self, text: str):
            self.status_code = 200
            self.text = text

    class Client:
        def get(self, *args, **kwargs):
            return Response('"cfb2h":"bl-test","FdrFJe":"sid-test"')

        def post(self, url, *, content, headers, timeout):
            return Response(_error_batchexecute(13))

    monkeypatch.setattr("swoop_hotels._hotels._get_client", lambda *args: Client())

    with pytest.raises(SwoopUpstreamError) as excinfo:
        fetch_hotels("New York", check_in="2026-06-01", check_out="2026-06-03")
    assert excinfo.value.grpc_code == 13


def test_fetch_hotels_degrades_when_results_rpc_rejected(monkeypatch):
    # The follow-up list RPC often rejects direct non-browser calls. That is a
    # secondary call: it must degrade to an incomplete result (is_complete
    # False) with the seed cards preserved, not raise.
    class Response:
        def __init__(self, text: str):
            self.status_code = 200
            self.text = text

    class Client:
        def get(self, *args, **kwargs):
            return Response('"cfb2h":"bl-test","FdrFJe":"sid-test"')

        def post(self, url, *, content, headers, timeout):
            parsed = urllib.parse.parse_qs(content.decode())
            outer = json.loads(parsed["f.req"][0])
            rpc_id = outer[0][0][0]
            if rpc_id == UNIVERSAL_SEARCH_RPC:
                return Response(_batchexecute(UNIVERSAL_SEARCH_RPC, _broad_universal_payload()))
            return Response(_error_batchexecute(13))

    monkeypatch.setattr("swoop_hotels._hotels._get_client", lambda *args: Client())

    result = fetch_hotels("New York", check_in="2026-06-01", check_out="2026-06-03")
    assert result.is_complete is False
    assert len(result.hotels) >= 1


def test_fetch_hotels_uses_captured_server_filter_payload(monkeypatch):
    class Response:
        def __init__(self, text: str):
            self.status_code = 200
            self.text = text

    class Client:
        def __init__(self):
            self.payloads = []

        def get(self, *args, **kwargs):
            return Response('"cfb2h":"bl-test","FdrFJe":"sid-test"')

        def post(self, url, *, content, headers, timeout):
            parsed = urllib.parse.parse_qs(content.decode())
            outer = json.loads(parsed["f.req"][0])
            rpc_id = outer[0][0][0]
            payload = json.loads(outer[0][0][1])
            self.payloads.append((rpc_id, payload))
            if (
                rpc_id == UNIVERSAL_SEARCH_RPC
                and len(payload) > 2
                and isinstance(payload[2], list)
                and payload[2]
                and payload[2][0] == 1
            ):
                return Response(_batchexecute(UNIVERSAL_SEARCH_RPC, _filtered_class_payload()))
            if rpc_id == UNIVERSAL_SEARCH_RPC:
                return Response(_batchexecute(UNIVERSAL_SEARCH_RPC, _broad_universal_payload()))
            return Response("not-json")

    client = Client()
    monkeypatch.setattr("swoop_hotels._hotels._get_client", lambda *args: client)

    result = fetch_hotels(
        "New York",
        check_in="2026-06-01",
        check_out="2026-06-03",
        min_hotel_class=4,
    )

    assert [hotel.name for hotel in result.hotels] == ["Second Test Hotel"]
    filtered_payload = client.payloads[1][1]
    assert filtered_payload[1][4][0][1] == [4, 5]
    assert filtered_payload[2][0] == 1


def test_fetch_hotels_returns_server_only_filtered_results_without_unfiltered_fallback(monkeypatch):
    class Response:
        def __init__(self, text: str):
            self.status_code = 200
            self.text = text

    class Client:
        def __init__(self):
            self.payloads = []

        def get(self, *args, **kwargs):
            return Response('"cfb2h":"bl-test","FdrFJe":"sid-test"')

        def post(self, url, *, content, headers, timeout):
            parsed = urllib.parse.parse_qs(content.decode())
            outer = json.loads(parsed["f.req"][0])
            rpc_id = outer[0][0][0]
            payload = json.loads(outer[0][0][1])
            self.payloads.append((rpc_id, payload))
            if (
                rpc_id == UNIVERSAL_SEARCH_RPC
                and len(payload) > 2
                and isinstance(payload[2], list)
                and payload[2]
                and payload[2][0] == 1
            ):
                return Response(_batchexecute(UNIVERSAL_SEARCH_RPC, _filtered_class_payload()))
            if rpc_id == UNIVERSAL_SEARCH_RPC:
                return Response(_batchexecute(UNIVERSAL_SEARCH_RPC, _broad_universal_payload()))
            raise AssertionError("server-only hotel filters must not request unfiltered results")

    client = Client()
    monkeypatch.setattr("swoop_hotels._hotels._get_client", lambda *args: client)

    result = fetch_hotels(
        "New York",
        check_in="2026-06-01",
        check_out="2026-06-03",
        property_types=["hostels"],
        has_pool=True,
    )

    assert [hotel.name for hotel in result.hotels] == ["Second Test Hotel"]
    assert [rpc_id for rpc_id, _ in client.payloads] == [
        UNIVERSAL_SEARCH_RPC,
        UNIVERSAL_SEARCH_RPC,
    ]
    filtered_payload = client.payloads[1][1]
    assert filtered_payload[1][4][0][0] == [6]
    assert filtered_payload[1][4][0][10] == [14]


def test_filter_and_sort_hotels_applies_client_side_controls():
    result = parse_hotels_payload(_broad_universal_payload(), query="New York", currency="USD")

    filtered = _filter_and_sort_hotels(
        result,
        sort_by="total-price",
        min_rating=3.5,
        min_hotel_class=3,
        max_total_price=200,
    )

    assert [hotel.name for hotel in filtered.hotels] == ["HI New York City Hostel"]


def test_filter_and_sort_hotels_can_require_booking_tokens_and_sort_rating():
    result = parse_hotels_payload(_broad_universal_payload(), query="New York", currency="USD")
    result.hotels[1].booking_token = "second-token"

    filtered = _filter_and_sort_hotels(
        result,
        sort_by="rating",
        require_booking_token=True,
    )

    assert [hotel.name for hotel in filtered.hotels] == ["Second Test Hotel"]


def test_parse_hotel_reviews_payload_extracts_reviews():
    payload = [
        [
            [
                [
                    ["Tripadvisor", None, ["https://www.gstatic.com/tripadvisor.png", 24, 24], 2, 100532569],
                    [
                        [
                            ["CJ2122", "https://www.tripadvisor.com/review", ["avatar", 40, 40]],
                            "7 months ago",
                            [4, 5],
                            [[[1, "Great stay. "], [1, "Clean rooms."]]],
                        ]
                    ],
                ]
            ]
        ]
    ]

    result = parse_hotel_reviews_payload(payload, hotel_token="hotel-token")

    assert result.hotel_token == "hotel-token"
    assert len(result.reviews) == 1
    review = result.reviews[0]
    assert review.source == "Tripadvisor"
    assert review.author == "CJ2122"
    assert review.url == "https://www.tripadvisor.com/review"
    assert review.rating == 4
    assert review.max_rating == 5
    assert review.relative_date == "7 months ago"
    assert review.text == "Great stay. Clean rooms."


def test_build_reviews_payload_places_hotel_token_at_captured_index():
    payload = _build_reviews_payload("hotel-token")
    assert payload[8] == "hotel-token"
    assert payload[-1] == [[]]
    assert HOTEL_RESULTS_RPC == "M0CRd"
    assert HOTEL_REVIEWS_RPC == "ocp93e"


DATES = {"check_in": "2026-06-01", "check_out": "2026-06-03"}


class ScriptedClient:
    """Reject unexpected requests and decode exactly one form-encoding layer."""

    def __init__(self, monkeypatch, *posts, gets=("",)):
        self.gets = list(gets)
        self.posts = list(posts)
        self.urls = []
        self.requests = []
        self.sleeps = []
        monkeypatch.setattr("swoop_hotels._hotels._get_client", lambda *_: self)
        monkeypatch.setattr("swoop_hotels._hotels.random.uniform", lambda *_: 0.25)
        monkeypatch.setattr("swoop_hotels._hotels.time.sleep", self.sleeps.append)

    @staticmethod
    def respond(queue):
        if not queue:
            pytest.fail("unexpected transport request")
        response = queue.pop(0)
        if isinstance(response, Exception):
            raise response
        if isinstance(response, int):
            return SimpleNamespace(status_code=response)  # No readable error body.
        return SimpleNamespace(status_code=200, text=response)

    def get(self, url, *, headers, timeout):
        self.urls.append(url)
        return self.respond(self.gets)

    def post(self, url, *, content, headers, timeout):
        fields = urllib.parse.parse_qs(content.decode(), strict_parsing=True)
        rpc_id, inner, _, _ = json.loads(fields["f.req"][0])[0][0]
        assert urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["rpcids"] == [rpc_id]
        self.requests.append((rpc_id, json.loads(inner)))
        return self.respond(self.posts)


def _universal(data):
    return _batchexecute(UNIVERSAL_SEARCH_RPC, data)


def _results(data):
    return _batchexecute(HOTEL_RESULTS_RPC, data)


def _detail(currency):
    row = [None] * 13
    row[0] = ["Example", 1]
    row[12] = [None] * 4 + [_price("$65", 65), _price("$130", 130)]
    return [None, [None, None, None, currency], [None, _price("$65", 65), [row]]]


@pytest.mark.parametrize(("options", "ids"), [
    ({"min_price": 0, "max_price": 0}, ["free"]),
    ({"min_total_price": 0, "max_total_price": 0}, ["free"]),
    ({"min_price": 120, "max_price": 120}, ["night"]),
    ({"min_total_price": 120, "max_total_price": 120}, ["stay"]),
    ({"max_total_price": 150}, ["stay", "free"]),
    ({"max_price": 150}, ["night", "free", "both"]),
    ({"min_total_price": 1, "min_price": 1}, ["both"]),
    ({"sort_by": "price"}, ["free", "both", "night", "missing", "stay"]),
    ({"sort_by": "total-price"}, ["free", "stay", "both", "missing", "night"]),
])
def test_price_basis_and_missing_last(options, ids):
    result = HotelSearchResult(hotels=[
        Hotel("night", "Night", price=120, currency="USD"),
        Hotel("stay", "Stay", total_price=120, currency="USD"),
        Hotel("free", "Free", price=0, total_price=0, currency="USD"),
        Hotel("missing", "Missing", currency="USD"),
        Hotel("both", "Both", price=80, total_price=210, currency="USD"),
    ], currency="USD")
    assert [h.hotel_id for h in _filter_and_sort_hotels(result, **options).hotels] == ids


def test_search_replaces_stale_currency_and_round_trips_one_form_decode(monkeypatch):
    seed = _broad_universal_payload()
    seed[1][7]["404340221"][0][3] = "EUR"
    client = ScriptedClient(monkeypatch, _universal(seed), _results(_broad_universal_payload()))
    query = "Zürich + 50% %2B & 東京"
    result = swoop_hotels.hotels(f" {query} ", currency=" usd ", **DATES)
    initial, followup = client.requests
    assert initial[1][0] == query
    assert initial[1][1][4][0][6] == followup[1][1][3] == "USD"
    assert result.currency == "USD" and result.is_complete
    assert {hotel.currency for hotel in result.hotels} == {"USD"}


@pytest.mark.parametrize("place_only", [False, True])
@pytest.mark.parametrize("ages", [[0, 17], None, []])
def test_detail_occupancy_currency_and_provider_units(monkeypatch, place_only, ages):
    seed = _universal_payload()
    context = seed[1][7]["404340221"][0]
    context[3] = "EUR"
    context[13] = [3, [[9]], 1]
    if place_only:
        del seed[1][7]["404340221"]
    client = ScriptedClient(monkeypatch, _universal(seed), _results(_detail("USD")))
    hotel = swoop_hotels.hotel_prices(
        seed[1][2][5], currency=" usd ", adults=3, rooms=2, child_ages=ages, **DATES
    )
    initial, detail = client.requests
    assert initial[1][1][1] == [[[3], [3], [3]] + [[2, age] for age in ages or []], 2]
    assert initial[1][1][4][0][6] == detail[1][1][3] == "USD"
    assert detail[1][1][4][2:] == [3, 2]
    assert detail[1][1][13] == ([3, [[0, 17]], 2] if ages else None)
    assert hotel.currency == hotel.providers[0].currency == "USD"
    assert hotel.total_price is None  # No total from a stale or unconfirmed seed.
    assert hotel.providers[0].total_price == 130


@pytest.mark.parametrize(("options", "expected"), [
    ({"adults": 3, "rooms": 2, "child_ages": [0, 17]}, None),
    ({"adults": 3, "child_ages": [9]}, None),
    ({"rooms": 2, "child_ages": [9]}, None),
    ({"child_ages": [8]}, None),
    ({"child_ages": [9], "check_in": "2026-06-02"}, None),
    ({"child_ages": [9], "check_out": "2026-06-04"}, None),
    ({"child_ages": [9]}, 130),
])
def test_detail_seed_total_requires_same_stay(monkeypatch, options, expected):
    seed = _universal_payload()
    seed[1][7]["404340221"][0][13] = [3, [[9]], 1]
    client = ScriptedClient(monkeypatch, _universal(seed), _results(_detail("USD")))
    hotel = swoop_hotels.hotel_prices(seed[1][2][5], **(DATES | options))
    assert client.requests[1][1][4][13] == [seed[1][7]["441552390"][9]]
    assert hotel.name == "HI New York City Hostel"
    assert hotel.price == 65 and hotel.total_price == expected


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("same_key", [False, True])
def test_detail_shared_token_never_selects_an_entity(monkeypatch, reverse, same_key):
    seed = _broad_universal_payload()
    records = seed[1][7]
    a, b = records["hotel_a"], records["hotel_b"]
    a[18] = b[18] = "shared-token"
    if same_key:
        b[22] = a[22]
    if reverse:
        records["hotel_a"], records["hotel_b"] = b, a
    client = ScriptedClient(monkeypatch, _universal(seed), _results(_detail("USD")))
    hotel = swoop_hotels.hotel_prices("shared-token", **DATES)
    assert client.requests[1][1][4][13] is None
    assert hotel.hotel_id == "shared-token" and hotel.name == ""
    assert hotel.entity_id is hotel.review_count is hotel.total_price is None
    assert hotel.price == 65 and hotel.providers[0].total_price == 130


def test_detail_does_not_match_name_derived_id(monkeypatch):
    seed = _broad_universal_payload()
    card = seed[1][7]["hotel_a"]
    card[9] = card[22] = card[23] = None
    ScriptedClient(monkeypatch, _universal(seed), _results(_detail("USD")))
    hotel = swoop_hotels.hotel_prices(card[1], **DATES)
    assert hotel.name == ""
    assert hotel.review_count is hotel.total_price is None


@pytest.mark.parametrize("ages", [[0, 17], None, []])
def test_results_replaces_child_state_without_mutating_context(ages):
    base = _context()
    base[13] = [3, [[8]], 1]
    context = {"m0crd_context": base, "currency": "EUR"}
    payload = _build_hotels_results_payload(context, rooms=2, child_ages=ages, **DATES)
    assert payload[1][3] == "USD"
    assert payload[1][4][2:] == [2, 2]
    assert payload[1][13] == ([3, [[0, 17]], 2] if ages else None)
    assert base[13] == [3, [[8]], 1]


def test_reject_conflicting_currency_before_thresholds_and_detail_pricing(monkeypatch):
    wrong = _broad_universal_payload()
    wrong[1][7]["404340221"][0][3] = "EUR"
    ScriptedClient(monkeypatch, _universal(_broad_universal_payload()), _results(wrong))
    with pytest.raises(SwoopParseError, match="currency"):
        swoop_hotels.hotels("NY", max_total_price=500, **DATES)
    ScriptedClient(monkeypatch, _universal(_universal_payload()), _results(_detail("EUR")))
    with pytest.raises(SwoopParseError, match="currency"):
        swoop_hotels.hotel_prices("token", **DATES)
    with pytest.raises(SwoopParseError, match="currency"):
        parse_hotels_payload([None, [None, None, None, "EUR"], _raw_hotel()], currency="USD")


def test_unknown_currency_stays_unknown_and_excluded_from_bounds(monkeypatch):
    data = [None, None, _raw_hotel()]
    result = parse_hotels_payload(data, currency="USD")
    assert result.currency is result.hotels[0].currency is None
    detail = parse_hotel_prices_payload(_detail(None), currency="USD")
    assert detail.currency is detail.providers[0].currency is None
    ScriptedClient(monkeypatch, _universal(data))
    assert not swoop_hotels.hotels("NY", max_total_price=500, **DATES).hotels


@pytest.mark.parametrize(("party", "page_party", "children", "expected"), [
    ({}, [2, 1], None, 2),
    ({"adults": 1}, [2, 1], None, 1),
    ({}, [2], None, 1),
    ({}, [2, 2], None, 1),
    ({}, [2, 1], [3, [[5]], 1], 1),
    ({"rooms": 2}, [2, 2], None, 1),
    ({"child_ages": [0, 17]}, [2, 1], [3, [[0, 17]], 1], 1),
])
def test_larger_html_requires_supported_matching_party(monkeypatch, party, page_party, children, expected):
    page = _broad_universal_payload()
    context = page[1][7]["404340221"][0]
    context[4][2:] = page_party
    context[13] = children
    seed = [None, None, _raw_hotel_without_token("Seed", "seed")]
    ScriptedClient(monkeypatch, _universal(seed), gets=[_af_init_data("ds:1", page)])
    result = swoop_hotels.hotels("NY", **DATES, **party)
    assert not result.is_complete and len(result.hotels) == expected
    if expected == 1:
        assert result.hotels[0].name == "Seed"


@pytest.mark.parametrize("case", ["conflict", "unrelated", "empty", "ambiguous", "duplicate", "name_only", "match"])
def test_missing_context_enrichment_requires_unique_stable_match(monkeypatch, case):
    broad = _broad_universal_payload()
    del broad[1][7]["404340221"]
    source = broad[1][7]["hotel_a"]
    source[6][2][8] = source[7] = None
    exact = _universal_payload()
    candidate = exact[1][7]["441552390"]
    if case == "conflict":
        candidate[9] = "different-entity"  # Same name and place.
    elif case == "unrelated":
        candidate[1], candidate[9], candidate[23][4] = "Elsewhere", "other", "other-place"
    elif case == "empty":
        del exact[1][7]["441552390"]
    elif case in ("ambiguous", "duplicate"):
        duplicate = _raw_hotel()
        if case == "ambiguous":
            duplicate[22] = "another-key"
        duplicate[18] = "another-token"
        exact[1][7]["duplicate"] = duplicate
    elif case == "name_only":
        for record in (source, candidate):
            record[9] = record[22] = record[23] = None
    client = ScriptedClient(monkeypatch, _universal(broad), _universal(exact))
    result = swoop_hotels.hotels(
        "NY", **DATES, include_booking_tokens=True, token_enrichment_limit=1,
        require_booking_token=case == "match",
    )
    assert [payload[0] for _, payload in client.requests] == ["NY", source[1]]
    assert not result.is_complete
    first = result.hotels[0]
    if case == "match":
        assert len(result.hotels) == 1
        assert first.booking_token == candidate[18]
        assert first.review_count == 4584
        assert first.total_price is None  # No currency on the original card.
    else:
        assert len(result.hotels) == 2
        assert first.booking_token is first.total_price is first.review_count is None


@pytest.mark.parametrize("value", [float("nan"), float("inf"), "-inf", "1e999", 10**500, -0.1, -1, True])
def test_malformed_structured_prices_are_unknown(value):
    assert _price_value(["$65", None, value]) is None


@pytest.mark.parametrize(("label", "expected"), [
    (",", None), ("89,50", None), ("2 guests $170", None), ("-$10", None),
    ("from 25", None), ("$1,23,456", None), ("1e999", None), ("9" * 500, None),
    ("$0", 0), ("1,234", 1234), ("USD 1,234.80", 1235), ("89.49", 89), ("89.50", 90),
])
def test_price_label_grammar_and_rounding(label, expected):
    assert _price_value([label]) == expected


def test_hotel_and_provider_share_price_rules_and_finite_metadata():
    raw = _raw_hotel()
    raw[6][2][1], raw[6][2][8] = ["89,50"], ["1,234.80"]
    raw[7] = [["nan", "1e999"]]
    hotel = parse_hotels_payload([None, raw]).hotels[0]
    assert hotel.rating is hotel.review_count is None
    detail = _detail("USD")
    detail[2][2][0][12][4:] = [["2 guests $65"], ["amount", None, 1234.8]]
    provider = parse_hotel_prices_payload(detail).providers[0]
    assert hotel.price is provider.price is None
    assert hotel.total_price == provider.total_price == 1235


@pytest.mark.parametrize("operation", ["hotels", "hotel_prices", "hotel_reviews"])
@pytest.mark.parametrize(("responses", "failure"), [
    ([429, 429], SwoopRateLimitError), ([503], SwoopHTTPError),
    ([403], SwoopHTTPError), ([TimeoutError()], SwoopTransportError),
    ([primp.TimeoutError("timed out")], SwoopTransportError),
])
def test_bootstrap_failures_stop_before_post(monkeypatch, operation, responses, failure):
    client = ScriptedClient(monkeypatch, gets=responses)
    dates = {} if operation == "hotel_reviews" else DATES
    with pytest.raises(failure) as exc:
        getattr(swoop_hotels, operation)("NY", **dates, transport=swoop_hotels.TransportConfig(retries=1))
    if failure is SwoopHTTPError:
        assert exc.value.status_code == responses[0]
    assert not client.requests and len(client.urls) == len(responses)
    assert client.sleeps == ([1.25] if len(responses) == 2 else [])


def test_rate_limits_recover_with_separate_get_and_post_budgets(monkeypatch):
    client = ScriptedClient(monkeypatch, 429, _universal(_universal_payload()), gets=[429, "ok"])
    result = swoop_hotels.hotels("NY", **DATES, transport=swoop_hotels.TransportConfig(retries=1))
    assert len(result.hotels) == 1
    assert len(client.urls) == len(client.requests) == 2
    assert client.urls[0] == client.urls[1] and client.requests[0] == client.requests[1]
    assert client.sleeps == [1.25, 1.25]


@pytest.mark.parametrize(("responses", "failure"), [
    ([429, 429], SwoopRateLimitError), ([503], SwoopHTTPError),
    ([TimeoutError()], SwoopTransportError), (["invalid"], SwoopParseError),
    ([_error_batchexecute()], SwoopUpstreamError),
    ([_results(_broad_universal_payload())], SwoopParseError),
])
def test_required_filter_failures_never_fall_back(monkeypatch, responses, failure):
    client = ScriptedClient(
        monkeypatch, _universal(_broad_universal_payload()), *responses,
        gets=[_af_init_data("ds:0", _broad_universal_payload())],
    )
    with pytest.raises(failure):
        swoop_hotels.hotels("NY", **DATES, has_pool=True, transport=swoop_hotels.TransportConfig(retries=1))
    assert len(client.urls) == 1
    assert len(client.requests) == 1 + len(responses)
    assert client.sleeps == ([1.25] if len(responses) == 2 else [])


def test_required_filter_cannot_be_formed(monkeypatch):
    client = ScriptedClient(monkeypatch, _universal([None, None, _raw_hotel()]))
    with pytest.raises(SwoopParseError, match="required hotel filters"):
        swoop_hotels.hotels("NY", **DATES, free_cancellation=True)
    assert len(client.requests) == 1


def test_required_filter_genuinely_empty_is_not_an_error(monkeypatch):
    client = ScriptedClient(monkeypatch, _universal(_broad_universal_payload()), _universal([]))
    result = swoop_hotels.hotels(
        "NY", **DATES, amenities=["pool"], include_booking_tokens=True, rooms=2, child_ages=[0, 17],
    )
    assert result.hotels == [] and not result.is_complete
    initial, filtered = client.requests
    assert filtered[1][1][1][0] == initial[1][1][1][0] == [[3], [3], [2, 0], [2, 17]]
    assert filtered[1][1][2][1][1][2] == 2


def test_optional_filter_and_list_rejection_allow_bounded_seed_fallback(monkeypatch):
    client = ScriptedClient(
        monkeypatch, _universal(_broad_universal_payload()), 503, _error_batchexecute(),
        _universal(_universal_payload()),
    )
    result = swoop_hotels.hotels(
        "NY", **DATES, max_price=70, include_booking_tokens=True,
        require_booking_token=True, token_enrichment_limit=1,
    )
    assert len(client.requests) == 4
    assert not result.is_complete and len(result.hotels) == 1
    assert result.hotels[0].price == 65 and result.hotels[0].booking_token


@pytest.mark.parametrize("inner", ["{", "null", "42", '{"wrong":"type"}'])
def test_frame_precedence_and_rpc_isolation(inner):
    malformed = json.dumps([["wrb.fr", UNIVERSAL_SEARCH_RPC, inner]])
    rejected = _error_batchexecute(13)
    valid = _universal(["ok"])
    wrong = _results(["other"])
    wrong_error = rejected.replace('"wrb.fr", null', '"wrb.fr", "other"')
    parse = _parse_batchexecute_response
    assert parse("\n".join([malformed, wrong, rejected, valid]), UNIVERSAL_SEARCH_RPC) == ["ok"]
    with pytest.raises(SwoopUpstreamError) as exc:
        parse("\n".join([malformed, wrong, rejected]), UNIVERSAL_SEARCH_RPC)
    assert exc.value.grpc_code == 13
    with pytest.raises(SwoopParseError):
        parse("\n".join([malformed, wrong, wrong_error]), UNIVERSAL_SEARCH_RPC)


@pytest.mark.parametrize("layer", ["outer", "inner"])
def test_frame_integer_limit_preserves_precedence(layer):
    oversized = "[" + "9" * 5000 + "]"
    malformed = oversized
    if layer == "inner":
        malformed = json.dumps([["wrb.fr", UNIVERSAL_SEARCH_RPC, oversized]])
    rejected = _error_batchexecute(13)
    valid = _universal(["ok"])
    parse = _parse_batchexecute_response
    assert parse("\n".join([malformed, rejected, valid]), UNIVERSAL_SEARCH_RPC) == ["ok"]
    with pytest.raises(SwoopUpstreamError):
        parse("\n".join([malformed, rejected]), UNIVERSAL_SEARCH_RPC)
    with pytest.raises(SwoopParseError):
        parse(malformed, UNIVERSAL_SEARCH_RPC)


def test_callback_quoted_brackets_and_truncation():
    payload = ['quoted ] } [ " and \\ chars', {"nested": ["["]}]
    truncated = "AF_initDataCallback({key:'bad', data:[1, ["
    assert _extract_af_init_data(truncated) == []
    assert _extract_af_init_data(truncated + _af_init_data("good", payload)) == [("good", payload)]


@pytest.mark.parametrize("source", ["room", "provider", "provider_with_fallback"])
@pytest.mark.parametrize("label", ["ZZ$65", "TT$65"])
@pytest.mark.parametrize("context", ["USD", None])
def test_currency_conflict_without_total_rejects_before_price_fallback(source, label, context):
    detail = _detail(context)
    row = detail[2][2][0]
    prices = [None] * 4 + [[label, None, 65], None]
    fallback = [None] * 4 + [_price("US$73", 73), None]
    if source == "room":
        row[7] = [["Basic 10 Bed Male Dorm", None, [prices]]]
        row[12] = fallback
    else:
        row[12] = prices
        if source == "provider_with_fallback":
            row.append(fallback)
    with pytest.raises(SwoopParseError, match="currency"):
        parse_hotel_prices_payload(detail, currency="USD")


def test_room_price_falls_back_only_for_missing_amount():
    detail = _detail("USD")
    prices = [None] * 4 + [_price("US$0", 0), None]
    detail[2][2][0][7] = [["Basic 10 Bed Male Dorm", None, [prices]]]
    provider = parse_hotel_prices_payload(detail).providers[0]
    assert provider.price == 0
    assert provider.total_price == 130


def test_explicit_currency_conflicts_in_hotel_and_provider_labels():
    data = _universal_payload()
    data[1][7]["441552390"][6][2][1][0] = "EUR 65"
    with pytest.raises(SwoopParseError, match="currency"):
        parse_hotels_payload(data, currency="USD")
    detail = _detail("USD")
    detail[2][2][0][12][5][0] = "130 EUR"
    with pytest.raises(SwoopParseError, match="currency"):
        parse_hotel_prices_payload(detail, currency="USD")
    assert _price_value(["USD 100 EUR"]) is None


@pytest.mark.parametrize("label", [
    "€65", "EUR 65 per night", "EUR 65", "65 EUR/night", "CA$65",
    "TT$65", "ZZ$65", "ZZUS$65", "65 eur/night", "65 eur / night", "65 gbp / stay",
])
@pytest.mark.parametrize("context", ["USD", None])
@pytest.mark.parametrize("source", ["card", "provider", "detail"])
def test_currency_evidence_precedes_numeric_slots(label, context, source):
    block = [label, None, 65]
    if source == "card":
        record = _raw_hotel()
        record[6][2][1] = block
        with pytest.raises(SwoopParseError, match="currency"):
            parse_hotels_payload([None, [None, None, None, context], record], currency="USD")
    else:
        detail = _detail(context)
        if source == "provider":
            detail[2][2][0][12][4] = block
        else:
            detail[2][1] = block
        with pytest.raises(SwoopParseError, match="currency"):
            parse_hotel_prices_payload(detail, currency="USD")


@pytest.mark.parametrize(("symbol", "code"), [
    ("€", "EUR"), ("£", "GBP"), ("₹", "INR"), ("₪", "ILS"), ("₩", "KRW"),
    ("₽", "RUB"), ("฿", "THB"), ("₫", "VND"), ("CA$", "CAD"), ("A$", "AUD"),
    ("US$", "USD"), ("MX$", "MXN"), ("AU$", "AUD"), ("NZ$", "NZD"), ("HK$", "HKD"),
    ("SG$", "SGD"), ("S$", "SGD"), ("TT$", "TTD"), ("JM$", "JMD"), ("RD$", "DOP"),
    ("BBD$", "BBD"), ("EC$", "XCD"),
])
def test_explicit_symbol_and_ambiguous_dollar(symbol, code):
    block = [f"from {symbol}65 per night", None, 65]
    assert _price_value(block, currency=code) == 65
    assert _price_value(["$65", None, 65], currency=code) == 65
    with pytest.raises(SwoopParseError, match="currency"):
        _price_value(block, currency="USD" if code != "USD" else "CAD")


@pytest.mark.parametrize("label", ["€65", "TT$65", "ZZ$65", "65 eur/night"])
@pytest.mark.parametrize("context", [True, False])
def test_search_rejects_foreign_label_on_selected_card(monkeypatch, context, label):
    seed = _universal_payload()
    if not context:
        del seed[1][7]["404340221"]
    seed[1][7]["441552390"][6][2][1] = [label, None, 65]
    ScriptedClient(monkeypatch, _universal(seed))
    with pytest.raises(SwoopParseError, match="currency"):
        swoop_hotels.hotels("NY", max_price=70, **DATES)


def test_lowercase_currency_before_slash_requires_adjacent_amount():
    assert _price_value(["US$65 for all / fees included", None, 65], currency="USD") == 65
    block = ["65 all/night", None, 65]
    assert _price_value(block, currency="ALL") == 65
    with pytest.raises(SwoopParseError, match="currency"):
        _price_value(block, currency="USD")


def test_currency_evidence_in_prose_without_requested_unit():
    assert _price_value(["ZZ$65", None, 65]) is None
    assert _price_value(["65 eur/night", None, 65], currency="EUR") == 65
    assert _price_value(["65 per/night", None, 65], currency="USD") == 65
    assert _price_value(["65 for / stay", None, 65], currency="USD") == 65
    assert _price_value(["USD 65 PER NIGHT", None, 65], currency="USD") == 65
    assert _price_value(["$65 including all taxes", None, 65], currency="USD") == 65
    for label in ("from€65", "eur 65 per night", "USD 65 / £50"):
        detail = _detail("USD")
        detail[2][2][0][12][5] = [label, None, 65]
        with pytest.raises(SwoopParseError, match="currency"):
            parse_hotel_prices_payload(detail)


def test_seed_merge_rejects_conflicting_entity_even_with_same_key():
    original = Hotel("key", "Same name", entity_id="a", currency="USD")
    other = Hotel("key", "Same name", entity_id="b", total_price=42, currency="USD", rating=5)
    _merge_seed_hotel(original, other, hotel_token="wrong", same_stay=True)
    assert original == Hotel("key", "Same name", entity_id="a", currency="USD")


@pytest.mark.parametrize(("seed_adults", "expected_total"), [(2, 130), (3, None)])
def test_property_key_alone_can_confirm_enrichment(monkeypatch, seed_adults, expected_total):
    broad = _broad_universal_payload()
    source = broad[1][7]["hotel_a"]
    source[6][2][8] = source[9] = source[23] = None
    exact = _universal_payload()
    candidate = exact[1][7]["441552390"]
    candidate[9] = candidate[23] = candidate[18] = None
    candidate[22] = source[22]
    exact[1][7]["404340221"][0][4][2] = seed_adults
    ScriptedClient(monkeypatch, _universal(broad), _results([]), _universal(exact))
    result = swoop_hotels.hotels(
        "NY", **DATES, include_booking_tokens=True, require_booking_token=True, token_enrichment_limit=1,
    )
    assert len(result.hotels) == 1
    assert result.hotels[0].booking_token == exact[1][2][5]
    assert result.hotels[0].total_price == expected_total


@pytest.mark.parametrize("required_filter", [True, False])
def test_completed_list_and_filtered_results_enrich_before_requiring_token(monkeypatch, required_filter):
    response = _universal if required_filter else _results
    client = ScriptedClient(
        monkeypatch, _universal(_broad_universal_payload()), response(_broad_universal_payload()),
        _universal(_universal_payload()),
    )
    result = swoop_hotels.hotels(
        "NY", **DATES, has_pool=required_filter, include_booking_tokens=True,
        require_booking_token=True, token_enrichment_limit=1,
    )
    assert len(client.requests) == 3
    assert len(result.hotels) == 1 and result.hotels[0].booking_token
    assert result.is_complete == (not required_filter)
