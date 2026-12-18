"""Integration constants."""

import json

DOMAIN = "dodena_phase6"
CONFIG_ENTRY_MINOR_VERSION = 2
CONF_BOOK_LIMITS = "book_limits"


def book_option_key(book_key: tuple[str, str]) -> str:
    """Encode the subject and owner IDs without delimiter ambiguity."""
    return json.dumps(book_key, separators=(",", ":"))
