"""Fixed-endpoint GET client. No raw URL, mutation, redirect or secret-output lane."""
import ipaddress
import json
import math
import os
import re
import socket
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    HTTPSHandler,
    ProxyHandler,
    Request,
    build_opener,
)

from . import __version__

_THIS_NET = ipaddress.ip_network("0.0.0.0/8")
_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")
_NAT64_LOCAL_NET = ipaddress.ip_network("64:ff9b:1::/48")
_NAT64_NETS = (ipaddress.ip_network("64:ff9b::/96"), _NAT64_LOCAL_NET)
_BROADCAST = ipaddress.ip_address("255.255.255.255")


class CoolifyError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _env_allow_private_host():
    return os.environ.get("COOLIFY_ALLOW_PRIVATE_HOST", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def validate_target_ip(ip_text, *, allow_private_host=False):
    try:
        ip = ipaddress.ip_address(str(ip_text).split("%", 1)[0])
    except ValueError as exc:
        raise CoolifyError("COOLIFY_BASE_URL resolved to an invalid IP address.") from exc
    candidates = [ip]
    if ip.version == 6:
        if ip.ipv4_mapped is not None:
            candidates.append(ip.ipv4_mapped)
        if ip.sixtofour is not None:
            candidates.append(ip.sixtofour)
        if ip.teredo is not None:
            candidates.extend(ip.teredo)
        if any(ip in net for net in _NAT64_NETS):
            candidates.append(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
    for addr in candidates:
        if (
            addr.is_loopback
            or addr.is_unspecified
            or addr.is_link_local
            or addr.is_multicast
            or addr == _BROADCAST
            or (addr.version == 4 and addr in _THIS_NET)
        ):
            raise CoolifyError(
                "COOLIFY_BASE_URL cannot target loopback, unspecified, multicast, "
                "broadcast, or link-local metadata addresses."
            )
    if not allow_private_host:
        for addr in candidates:
            if (
                addr.is_private
                or addr.is_reserved
                or not addr.is_global
                or (addr.version == 4 and addr in _CGNAT_NET)
                or (addr.version == 6 and (addr.sixtofour is not None or addr in _NAT64_LOCAL_NET))
            ):
                raise CoolifyError(
                    "COOLIFY_BASE_URL resolves to a private or Tailscale address; "
                    "pass --allow-private-host or set COOLIFY_ALLOW_PRIVATE_HOST=1 "
                    "for private-LAN Coolify instances."
                )
    return ip


def resolve_and_validate_host(hostname, port, *, allow_private_host=False):
    try:
        infos = socket.getaddrinfo(
            hostname, port, socket.AF_UNSPEC, socket.SOCK_STREAM
        )
    except OSError as exc:
        raise CoolifyError(
            "Coolify request failed: verify network, TLS, instance URL and response format. Details omitted."
        ) from exc
    if not infos:
        raise CoolifyError(
            "Coolify request failed: verify network, TLS, instance URL and response format. Details omitted."
        )
    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            raise CoolifyError("COOLIFY_BASE_URL resolved to an empty socket address.")
        validate_target_ip(sockaddr[0], allow_private_host=allow_private_host)
    return infos


class _PinnedHTTPSHandler(HTTPSHandler):
    def __init__(self, *, allow_private_host=False):
        super().__init__()
        self.allow_private_host = bool(allow_private_host)

    def https_open(self, req):
        parsed = urlsplit(req.full_url)
        host = (parsed.hostname or "").strip().rstrip(".")
        port = parsed.port or 443
        infos = resolve_and_validate_host(
            host, port, allow_private_host=self.allow_private_host
        )
        real_getaddrinfo = socket.getaddrinfo

        def pinned_getaddrinfo(target_host, target_port, *args, **kwargs):
            norm = (str(target_host) if target_host is not None else "").strip().rstrip(".")
            if norm.lower() == host.lower():
                return infos
            return real_getaddrinfo(target_host, target_port, *args, **kwargs)

        socket.getaddrinfo = pinned_getaddrinfo
        try:
            return super().https_open(req)
        finally:
            socket.getaddrinfo = real_getaddrinfo


LISTS = {"applications", "databases", "services", "servers", "projects"}
STATIC_PATHS = {"/health", "/version", "/deployments", "/vulnerabilities", "/dns/zones"} | {
    "/" + item for item in LISTS
}
DETAIL = re.compile(
    r"^/(applications|databases|services|servers)/[A-Za-z0-9_-]{1,128}"
    r"(?:/(envs|backups|vulnerabilities|image-scanning|dns))?$"
)
ALLOWED_DETAIL_SUBS = {
    ("applications", "envs"),
    ("applications", "vulnerabilities"),
    ("applications", "dns"),
    ("databases", "backups"),
    ("databases", "vulnerabilities"),
    ("services", "vulnerabilities"),
    ("services", "dns"),
    ("servers", "image-scanning"),
}
DEPLOY_DETAIL = re.compile(r"^/deployments/(?:applications/)?[A-Za-z0-9_-]{1,128}$")
VULN_PATHS = re.compile(
    r"^/(?:vulnerabilities|(?:applications|databases|services)/[A-Za-z0-9_-]{1,128}/vulnerabilities)$"
)

# Query windows are only accepted on reviewed paginated read routes.
# Keys outside these tables are rejected before any network access.
HISTORY_PARAMS = {"/deployments/applications/": {"skip": (0, 100000), "take": (1, 50)}}
VULNERABILITY_PARAMS = {"page": (1, 10000), "per_page": (1, 100)}

DEPLOYMENT_OUTCOMES = {
    "queued": "active",
    "in_progress": "active",
    "finished": "finished",
    "failed": "failed",
    "cancelled-by-user": "cancelled",
}


def identifier(value):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value or ""):
        raise CoolifyError("Invalid resource identifier; use the exact UUID from inventory.")
    return value


def allowed_path(path):
    if path in STATIC_PATHS:
        return True
    match = DETAIL.fullmatch(path)
    if match:
        if match[2] is None:
            return match[1] in {"applications", "databases"}
        return (match[1], match[2]) in ALLOWED_DETAIL_SUBS
    if path == "/deployments/applications":
        return False
    return bool(DEPLOY_DETAIL.fullmatch(path))


def validated_params(path, params):
    """Accept only documented integer pagination windows on reviewed routes."""
    if not params:
        return {}
    table = None
    for prefix, allowed in HISTORY_PARAMS.items():
        if path.startswith(prefix) and DEPLOY_DETAIL.fullmatch(path):
            table = allowed
            break
    if table is None and VULN_PATHS.fullmatch(path):
        table = VULNERABILITY_PARAMS
    if table is None:
        raise CoolifyError("Query parameters are only supported for application deployment history and vulnerabilities pagination.")
    clean = {}
    for key, value in params.items():
        bounds = table.get(key)
        if bounds is None:
            raise CoolifyError("Unsupported query parameter: %s." % key)
        if isinstance(value, bool) or not isinstance(value, int):
            raise CoolifyError("Query parameter %s must be an integer." % key)
        if not bounds[0] <= value <= bounds[1]:
            raise CoolifyError("Query parameter %s must be between %d and %d." % (key, bounds[0], bounds[1]))
        clean[key] = value
    return clean


def _reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


class Client:
    def __init__(self, base_url, token, *, timeout=20, allow_private_host=None):
        self.allow_private_host = (
            _env_allow_private_host()
            if allow_private_host is None
            else bool(allow_private_host)
        )
        try:
            url = urlsplit(base_url)
            valid = (url.scheme == "https" and url.hostname and not url.username
                     and not url.password and url.path in ("", "/")
                     and not url.query and not url.fragment and url.port != 0
                     and not any(c.isspace() for c in base_url))
        except ValueError:
            valid = False
        if not valid:
            raise CoolifyError("COOLIFY_BASE_URL must be an HTTPS instance origin, without credentials, path, query or fragment.")
        hostname = (url.hostname or "").strip().rstrip(".").lower()
        if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith(".localhost"):
            raise CoolifyError(
                "COOLIFY_BASE_URL cannot target loopback, unspecified, multicast, "
                "or link-local metadata addresses."
            )
        if hostname.endswith(".ts.net") and not self.allow_private_host:
            raise CoolifyError(
                "COOLIFY_BASE_URL targets a private Tailscale hostname; "
                "pass --allow-private-host or set COOLIFY_ALLOW_PRIVATE_HOST=1."
            )
        try:
            ipaddress.ip_address(hostname.split("%", 1)[0])
            is_ip_literal = True
        except ValueError:
            is_ip_literal = False
        if is_ip_literal:
            validate_target_ip(hostname, allow_private_host=self.allow_private_host)
        if not token or not re.fullmatch(r"[\x21-\x7E]+", token):
            raise CoolifyError("Set COOLIFY_API_TOKEN to a read-permission token.")
        self.base_url = base_url.rstrip("/")
        self._token = token
        self.timeout = timeout
        self.last_headers = {}
        # Avoid implicit credential routing through ambient proxy settings and pin resolved IPs.
        self._opener = build_opener(
            ProxyHandler({}),
            NoRedirect(),
            _PinnedHTTPSHandler(allow_private_host=self.allow_private_host),
        )

    def get_with_meta(self, path, params=None):
        if not allowed_path(path):
            raise CoolifyError("Endpoint is outside the read-only allowlist.")
        query = validated_params(path, params or {})
        prefix = "/api" if path == "/health" else "/api/v1"
        url = self.base_url + prefix + path
        if query:
            url += "?" + urlencode(sorted(query.items()))
        try:
            req = Request(url, method="GET", headers={
                "Authorization": "Bearer " + self._token, "Accept": "application/json",
                "User-Agent": "legends-coolify/" + __version__,
            })
            with self._opener.open(req, timeout=self.timeout) as response:
                raw = response.read(8 * 1024 * 1024 + 1)
                if len(raw) > 8 * 1024 * 1024:
                    raise CoolifyError("Response exceeded the 8 MiB limit.")
                headers = _extract_headers(response)
                self.last_headers = headers
                text = raw.decode("utf-8")
                if path in {"/health", "/version"}:
                    try:
                        return json.loads(text, object_pairs_hook=_reject_duplicate_keys), headers
                    except (ValueError, RecursionError):
                        return text.strip(), headers
                return json.loads(text, object_pairs_hook=_reject_duplicate_keys), headers
        except CoolifyError:
            raise
        except HTTPError as error:
            error.close()
            hint = {
                401: "check that the token is valid and API access is enabled",
                403: "check token permissions, role and team scope",
                404: "check the identifier and instance version support",
                429: "rate limited; wait for Retry-After, then retry with fewer requests",
            }.get(error.code, "check API access, team scope and permissions")
            raise CoolifyError("Coolify returned HTTP %d; %s. Response body omitted." % (error.code, hint)) from None
        except (URLError, OSError, ValueError, UnicodeError, RecursionError):
            raise CoolifyError("Coolify request failed: verify network, TLS, instance URL and response format. Details omitted.") from None

    def get(self, path, params=None):
        payload, _ = self.get_with_meta(path, params=params)
        return payload


def _extract_headers(response):
    headers = getattr(response, "headers", None)
    if headers is None:
        return {}
    if isinstance(headers, dict):
        items = headers.items()
    elif hasattr(headers, "items") and not isinstance(headers, (str, bytes)):
        try:
            items = headers.items()
        except Exception:
            return {}
    else:
        return {}
    clean = {}
    try:
        for pair in items:
            if not isinstance(pair, tuple) or len(pair) != 2:
                continue
            key, val = pair
            if isinstance(key, str) and isinstance(val, (str, int)):
                clean[key.lower()] = str(val).strip()
    except TypeError:
        return {}
    return clean


def _header_total_count(headers):
    if not isinstance(headers, dict):
        return None
    for key, val in headers.items():
        if isinstance(key, str) and key.lower() == "x-total-count":
            text = str(val).strip()
            if text.isdigit():
                return int(text)
    return None


def _nonneg_int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _pos_int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 1 else None


def _nonneg_number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value >= 0:
        return value
    if isinstance(value, float) and math.isfinite(value) and value >= 0:
        return value
    return None


def extract_collection(
    value,
    *,
    headers=None,
    page=None,
    per_page=None,
    wrapper_keys=("data", "resources", "vulnerabilities", "findings", "zones", "records", "hostnames", "items"),
):
    """Parse both v4.7.x wrapped envelopes and v4.8.0-rc.1 plain arrays with X-Total-Count."""
    header_total = _header_total_count(headers)
    caller_page = _pos_int(page)
    caller_per_page = _pos_int(per_page)
    if isinstance(value, list):
        if any(not isinstance(item, dict) for item in value):
            raise CoolifyError("Unexpected list response; refusing to report malformed entries.")
        total = header_total
        if not value:
            has_more = False
        elif total is not None:
            eff_page = caller_page if caller_page is not None else 1
            eff_per_page = caller_per_page if caller_per_page is not None else (50 if eff_page > 1 else None)
            seen = (eff_page - 1) * eff_per_page + len(value) if eff_per_page is not None else len(value)
            has_more = seen < total
        else:
            has_more = False
        return {
            "items": value,
            "total_count": total,
            "has_more": has_more,
            "envelope_format": "array",
            "pagination_source": "X-Total-Count" if header_total is not None else None,
        }
    if isinstance(value, dict):
        chosen_key = None
        for key in wrapper_keys:
            if key in value:
                chosen_key = key
                break
        if chosen_key is None:
            raise CoolifyError("Unexpected list response; refusing to report an empty inventory as success.")
        items = value[chosen_key]
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            raise CoolifyError("Unexpected list response; refusing to report malformed entries.")
        meta = value.get("meta") if isinstance(value.get("meta"), dict) else {}
        pagination = value.get("pagination") if isinstance(value.get("pagination"), dict) else {}
        links = value.get("links") if isinstance(value.get("links"), dict) else {}
        env_total = None
        for candidate in (
            value.get("total"),
            value.get("total_count"),
            value.get("count"),
            meta.get("total"),
            pagination.get("total"),
        ):
            parsed = _nonneg_int(candidate)
            if parsed is not None:
                env_total = parsed
                break
        if env_total is not None:
            total = env_total
            pagination_source = "envelope"
        elif header_total is not None:
            total = header_total
            pagination_source = "X-Total-Count"
        else:
            total = None
            pagination_source = None
        if not items:
            has_more = False
        elif total is not None:
            eff_page = None
            for candidate in (
                pagination.get("page"),
                pagination.get("current_page"),
                meta.get("current_page"),
                meta.get("page"),
                value.get("current_page"),
                value.get("page"),
                caller_page,
            ):
                parsed = _pos_int(candidate)
                if parsed is not None:
                    eff_page = parsed
                    break
            if eff_page is None:
                eff_page = 1
            eff_per_page = None
            for candidate in (
                pagination.get("per_page"),
                meta.get("per_page"),
                value.get("per_page"),
                caller_per_page,
            ):
                parsed = _pos_int(candidate)
                if parsed is not None:
                    eff_per_page = parsed
                    break
            if eff_per_page is None and eff_page > 1:
                eff_per_page = 50
            seen = (eff_page - 1) * eff_per_page + len(items) if eff_per_page is not None else len(items)
            has_more = seen < total
        else:
            has_more = False
            for container in (value, meta, pagination):
                cur = _nonneg_int(container.get("current_page") if "current_page" in container else container.get("page"))
                last = _nonneg_int(container.get("last_page") if "last_page" in container else container.get("total_pages"))
                if cur is not None and last is not None and cur < last:
                    has_more = True
                    break
                if isinstance(container.get("has_more"), bool) and container.get("has_more"):
                    has_more = True
                    break
            if not has_more and isinstance(links.get("next"), str) and links.get("next"):
                has_more = True
        return {
            "items": items,
            "total_count": total,
            "has_more": has_more,
            "envelope_format": "wrapped:" + chosen_key,
            "pagination_source": pagination_source,
        }
    raise CoolifyError("Unexpected list response; refusing to report an empty inventory as success.")


def records(value):
    if isinstance(value, dict):
        if set(value) != {"data"}:
            if "data" in value:
                raise CoolifyError("Paginated list response; refusing to report one page as a complete inventory.")
            raise CoolifyError("Unexpected list response; refusing to report an empty inventory as success.")
        value = value["data"]
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise CoolifyError("Unexpected list response; refusing to report an empty inventory as success.")
    return value


def safe_text(value):
    return value if isinstance(value, str) else None


def status_summary(value):
    raw = safe_text(value)
    parts = (raw or "").lower().split(":")
    return {"status": raw, "running": parts[0] in {"running", "started"},
            "stopped": parts[0] in {"exited", "stopped", "offline"},
            "health": parts[1] if len(parts) > 1 and parts[1] in {"healthy", "unhealthy"} else "unknown"}


def summary(item):
    if not isinstance(item, dict) or not isinstance(item.get("uuid"), str) or not item["uuid"]:
        raise CoolifyError("Unexpected resource response.")
    return {"uuid": safe_text(item.get("uuid")), "name": safe_text(item.get("name")),
            **status_summary(item.get("status"))}


def env_summary(item):
    # Never emit values, even for keys claiming to be public.
    if not isinstance(item.get("key"), str) or not item["key"]:
        raise CoolifyError("Unexpected environment response; variable key is missing.")
    return {"key": safe_text(item.get("key")),
            **{k: item.get(k) if isinstance(item.get(k), bool) else None
               for k in ("is_preview", "is_runtime", "is_buildtime")}}


def backup_summary(item):
    if not isinstance(item.get("uuid"), str) or not item["uuid"]:
        raise CoolifyError("Unexpected backup response; schedule UUID is missing.")
    return {"uuid": safe_text(item.get("uuid")),
            "enabled": item.get("enabled") if isinstance(item.get("enabled"), bool) else None,
            "frequency": safe_text(item.get("frequency")),
            "save_s3": item.get("save_s3") if isinstance(item.get("save_s3"), bool) else None}


def deployment_summary(item):
    # Whitelist only; logs and any future secret-bearing fields never pass.
    if not isinstance(item, dict) or not isinstance(item.get("deployment_uuid"), str) or not item["deployment_uuid"]:
        raise CoolifyError("Unexpected deployment response; deployment UUID is missing.")
    status = safe_text(item.get("status"))
    return {"deployment_uuid": item["deployment_uuid"], "status": status,
            "outcome": DEPLOYMENT_OUTCOMES.get(status or "", "unknown"),
            "commit": safe_text(item.get("commit")),
            "commit_message": safe_text(item.get("commit_message")),
            "created_at": safe_text(item.get("created_at")),
            "updated_at": safe_text(item.get("updated_at"))}


def deployment_window(value, skip, take):
    """Split a history envelope into its total and the returned window.

    The history route is paginated server-side; a missing count, a bare
    list, or a window inconsistent with its total and limits is a shape
    failure, never a complete history.
    """
    if isinstance(skip, bool) or not isinstance(skip, int) or skip < 0:
        raise CoolifyError("Deployment history offset must be a non-negative integer.")
    if isinstance(take, bool) or not isinstance(take, int) or take < 1:
        raise CoolifyError("Deployment history limit must be a positive integer.")
    if not isinstance(value, dict) or not isinstance(value.get("deployments"), list):
        raise CoolifyError("Unexpected deployment history response; refusing to report a partial window as complete history.")
    total = value.get("count")
    if isinstance(total, bool) or not isinstance(total, int) or total < 0:
        raise CoolifyError("Unexpected deployment history response; total count is missing.")
    items = value["deployments"]
    if any(not isinstance(entry, dict) for entry in items):
        raise CoolifyError("Unexpected deployment history response; refusing to report a partial window as complete history.")
    if len(items) > take:
        raise CoolifyError("Inconsistent deployment history window; refusing to report it as a trustworthy page.")
    if skip >= total:
        if items:
            raise CoolifyError("Inconsistent deployment history window; refusing to report it as a trustworthy page.")
    elif not items or skip + len(items) > total:
        raise CoolifyError("Inconsistent deployment history window; refusing to report it as a trustworthy page.")
    return total, items


def _safe_id(value):
    if isinstance(value, str) and value:
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return None


def _severity_counts(mapping):
    if not isinstance(mapping, dict):
        return None
    out = {}
    for key, alt_key in (
        ("critical", "critical_count"),
        ("high", "high_count"),
        ("medium", "medium_count"),
        ("low", "low_count"),
        ("unknown", "unknown_count"),
        ("exploited", "exploited_count"),
        ("total", "problem_count"),
    ):
        parsed = _nonneg_int(mapping.get(key))
        if parsed is None:
            parsed = _nonneg_int(mapping.get(alt_key))
        if parsed is not None:
            out[key] = parsed
    if "total" not in out:
        alt = _nonneg_int(mapping.get("vulnerability_count"))
        if alt is not None:
            out["total"] = alt
    return out or None


def _security_summary(security):
    if not isinstance(security, dict):
        return None
    eol = security.get("eol")
    return {
        "status": safe_text(security.get("status")),
        "label": safe_text(security.get("label")),
        "action": safe_text(security.get("action")),
        "check_reason": safe_text(security.get("check_reason")),
        "checked_at": safe_text(security.get("checked_at")),
        "problem_count": _nonneg_int(security.get("problem_count")),
        "exploited_count": _nonneg_int(security.get("exploited_count")),
        "any_exploited": (
            security.get("any_exploited")
            if isinstance(security.get("any_exploited"), bool)
            else None
        ),
        "critical_count": _nonneg_int(security.get("critical_count")),
        "high_count": _nonneg_int(security.get("high_count")),
        "medium_count": _nonneg_int(security.get("medium_count")),
        "eol": eol if isinstance(eol, (bool, str)) else None,
    }


def vulnerability_envelope_meta(payload):
    """Extract whitelisted Coolify v4.7.x scoped vulnerability envelope metadata."""
    if not isinstance(payload, dict):
        return {}
    meta = {}
    if "off_reason" in payload:
        meta["off_reason"] = safe_text(payload.get("off_reason"))
    if "security" in payload:
        meta["security"] = _security_summary(payload.get("security"))
    raw_images = payload.get("images")
    if isinstance(raw_images, list):
        meta["images_count"] = len(raw_images)
    elif isinstance(raw_images, dict):
        total_images = _nonneg_int(raw_images.get("total"))
        if total_images is not None:
            meta["images_count"] = total_images
    raw_pag = payload.get("pagination")
    if isinstance(raw_pag, dict):
        pag = {}
        for key in ("page", "per_page", "total", "current_page", "last_page", "total_pages"):
            parsed = _nonneg_int(raw_pag.get(key))
            if parsed is not None:
                pag[key] = parsed
        if isinstance(raw_pag.get("has_more"), bool):
            pag["has_more"] = raw_pag["has_more"]
        if pag:
            meta["pagination"] = pag
    return meta


def _first_cve_alias(aliases):
    if not isinstance(aliases, list):
        return None
    for entry in aliases:
        if isinstance(entry, str) and entry.upper().startswith("CVE-"):
            return entry
    return None


def vulnerability_summary(item):
    # Whitelist only; never emit secrets, env values, tokens, or raw scanner logs.
    if not isinstance(item, dict):
        raise CoolifyError("Unexpected vulnerability response.")
    sec = item.get("security") if isinstance(item.get("security"), dict) else None
    item_id = _safe_id(item.get("uuid")) or _safe_id(item.get("id"))
    cve = (
        safe_text(item.get("cve"))
        or safe_text(item.get("display_id"))
        or safe_text(item.get("displayId"))
        or safe_text(item.get("vulnerability_id"))
        or safe_text(item.get("advisory_id"))
        or _first_cve_alias(item.get("aliases"))
        or (item_id if isinstance(item_id, str) and item_id.upper().startswith("CVE-") else None)
    ) or None
    package = (
        safe_text(item.get("package"))
        or safe_text(item.get("package_name"))
        or safe_text(item.get("pkg_name"))
    )
    resource_uuid = safe_text(item.get("resource_uuid")) or safe_text(item.get("owner_uuid"))
    if resource_uuid is None and any(
        k in item
        for k in (
            "resource_type",
            "type",
            "vulnerabilities",
            "critical",
            "high",
            "vulnerability_count",
            "security",
        )
    ):
        resource_uuid = safe_text(item.get("uuid"))
    resource_name = safe_text(item.get("resource_name")) or safe_text(item.get("name"))
    image = safe_text(item.get("image")) or safe_text(item.get("image_ref"))
    if not any((item_id, cve, package, resource_uuid, resource_name, image)):
        raise CoolifyError("Unexpected vulnerability response; item identifier is missing.")
    counts = (
        _severity_counts(item.get("summary"))
        or _severity_counts(sec)
        or _severity_counts(item)
    )
    status = (
        safe_text(item.get("status"))
        or safe_text(item.get("state"))
        or safe_text(item.get("fixState"))
        or (safe_text(sec.get("status")) if sec else None)
    )
    scanned_at = (
        safe_text(item.get("scanned_at"))
        or safe_text(item.get("last_scan_at"))
        or safe_text(item.get("updated_at"))
        or (safe_text(sec.get("checked_at")) if sec else None)
    )
    result = {
        "id": item_id,
        "cve": cve,
        "severity": safe_text(item.get("severity")),
        "package": package,
        "installed_version": safe_text(item.get("installed_version")) or safe_text(item.get("version")),
        "fixed_version": (
            safe_text(item.get("fixed_version"))
            or safe_text(item.get("fixed_in"))
            or safe_text(item.get("fixedIn"))
        ),
        "status": status,
        "resource_uuid": resource_uuid,
        "resource_name": resource_name,
        "resource_type": safe_text(item.get("resource_type")) or safe_text(item.get("type")),
        "image": image,
        "scanned_at": scanned_at,
    }
    if isinstance(item.get("kev"), bool):
        result["kev"] = item["kev"]
    cvss = _nonneg_number(item.get("cvss_score"))
    if cvss is None:
        cvss = _nonneg_number(item.get("cvssScore"))
    if cvss is not None:
        result["cvss_score"] = cvss
    for key in ("package_type", "title", "advisory_url"):
        text = safe_text(item.get(key))
        if text is not None:
            result[key] = text
    if counts is not None:
        result["counts"] = counts
    if sec is not None:
        result["security"] = _security_summary(sec)
    raw_images = item.get("images")
    if isinstance(raw_images, dict):
        img_meta = {}
        for key in ("total", "update"):
            parsed = _nonneg_int(raw_images.get(key))
            if parsed is not None:
                img_meta[key] = parsed
        if img_meta:
            result["images"] = img_meta
    return result


def _scan_item_summary(item):
    if not isinstance(item, dict):
        raise CoolifyError("Unexpected image scanning entry.")
    item_id = _safe_id(item.get("uuid")) or _safe_id(item.get("id"))
    image = safe_text(item.get("image")) or safe_text(item.get("name"))
    status = safe_text(item.get("status"))
    if not any((item_id, image, status)):
        raise CoolifyError("Unexpected image scanning entry; identifier is missing.")
    counts = _severity_counts(item.get("summary") if isinstance(item.get("summary"), dict) else item)
    out = {
        "id": item_id,
        "image": image,
        "status": status,
        "scanned_at": (
            safe_text(item.get("scanned_at"))
            or safe_text(item.get("last_scan_at"))
            or safe_text(item.get("updated_at"))
        ),
    }
    if counts is not None:
        out["counts"] = counts
    return out


_SCAN_CONFIG_KEYS = {
    "enabled",
    "is_image_scan_enabled",
    "is_image_scanning_enabled",
    "image_scan_memory_mb",
    "image_scan_syft_timeout",
    "image_scan_grype_timeout",
    "image_scan_cpus",
    "image_rescan_days",
    "scanner_state",
    "scanner_failed_step",
    "scanner_built_at",
    "scanner_disk_used_bytes",
    "scanner",
    "tool",
    "status",
    "schedule",
    "cron",
    "frequency",
    "last_scan_at",
    "updated_at",
    "summary",
    "counts",
    "scans",
    "images",
    "trivy_version",
    "server_uuid",
    "uuid",
}


def image_scanning_summary(value, *, headers=None):
    # Whitelist server image-scanning settings/status or scan lists without leaking credentials.
    if isinstance(value, list):
        col = extract_collection(value, headers=headers)
        return {
            "envelope_format": col["envelope_format"],
            "total_count": col["total_count"],
            "has_more": col["has_more"],
            "enabled": None,
            "scanner": None,
            "status": None,
            "schedule": None,
            "last_scan_at": None,
            "counts": None,
            "scans": [_scan_item_summary(entry) for entry in col["items"]],
        }
    if not isinstance(value, dict):
        raise CoolifyError("Unexpected image scanning response.")
    envelope_format = "object"
    obj = value
    if set(value) == {"data"}:
        inner = value["data"]
        if isinstance(inner, list):
            col = extract_collection(value, headers=headers)
            return {
                "envelope_format": col["envelope_format"],
                "total_count": col["total_count"],
                "has_more": col["has_more"],
                "enabled": None,
                "scanner": None,
                "status": None,
                "schedule": None,
                "last_scan_at": None,
                "counts": None,
                "scans": [_scan_item_summary(entry) for entry in col["items"]],
            }
        if isinstance(inner, dict):
            obj = inner
            envelope_format = "wrapped:data"
        else:
            raise CoolifyError("Unexpected image scanning response.")
    if not any(key in obj for key in _SCAN_CONFIG_KEYS):
        if any(key in obj for key in ("data", "resources", "items")):
            col = extract_collection(obj, headers=headers, wrapper_keys=("data", "resources", "items"))
            return {
                "envelope_format": col["envelope_format"],
                "total_count": col["total_count"],
                "has_more": col["has_more"],
                "enabled": None,
                "scanner": None,
                "status": None,
                "schedule": None,
                "last_scan_at": None,
                "counts": None,
                "scans": [_scan_item_summary(entry) for entry in col["items"]],
            }
        raise CoolifyError("Unexpected image scanning response.")
    enabled = None
    for key in ("enabled", "is_image_scan_enabled", "is_image_scanning_enabled"):
        val = obj.get(key)
        if isinstance(val, bool):
            enabled = val
            break
    raw_scans = obj.get("scans") if isinstance(obj.get("scans"), list) else (
        obj.get("images") if isinstance(obj.get("images"), list) else []
    )
    scans = [_scan_item_summary(entry) for entry in raw_scans]
    counts = _severity_counts(
        obj.get("summary")
        if isinstance(obj.get("summary"), dict)
        else (obj.get("counts") if isinstance(obj.get("counts"), dict) else obj)
    )
    result = {
        "envelope_format": envelope_format,
        "total_count": _header_total_count(headers),
        "has_more": False,
        "enabled": enabled,
        "scanner": safe_text(obj.get("scanner")) or safe_text(obj.get("tool")),
        "status": safe_text(obj.get("status")) or safe_text(obj.get("scanner_state")),
        "schedule": (
            safe_text(obj.get("schedule"))
            or safe_text(obj.get("cron"))
            or safe_text(obj.get("frequency"))
        ),
        "last_scan_at": safe_text(obj.get("last_scan_at")) or safe_text(obj.get("updated_at")),
        "counts": counts,
        "scans": scans,
    }
    for key in (
        "image_scan_memory_mb",
        "image_scan_syft_timeout",
        "image_scan_grype_timeout",
        "image_rescan_days",
        "scanner_disk_used_bytes",
    ):
        if key in obj:
            result[key] = _nonneg_int(obj.get(key))
    if "image_scan_cpus" in obj:
        result["image_scan_cpus"] = _nonneg_number(obj.get("image_scan_cpus"))
    for key in ("scanner_state", "scanner_failed_step", "scanner_built_at"):
        if key in obj:
            result[key] = safe_text(obj.get(key))
    return result


def _dns_provider_summary(entry):
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        out = {}
        entry_id = _safe_id(entry.get("uuid")) or _safe_id(entry.get("id"))
        if entry_id is not None:
            out["id"] = entry_id
        for key in (
            "name",
            "provider",
            "type",
            "status",
            "zone",
            "integration_token_uuid",
            "integration_token_name",
        ):
            text = safe_text(entry.get(key))
            if text is not None:
                out[key] = text
        for key in ("automatic_dns", "proxied_dns"):
            val = entry.get(key)
            if isinstance(val, bool):
                out[key] = val
        return out or None
    return None


def _dns_record_summary(entry):
    if not isinstance(entry, dict):
        return None
    ttl = entry.get("ttl")
    out = {
        "id": _safe_id(entry.get("uuid")) or _safe_id(entry.get("id")),
        "name": (
            safe_text(entry.get("name"))
            or safe_text(entry.get("hostname"))
            or safe_text(entry.get("zone"))
            or safe_text(entry.get("domain"))
            or safe_text(entry.get("fqdn"))
        ),
        "type": safe_text(entry.get("type")) or safe_text(entry.get("record_type")),
        "provider": safe_text(entry.get("provider")),
        "status": safe_text(entry.get("status")),
        "target": (
            safe_text(entry.get("target"))
            or safe_text(entry.get("address"))
            or safe_text(entry.get("content"))
        ),
        "proxied": entry.get("proxied") if isinstance(entry.get("proxied"), bool) else None,
        "ttl": ttl if isinstance(ttl, int) and not isinstance(ttl, bool) else None,
    }
    if isinstance(entry.get("owned"), bool):
        out["owned"] = entry["owned"]
    tok_uuid = safe_text(entry.get("integration_token_uuid"))
    if tok_uuid is not None:
        out["integration_token_uuid"] = tok_uuid
    return out


def dns_envelope_meta(payload):
    """Extract whitelisted Coolify v4.7.x resource DNS address metadata."""
    if not isinstance(payload, dict):
        return {}
    meta = {}
    if "default_address" in payload:
        meta["default_address"] = safe_text(payload.get("default_address"))
    raw_addrs = payload.get("public_addresses")
    if isinstance(raw_addrs, list):
        meta["public_addresses"] = [addr for addr in raw_addrs if isinstance(addr, str)]
    return meta


def dns_summary(item):
    # Whitelist DNS zone/record/hostname metadata only; never emit API tokens or provider secrets.
    if not isinstance(item, dict):
        raise CoolifyError("Unexpected DNS response.")
    item_id = _safe_id(item.get("uuid")) or _safe_id(item.get("id"))
    name = (
        safe_text(item.get("name"))
        or safe_text(item.get("hostname"))
        or safe_text(item.get("zone"))
        or safe_text(item.get("domain"))
        or safe_text(item.get("fqdn"))
    )
    if not any((item_id, name)):
        raise CoolifyError("Unexpected DNS response; zone or record identifier is missing.")
    ttl = item.get("ttl")
    out = {
        "id": item_id,
        "name": name,
        "type": safe_text(item.get("type")) or safe_text(item.get("record_type")),
        "provider": safe_text(item.get("provider")),
        "status": safe_text(item.get("status")),
        "target": (
            safe_text(item.get("target"))
            or safe_text(item.get("address"))
            or safe_text(item.get("content"))
        ),
        "proxied": item.get("proxied") if isinstance(item.get("proxied"), bool) else None,
        "ttl": ttl if isinstance(ttl, int) and not isinstance(ttl, bool) else None,
    }
    if isinstance(item.get("owned"), bool):
        out["owned"] = item["owned"]
    if "account_name" in item:
        out["account_name"] = safe_text(item.get("account_name"))
    for key in ("integration_token_uuid", "integration_token_name"):
        text = safe_text(item.get(key))
        if text is not None:
            out[key] = text
    if "managed_records_count" in item:
        count = _nonneg_int(item.get("managed_records_count"))
        if count is not None:
            out["managed_records_count"] = count
    if isinstance(item.get("providers"), list):
        providers = []
        for entry in item["providers"]:
            cleaned = _dns_provider_summary(entry)
            if cleaned is not None:
                providers.append(cleaned)
        out["providers"] = providers
    if isinstance(item.get("records"), list):
        recs = []
        for entry in item["records"]:
            cleaned = _dns_record_summary(entry)
            if cleaned is not None:
                recs.append(cleaned)
        out["records"] = recs
    return out


def scrub_token(value, token):
    """Remove a known Bearer [REDACTED] even if it is reflected in a display field."""
    if isinstance(value, str):
        return value.replace(token, "[redacted]") if token else value
    if isinstance(value, list):
        return [scrub_token(item, token) for item in value]
    if isinstance(value, dict):
        return {key: scrub_token(item, token) for key, item in value.items()}
    return value
