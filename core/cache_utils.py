import hashlib
from typing import Any, Optional

from django.conf import settings
from django.core.cache import cache

PRODUCTS_VERSION_KEY = "pos:products:version"
REPORTS_VERSION_KEY = "pos:reports:version"


def _get_version(version_key: str) -> int:
    try:
        val = cache.get(version_key)
        if val is None:
            cache.set(version_key, 1, timeout=None)
            return 1
        return int(val)
    except Exception:
        return 1


def _bump_version(version_key: str) -> None:
    try:
        current = cache.get(version_key)
        if current is None:
            cache.set(version_key, 2, timeout=None)
        else:
            cache.incr(version_key)
    except Exception:
        pass


def build_cache_key(prefix: str, version_key: str, *parts: Any) -> str:
    version = _get_version(version_key)
    raw = "|".join("" if p is None else str(p) for p in parts)
    digest = hashlib.md5(raw.encode("utf-8")).hexdigest()
    return f"pos:{prefix}:v{version}:{digest}"


def cache_get_safe(key: str) -> Optional[Any]:
    try:
        return cache.get(key)
    except Exception:
        return None


def cache_set_safe(key: str, value: Any, timeout: Optional[int] = None) -> None:
    try:
        ttl = settings.CACHE_TTL_SECONDS if timeout is None else timeout
        cache.set(key, value, timeout=ttl)
    except Exception:
        pass


def invalidate_products_cache() -> None:
    _bump_version(PRODUCTS_VERSION_KEY)


def invalidate_reports_cache() -> None:
    _bump_version(REPORTS_VERSION_KEY)
