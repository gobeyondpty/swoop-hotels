# Changelog

All notable changes to `swoop-hotels` are documented here.

## [0.1.0] — Unreleased

Initial release. Carves the Google Travel Hotels proof-of-concept out of the
[swoop](https://github.com/saraswatayu/swoop) fork into a standalone sibling
package that depends on `swoop-flights` for its RPC core.

### Added
- `swoop_hotels.hotels()` — search Google Travel Hotels with server-side
  filters (class, amenities, property types, brands, pool, free cancellation,
  special offers, eco-certified) and client-side sort/price/rating filters.
- `swoop_hotels.hotel_prices()` — bookable provider prices for a hotel token.
- `swoop_hotels.hotel_reviews()` — reviews for a hotel token.
- Public dataclasses: `Hotel`, `HotelProvider`, `HotelSearchResult`,
  `HotelReview`, `HotelReviewsResult` (frozen surface in
  `tests/test_api_surface.py`).
- `swoop-hotels` CLI (`[cli]` extra) with `search`, `prices`, and `reviews`
  subcommands and `table`/`json`/`csv`/`brief` output formats.

### Notes
- Reuses swoop's RPC core (batchexecute encoding, `primp` impersonation,
  country handling, error-envelope detection) via a `swoop-flights>=0.7.0`
  dependency — flight code is never duplicated here.
- Top-level import is `swoop_hotels`, so it coexists with `import swoop`.
