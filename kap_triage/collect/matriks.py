"""Matriks API settings, in one place for every module that calls the vendor and for the nightly network check.

Before this module (6 Dec 2026):
- collector.py read MATRIKS_NB_API / MATRIKS_NEWS_API before it loaded .env, so a value set only in .env was used
  when nightly.py started the collector (nightly had loaded .env into the environment it passes on) and ignored when
  the collector was run by hand.
- nightly.py waited for a fixed copy of the two host names, so an override in .env was not the host it checked.
- prices.py and sectors.py read KAP_TOKEN with os.environ[...] (a bare KeyError when it was missing).

Importing this module has no side effects: `load_env()` loads .env (it never overrides a variable that is already
set), and the URL functions read the environment when they are called. Only https URLs with a host and no user
part are accepted, so a typo can never send the token in clear text or to an unintended host.
"""

import os
from urllib.parse import urlsplit

# The public copy replaces the real host names with this placeholder (docs/public_release.md); in the original,
# new_business is on prod and news on apitest, so the two defaults are kept apart even where they are equal here.
DEFAULT_NB_API = 'https://<MATRIKS_API_HOST>/dumrul'
DEFAULT_NEWS_API = 'https://<MATRIKS_API_HOST>/dumrul'
# Daily bars and sector metadata (prices.py, sectors.py): fixed, as before; no environment override.
MARKET_API = 'https://<MATRIKS_API_HOST>/dumrul'


class ConfigError(ValueError):
    """An API setting that must not be used."""


def load_env():
    from dotenv import load_dotenv

    load_dotenv()


def base_url(value, name):
    """value if it is an https URL with a host, no user part, query or fragment, and one that requests accepts;
    else ConfigError naming the setting. Checked before the day's claim, so a bad value never costs the pull."""
    from requests.exceptions import RequestException
    from requests.models import PreparedRequest

    try:
        parts = urlsplit(value)
        port = parts.port
        if any(c.isspace() or not c.isprintable() for c in value):
            raise ValueError
        PreparedRequest().prepare_url(f'{value.rstrip("/")}/probe', None)
    except (TypeError, ValueError, AttributeError, RequestException):
        raise ConfigError(f'{name} is not a valid URL') from None
    if (
        parts.scheme != 'https'
        or not parts.hostname
        or parts.username is not None
        or port == 0
        or parts.query
        or parts.fragment
        or '?' in value
        or '#' in value
    ):
        raise ConfigError(f'{name} must be an https:// URL with a host name (no user part, query or fragment)')
    return value.rstrip('/')


def nb_api():
    return base_url(os.environ.get('MATRIKS_NB_API', DEFAULT_NB_API), 'MATRIKS_NB_API')


def news_api():
    return base_url(os.environ.get('MATRIKS_NEWS_API', DEFAULT_NEWS_API), 'MATRIKS_NEWS_API')


def collector_hosts():
    """Host names the collector will call (new_business first, then news), for the nightly network check."""
    return tuple(urlsplit(url).hostname for url in (nb_api(), news_api()))


def token():
    """The Matriks token from the environment (.env), read when a request is made."""
    value = os.environ.get('KAP_TOKEN')
    if not value:
        raise RuntimeError('KAP_TOKEN is missing: put it in .env (never commit it)')
    return value


def auth_headers():
    return {'Authorization': f'jwt {token()}'}
