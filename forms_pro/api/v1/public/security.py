"""Public-endpoint guards: CAPTCHA and rate limiting.

The CAPTCHA logic itself lives in forms_pro.services.security.captcha; this
module only turns its result into the HTTP-facing error.
"""

import frappe
from frappe import _

from forms_pro.services.security import captcha as captcha_service

RATE_LIMIT_PER_MINUTE = 10


class SubmissionRefused(frappe.PermissionError):
    """A public submission refused by the CAPTCHA or the rate limit.

    This is an expected 403, not a fault, so Frappe writes no Error Log for it.
    The CAPTCHA service logs a configuration problem itself, once an hour.
    """

    skip_error_log = True


def verify_captcha(token: str | None, action: str = "submit", form_captcha: int | None = None):
    """
    Verify a submission's CAPTCHA token.

    Returns the score when verification passes, or None when CAPTCHA is turned
    off. Throws SubmissionRefused (a PermissionError) otherwise.
    """
    if not captcha_service.is_enabled(form_captcha):
        return None

    try:
        return captcha_service.verify(token, action=action)
    except captcha_service.CaptchaError as exc:
        frappe.throw(_(str(exc)), exc=SubmissionRefused)


def check_rate_limit(route: str):
    """Cap submissions per IP per form so a public endpoint can't be hammered."""
    from forms_pro.services.security.rate_limit import check

    ip = getattr(frappe.local, "request_ip", None) or "unknown"
    if not check(f"submit:{route}:{ip}", max_requests=RATE_LIMIT_PER_MINUTE, window_seconds=60):
        frappe.throw(
            _("Too many requests. Please try again later."),
            exc=SubmissionRefused,
        )
