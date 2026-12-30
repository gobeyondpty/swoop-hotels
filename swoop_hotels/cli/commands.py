"""CLI commands for swoop-hotels: search, prices, reviews."""

from contextlib import nullcontext

import click
from rich.console import Console

from swoop.models import TransportConfig

from .utils import (
    DATE,
    check_past_date,
    configure_verbose_logging,
    resolve_quiet,
)

HOTEL_PROPERTY_TYPE_CHOICES = [
    "beach-hotels",
    "boutique-hotels",
    "hostels",
    "inns",
    "motels",
    "resorts",
    "spa-hotels",
    "bed-and-breakfasts",
    "other",
    "apartment-hotels",
]
HOTEL_AMENITY_CHOICES = [
    "free-parking",
    "parking",
    "indoor-pool",
    "outdoor-pool",
    "pool",
    "fitness-center",
    "restaurant",
    "free-breakfast",
    "spa",
    "beach-access",
    "kid-friendly",
    "bar",
    "pet-friendly",
    "room-service",
    "free-wifi",
    "air-conditioned",
    "all-inclusive-available",
    "wheelchair-accessible",
    "ev-charger",
]
HOTEL_BRAND_CHOICES = [
    "accor-live-limitless",
    "best-western-international",
    "choice-hotels",
    "extended-stay-america",
    "four-seasons",
    "hilton-honors",
    "hyatt",
    "ihcl",
    "ihg-hotels-resorts",
    "knights-inn",
    "marriott-bonvoy",
    "melia-hotels-international",
    "nh-hotel-group",
    "omni-hotels-resorts",
    "oyo",
    "radisson-hotel-group",
    "red-roof-inn",
    "riu-hotels-resorts",
    "sonesta-hotels",
    "starwood-hotels",
    "westgate-resorts",
    "wyndham-hotels-resorts",
]


def _err_console(no_color: bool = False) -> Console:
    return Console(stderr=True, no_color=no_color)


def _output_options(formats: list[str]):
    """Apply output format options to a command."""
    def decorator(f):
        options = [
            click.option("-o", "--output", "output_format", type=click.Choice(formats, case_sensitive=False), default=formats[0], show_default=True, help="Output format."),
            click.option("--no-color", is_flag=True, default=False, help="Disable color output."),
            click.option("-q", "--quiet", is_flag=True, default=False,
                         help="Suppress spinners/headers. Auto-on when stdout is not a TTY."),
            click.option("-v", "--verbose", is_flag=True, default=False,
                         help="Show debug logging (RPC URLs, response sizes, retries) on stderr."),
        ]
        for option in reversed(options):
            f = option(f)
        return f
    return decorator


def _hotel_transport(*, timeout, retries, country, proxy) -> TransportConfig:
    return TransportConfig(timeout=timeout, retries=retries, country=country, proxy=proxy)


def _hotel_error(ctx, err, exc) -> None:
    from swoop.exceptions import (
        SwoopHTTPError, SwoopParseError, SwoopRateLimitError,
        SwoopTransportError, SwoopUpstreamError,
    )

    if isinstance(exc, ValueError):
        err.print(f"[red]Error: {exc}[/red]")
        ctx.exit(2)
    if isinstance(exc, SwoopRateLimitError):
        err.print("[red]Rate limited. Wait a few minutes. Tip: use --retries 3[/red]")
        ctx.exit(3)
    if isinstance(exc, SwoopHTTPError):
        err.print(f"[red]Google Hotels returned HTTP {exc.status_code}[/red]")
        ctx.exit(3)
    if isinstance(exc, SwoopTransportError):
        err.print("[red]Google Hotels request failed in transit[/red]")
        ctx.exit(3)
    if isinstance(exc, SwoopUpstreamError):
        err.print("[red]Google Hotels rejected the request[/red]")
        ctx.exit(3)
    if isinstance(exc, SwoopParseError):
        err.print("[red]Could not parse Google Hotels response[/red]")
        ctx.exit(4)
    raise exc


@click.command("search")
@click.argument("query", type=str)
@click.argument("check_in", type=DATE)
@click.argument("check_out", type=DATE)
@click.option("-p", "--adults", type=click.IntRange(1), default=2, show_default=True, help="Number of adults.")
@click.option("--child-age", "child_ages", type=click.IntRange(0, 17), multiple=True, help="Child age (repeatable).")
@click.option("--rooms", type=click.IntRange(1), default=1, show_default=True, help="Room count.")
@click.option("--currency", type=str, default="USD", show_default=True, help="Requested ISO 4217 currency.")
@click.option("--sort", "sort_by", type=click.Choice(["default", "price", "total-price", "rating", "most-reviewed", "class", "name"], case_sensitive=False), default="default", show_default=True, help="Client-side sort for returned hotel cards.")
@click.option("--min-price", type=click.IntRange(0), default=None, help="Minimum nightly price.")
@click.option("--max-price", type=click.IntRange(0), default=None, help="Maximum nightly price.")
@click.option("--min-total-price", type=click.IntRange(0), default=None, help="Minimum total stay price.")
@click.option("--max-total-price", type=click.IntRange(0), default=None, help="Maximum total stay price.")
@click.option("--min-rating", type=click.FloatRange(0, 5), default=None, help="Minimum Google rating.")
@click.option("--min-class", "min_hotel_class", type=click.IntRange(0, 5), default=None, help="Minimum hotel class/star count.")
@click.option("--hotel-class", "hotel_classes", type=click.IntRange(2, 5), multiple=True, help="Exact hotel class/star count (repeatable).")
@click.option("--amenity", "amenities", type=click.Choice(HOTEL_AMENITY_CHOICES, case_sensitive=False), multiple=True, help="Amenity filter (repeatable).")
@click.option("--property-type", "property_types", type=click.Choice(HOTEL_PROPERTY_TYPE_CHOICES, case_sensitive=False), multiple=True, help="Property type filter (repeatable).")
@click.option("--brand", "brands", type=click.Choice(HOTEL_BRAND_CHOICES, case_sensitive=False), multiple=True, help="Hotel brand filter (repeatable).")
@click.option("--pool", "has_pool", is_flag=True, default=False, help="Only show hotels with a pool.")
@click.option("--free-cancellation", is_flag=True, default=False, help="Only show hotels with free cancellation offers.")
@click.option("--special-offers", is_flag=True, default=False, help="Only show hotels with special offers.")
@click.option("--eco-certified", is_flag=True, default=False, help="Only show eco-certified hotels.")
@click.option("--require-booking-token", is_flag=True, default=False, help="Show only hotels with pricing/review tokens.")
@click.option("--include-booking-tokens", is_flag=True, default=False, help="Run exact follow-up searches to attach pricing/review tokens.")
@click.option("--token-enrichment-limit", type=click.IntRange(0), default=None, help="Maximum number of hotel cards to enrich.")
@click.option("--country", type=str, default=None, help="Point-of-sale country code.")
@click.option("--proxy", type=str, default=None, help="HTTP/SOCKS5 proxy URL.")
@click.option("--timeout", type=click.IntRange(1), default=90, show_default=True, help="HTTP timeout in seconds.")
@click.option("--retries", type=click.IntRange(0), default=2, show_default=True, help="Retries on rate limit.")
@click.option("-l", "--limit", type=click.IntRange(1), default=None, help="Max hotels to display.")
@_output_options(["table", "json", "csv", "brief"])
@click.pass_context
def hotels_cmd(
    ctx, query, check_in, check_out,
    adults, child_ages, rooms, currency,
    sort_by, min_price, max_price,
    min_total_price, max_total_price,
    min_rating, min_hotel_class, hotel_classes, amenities, property_types, brands,
    has_pool, free_cancellation, special_offers, eco_certified,
    require_booking_token,
    include_booking_tokens, token_enrichment_limit,
    country, proxy, timeout, retries,
    limit, output_format, no_color, quiet, verbose,
):
    """Search Google Travel Hotels.

    \b
    Examples:
      swoop-hotels search "New York" 2026-06-01 2026-06-03
      swoop-hotels search "New York" 2026-06-01 2026-06-03 --sort rating --min-rating 4
      swoop-hotels search "New York" 2026-06-01 2026-06-03 --amenity free-wifi --property-type hostels
      swoop-hotels search "New York" 2026-06-01 2026-06-03 --include-booking-tokens --token-enrichment-limit 3
      swoop-hotels search "HI New York City Hostel" 2026-06-01 2026-06-03 -o json -q
    """
    import swoop_hotels

    from .formatters import (
        format_hotels_brief,
        format_hotels_csv,
        format_hotels_json,
        format_hotels_table,
    )

    err = _err_console(no_color)

    configure_verbose_logging(ctx, verbose)
    quiet = resolve_quiet(quiet)

    warning = check_past_date(check_in)
    if warning:
        err.print(f"[yellow]{warning}[/yellow]")

    spinner = err.status("[bold]Searching hotels...[/bold]") if (not quiet and output_format == "table") else nullcontext()
    with spinner:
        try:
            result = swoop_hotels.hotels(
                query,
                check_in,
                check_out,
                adults=adults,
                child_ages=list(child_ages) or None,
                rooms=rooms,
                currency=currency,
                sort_by=sort_by,
                min_price=min_price,
                max_price=max_price,
                min_total_price=min_total_price,
                max_total_price=max_total_price,
                min_rating=min_rating,
                min_hotel_class=min_hotel_class,
                hotel_classes=list(hotel_classes) or None,
                amenities=[value.replace("-", "_") for value in amenities] or None,
                property_types=[value.replace("-", "_") for value in property_types] or None,
                brands=[value.replace("-", "_") for value in brands] or None,
                has_pool=has_pool,
                free_cancellation=free_cancellation,
                special_offers=special_offers,
                eco_certified=eco_certified,
                require_booking_token=require_booking_token,
                include_booking_tokens=include_booking_tokens,
                token_enrichment_limit=token_enrichment_limit,
                transport=_hotel_transport(timeout=timeout, retries=retries, country=country, proxy=proxy),
            )
        except Exception as exc:
            _hotel_error(ctx, err, exc)
            return

    if not result.hotels:
        err.print(f"[yellow]No hotels found for {query}.[/yellow]")
        ctx.exit(1)

    if output_format == "table":
        format_hotels_table(result, check_in=check_in, check_out=check_out, no_color=no_color, limit=limit)
    elif output_format == "json":
        format_hotels_json(result, check_in=check_in, check_out=check_out, limit=limit)
    elif output_format == "csv":
        format_hotels_csv(result, limit=limit)
    elif output_format == "brief":
        format_hotels_brief(result, limit=limit)


@click.command("prices")
@click.argument("hotel_token", type=str)
@click.option("--query", type=str, default="", help="Original hotel name/query for destination context.")
@click.option("--check-in", type=DATE, required=True, help="Check-in date.")
@click.option("--check-out", type=DATE, required=True, help="Check-out date.")
@click.option("-p", "--adults", type=click.IntRange(1), default=2, show_default=True, help="Number of adults.")
@click.option("--child-age", "child_ages", type=click.IntRange(0, 17), multiple=True, help="Child age (repeatable).")
@click.option("--rooms", type=click.IntRange(1), default=1, show_default=True, help="Room count.")
@click.option("--currency", type=str, default="USD", show_default=True, help="Requested ISO 4217 currency.")
@click.option("--country", type=str, default=None, help="Point-of-sale country code.")
@click.option("--proxy", type=str, default=None, help="HTTP/SOCKS5 proxy URL.")
@click.option("--timeout", type=click.IntRange(1), default=90, show_default=True, help="HTTP timeout in seconds.")
@click.option("--retries", type=click.IntRange(0), default=2, show_default=True, help="Retries on rate limit.")
@click.option("-l", "--limit", type=click.IntRange(1), default=None, help="Max providers to display.")
@_output_options(["table", "json", "brief"])
@click.pass_context
def hotel_prices_cmd(
    ctx, hotel_token, query, check_in, check_out,
    adults, child_ages, rooms, currency,
    country, proxy, timeout, retries,
    limit, output_format, no_color, quiet, verbose,
):
    """Fetch provider prices for a Google Travel hotel token."""
    import swoop_hotels

    from .formatters import format_hotel_prices_brief, format_hotel_prices_json, format_hotel_prices_table

    err = _err_console(no_color)

    configure_verbose_logging(ctx, verbose)
    quiet = resolve_quiet(quiet)

    spinner = err.status("[bold]Checking hotel prices...[/bold]") if (not quiet and output_format == "table") else nullcontext()
    with spinner:
        try:
            hotel = swoop_hotels.hotel_prices(
                hotel_token,
                query=query,
                check_in=check_in,
                check_out=check_out,
                adults=adults,
                child_ages=list(child_ages) or None,
                rooms=rooms,
                currency=currency,
                transport=_hotel_transport(timeout=timeout, retries=retries, country=country, proxy=proxy),
            )
        except Exception as exc:
            _hotel_error(ctx, err, exc)
            return

    if output_format == "table":
        format_hotel_prices_table(hotel, no_color=no_color, limit=limit)
    elif output_format == "json":
        format_hotel_prices_json(hotel, limit=limit)
    elif output_format == "brief":
        format_hotel_prices_brief(hotel, limit=limit)


@click.command("reviews")
@click.argument("hotel_token", type=str)
@click.option("--country", type=str, default=None, help="Point-of-sale country code.")
@click.option("--proxy", type=str, default=None, help="HTTP/SOCKS5 proxy URL.")
@click.option("--timeout", type=click.IntRange(1), default=90, show_default=True, help="HTTP timeout in seconds.")
@click.option("--retries", type=click.IntRange(0), default=2, show_default=True, help="Retries on rate limit.")
@click.option("-l", "--limit", type=click.IntRange(1), default=10, show_default=True, help="Max reviews to display.")
@_output_options(["table", "json", "brief"])
@click.pass_context
def hotel_reviews_cmd(
    ctx, hotel_token,
    country, proxy, timeout, retries,
    limit, output_format, no_color, quiet, verbose,
):
    """Fetch reviews for a Google Travel hotel token."""
    import swoop_hotels

    from .formatters import format_hotel_reviews_brief, format_hotel_reviews_json, format_hotel_reviews_table

    err = _err_console(no_color)

    configure_verbose_logging(ctx, verbose)
    quiet = resolve_quiet(quiet)

    spinner = err.status("[bold]Fetching hotel reviews...[/bold]") if (not quiet and output_format == "table") else nullcontext()
    with spinner:
        try:
            result = swoop_hotels.hotel_reviews(
                hotel_token,
                transport=_hotel_transport(timeout=timeout, retries=retries, country=country, proxy=proxy),
            )
        except Exception as exc:
            _hotel_error(ctx, err, exc)
            return

    if not result.reviews:
        err.print("[yellow]No hotel reviews found.[/yellow]")
        ctx.exit(1)

    if output_format == "table":
        format_hotel_reviews_table(result, no_color=no_color, limit=limit)
    elif output_format == "json":
        format_hotel_reviews_json(result, limit=limit)
    elif output_format == "brief":
        format_hotel_reviews_brief(result, limit=limit)
