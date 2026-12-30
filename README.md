# swoop-hotels

Search **Google Travel Hotels** programmatically — real prices, typed results, no API key.

`swoop-hotels` is a sibling package to [`swoop-flights`](https://github.com/saraswatayu/swoop). It reuses swoop's RPC core (batchexecute encoding, `primp` browser impersonation, country handling, defensive nested-list parsing) and adds the Google Travel Hotels surface on top. Flights stay in `swoop`; hotels live here.

```python
import swoop_hotels

result = swoop_hotels.hotels("New York", "2026-06-01", "2026-06-03")
for hotel in result.hotels:
    print(f"{hotel.name:40s} {hotel.total_price}  ★{hotel.rating}")
```

## Why a separate package?

Google Hotels is a genuinely separate domain from Google Flights — different `TravelFrontendUi` endpoints, a different product, its own maintenance surface. Rather than grow the flights core, `swoop-hotels` depends on it: you install both, `swoop` keeps doing flights, and hotels evolve independently.

This mirrors the sibling-package model proposed in [saraswatayu/swoop#26](https://github.com/saraswatayu/swoop/issues/26).

## Install

```bash
pip install swoop-hotels            # library
pip install "swoop-hotels[cli]"     # library + `swoop-hotels` CLI
```

`swoop-flights` is pulled in automatically as a dependency.

## Library API

Three functions, mirroring the shape of the swoop core:

| Function | Returns | Purpose |
|----------|---------|---------|
| `hotels(query, check_in, check_out, ...)` | `HotelSearchResult` | Search hotels for a destination/date range. |
| `hotel_prices(hotel_token, *, check_in, check_out, ...)` | `Hotel` | Fetch bookable provider prices for a hotel token. |
| `hotel_reviews(hotel_token, ...)` | `HotelReviewsResult` | Fetch reviews for a hotel token. |

### Search

```python
import swoop_hotels

result = swoop_hotels.hotels(
    "New York",
    "2026-06-01",
    "2026-06-03",
    adults=2,
    sort_by="rating",
    min_rating=4.0,
    amenities=["free_wifi", "pool"],
    property_types=["hostels"],
)
print(result)                       # HotelSearchResult(24 hotels in New York)
top = result.hotels[0]
print(top.name, top.total_price, top.currency, top.booking_token)
```

Broad destination searches return cards without provider pricing tokens. Pass
`include_booking_tokens=True` (optionally with `token_enrichment_limit=N`) to run
exact follow-up searches that attach pricing/review tokens.

### Prices & reviews

```python
hotel = swoop_hotels.hotel_prices(
    top.booking_token,
    check_in="2026-06-01",
    check_out="2026-06-03",
)
for p in hotel.providers:
    print(p.name, p.total_price, p.url)

reviews = swoop_hotels.hotel_reviews(top.booking_token)
for r in reviews.reviews:
    print(r.source, r.rating, r.text)
```

### Transport & errors

Transport configuration and the exception hierarchy come from the swoop core:

```python
from swoop import TransportConfig
from swoop.exceptions import SwoopUpstreamError, SwoopRateLimitError

result = swoop_hotels.hotels(
    "Lisbon", "2026-06-01", "2026-06-03",
    transport=TransportConfig(country="PT", timeout=90, retries=3),
)
```

`swoop_hotels.TransportConfig` is re-exported for convenience. Primary calls raise
`SwoopUpstreamError` when Google returns an error envelope; see the swoop docs for
the full error contract.

## CLI

The `[cli]` extra installs a `swoop-hotels` command:

```bash
swoop-hotels search "New York" 2026-06-01 2026-06-03
swoop-hotels search "New York" 2026-06-01 2026-06-03 --sort rating --min-rating 4
swoop-hotels search "New York" 2026-06-01 2026-06-03 --amenity free-wifi --property-type hostels -o json
swoop-hotels prices <HOTEL_TOKEN> --check-in 2026-06-01 --check-out 2026-06-03
swoop-hotels reviews <HOTEL_TOKEN>
```

Output formats: `table` (default), `json`, `csv` (search only), `brief`. Add `-q` for
clean piping and `-v` for RPC debug logging on stderr.

## Data models

`Hotel`, `HotelProvider`, `HotelSearchResult`, `HotelReview`, and `HotelReviewsResult`
are mutable dataclasses. Their public fields are stable (see `tests/test_api_surface.py`).
Prices are rounded to whole major units (e.g. `342` for $342). Nightly and stay
prices are independent. Missing amounts and unconfirmed currencies are `None`.
Price bounds exclude cards without a confirmed currency or the requested amount.

## Relationship to swoop-flights

- **Depends on** `swoop-flights>=0.7.0` — installs alongside it, imports its RPC core.
- **Does not fork it** — flights code is never duplicated here.
- **Top-level import is `swoop_hotels`**, so `import swoop` (flights) and
  `import swoop_hotels` coexist in one environment.

## License

MIT. Built on [swoop](https://github.com/saraswatayu/swoop) by Ayush Saraswat.
