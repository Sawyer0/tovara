"""SSRF-hardened callback URL validation with DNS-rebinding defense."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable, Mapping, Sequence
from typing import Any, cast
from urllib.parse import SplitResult, urlsplit, urlunsplit

_LOOPBACK_HOSTS = frozenset({"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"})


class SsrfBlockedError(ValueError):
    """Raised when a callback URL targets a forbidden or non-public address."""


def _normalize_address(ip_text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        address = ipaddress.ip_address(ip_text.strip())
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return address.ipv4_mapped
        if address.sixtofour is not None:
            return address.sixtofour
    return address


def is_blocked_ip(ip_text: str, *, allow_loopback: bool) -> bool:
    """Return True when an IP literal is not a safe public unicast target."""
    address = _normalize_address(ip_text)
    if address is None:
        return True
    if address.is_loopback:
        return not allow_loopback
    return bool(
        address.is_private
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


def _address_from_sockaddr(value: object) -> str | None:
    if not isinstance(value, tuple | list):
        return None
    sockaddr = cast(Sequence[Any], value)
    if sockaddr and isinstance(sockaddr[0], str):
        return sockaddr[0]
    return None


def _address_from_entry(entry: object) -> str | None:
    if isinstance(entry, str):
        return entry
    if isinstance(entry, ipaddress.IPv4Address | ipaddress.IPv6Address):
        return str(entry)
    if isinstance(entry, Mapping):
        mapping = cast(Mapping[str, Any], entry)
        for key in ("address", "ip", "host"):
            value = mapping.get(key)
            if isinstance(value, str):
                return value
        return None
    if not isinstance(entry, tuple | list):
        return None
    sequence = cast(Sequence[Any], entry)
    if not sequence:
        return None
    if isinstance(sequence[0], str):
        return sequence[0]
    if len(sequence) >= 5:
        return _address_from_sockaddr(sequence[4])
    return None


def _extract_addresses(entries: Sequence[Any]) -> list[str]:
    addresses: list[str] = []
    for entry in entries:
        address = _address_from_entry(entry)
        if address is not None:
            addresses.append(address)
    return addresses


def _validated_host(parsed: SplitResult, *, allow_loopback: bool) -> str:
    if parsed.username is not None or parsed.password is not None:
        raise SsrfBlockedError("callback url must not include userinfo")
    raw_host = parsed.hostname
    if not raw_host:
        raise SsrfBlockedError("callback url must include a host")
    host = raw_host.lower().rstrip(".")
    if not host:
        raise SsrfBlockedError("callback url must include a host")
    if host == "sprite.internal" or host.endswith(".internal"):
        raise SsrfBlockedError(f"callback host {host!r} is blocked")
    if (host in _LOOPBACK_HOSTS or host.endswith(".localhost")) and not allow_loopback:
        raise SsrfBlockedError(f"callback host {host!r} is blocked outside local env")
    return host


def _resolve_host(resolver: Callable[..., list[Any]] | None, host: str) -> list[Any]:
    resolve = resolver if resolver is not None else socket.getaddrinfo
    try:
        try:
            resolved: list[Any] = list(resolve(host, 0, type=socket.SOCK_STREAM))
        except TypeError:
            resolved = list(resolve(host, 0))
    except (socket.gaierror, OSError) as error:
        raise SsrfBlockedError(f"callback host {host!r} failed to resolve") from error
    return resolved


def validate_callback_url(
    url: str,
    *,
    app_env: str = "production",
    resolver: Callable[..., list[Any]] | None = None,
) -> tuple[str, ...]:
    """Validate URL scheme, host, and resolved DNS addresses, returning IP strings."""
    if not url.strip():
        raise SsrfBlockedError("callback url must be a non-empty string")
    parsed = urlsplit(url.strip())
    scheme = parsed.scheme.lower()
    allow_loopback = app_env == "local"
    if scheme != "https" and not (allow_loopback and scheme == "http"):
        raise SsrfBlockedError(f"callback url scheme {scheme!r} is not allowed")
    host = _validated_host(parsed, allow_loopback=allow_loopback)
    entries = _resolve_host(resolver, host)
    addresses = _extract_addresses(entries)
    if not addresses:
        raise SsrfBlockedError(f"callback host {host!r} resolved to zero addresses")
    for address in addresses:
        if is_blocked_ip(address, allow_loopback=allow_loopback):
            raise SsrfBlockedError(f"callback host {host!r} resolves to blocked address")
    return tuple(addresses)


def pin_request_url(
    url: str,
    validated_ips: tuple[str, ...],
) -> tuple[str, str, dict[str, str]]:
    """Pin the outbound URL host to a validated IP while preserving Host and SNI."""
    if not validated_ips or not validated_ips[0].strip():
        raise SsrfBlockedError("at least one validated IP is required")
    parsed = urlsplit(url.strip())
    original_host = parsed.hostname
    if not original_host:
        raise SsrfBlockedError("callback url must include a host")
    pinned_ip = validated_ips[0].strip()
    ip_host = f"[{pinned_ip}]" if ":" in pinned_ip else pinned_ip
    pinned_netloc = f"{ip_host}:{parsed.port}" if parsed.port is not None else ip_host
    pinned_url = urlunsplit(
        (parsed.scheme, pinned_netloc, parsed.path, parsed.query, parsed.fragment)
    )
    host_header = parsed.netloc
    return pinned_url, host_header, {"sni_hostname": original_host}
