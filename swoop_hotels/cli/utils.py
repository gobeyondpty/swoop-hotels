"""CLI helpers for swoop-hotels.

Thin layer over swoop-flights' shared Click types and helpers. The only thing
reimplemented is ``configure_verbose_logging``, so that ``-v`` also surfaces
this package's ``swoop_hotels.*`` debug lines, not just the swoop core's.
"""

from __future__ import annotations

import logging
import sys
from typing import Optional

import click

# Reuse swoop's shared Click parameter types + helpers verbatim.
from swoop.cli.utils import (  # noqa: F401
    DATE,
    check_past_date,
    resolve_quiet,
)


class _HotelsVerboseHandler(logging.StreamHandler):
    """Tagged stderr handler for the CLI's ``--verbose`` mode.

    Subclassed so idempotency checks can use ``isinstance`` without
    monkey-patching a stdlib class.
    """


def configure_verbose_logging(ctx: Optional[click.Context], verbose: bool) -> None:
    """Wire ``swoop.*`` and ``swoop_hotels.*`` loggers to stderr at DEBUG.

    Mirrors swoop's helper but covers both logger trees so ``-v`` surfaces the
    hotel endpoint's RPC debug lines as well as the core's. Idempotent and,
    when ``ctx`` is provided, scoped: prior level/propagate/handlers are
    restored via ``ctx.call_on_close`` so in-process callers (tests, embedding
    wrappers) don't leak DEBUG state into later non-verbose invocations.
    """
    if not verbose:
        return
    for name in ("swoop", "swoop_hotels"):
        logger = logging.getLogger(name)
        if any(isinstance(h, _HotelsVerboseHandler) for h in logger.handlers):
            continue
        prior_level = logger.level
        prior_propagate = logger.propagate
        logger.setLevel(logging.DEBUG)
        # Don't double-emit through root: a host app embedding swoop may have
        # its own root handler that would surface our DEBUG records (which per
        # SECURITY.md can quote proxy URLs / request bodies) where the user
        # didn't opt in.
        logger.propagate = False
        handler = _HotelsVerboseHandler(sys.stderr)
        handler.setLevel(logging.DEBUG)
        handler.setFormatter(logging.Formatter("[%(levelname)s %(name)s] %(message)s"))
        logger.addHandler(handler)

        if ctx is not None:
            def _restore(
                logger: logging.Logger = logger,
                handler: logging.Handler = handler,
                prior_level: int = prior_level,
                prior_propagate: bool = prior_propagate,
            ) -> None:
                logger.removeHandler(handler)
                logger.setLevel(prior_level)
                logger.propagate = prior_propagate

            ctx.call_on_close(_restore)
