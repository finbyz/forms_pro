import re
from urllib.parse import urlsplit

import frappe
from frappe import _
from frappe.utils import cint

_EMBED_HOST_RE = re.compile(
    r"^(?:\*\.)?[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*$"
)
_LOCAL_EMBED_HOSTS = {"localhost", "127.0.0.1", "::1"}


def validate_web_url(value, label):
    value = (value or "").strip()
    if not value:
        return ""
    try:
        parsed = urlsplit(value)
        valid = (
            parsed.scheme.lower() in ("http", "https")
            and parsed.hostname
            and not parsed.username
            and not parsed.password
            and not any(character.isspace() for character in value)
        )
        parsed.port
    except ValueError:
        valid = False
    if not valid:
        frappe.throw(_("{0} must be a complete http:// or https:// address.").format(label))
    return value


def validate_public_form_url(value):
    """The address forms are shared at: scheme and host (and port), nothing after it."""
    value = validate_web_url(value, "Public Form Address").rstrip("/")
    if not value:
        return ""
    parsed = urlsplit(value)
    if parsed.path or parsed.query or parsed.fragment:
        frappe.throw(
            _("Public Form Address must be the address only, for example {0}, without a path.").format(
                "https://forms.example.com"
            )
        )
    if parsed.scheme.lower() != "https" and (parsed.hostname or "").lower() not in _LOCAL_EMBED_HOSTS:
        frappe.throw(_("Public Form Address must start with https://."))
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def public_form_base_url():
    """The configured Public Form Address, or "" when forms use the address they are opened at.

    No server-side fallback on purpose: `get_url()` can differ from the host the
    author is actually on (a wrong host_name, a proxy), and a share link that
    names another host is worse than none. The browser falls back to its own origin.
    """
    return (frappe.get_cached_doc("Forms Pro Settings").get("public_form_url") or "").strip()


def public_watermark():
    settings = frappe.get_cached_doc("Forms Pro Settings")
    label = (settings.get("watermark_label") or "").strip()
    url = (settings.get("watermark_url") or "").strip()
    try:
        url = validate_web_url(url, _("Watermark Link"))
    except frappe.ValidationError:
        url = ""
    return {
        "enabled": bool(cint(settings.get("watermark_enabled")) and label),
        "label": label,
        "url": url,
    }


def _allowed_stylesheet_hosts():
    settings = frappe.get_cached_doc("Forms Pro Settings")
    raw = settings.get("allowed_stylesheet_hosts") or ""
    return {h.strip().lower() for h in raw.replace(",", "\n").splitlines() if h.strip()}


def validate_stylesheet_url(value, label=None, allowed_hosts=None):
    """
    A stylesheet loads into a public page, so it is held to a stricter rule than
    other links: https only, and when Forms Pro Settings lists allowed hosts,
    only those hosts. A third-party sheet can restyle the page or read values
    through attribute selectors.
    """
    label = label or _("Stylesheet URL")
    value = validate_web_url(value, label)
    if not value:
        return ""
    parsed = urlsplit(value)
    if parsed.scheme.lower() != "https":
        frappe.throw(_("{0} must start with https://.").format(label))
    allowed = set(allowed_hosts) if allowed_hosts is not None else _allowed_stylesheet_hosts()
    if allowed and parsed.hostname.lower() not in allowed:
        frappe.throw(
            _("{0} must be on one of these hosts: {1}.").format(label, ", ".join(sorted(allowed)))
        )
    return value


def public_stylesheet_url(form_url=None):
    """The stylesheet a visitor gets: the form's own, else the site default. Re-checked on every read."""
    settings = frappe.get_cached_doc("Forms Pro Settings")
    for candidate in (form_url, settings.get("default_stylesheet_url")):
        try:
            url = validate_stylesheet_url(candidate)
        except frappe.ValidationError:
            frappe.clear_last_message()
            continue
        if url:
            return url
    return ""


def _parse_single_embed_origin(raw: str) -> str:
    entry = raw.strip().rstrip("/")
    if not entry:
        return ""
    if any(ch.isspace() or ch in ";," for ch in entry):
        frappe.throw(_("Allowed Embed Origins must contain one origin per line without spaces or semicolons."))

    # Accept bare host/domain entries (e.g. "megasol.ch") as HTTPS origins.
    candidate = entry if "://" in entry else f"https://{entry}"
    try:
        parsed = urlsplit(candidate)
        port = parsed.port
    except ValueError:
        frappe.throw(_("Invalid embed origin: {0}").format(entry))

    scheme = parsed.scheme.lower()
    hostname = (parsed.hostname or "").lower()
    is_local = hostname in _LOCAL_EMBED_HOSTS
    if scheme != "https" and not (scheme == "http" and is_local):
        frappe.throw(_("Allowed Embed Origins must use https:// (got {0}).").format(entry))

    if (
        not hostname
        or hostname.startswith("*.") and "." not in hostname[2:]
        or (not is_local and "." not in hostname)
        or (hostname != "::1" and not _EMBED_HOST_RE.fullmatch(hostname))
        or parsed.username
        or parsed.password
        or parsed.path
        or parsed.query
        or parsed.fragment
    ):
        frappe.throw(_("Invalid embed origin: {0}").format(entry))

    host_part = f"[{hostname}]" if ":" in hostname else hostname
    expected_netloc = f"{host_part}{f':{port}' if port else ''}"
    if parsed.netloc.lower() != expected_netloc:
        frappe.throw(_("Invalid embed origin: {0}").format(entry))
    return f"{scheme}://{expected_netloc}"


def parse_embed_origins(value: str | None) -> list[str]:
    """Validate and deduplicate Allowed Embed Origins from Forms Pro Settings."""
    origins: list[str] = []
    for raw_line in (value or "").replace(",", "\n").splitlines():
        origin = _parse_single_embed_origin(raw_line)
        if origin and origin not in origins:
            origins.append(origin)
    return origins


def allowed_embed_origins() -> list[str]:
    """Configured iframe embedding origins, ignoring malformed entries on read."""
    try:
        raw = frappe.get_cached_doc("Forms Pro Settings").get("allowed_embed_origins") or ""
    except Exception:
        return []

    origins: list[str] = []
    for raw_line in raw.replace(",", "\n").splitlines():
        try:
            origin = _parse_single_embed_origin(raw_line)
        except frappe.ValidationError:
            frappe.clear_last_message()
            continue
        if origin and origin not in origins:
            origins.append(origin)
    return origins


def frame_ancestors_policy() -> str:
    """Content-Security-Policy frame-ancestors directive for public forms."""
    origins = allowed_embed_origins()
    if not origins:
        return "frame-ancestors *"
    return "frame-ancestors 'self' " + " ".join(origins)
