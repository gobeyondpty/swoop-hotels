"""``python -m swoop_hotels`` entry point."""

try:
    from .cli import main
except ImportError:  # pragma: no cover
    raise SystemExit(
        "The swoop-hotels CLI requires the 'cli' extra. "
        "Install it with: pip install 'swoop-hotels[cli]'"
    )

if __name__ == "__main__":
    main()
