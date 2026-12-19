"""Rate limiting on Django's cache (a shared DatabaseCache in production, see settings.CACHES)."""
import hashlib
import ipaddress
import time

from django.conf import settings
from django.core.cache import cache


def client_ip(request):
    """Best-effort client IP as a string, or None. Forwarding headers are read only when
    settings.TRUST_X_FORWARDED_FOR is true (a proxy that overwrites them, e.g. Vercel)."""
    meta = request.META
    ip = meta.get("REMOTE_ADDR") or ""
    if getattr(settings, "TRUST_X_FORWARDED_FOR", False):
        xff = [p.strip() for p in meta.get("HTTP_X_FORWARDED_FOR", "").split(",") if p.strip()]
        ip = meta.get("HTTP_X_VERCEL_FORWARDED_FOR", "").strip() or meta.get("HTTP_X_REAL_IP", "").strip() or (xff[-1] if xff else "") or ip
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return None
    if addr.version == 6 and addr.ipv4_mapped:  # ::ffff:1.2.3.4 is the same client as 1.2.3.4
        return str(addr.ipv4_mapped)
    return str(addr)


def throttle_ip(request):
    """client_ip() for rate-limit keys: an IPv6 client is keyed on its /64, because one user controls the
    whole network and could otherwise rotate addresses for free. Audit rows keep the exact client_ip()."""
    ip = client_ip(request)
    if ip and ":" in ip:
        return str(ipaddress.ip_network(f"{ip}/64", strict=False).network_address) + "/64"
    return ip


def _k(*parts) -> str:
    return "rl:" + hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:40]


def count_hit(key: str, window: int) -> int:
    """Fixed-window counter that keeps its original expiry (DatabaseCache.incr would reset the TTL to the
    default 300 s). Read-modify-write: a burst of parallel requests can lose a few counts. Fine for
    abuse limits; the login throttle below uses atomic slots instead."""
    now = time.time()
    n, expires = cache.get(key) or (0, now + window)
    if expires <= now:
        n, expires = 0, now + window
    n += 1
    cache.set(key, (n, expires), max(1, int(expires - now) + 1))
    return n


def allow(scope: str, key, limit: int, window: int) -> bool:
    return count_hit(_k("allow", scope, key), window) <= limit


# ---- login throttle: atomic, cooling

LOCK_BASE, LOCK_MAX, STRIKE_TTL = 900, 86400, 86400


def take_slot(scope: str, key, limit: int, window: int) -> bool:
    """Atomically claim one of `limit` attempt slots (cache.add is a unique-key insert, so parallel
    requests cannot both take the same slot). False once all slots are taken or the key is locked.
    The attempt is counted BEFORE the password is checked, so a burst cannot out-run the limit."""
    base = _k("slot", scope, key)
    if cache.get(base + ":lock"):
        return False
    for i in range(limit):
        if cache.add(f"{base}:{i}", 1, window):
            return True
    if cache.add(base + ":lock", 1, LOCK_MAX):  # one winner per lock; it then sets the real duration
        strikes = (cache.get(base + ":strikes") or 0) + 1
        cache.set(base + ":strikes", strikes, STRIKE_TTL)
        cache.set(base + ":lock", 1, min(LOCK_MAX, LOCK_BASE * 2 ** (strikes - 1)))
    return False


def clear_slots(scope: str, key, limit: int) -> None:
    base = _k("slot", scope, key)
    cache.delete_many([f"{base}:{i}" for i in range(limit)])
