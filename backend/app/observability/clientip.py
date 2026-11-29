"""Resolve the real client address behind a trusted reverse proxy.

When the API runs behind nginx every request carries the proxy container as its
socket peer, so a rate limit keyed on ``request.client.host`` would give every
user the same bucket. ``TRUSTED_PROXY_IPS`` lists the proxies we control; only
when the direct peer is one of them is the first ``X-Forwarded-For`` hop used.
Anything else keeps the socket peer, so a client cannot mint fresh buckets by
sending its own forwarding header. Addresses are exact, never CIDR, and invalid
values never raise: they fall back to the socket peer.
"""

from collections.abc import Mapping
from ipaddress import ip_address
from os import environ

from fastapi import Request

TRUSTED_PROXY_VARIABLE = "TRUSTED_PROXY_IPS"
FORWARDED_FOR_HEADER = "X-Forwarded-For"
FORWARDED_PROTO_HEADER = "X-Forwarded-Proto"
UNKNOWN_PEER = "unknown"
_SCHEMES = frozenset({"http", "https"})


def _address(value: object) -> str | None:
    """Normalize an IPv4/IPv6 address, or return ``None`` when it is not one."""

    if not isinstance(value, str):
        return None
    try:
        return str(ip_address(value.strip()))
    except ValueError:
        return None


def trusted_proxies(source: Mapping[str, str] | None = None) -> frozenset[str]:
    """Parse the comma-separated trusted proxy list; empty means trust nobody."""

    raw = (environ if source is None else source).get(TRUSTED_PROXY_VARIABLE, "")
    normalized = (_address(chunk) for chunk in raw.split(","))
    return frozenset(address for address in normalized if address is not None)


def socket_peer(request: Request) -> str:
    """The direct peer of the connection, or ``unknown`` without one."""

    client = getattr(request, "client", None)
    host = getattr(client, "host", None) if client is not None else None
    return host or UNKNOWN_PEER


def _is_trusted_proxy(peer: str, trusted: frozenset[str]) -> bool:
    return bool(trusted) and _address(peer) in trusted


def client_ip(request: Request, *, source: Mapping[str, str] | None = None) -> str:
    """The address used to key rate limits and logs."""

    peer = socket_peer(request)
    if not _is_trusted_proxy(peer, trusted_proxies(source)):
        return peer
    first_hop = request.headers.get(FORWARDED_FOR_HEADER, "").split(",", 1)[0]
    return _address(first_hop) or peer


def request_scheme(request: Request, *, source: Mapping[str, str] | None = None) -> str:
    """The original request scheme, honouring only a trusted proxy's report."""

    # Starlette falls back to the configured default for http requests, so the
    # scope value is the honest one unless a proxy we control says otherwise.
    forwarded = request.headers.get(FORWARDED_PROTO_HEADER, "")
    if not forwarded:
        return request.scope.get("scheme", "http")
    scheme = forwarded.split(",", 1)[0].strip().lower()
    peer = socket_peer(request)
    if scheme in _SCHEMES and _is_trusted_proxy(peer, trusted_proxies(source)):
        return scheme
    return request.scope.get("scheme", "http")


__all__ = [
    "FORWARDED_FOR_HEADER",
    "FORWARDED_PROTO_HEADER",
    "TRUSTED_PROXY_VARIABLE",
    "client_ip",
    "request_scheme",
    "socket_peer",
    "trusted_proxies",
]
