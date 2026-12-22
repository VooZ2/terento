"""The country of a reported provider region code, for Maps Countries only.

A result can arrive without a catalog package (map usage sharing off, or a
package that has left the catalog). Its provider and region code still say
which country the map covers. This never names a package or a map.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from .admin_world_map import WORLD_MAP_COUNTRY_ALIASES
from .bbbike_geography import COUNTRY_CODES as BBBIKE_COUNTRY_CODES
from .bbbike_geography import REGION_NAMES as BBBIKE_REGION_NAMES
from .bbbike_geography import geography as bbbike_geography
from .luckymaps_geography import REGION_GEOGRAPHY as LUCKYMAPS_GEOGRAPHY
from .maprando_geography import REGION_GEOGRAPHY as MAPRANDO_GEOGRAPHY
from .openfietsmap import EUROPE as OPENFIETSMAP_EUROPE
from .openfietsmap import FIXED_AREAS as OPENFIETSMAP_AREAS

SEVERAL_COUNTRIES = "several"
# BBBike region codes end with the map style: ASIA-CHINA-ONTRAIL-LATIN1.
_BBBIKE_STYLE = re.compile(r"-[A-Z0-9]+-LATIN1$")


def _token(value: Any) -> str:
    return re.sub(r"[^A-Z0-9]+", "", str(value or "").upper())


def _scope(codes: Iterable[str], kind: str = "") -> str | None:
    codes = tuple(codes)
    if len(codes) > 1 or kind == "multiCountry":
        return SEVERAL_COUNTRIES
    return codes[0].lower() if codes else None


_BY_PROVIDER: dict[str, dict[str, str | None]] = {
    "maprando": {_token(slug): _scope(codes, kind) for slug, (codes, kind) in MAPRANDO_GEOGRAPHY.items()},
    "luckymaps": {_token(stem): _scope(codes, kind) for stem, (_name, codes, kind) in LUCKYMAPS_GEOGRAPHY.items()},
    "bbbike": {_token(path): _scope(bbbike_geography(path)[2]) for path in BBBIKE_REGION_NAMES},
    "openfietsmap": {
        **{_token(area.key): _scope(area.country_codes) for area in OPENFIETSMAP_AREAS},
        **{_token(f"europe-{key}"): _scope(codes) for key, (_name, codes) in OPENFIETSMAP_EUROPE.items()},
    },
    # OpenTopoMap names its extracts like BBBike and adds the British Isles.
    "opentopomap": {
        **{_token(key): _scope(codes) for key, codes in BBBIKE_COUNTRY_CODES.items()},
        "BRITISHISLES": SEVERAL_COUNTRIES,
    },
}


# Providers that map one country.
_ONE_COUNTRY = {"osmapa": "pl", "tmz": "jp"}


def _freizeitkarte_scope(region: str) -> str | None:
    """DEU+SOUTH is Germany, BEL-NLD-LUX and BALKAN are several countries."""
    if region.rstrip("+") in {"ALPS", "BALKAN"}:
        return SEVERAL_COUNTRIES
    return _scope({WORLD_MAP_COUNTRY_ALIASES[part] for part in re.split(r"[^A-Z]+", region)
                   if len(part) == 3 and part in WORLD_MAP_COUNTRY_ALIASES})


def region_country_scope(provider_id: Any, *regions: Any) -> str | None:
    """A lower-case country code, ``several``, or None when it is not known."""
    provider = str(provider_id or "").lower()
    if provider in _ONE_COUNTRY:
        return _ONE_COUNTRY[provider]
    for value in regions:
        region = str(value or "").strip().upper()
        if provider == "freizeitkarte":
            scope = _freizeitkarte_scope(region)
        else:
            if provider == "bbbike":
                region = _BBBIKE_STYLE.sub("", region)
            scope = _BY_PROVIDER.get(provider, {}).get(_token(region))
        if scope:
            return scope
    return None
