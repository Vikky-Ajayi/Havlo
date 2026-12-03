"""
Resend email service.

Used for:
- Welcome email on user registration
- New unread inbox message notification email
- Admin / agent notification emails
- StaleListings report-ready emails

Like every other integration in this codebase, the service is fully optional:
when RESEND_API_KEY / EMAIL_FROM are not configured the helpers log a warning
and return False. They never raise, so the API request that triggered the
email cannot fail because of an email problem.

Sending is performed in a worker thread (the Resend SDK is sync), and is
always called from a FastAPI BackgroundTask so the user-facing HTTP response
is sent before Resend is contacted.
"""
from __future__ import annotations

import asyncio
import base64
import html as _html_lib
import logging
import time
from pathlib import Path
from typing import Any, Iterable, Optional
from urllib.parse import quote

from app.config import get_settings

logger = logging.getLogger(__name__)

# Retry policy — short, bounded, sync-safe.
_RETRY_ATTEMPTS = 3
_RETRY_BACKOFF_S = (1, 3, 6)


def _is_configured() -> bool:
    s = get_settings()
    return bool(s.RESEND_API_KEY and s.EMAIL_FROM)


def _send_sync(
    to_email: str,
    subject: str,
    html_body: str,
    plain_body: str,
    attachments: Optional[list[dict]] = None,
    unsubscribe_url: Optional[str] = None,
    utm_campaign: Optional[str] = None,
    utm_content: Optional[str] = None,
    from_name: Optional[str] = None,
) -> bool:
    """Synchronous send with bounded retries. Always returns a bool, never raises.

    utm_campaign (the funnel flows): every link to the site in the email gets
    utm_source=email, utm_medium=email, utm_campaign and utm_content (the
    step), so a visit from it shows where it came from (attribution.py).

    unsubscribe_url (marketing emails): sent as the List-Unsubscribe and
    List-Unsubscribe-Post headers, so Gmail, Yahoo and others show their own
    "Unsubscribe" button and can opt the reader out in one click (a POST to
    that URL). Bulk senders without these headers are far more likely to be
    filtered to spam.

    Retries on transient errors (HTTP 429 rate-limit, HTTP 5xx, network/timeout).
    Permanent 4xx failures (other than 429) are not retried.
    """
    if not _is_configured():
        logger.warning(
            "Skipping email to %s — Resend is not configured (RESEND_API_KEY=%s, EMAIL_FROM=%s).",
            to_email,
            "set" if get_settings().RESEND_API_KEY else "MISSING",
            get_settings().EMAIL_FROM or "MISSING",
        )
        return False

    try:
        import resend  # type: ignore[import]
    except ImportError:
        logger.warning("resend package not installed — email is disabled.")
        return False

    if utm_campaign:
        from app.services import attribution

        html_body = attribution.tag_html(html_body, campaign=utm_campaign, content=utm_content)
        plain_body = attribution.tag_text(plain_body, source="email", campaign=utm_campaign, content=utm_content)

    s = get_settings()
    resend.api_key = s.RESEND_API_KEY

    from_name = (from_name or s.EMAIL_FROM_NAME or "Havlo").strip()
    from_field = f"{from_name} <{s.EMAIL_FROM}>"

    params: dict = {
        "from": from_field,
        "to": [to_email],
        "subject": subject,
        "html": html_body,
        "text": plain_body,
    }
    if s.EMAIL_REPLY_TO:
        params["reply_to"] = s.EMAIL_REPLY_TO
    if attachments:
        params["attachments"] = attachments
    if unsubscribe_url:
        params["headers"] = {
            "List-Unsubscribe": f"<{unsubscribe_url}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        }

    last_error: Optional[str] = None
    for attempt in range(1, _RETRY_ATTEMPTS + 1):
        try:
            result = resend.Emails.send(params)
            email_id = result.get("id") if isinstance(result, dict) else getattr(result, "id", None)
            if email_id:
                logger.info(
                    "Email delivered to %s (subject=%r, id=%s, attempt=%d)",
                    to_email, subject, email_id, attempt,
                )
                return True
            # Unexpected response without an id
            logger.error(
                "Resend returned no id for %s (attempt %d/%d): %s",
                to_email, attempt, _RETRY_ATTEMPTS, result,
            )
            last_error = f"no_id result={result}"
            # Treat as transient — may be a brief API hiccup
        except Exception as exc:  # noqa: BLE001
            status_code = getattr(exc, "status_code", None)
            body = getattr(exc, "body", None)
            try:
                body_preview = (
                    body.decode("utf-8", "replace") if isinstance(body, (bytes, bytearray))
                    else str(body or "")
                )[:500]
            except Exception:
                body_preview = str(exc)[:500]
            transient = (
                status_code is None
                or status_code == 429
                or (isinstance(status_code, int) and 500 <= status_code < 600)
            )
            logger.error(
                "Resend %s for %s (attempt %d/%d, from=%s): status=%s body=%s exc=%s",
                "transient error" if transient else "permanent error",
                to_email, attempt, _RETRY_ATTEMPTS, s.EMAIL_FROM,
                status_code if status_code is not None else "n/a",
                body_preview, exc,
            )
            last_error = f"status={status_code} body={body_preview!r}" if status_code else str(exc)
            if not transient:
                return False

        if attempt < _RETRY_ATTEMPTS:
            time.sleep(_RETRY_BACKOFF_S[attempt - 1])

    logger.error(
        "Resend send permanently failed for %s after %d attempts: %s",
        to_email, _RETRY_ATTEMPTS, last_error,
    )
    return False


async def _send_async(to_email: str, subject: str, html_body: str, plain_body: str) -> bool:
    return await asyncio.to_thread(_send_sync, to_email, subject, html_body, plain_body)


_EMAIL_PREVIEW_TEMPLATES = (
    "welcome",
    "inbox-notice",
    "admin-notice",
    "custom-offer-confirmation",
    "custom-offer-status",
    "product-access-magic-link",
    "stale-report-ready",
    "stale-agent-notification",
)


def _frontend_base_url(*, preview: bool = False, override: str | None = None) -> str:
    if override and override.strip():
        return override.strip().rstrip("/")

    configured = (get_settings().FRONTEND_URL or "").strip().rstrip("/")
    if preview:
        if configured and ("localhost" in configured or "127.0.0.1" in configured):
            return "http://localhost:5001"
        return configured or "http://localhost:5001"

    if configured and "localhost" not in configured and "127.0.0.1" not in configured:
        return configured
    return "https://www.heyhavlo.com"


def _email_asset_url(
    asset_path: str,
    *,
    preview: bool = False,
    frontend_base_url: str | None = None,
) -> str:
    clean_path = asset_path.lstrip("/")
    encoded_path = "/".join(quote(part) for part in clean_path.split("/"))
    return f"{_frontend_base_url(preview=preview, override=frontend_base_url)}/{encoded_path}"


def _email_brand(frontend_base_url: str | None = None, *, preview: bool = False) -> dict[str, str]:
    s = get_settings()
    support_email = (s.SUPPORT_EMAIL or "hello@heyhavlo.com").strip()
    phone_display = (s.EMAIL_SUPPORT_PHONE_DISPLAY or "+44 292 1819 1819").strip()
    phone_link = (s.EMAIL_SUPPORT_PHONE_LINK or "+4429218191819").strip().replace(" ", "")
    hero_url = (s.EMAIL_HERO_IMAGE_URL or "").strip() or _email_asset_url(
        "email-assets/havlo-email-hero.png",
        preview=preview,
        frontend_base_url=frontend_base_url,
    )
    return {
        "support_email": support_email,
        "support_email_escaped": _html_lib.escape(support_email),
        "phone_display": phone_display,
        "phone_link": f"tel:{_html_lib.escape(phone_link)}",
        "facebook_url": (s.EMAIL_SOCIAL_FACEBOOK_URL or "https://www.facebook.com/profile.php?id=61586495581183").strip(),
        "instagram_url": (s.EMAIL_SOCIAL_INSTAGRAM_URL or "https://www.instagram.com/heyhavlo/").strip(),
        "x_url": (s.EMAIL_SOCIAL_X_URL or "https://x.com/heyhavlo?s=21").strip(),
        "logo_url": _email_asset_url(
            "Havlo Black Transparent.png",
            preview=preview,
            frontend_base_url=frontend_base_url,
        ),
        "hero_url": hero_url,
        "icon_facebook_url": _email_asset_url(
            "email-assets/icon-facebook.svg",
            preview=preview,
            frontend_base_url=frontend_base_url,
        ),
        "icon_instagram_url": _email_asset_url(
            "email-assets/icon-instagram.svg",
            preview=preview,
            frontend_base_url=frontend_base_url,
        ),
        "icon_x_url": _email_asset_url(
            "email-assets/icon-x.svg",
            preview=preview,
            frontend_base_url=frontend_base_url,
        ),
    }


def _email_social_buttons_html(brand: dict[str, str]) -> str:
    socials = (
        ("Facebook", brand["facebook_url"], brand["icon_facebook_url"]),
        ("Instagram", brand["instagram_url"], brand["icon_instagram_url"]),
        ("X", brand["x_url"], brand["icon_x_url"]),
    )
    buttons = []
    for label, href, icon_url in socials:
        buttons.append(
            f'<a href="{_html_lib.escape(href)}" target="_blank" rel="noopener noreferrer" '
            'style="display:inline-block;margin-left:10px;width:32px;height:32px;border:1px solid rgba(17,17,17,0.14);'
            'border-radius:8px;background:#FFFFFF;text-decoration:none;text-align:center;line-height:32px;">'
            f'<img src="{icon_url}" alt="{label}" width="16" height="16" '
            'style="display:inline-block;vertical-align:middle;margin-top:7px;" /></a>'
        )
    return "".join(buttons)


def _email_button_html(url: str, label: str, *, accent: str = "#000000", text_color: str = "#FFFFFF") -> str:
    return (
        f'<a href="{_html_lib.escape(url)}" '
        f'style="display:inline-block;background:{accent};color:{text_color};text-decoration:none;'
        'padding:14px 28px;border-radius:8px;font-weight:700;font-size:14px;line-height:18px;">'
        f"{_html_lib.escape(label)}</a>"
    )


def _email_phone_banner_html(brand: dict[str, str], eyebrow: str, headline: str) -> str:
    return f"""
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
           style="margin:0 0 26px 0;background:#060606;border-radius:0;">
      <tr>
        <td style="padding:22px 20px;background:
            linear-gradient(135deg, #000000 0%, #000000 14%, #2a2a2a 14%, #2a2a2a 28%, #000000 28%, #000000 100%);
            text-align:center;">
          <p style="margin:0 0 10px 0;font-size:12px;line-height:16px;font-weight:700;letter-spacing:0.4px;color:#FFFFFF;text-transform:uppercase;">
            {_html_lib.escape(eyebrow)}
          </p>
          <a href="{brand["phone_link"]}" style="color:#FFFFFF;text-decoration:none;font-size:18px;line-height:24px;font-weight:800;">
            {_html_lib.escape(headline)}
          </a>
        </td>
      </tr>
    </table>
    """


def _email_arrow_list_html(items: Iterable[str]) -> str:
    rows: list[str] = []
    for item in items:
        rows.append(
            "<tr>"
            '<td valign="top" width="26" style="padding:6px 8px 10px 0;font-size:26px;line-height:24px;color:#8C133B;font-weight:700;">'
            "&#8594;</td>"
            f'<td style="padding:6px 0 10px 0;font-size:15px;line-height:24px;color:#556274;">{_html_lib.escape(item)}</td>'
            "</tr>"
        )
    return "<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\">" + "".join(rows) + "</table>"


def _product_access_magic_link_html(
    email: str,
    scope_label: str,
    magic_link: str,
    *,
    first_name: str = "",
) -> str:
    brand = _email_brand()
    safe_name = _html_lib.escape(first_name.strip() or "there")
    safe_scope = _html_lib.escape(scope_label)
    safe_email = _html_lib.escape(email)
    body_html = f"""
    <tr>
      <td class="havlo-pad-x" style="padding:24px 48px 0 48px;font-family:Arial,Helvetica,sans-serif;">
        <p class="havlo-subheading" style="margin:0 0 12px 0;">Hi {safe_name},</p>
        <h1 class="havlo-heading" style="margin:0 0 12px 0;color:#556274;">Sign in easily without a password.</h1>
        <p class="havlo-body-copy" style="margin:0 0 14px 0;">
          Use the secure magic link below to access your <strong style="color:#111111;">{safe_scope}</strong> updates with the email address
          <strong style="color:#111111;">{safe_email}</strong>.
        </p>
      </td>
    </tr>
    <tr>
      <td class="havlo-pad-x" style="padding:0 48px 18px 48px;font-family:Arial,Helvetica,sans-serif;">
        <div style="text-align:left;margin-bottom:16px;">{_email_button_html(magic_link, "Sign in with magic link", accent="#000000", text_color="#FFFFFF")}</div>
        <p class="havlo-body-copy" style="margin:0 0 10px 0;font-size:13px;line-height:22px;">This link expires in 30 minutes and can only be used once.</p>
        <p class="havlo-body-copy" style="margin:0;font-size:13px;line-height:22px;">If the button doesn't work, copy and paste this link into your browser:<br /><a href="{_html_lib.escape(magic_link)}" style="color:#3247E5;text-decoration:none;">{_html_lib.escape(magic_link)}</a></p>
      </td>
    </tr>
    """
    return _email_shell_html(
        title=f"{scope_label} sign in link",
        preheader=f"Use this secure magic link to access your {scope_label} updates.",
        body_html=body_html,
        brand=brand,
        show_hero=True,
    )


def _password_reset_otp_html(
    email: str,
    otp_code: str,
    *,
    first_name: str = "",
) -> str:
    brand = _email_brand()
    safe_name = _html_lib.escape(first_name.strip() or "there")
    safe_email = _html_lib.escape(email)
    safe_code = _html_lib.escape(otp_code)
    body_html = f"""
    <tr>
      <td class="havlo-pad-x" style="padding:24px 48px 0 48px;font-family:Arial,Helvetica,sans-serif;">
        <p class="havlo-subheading" style="margin:0 0 12px 0;">Hi {safe_name},</p>
        <h1 class="havlo-heading" style="margin:0 0 12px 0;color:#556274;">Use this code to reset your password.</h1>
        <p class="havlo-body-copy" style="margin:0 0 16px 0;">
          Enter the one-time code below in Havlo to continue resetting the password for
          <strong style="color:#111111;"> {safe_email}</strong>.
        </p>
      </td>
    </tr>
    <tr>
      <td class="havlo-pad-x" style="padding:0 48px 18px 48px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
               style="background:#FFF4FD;border-left:4px solid #8C133B;border-radius:10px;">
          <tr>
            <td align="center" style="padding:18px 20px;font-size:34px;line-height:1.1;font-weight:800;letter-spacing:10px;color:#111111;">
              {safe_code}
            </td>
          </tr>
        </table>
      </td>
    </tr>
    <tr>
      <td class="havlo-pad-x" style="padding:0 48px 34px 48px;font-family:Arial,Helvetica,sans-serif;">
        <p class="havlo-body-copy" style="margin:0 0 12px 0;">This code expires in 15 minutes and can only be used once.</p>
        <p class="havlo-body-copy" style="margin:0;font-size:13px;line-height:22px;">If you didn't request a password reset, you can safely ignore this email.</p>
      </td>
    </tr>
    """
    return _email_shell_html(
        title="Reset your Havlo password",
        preheader="Use this one-time code to reset your Havlo password.",
        body_html=body_html,
        brand=brand,
        show_hero=True,
    )


def _email_value_table_html(fields: dict[str, str]) -> str:
    rows = []
    for index, (key, value) in enumerate(fields.items()):
        bg = "#F8F8F8" if index % 2 == 0 else "#FFFFFF"
        rows.append(
            f"<tr style=\"background:{bg};\">"
            f"<td style=\"padding:11px 14px;font-size:13px;line-height:18px;font-weight:700;color:#111111;border-bottom:1px solid #ECECEC;\">{_html_lib.escape(str(key))}</td>"
            f"<td style=\"padding:11px 14px;font-size:13px;line-height:18px;color:#4F5A68;border-bottom:1px solid #ECECEC;\">{_html_lib.escape(str(value))}</td>"
            "</tr>"
        )
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="border:1px solid #ECECEC;border-radius:10px;overflow:hidden;">'
        + "".join(rows)
        + "</table>"
    )


def _email_shell_html(
    *,
    title: str,
    preheader: str,
    body_html: str,
    brand: dict[str, str],
    show_hero: bool = True,
) -> str:
    hero_html = ""
    if show_hero:
        hero_html = f"""
        <tr>
          <td class="havlo-pad-x" style="padding:18px 48px 0 48px;">
            <img src="{brand["hero_url"]}" alt="Havlo property illustration" width="508"
                 style="display:block;width:100%;max-width:508px;height:auto;" />
          </td>
        </tr>
        """

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{_html_lib.escape(title)}</title>
<style>
  body {{ margin:0; padding:0; background:#F4F4F4; }}
  table {{ border-collapse:collapse; }}
  img {{ border:0; outline:none; text-decoration:none; display:block; }}
  a {{ color:#3247E5; text-decoration:none; }}
  .havlo-card {{ width:600px; max-width:600px; }}
  .havlo-pad-x {{ padding-left:48px; padding-right:48px; }}
  .havlo-body-copy {{ font-size:15px; line-height:28px; color:#556274; }}
  .havlo-heading {{ font-size:28px; line-height:36px; font-weight:800; letter-spacing:-0.8px; color:#556274; }}
  .havlo-subheading {{ font-size:16px; line-height:24px; color:#556274; }}
  @media only screen and (max-width: 620px) {{
    .havlo-card {{ width:100% !important; max-width:100% !important; }}
    .havlo-pad-x {{ padding-left:16px !important; padding-right:16px !important; }}
    .havlo-heading {{ font-size:24px !important; line-height:32px !important; }}
    .havlo-body-copy {{ font-size:14px !important; line-height:24px !important; }}
  }}
</style>
</head>
<body style="margin:0;padding:0;background:#F4F4F4;font-family:Arial,Helvetica,sans-serif;color:#111111;">
<div style="display:none;max-height:0;overflow:hidden;mso-hide:all;font-size:1px;line-height:1px;color:#F4F4F4;">
  {_html_lib.escape(preheader)}
</div>

<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#F4F4F4">
  <tr>
    <td align="center" style="padding:42px 16px 22px;">
      <table role="presentation" class="havlo-card" cellpadding="0" cellspacing="0" border="0"
             style="background:#FFFFFF;border:1px solid rgba(207,207,206,0.24);width:600px;max-width:600px;">
        <tr>
          <td class="havlo-pad-x" style="padding:34px 48px 0 48px;">
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
              <tr>
                <td align="left">
                  <img src="{brand["logo_url"]}" alt="Havlo" width="137" style="display:block;width:137px;max-width:100%;height:auto;" />
                </td>
                <td align="right" style="white-space:nowrap;">
                  {_email_social_buttons_html(brand)}
                </td>
              </tr>
            </table>
          </td>
        </tr>
        {hero_html}
        {body_html}
      </table>

      <table role="presentation" class="havlo-card" cellpadding="0" cellspacing="0" border="0" style="width:600px;max-width:600px;">
        <tr>
          <td align="center" style="padding:18px 16px 8px 16px;font-family:Arial,Helvetica,sans-serif;font-size:13px;line-height:22px;color:#556274;">
            If you ever need support, we're always here:
            <a href="mailto:{brand["support_email_escaped"]}" style="color:#3247E5;text-decoration:none;">{brand["support_email_escaped"]}</a>
          </td>
        </tr>
        <tr>
          <td align="center" style="padding:0 16px 24px 16px;font-family:Arial,Helvetica,sans-serif;font-size:12px;line-height:18px;color:#556274;">
            Copyright &copy;Havlo. All rights reserved.
          </td>
        </tr>
      </table>
    </td>
  </tr>
</table>
</body>
</html>
"""


def preview_template_names() -> list[str]:
    return list(_EMAIL_PREVIEW_TEMPLATES)


_PUBLIC_DIR = Path(__file__).resolve().parents[2] / "havlo_frontend" / "public"


def _asset_data_uri(public_relative_path: str) -> str:
    file_path = _PUBLIC_DIR / public_relative_path
    if not file_path.exists():
        return ""
    suffix = file_path.suffix.lower()
    mime = {
        ".png": "image/png",
        ".svg": "image/svg+xml",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif": "image/gif",
    }.get(suffix, "application/octet-stream")
    encoded = base64.b64encode(file_path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _inline_preview_assets(html: str, frontend_base_url: str | None = None) -> str:
    preview_brand = _email_brand(frontend_base_url, preview=True)
    default_brand = _email_brand()
    replacements = {}
    for brand in (preview_brand, default_brand):
        replacements[brand["logo_url"]] = _asset_data_uri("Havlo Black Transparent.png")
        replacements[brand["hero_url"]] = _asset_data_uri("email-assets/havlo-email-hero.png")
        replacements[brand["icon_facebook_url"]] = _asset_data_uri("email-assets/icon-facebook.svg")
        replacements[brand["icon_instagram_url"]] = _asset_data_uri("email-assets/icon-instagram.svg")
        replacements[brand["icon_x_url"]] = _asset_data_uri("email-assets/icon-x.svg")
    rendered = html
    for old, new in replacements.items():
        if old and new:
            rendered = rendered.replace(old, new)
    return rendered


def render_email_preview(template_name: str, frontend_base_url: str | None = None) -> str:
    key = (template_name or "").strip().lower()
    brand = _email_brand(frontend_base_url, preview=True)
    if key == "welcome":
        html = _welcome_html("First Name", brand["support_email"])
    elif key == "inbox-notice":
        html = _inbox_notice_html(
            "First Name",
            "Havlo Property Expert",
            "Based on what you shared, the next step is a short conversation with one of our property experts.",
            "https://www.heyhavlo.com/dashboard/messages",
        )
    elif key == "admin-notice":
        html = _admin_notice_html(
            "Buy Abroad Enquiries",
            "A new Havlo lead has been captured and added to the sheet.",
            {
                "Name": "First Name Last Name",
                "Email": "lead@example.com",
                "Country": "Portugal",
                "Timeline": "Within 6 months",
            },
        )
    elif key == "custom-offer-confirmation":
        html = _email_shell_html(
            title="CustomOffer submission received",
            preheader="Your CustomOffer proposal has been submitted.",
            brand=brand,
            show_hero=True,
            body_html=f"""
            <tr>
              <td class="havlo-pad-x" style="padding:24px 48px 0 48px;font-family:Arial,Helvetica,sans-serif;">
                <p class="havlo-subheading" style="margin:0 0 12px 0;">Hi First Name,</p>
                <h1 class="havlo-heading" style="margin:0 0 12px 0;color:#556274;">Your proposal has been submitted.</h1>
                <p class="havlo-body-copy" style="margin:0 0 14px 0;">Your CustomOffer proposal for <strong style="color:#111111;">14 Ashford Road, Bristol BS3 4TH</strong> has been securely delivered for homeowner review.</p>
                <p style="margin:0 0 18px 0;font-size:14px;line-height:24px;color:#556274;">Reference: <strong style="color:#111111;">CO-1A2B3C</strong></p>
              </td>
            </tr>
            <tr><td class="havlo-pad-x" style="padding:0 48px 0 48px;">{_email_phone_banner_html(brand, "Call us here", brand["phone_display"])}</td></tr>
            <tr>
              <td class="havlo-pad-x" style="padding:0 48px 34px 48px;font-family:Arial,Helvetica,sans-serif;">
                <div style="text-align:left;margin-bottom:18px;">{_email_button_html("https://www.heyhavlo.com/custom-offers/status/CO-1A2B3C", "View proposal status")}</div>
                <p class="havlo-body-copy" style="margin:0;">We'll notify you if the homeowner chooses to engage.</p>
              </td>
            </tr>
            """,
        )
    elif key == "custom-offer-status":
        html = _email_shell_html(
            title="CustomOffer status update",
            preheader="Your CustomOffer status has changed.",
            brand=brand,
            show_hero=True,
            body_html=f"""
            <tr>
              <td class="havlo-pad-x" style="padding:24px 48px 0 48px;font-family:Arial,Helvetica,sans-serif;">
                <p class="havlo-subheading" style="margin:0 0 12px 0;">Hi First Name,</p>
                <h1 class="havlo-heading" style="margin:0 0 12px 0;color:#556274;">Your proposal status has changed.</h1>
                <p class="havlo-body-copy" style="margin:0 0 14px 0;">Your CustomOffer submission <strong style="color:#111111;">CO-1A2B3C</strong> is now marked as <strong style="color:#111111;">Seller reviewing proposal</strong>.</p>
              </td>
            </tr>
            <tr>
              <td class="havlo-pad-x" style="padding:0 48px 34px 48px;font-family:Arial,Helvetica,sans-serif;">
                <div style="text-align:left;margin-bottom:18px;">{_email_button_html("https://www.heyhavlo.com/custom-offers/status/CO-1A2B3C", "View proposal status")}</div>
                <p class="havlo-body-copy" style="margin:0;">We'll keep you updated as soon as anything changes on the seller side.</p>
              </td>
            </tr>
            """,
        )
    elif key == "product-access-magic-link":
        html = _product_access_magic_link_html(
            "first.last@example.com",
            "Stale Listings",
            "https://www.heyhavlo.com/stale-listings/access?token=preview-token",
            first_name="First Name",
        )
    elif key == "stale-report-ready":
        html = _email_shell_html(
            title="Your StaleListings report is ready",
            preheader="Your StaleListings property assessment report is ready.",
            brand=brand,
            show_hero=True,
            body_html=f"""
            <tr>
              <td class="havlo-pad-x" style="padding:24px 48px 0 48px;font-family:Arial,Helvetica,sans-serif;">
                <p class="havlo-subheading" style="margin:0 0 12px 0;">Hi First Name,</p>
                <h1 class="havlo-heading" style="margin:0 0 12px 0;color:#556274;">Your report is ready.</h1>
                <p class="havlo-body-copy" style="margin:0 0 14px 0;">Your StaleListings property assessment has been reviewed and your personalised report is now available.</p>
                <p style="margin:0 0 18px 0;font-size:14px;line-height:24px;color:#556274;">Reference: <strong style="color:#111111;">SL-Q44816</strong></p>
              </td>
            </tr>
            <tr>
              <td class="havlo-pad-x" style="padding:0 48px 34px 48px;font-family:Arial,Helvetica,sans-serif;">
                <div style="text-align:left;margin-bottom:18px;">{_email_button_html("https://www.heyhavlo.com/stale-listings/report/SL-Q44816", "View my report")}</div>
                <p class="havlo-body-copy" style="margin:0;">Inside your report you'll find your listing score, key findings, and a prioritised action plan.</p>
              </td>
            </tr>
            """,
        )
    elif key == "stale-agent-notification":
        html = _email_shell_html(
            title="New StaleListings assessment",
            preheader="A new StaleListings assessment needs review.",
            brand=brand,
            show_hero=False,
            body_html=f"""
            <tr>
              <td class="havlo-pad-x" style="padding:24px 48px 0 48px;font-family:Arial,Helvetica,sans-serif;">
                <p style="margin:0 0 10px 0;font-size:12px;line-height:16px;font-weight:800;letter-spacing:0.6px;color:#8C133B;text-transform:uppercase;">Internal alert</p>
                <h1 class="havlo-heading" style="margin:0 0 10px 0;color:#556274;">New assessment needs review</h1>
                <p class="havlo-body-copy" style="margin:0 0 18px 0;">A new StaleListings assessment has been submitted and the AI report has been generated.</p>
              </td>
            </tr>
            <tr>
              <td class="havlo-pad-x" style="padding:0 48px 14px 48px;">{_email_value_table_html({"Client": "Jane Seller", "Email": "jane@example.com", "Reference": "SL-Q44816", "Package": "Professional Review (GBP 299.99)"})}</td>
            </tr>
            <tr>
              <td class="havlo-pad-x" style="padding:0 48px 34px 48px;font-family:Arial,Helvetica,sans-serif;">
                <div style="text-align:left;margin-bottom:18px;">{_email_button_html("https://www.heyhavlo.com/dashboard/stale-listings", "Review in dashboard")}</div>
                <p class="havlo-body-copy" style="margin:0;">Reference: SL-Q44816 - Sent automatically when an AI report is generated.</p>
              </td>
            </tr>
            """,
        )
    else:
        raise KeyError(key)

    return _inline_preview_assets(html, frontend_base_url)


# ────────────────────────────────────────────────────────────────────────────
# Welcome email — matches the Figma design supplied by the product team.
# ────────────────────────────────────────────────────────────────────────────

_WELCOME_HERO_URL = (
    "https://api.builder.io/api/v1/image/assets/TEMP/"
    "64884eb598f4215081379f41efe3ccc7f5caa687?width=1016"
)


def _welcome_html(first_name: str, support_email: str) -> str:
    safe_name = _html_lib.escape(first_name or "there")
    brand = _email_brand()
    brand["support_email"] = support_email or brand["support_email"]
    brand["support_email_escaped"] = _html_lib.escape(brand["support_email"])

    body_html = f"""
    <tr>
      <td class="havlo-pad-x" style="padding:24px 48px 0 48px;font-family:Arial,Helvetica,sans-serif;">
        <p class="havlo-subheading" style="margin:0 0 12px 0;">Hi {safe_name},</p>
        <h1 class="havlo-heading" style="margin:0 0 12px 0;color:#556274;">Welcome to Havlo, the future of property is here.</h1>
        <p class="havlo-body-copy" style="margin:0 0 12px 0;">
          We're excited to have you join a new kind of property platform — one built to connect opportunity across borders, simplify selling, and unlock global buying power.
        </p>
        <p class="havlo-body-copy" style="margin:0 0 16px 0;">
          At Havlo, we bring together estate agents, homeowners, and international buyers in one seamless place designed for speed, visibility, and trust.
        </p>
      </td>
    </tr>
    <tr>
      <td class="havlo-pad-x" style="padding:0 48px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
               style="border:1px solid #F4D4F6;background:#FEEFFF;border-radius:10px;">
          <tr>
            <td style="padding:14px 16px 16px 16px;">
              <p style="margin:0 0 10px 0;font-size:12px;line-height:16px;font-weight:800;letter-spacing:0.6px;color:#A0049A;text-transform:uppercase;">Whether you're</p>
              <p style="margin:0 0 10px 0;font-size:14px;line-height:24px;color:#111111;"><strong>An estate agent</strong> looking to expand your reach and attract serious, qualified buyers</p>
              <p style="margin:0 0 10px 0;font-size:14px;line-height:24px;color:#111111;"><strong>A homeowner</strong> ready to sell your property with maximum exposure</p>
              <p style="margin:0 0 10px 0;font-size:14px;line-height:24px;color:#111111;"><strong>A buyer searching</strong> for your next home abroad with confidence and ease</p>
              <p style="margin:0;font-size:14px;line-height:24px;color:#111111;">Havlo is built to make it happen — faster and smarter.</p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
    <tr>
      <td class="havlo-pad-x" style="padding:18px 48px 0 48px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
               style="background:#070707;border-radius:10px;">
          <tr>
            <td style="padding:16px;">
              <p style="margin:0 0 12px 0;font-size:12px;line-height:16px;font-weight:800;letter-spacing:0.6px;color:#FFFFFF;text-transform:uppercase;">Why Havlo?</p>
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:10px;background:#1A1A1A;border-radius:10px;">
                <tr>
                  <td width="38" align="center" style="padding:10px 0 10px 10px;">
                    <div style="width:28px;height:28px;border-radius:999px;background:#B018B2;color:#FFFFFF;font-size:15px;line-height:28px;text-align:center;">&#127760;</div>
                  </td>
                  <td style="padding:12px 14px;font-size:14px;line-height:22px;color:#FFFFFF;">Global property exposure, without the complexity</td>
                </tr>
              </table>
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:10px;background:#1A1A1A;border-radius:10px;">
                <tr>
                  <td width="38" align="center" style="padding:10px 0 10px 10px;">
                    <div style="width:28px;height:28px;border-radius:999px;background:#B018B2;color:#FFFFFF;font-size:15px;line-height:28px;text-align:center;">&#8634;</div>
                  </td>
                  <td style="padding:12px 14px;font-size:14px;line-height:22px;color:#FFFFFF;">A streamlined experience for international transactions</td>
                </tr>
              </table>
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#1A1A1A;border-radius:10px;">
                <tr>
                  <td width="38" align="center" style="padding:10px 0 10px 10px;">
                    <div style="width:28px;height:28px;border-radius:999px;background:#B018B2;color:#FFFFFF;font-size:15px;line-height:28px;text-align:center;">&#9650;</div>
                  </td>
                  <td style="padding:12px 14px;font-size:14px;line-height:22px;color:#FFFFFF;">More visibility for listings, more opportunities for deals</td>
                </tr>
              </table>
            </td>
          </tr>
        </table>
      </td>
    </tr>
    <tr>
      <td class="havlo-pad-x" style="padding:22px 48px 34px 48px;font-family:Arial,Helvetica,sans-serif;">
        <p class="havlo-body-copy" style="margin:0 0 14px 0;">
          We're not just another property platform — we're building a global bridge for real estate. Your journey starts here, and we're excited to be part of it.
        </p>
        <p style="margin:0 0 14px 0;font-size:16px;line-height:26px;color:#111111;font-weight:700;">Welcome to the future of property.</p>
        <p style="margin:0 0 6px 0;font-size:15px;line-height:24px;color:#556274;">Warm regards,</p>
        <p style="margin:0;font-size:15px;line-height:24px;color:#111111;font-weight:700;">The Havlo Team.</p>
      </td>
    </tr>
    """
    return _email_shell_html(
        title="Welcome to Havlo",
        preheader="Welcome to Havlo — the future of property is here.",
        body_html=body_html,
        brand=brand,
        show_hero=True,
    )
    safe_support = _html_lib.escape(support_email or "hello@heyhavlo.com")

    # Email-client-safe HTML: tables for layout, inline styles for everything,
    # @media query for the mobile breakpoint. Keep <style> minimal so Outlook
    # / Gmail Web both render correctly. Width: 600px is the standard.
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Welcome to Havlo</title>
<style>
  body {{ margin:0; padding:0; background:#F4F4F4; }}
  table {{ border-collapse:collapse; }}
  img {{ border:0; outline:none; text-decoration:none; display:block; }}
  a {{ color:#3247E5; text-decoration:none; }}
  .havlo-card {{ width:600px; max-width:600px; }}
  .havlo-pad-x {{ padding-left:48px; padding-right:48px; }}
  .havlo-pad-y {{ padding-top:32px; padding-bottom:32px; }}
  @media only screen and (max-width: 620px) {{
    .havlo-card  {{ width:100% !important; max-width:100% !important; }}
    .havlo-pad-x {{ padding-left:16px !important; padding-right:16px !important; }}
    .havlo-h1    {{ font-size:24px !important; line-height:32px !important; }}
    .havlo-hero  {{ height:auto !important; max-height:200px !important; }}
  }}
</style>
</head>
<body style="margin:0;padding:0;background:#F4F4F4;font-family:Arial,Helvetica,sans-serif;color:#000;">
<!-- preheader (hidden) -->
<div style="display:none;max-height:0;overflow:hidden;mso-hide:all;font-size:1px;line-height:1px;color:#F4F4F4;">
  Welcome to Havlo — the future of property is here.
</div>

<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#F4F4F4">
  <tr>
    <td align="center" style="padding:24px 16px;">
      <!-- Card -->
      <table role="presentation" class="havlo-card" cellpadding="0" cellspacing="0" border="0"
             style="background:#FFFFFF;border:1px solid rgba(207,207,206,0.20);width:600px;max-width:600px;">
        <!-- Header: logo + social icons -->
        <tr>
          <td class="havlo-pad-x" style="padding:32px 48px 0 48px;">
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
              <tr>
                <td align="left" style="font-family:Arial,Helvetica,sans-serif;font-weight:900;font-size:28px;letter-spacing:-1px;color:#000;">
                  HAVLO
                </td>
                <td align="right">
                  <a href="https://facebook.com/havlo" style="display:inline-block;margin-left:6px;width:32px;height:32px;line-height:32px;text-align:center;border:1px solid rgba(0,0,0,0.10);border-radius:8px;background:#FFF;color:#000;font-family:Arial,sans-serif;font-size:14px;font-weight:bold;text-decoration:none;">f</a>
                  <a href="https://instagram.com/havlo" style="display:inline-block;margin-left:6px;width:32px;height:32px;line-height:32px;text-align:center;border:1px solid rgba(0,0,0,0.10);border-radius:8px;background:#FFF;color:#000;font-family:Arial,sans-serif;font-size:13px;text-decoration:none;">IG</a>
                  <a href="https://x.com/havlo" style="display:inline-block;margin-left:6px;width:32px;height:32px;line-height:32px;text-align:center;border:1px solid rgba(0,0,0,0.10);border-radius:8px;background:#FFF;color:#000;font-family:Arial,sans-serif;font-size:14px;font-weight:bold;text-decoration:none;">X</a>
                </td>
              </tr>
            </table>
          </td>
        </tr>

        <!-- Hero illustration -->
        <tr>
          <td class="havlo-pad-x" style="padding:24px 48px 0 48px;" align="center">
            <img class="havlo-hero" src="{_WELCOME_HERO_URL}" width="508" alt=""
                 style="display:block;width:100%;max-width:508px;height:auto;" />
          </td>
        </tr>

        <!-- Greeting + body -->
        <tr>
          <td class="havlo-pad-x" style="padding:24px 48px 0 48px;font-family:Arial,Helvetica,sans-serif;color:#000;">
            <p style="margin:0 0 12px 0;font-size:16px;line-height:24px;color:#000;">Hi {safe_name},</p>
            <h1 class="havlo-h1" style="margin:0 0 16px 0;font-size:28px;line-height:36px;font-weight:800;letter-spacing:-0.6px;color:#000;">
              Welcome to Havlo, the future of property is here.
            </h1>
            <p style="margin:0 0 12px 0;font-size:14px;line-height:22px;color:#4F5A68;">
              We&rsquo;re excited to have you join a new kind of property platform &mdash; one built to connect opportunity across borders, simplify selling, and unlock global buying power.
            </p>
            <p style="margin:0 0 16px 0;font-size:14px;line-height:22px;color:#4F5A68;">
              At Havlo, we bring together estate agents, homeowners, and international buyers in one seamless place designed for speed, visibility, and trust.
            </p>
          </td>
        </tr>

        <!-- WHETHER YOU'RE block (light pink) -->
        <tr>
          <td class="havlo-pad-x" style="padding:0 48px;">
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
                   style="border:1px solid #FEE1FD;background:#FFF0FE;border-radius:8px;">
              <tr>
                <td style="padding:16px;font-family:Arial,Helvetica,sans-serif;color:#000;">
                  <p style="margin:0 0 12px 0;font-size:12px;font-weight:800;letter-spacing:1px;color:#A0049A;">WHETHER YOU&rsquo;RE</p>
                  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                    <tr>
                      <td valign="top" width="14" style="padding:6px 8px 0 0;">
                        <div style="width:8px;height:8px;border-radius:50%;background:#A0049A;"></div>
                      </td>
                      <td style="padding:4px 0;font-size:14px;line-height:22px;color:#000;">
                        <strong>An estate agent</strong> looking to expand your reach and attract serious, qualified buyers
                      </td>
                    </tr>
                    <tr>
                      <td valign="top" width="14" style="padding:6px 8px 0 0;">
                        <div style="width:8px;height:8px;border-radius:50%;background:#A0049A;"></div>
                      </td>
                      <td style="padding:4px 0;font-size:14px;line-height:22px;color:#000;">
                        <strong>A homeowner</strong> ready to sell your property with maximum exposure
                      </td>
                    </tr>
                    <tr>
                      <td valign="top" width="14" style="padding:6px 8px 0 0;">
                        <div style="width:8px;height:8px;border-radius:50%;background:#A0049A;"></div>
                      </td>
                      <td style="padding:4px 0;font-size:14px;line-height:22px;color:#000;">
                        <strong>A buyer searching</strong> for your next home abroad with confidence and ease
                      </td>
                    </tr>
                    <tr>
                      <td colspan="2" style="padding:8px 0 0 0;font-size:14px;line-height:22px;color:#000;">
                        Havlo is built to make it happen &mdash; faster and smarter.
                      </td>
                    </tr>
                  </table>
                </td>
              </tr>
            </table>
          </td>
        </tr>

        <!-- WHY HAVLO? block (dark) -->
        <tr>
          <td class="havlo-pad-x" style="padding:24px 48px 0 48px;">
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
                   style="background:#0E0E10;border-radius:8px;">
              <tr>
                <td style="padding:16px;font-family:Arial,Helvetica,sans-serif;color:#FFF;">
                  <p style="margin:0 0 12px 0;font-size:12px;font-weight:800;letter-spacing:1px;color:#FFF;">WHY HAVLO?</p>
                  <!-- pill 1 -->
                  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:10px;background:#1A1A1D;border-radius:24px;">
                    <tr>
                      <td width="36" align="center" style="padding:8px 0 8px 8px;">
                        <div style="width:28px;height:28px;border-radius:50%;background:#A0049A;color:#FFF;font-weight:bold;line-height:28px;text-align:center;">&#127760;</div>
                      </td>
                      <td style="padding:10px 12px;font-size:13px;line-height:18px;color:#FFF;">
                        Global property exposure, without the complexity
                      </td>
                    </tr>
                  </table>
                  <!-- pill 2 -->
                  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:10px;background:#1A1A1D;border-radius:24px;">
                    <tr>
                      <td width="36" align="center" style="padding:8px 0 8px 8px;">
                        <div style="width:28px;height:28px;border-radius:50%;background:#A0049A;color:#FFF;font-weight:bold;line-height:28px;text-align:center;">&#8634;</div>
                      </td>
                      <td style="padding:10px 12px;font-size:13px;line-height:18px;color:#FFF;">
                        A streamlined experience for international transactions
                      </td>
                    </tr>
                  </table>
                  <!-- pill 3 -->
                  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#1A1A1D;border-radius:24px;">
                    <tr>
                      <td width="36" align="center" style="padding:8px 0 8px 8px;">
                        <div style="width:28px;height:28px;border-radius:50%;background:#A0049A;color:#FFF;font-weight:bold;line-height:28px;text-align:center;">&#9650;</div>
                      </td>
                      <td style="padding:10px 12px;font-size:13px;line-height:18px;color:#FFF;">
                        More visibility for listings, more opportunities for deals
                      </td>
                    </tr>
                  </table>
                </td>
              </tr>
            </table>
          </td>
        </tr>

        <!-- Closing -->
        <tr>
          <td class="havlo-pad-x" style="padding:24px 48px 32px 48px;font-family:Arial,Helvetica,sans-serif;color:#000;">
            <p style="margin:0 0 12px 0;font-size:14px;line-height:22px;color:#4F5A68;">
              We&rsquo;re not just another property platform &mdash; we&rsquo;re building a global bridge for real estate. Your journey starts here, and we&rsquo;re excited to be part of it.
            </p>
            <p style="margin:0 0 16px 0;font-size:14px;line-height:22px;color:#000;font-weight:bold;">
              Welcome to the future of property.
            </p>
            <p style="margin:0 0 4px 0;font-size:14px;line-height:22px;color:#000;">Warm regards,</p>
            <p style="margin:0;font-size:14px;line-height:22px;color:#000;font-weight:bold;">The Havlo Team.</p>
          </td>
        </tr>
      </table>
      <!-- /Card -->

      <!-- Footer -->
      <table role="presentation" class="havlo-card" cellpadding="0" cellspacing="0" border="0" style="width:600px;max-width:600px;">
        <tr>
          <td align="center" style="padding:24px 16px 8px 16px;font-family:Inter,Arial,Helvetica,sans-serif;font-size:13px;line-height:20px;color:#3247E5;">
            If you ever need support, we&rsquo;re always here:
            <a href="mailto:{safe_support}" style="color:#3247E5;text-decoration:underline;">{safe_support}</a>
          </td>
        </tr>
        <tr>
          <td align="center" style="padding:0 16px 24px 16px;font-family:Inter,Arial,Helvetica,sans-serif;font-size:12px;color:#3A3C3E;">
            Copyright &copy;Havlo. All rights reserved.
          </td>
        </tr>
      </table>
    </td>
  </tr>
</table>
</body>
</html>
"""


def _welcome_plain(first_name: str, support_email: str) -> str:
    name = first_name or "there"
    return (
        f"Hi {name},\n\n"
        "Welcome to Havlo — the future of property is here.\n\n"
        "We're excited to have you join a new kind of property platform — one built to "
        "connect opportunity across borders, simplify selling, and unlock global buying power.\n\n"
        "At Havlo, we bring together estate agents, homeowners, and international buyers in "
        "one seamless place designed for speed, visibility, and trust.\n\n"
        "WHETHER YOU'RE\n"
        " • An estate agent looking to expand your reach and attract serious, qualified buyers\n"
        " • A homeowner ready to sell your property with maximum exposure\n"
        " • A buyer searching for your next home abroad with confidence and ease\n"
        "Havlo is built to make it happen — faster and smarter.\n\n"
        "WHY HAVLO?\n"
        " • Global property exposure, without the complexity\n"
        " • A streamlined experience for international transactions\n"
        " • More visibility for listings, more opportunities for deals\n\n"
        "We're not just another property platform — we're building a global bridge for real estate.\n"
        "Your journey starts here, and we're excited to be part of it.\n\n"
        "Welcome to the future of property.\n\n"
        "Warm regards,\n"
        "The Havlo Team\n\n"
        f"Need support? {support_email}\n"
    )


def send_welcome_email_sync(to_email: str, first_name: str) -> bool:
    """Send the welcome email synchronously (intended for FastAPI BackgroundTasks)."""
    s = get_settings()
    support_email = s.SUPPORT_EMAIL or "hello@heyhavlo.com"
    return _send_sync(
        to_email=to_email,
        subject="Welcome to Havlo — the future of property is here",
        html_body=_welcome_html(first_name, support_email),
        plain_body=_welcome_plain(first_name, support_email),
    )


async def send_welcome_email(to_email: str, first_name: str) -> bool:
    return await asyncio.to_thread(send_welcome_email_sync, to_email, first_name)


# ────────────────────────────────────────────────────────────────────────────
# Inbox notification email — sent when a user has an unread message and is
# not currently connected over the inbox WebSocket.
# ────────────────────────────────────────────────────────────────────────────

def _inbox_notice_html(first_name: str, sender_name: str, snippet: str, inbox_url: str) -> str:
    name_safe = _html_lib.escape(first_name or "there")
    sender_safe = _html_lib.escape(sender_name or "Havlo Advisory")
    snippet_safe = _html_lib.escape((snippet or "").strip()) or "You have a new message in your Havlo inbox."
    brand = _email_brand()
    body_html = f"""
    <tr>
      <td class="havlo-pad-x" style="padding:24px 48px 0 48px;font-family:Arial,Helvetica,sans-serif;">
        <p class="havlo-subheading" style="margin:0 0 12px 0;">Hi {name_safe},</p>
        <h1 class="havlo-heading" style="margin:0 0 12px 0;color:#556274;">You have a new message waiting.</h1>
        <p class="havlo-body-copy" style="margin:0 0 16px 0;">
          <strong style="color:#111111;">{sender_safe}</strong> just sent you a new message on Havlo. We've pulled the key preview below so you can pick it up quickly.
        </p>
      </td>
    </tr>
    <tr>
      <td class="havlo-pad-x" style="padding:0 48px 22px 48px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
               style="background:#FFF4FD;border-left:4px solid #8C133B;border-radius:10px;">
          <tr>
            <td style="padding:16px 18px;font-size:15px;line-height:26px;color:#556274;">{snippet_safe}</td>
          </tr>
        </table>
      </td>
    </tr>
    <tr>
      <td class="havlo-pad-x" style="padding:0 48px 34px 48px;font-family:Arial,Helvetica,sans-serif;">
        {_email_phone_banner_html(brand, "Open your inbox", "Need help? Call +44 292 1819 1819")}
        <div style="text-align:left;">{_email_button_html(inbox_url, "Open inbox")}</div>
        <p class="havlo-body-copy" style="margin:20px 0 0 0;font-size:13px;line-height:22px;">
          You're receiving this because message notifications are enabled for your Havlo account.
        </p>
      </td>
    </tr>
    """
    return _email_shell_html(
        title="You have a new message",
        preheader="A new Havlo inbox message is waiting for you.",
        body_html=body_html,
        brand=brand,
        show_hero=True,
    )

    return f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" /></head>
<body style="margin:0;padding:0;background:#F4F4F4;font-family:Arial,Helvetica,sans-serif;color:#000;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#F4F4F4">
  <tr><td align="center" style="padding:24px 16px;">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" style="width:560px;max-width:100%;background:#FFFFFF;border:1px solid rgba(0,0,0,0.06);border-radius:12px;">
      <tr><td style="padding:24px 28px 8px 28px;">
        <div style="font-weight:900;font-size:22px;letter-spacing:-1px;color:#000;">HAVLO</div>
      </td></tr>
      <tr><td style="padding:8px 28px 0 28px;">
        <h1 style="margin:0 0 12px 0;font-size:22px;line-height:30px;font-weight:800;color:#000;">
          You have a new message
        </h1>
        <p style="margin:0 0 16px 0;font-size:14px;line-height:22px;color:#4F5A68;">
          Hi {name_safe}, <strong>{sender_safe}</strong> just sent you a message on Havlo.
        </p>
      </td></tr>
      <tr><td style="padding:0 28px;">
        <div style="border-left:3px solid #A0049A;background:#FFF0FE;padding:14px 16px;border-radius:6px;font-size:14px;line-height:22px;color:#000;">
          {snippet_safe}
        </div>
      </td></tr>
      <tr><td align="center" style="padding:24px 28px 8px 28px;">
        <a href="{_html_lib.escape(inbox_url)}"
           style="display:inline-block;background:#A409D2;color:#FFFFFF;text-decoration:none;
                  padding:12px 28px;border-radius:32px;font-weight:bold;font-size:14px;">
          Open inbox
        </a>
      </td></tr>
      <tr><td style="padding:8px 28px 24px 28px;">
        <p style="margin:0;font-size:12px;line-height:18px;color:#3A3C3E;">
          You&rsquo;re receiving this because you have notifications turned on for new messages.
        </p>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>"""


def _inbox_notice_plain(first_name: str, sender_name: str, snippet: str, inbox_url: str) -> str:
    name = first_name or "there"
    s = (snippet or "").strip() or "You have a new message in your Havlo inbox."
    return (
        f"Hi {name},\n\n"
        f"{sender_name or 'Havlo Advisory'} just sent you a new message on Havlo:\n\n"
        f"  {s}\n\n"
        f"Open your inbox: {inbox_url}\n"
    )


def send_inbox_notification_sync(
    to_email: str,
    first_name: str,
    sender_name: str,
    snippet: str,
    inbox_url: str,
) -> bool:
    return _send_sync(
        to_email=to_email,
        subject=f"New message from {sender_name or 'Havlo'}",
        html_body=_inbox_notice_html(first_name, sender_name, snippet, inbox_url),
        plain_body=_inbox_notice_plain(first_name, sender_name, snippet, inbox_url),
    )


# ────────────────────────────────────────────────────────────────────────────
# Admin "new sheet entry" notification
# Sent (best-effort) to ADMIN_NOTIFY_EMAIL whenever a website form writes a
# new row to a Google Sheet tab. Uses BackgroundTasks so the user-facing
# response is never delayed.
# ────────────────────────────────────────────────────────────────────────────

def _admin_notice_html(
    sheet_tab: str,
    summary: str,
    fields: dict[str, str],
    *,
    source_label: str = "",
    property_url: str = "",
) -> str:
    brand = _email_brand()

    # Build the fields table, stripping internal-only keys
    display_fields = {k: v for k, v in fields.items() if k not in ("_property_url", "_source_label")}
    rows = _email_value_table_html(display_fields)

    source_badge = ""
    if source_label:
        safe_src = _html_lib.escape(source_label)
        source_badge = (
            f'<p style="margin:0 0 14px 0;">'
            f'<span style="display:inline-block;background:#f3f0ff;color:#7c3aed;font-size:11px;'
            f'font-weight:800;letter-spacing:0.06em;text-transform:uppercase;padding:4px 12px;'
            f'border-radius:999px;border:1px solid #ddd6fe;">Source: {safe_src}</span>'
            f'</p>'
        )

    property_btn = ""
    if property_url:
        safe_url = _html_lib.escape(property_url)
        property_btn = (
            f'<tr><td class="havlo-pad-x" style="padding:0 48px 18px 48px;">'
            f'{_email_button_html(property_url, "View Property on Havlo →", accent="#b100df", text_color="#FFFFFF")}'
            f'</td></tr>'
        )

    body_html = f"""
    <tr>
      <td class="havlo-pad-x" style="padding:24px 48px 0 48px;font-family:Arial,Helvetica,sans-serif;">
        <p style="margin:0 0 10px 0;font-size:12px;line-height:16px;font-weight:800;letter-spacing:0.6px;color:#8C133B;text-transform:uppercase;">Internal alert</p>
        <h1 class="havlo-heading" style="margin:0 0 10px 0;color:#111111;">New enquiry: {_html_lib.escape(sheet_tab)}</h1>
        {source_badge}
        <p class="havlo-body-copy" style="margin:0 0 18px 0;">{_html_lib.escape(summary)}</p>
      </td>
    </tr>
    <tr>
      <td class="havlo-pad-x" style="padding:0 48px 14px 48px;">{rows}</td>
    </tr>
    {property_btn}
    <tr>
      <td class="havlo-pad-x" style="padding:0 48px 34px 48px;font-family:Arial,Helvetica,sans-serif;">
        <p class="havlo-body-copy" style="margin:0;font-size:13px;line-height:22px;color:#aaa;">
          Sent automatically when a Havlo website form writes a row to your Google Sheet.
        </p>
      </td>
    </tr>
    """
    return _email_shell_html(
        title=f"New enquiry: {sheet_tab}",
        preheader=f"New form submission via {source_label or sheet_tab}.",
        body_html=body_html,
        brand=brand,
        show_hero=False,
    )

    return f"""<!DOCTYPE html>
<html><head><meta charset='UTF-8'></head>
<body style="margin:0;padding:0;background:#F4F4F4;font-family:Arial,Helvetica,sans-serif;color:#000;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#F4F4F4">
  <tr><td align="center" style="padding:24px 16px;">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0"
           style="width:560px;max-width:100%;background:#FFFFFF;border:1px solid rgba(0,0,0,0.06);border-radius:12px;">
      <tr><td style="padding:24px 28px 4px 28px;">
        <div style="font-weight:900;font-size:22px;letter-spacing:-1px;color:#000;">HAVLO</div>
      </td></tr>
      <tr><td style="padding:8px 28px 0 28px;">
        <h1 style="margin:0 0 8px 0;font-size:20px;line-height:28px;font-weight:800;color:#000;">
          New entry: {_html_lib.escape(sheet_tab)}
        </h1>
        <p style="margin:0 0 16px 0;font-size:14px;line-height:22px;color:#4F5A68;">
          {_html_lib.escape(summary)}
        </p>
      </td></tr>
      <tr><td style="padding:0 28px 16px 28px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
               style="border:1px solid #eee;border-radius:8px;font-size:14px;">
          {rows}
        </table>
      </td></tr>
      <tr><td style="padding:0 28px 24px 28px;">
        <p style="margin:0;font-size:12px;color:#3A3C3E;">
          Sent automatically when a Havlo website form writes a row to your Google Sheet.
        </p>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>"""


def _admin_notice_plain(
    sheet_tab: str,
    summary: str,
    fields: dict[str, str],
    *,
    source_label: str = "",
    property_url: str = "",
) -> str:
    body = f"New enquiry: {sheet_tab}\n"
    if source_label:
        body += f"Source: {source_label}\n"
    body += f"{summary}\n\n"
    for k, v in fields.items():
        if k.startswith("_"):
            continue
        body += f"  {k}: {v}\n"
    if property_url:
        body += f"\nView property on Havlo:\n{property_url}\n"
    body += "\nSent automatically when a Havlo website form writes a row to your Google Sheet.\n"
    return body


def send_admin_notification_sync(
    sheet_tab: str,
    summary: str,
    fields: dict[str, str],
    *,
    source_label: str = "",
    property_url: str = "",
) -> bool:
    """Notify the configured admin address that a new row was added to a sheet."""
    s = get_settings()
    to_email = (s.ADMIN_NOTIFY_EMAIL or "").strip()
    if not to_email:
        logger.info("Skipping admin notification (ADMIN_NOTIFY_EMAIL empty).")
        return False
    return _send_sync(
        to_email=to_email,
        subject=f"[Havlo] New enquiry — {source_label or sheet_tab}",
        html_body=_admin_notice_html(sheet_tab, summary, fields, source_label=source_label, property_url=property_url),
        plain_body=_admin_notice_plain(sheet_tab, summary, fields, source_label=source_label, property_url=property_url),
    )


async def send_admin_notification(
    sheet_tab: str,
    summary: str,
    fields: dict[str, str],
    *,
    source_label: str = "",
    property_url: str = "",
) -> bool:
    return await asyncio.to_thread(
        send_admin_notification_sync, sheet_tab, summary, fields,
        source_label=source_label, property_url=property_url,
    )


def send_custom_offer_buyer_confirmation_sync(
    to_email: str,
    first_name: str,
    reference: str,
    status_url: str,
    property_address: str,
) -> bool:
    safe_name = _html_lib.escape(first_name or "there")
    safe_reference = _html_lib.escape(reference)
    safe_property = _html_lib.escape(property_address or "your selected property")
    safe_status_url = _html_lib.escape(status_url)
    brand = _email_brand()
    html_body = _email_shell_html(
        title="CustomOffer submission received",
        preheader="Your CustomOffer proposal has been submitted.",
        brand=brand,
        show_hero=True,
        body_html=f"""
        <tr>
          <td class="havlo-pad-x" style="padding:24px 48px 0 48px;font-family:Arial,Helvetica,sans-serif;">
            <p class="havlo-subheading" style="margin:0 0 12px 0;">Hi {safe_name},</p>
            <h1 class="havlo-heading" style="margin:0 0 12px 0;color:#556274;">Your proposal has been submitted.</h1>
            <p class="havlo-body-copy" style="margin:0 0 14px 0;">
              Your CustomOffer proposal for <strong style="color:#111111;">{safe_property}</strong> has been securely delivered for homeowner review.
            </p>
            <p style="margin:0 0 18px 0;font-size:14px;line-height:24px;color:#556274;">Reference: <strong style="color:#111111;">{safe_reference}</strong></p>
          </td>
        </tr>
        <tr>
          <td class="havlo-pad-x" style="padding:0 48px 0 48px;">{_email_phone_banner_html(brand, "Call us here", brand["phone_display"])}</td>
        </tr>
        <tr>
          <td class="havlo-pad-x" style="padding:0 48px 34px 48px;font-family:Arial,Helvetica,sans-serif;">
            <div style="text-align:left;margin-bottom:18px;">{_email_button_html(status_url, "View proposal status")}</div>
            <p class="havlo-body-copy" style="margin:0 0 12px 0;">We'll notify you if the homeowner chooses to engage.</p>
            <p class="havlo-body-copy" style="margin:0;font-size:13px;line-height:22px;">Seller responses are not guaranteed, and submission fees are non-refundable once outreach has started.</p>
          </td>
        </tr>
        """,
    )
    plain_body = (
        f"Hi {first_name or 'there'},\n\n"
        f"Your CustomOffer proposal has been submitted for {property_address or 'your selected property'}.\n"
        f"Reference: {reference}\n\n"
        f"Track status here:\n{status_url}\n"
    )
    return _send_sync(
        to_email=resolved_to_email,
        subject=f"[CustomOffer] Proposal submitted - {reference}",
        html_body=html_body,
        plain_body=plain_body,
    )
    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>CustomOffer submission received</title></head>
<body style="margin:0;padding:0;background:#f4f4f5;font-family:Arial,sans-serif;">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#f4f4f5;padding:40px 20px;">
  <tr><td align="center">
    <table width="600" cellpadding="0" cellspacing="0" style="background:#ffffff;border-radius:10px;overflow:hidden;max-width:600px;width:100%;">
      <tr><td style="background:#000000;padding:24px 32px;">
        <span style="color:#ffffff;font-size:20px;font-weight:700;letter-spacing:-0.5px;">CustomOffer</span>
        <span style="color:#a3a3a3;font-size:13px;margin-left:8px;">by HAVLO</span>
      </td></tr>
      <tr><td style="padding:34px 32px;">
        <h1 style="margin:0 0 12px;font-size:26px;font-weight:800;color:#111827;">Your proposal has been submitted.</h1>
        <p style="margin:0 0 16px;color:#4b5563;line-height:1.6;">Hi {safe_name}, your CustomOffer proposal for <strong style="color:#111827;">{safe_property}</strong> has been securely delivered for homeowner review.</p>
        <p style="margin:0 0 8px;color:#6b7280;font-size:13px;">Reference: <strong style="color:#111827;">{safe_reference}</strong></p>
        <div style="margin:28px 0;">
          <a href="{safe_status_url}" style="display:inline-block;background:#000000;color:#ffffff;text-decoration:none;padding:14px 28px;border-radius:6px;font-weight:600;font-size:14px;">View proposal status</a>
        </div>
        <p style="margin:0;color:#6b7280;font-size:13px;line-height:1.6;">We will notify you if the homeowner chooses to engage. Seller responses are not guaranteed, and submission fees are non-refundable once outreach has started.</p>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>"""
    plain_body = (
        f"Hi {first_name or 'there'},\n\n"
        f"Your CustomOffer proposal has been submitted for {property_address or 'your selected property'}.\n"
        f"Reference: {reference}\n\n"
        f"Track status here:\n{status_url}\n"
    )
    return _send_sync(
        to_email=to_email,
        subject=f"[CustomOffer] Proposal submitted - {reference}",
        html_body=html_body,
        plain_body=plain_body,
    )


async def send_custom_offer_buyer_confirmation(
    to_email: str,
    first_name: str,
    reference: str,
    status_url: str,
    property_address: str,
) -> bool:
    return await asyncio.to_thread(
        send_custom_offer_buyer_confirmation_sync,
        to_email,
        first_name,
        reference,
        status_url,
        property_address,
    )


def send_custom_offer_status_update_sync(
    to_email: str,
    first_name: str,
    reference: str,
    status_label: str,
    status_url: str,
) -> bool:
    safe_name = _html_lib.escape(first_name or "there")
    safe_reference = _html_lib.escape(reference)
    safe_status = _html_lib.escape(status_label)
    safe_status_url = _html_lib.escape(status_url)
    brand = _email_brand()
    html_body = _email_shell_html(
        title="CustomOffer status update",
        preheader="Your CustomOffer status has changed.",
        brand=brand,
        show_hero=True,
        body_html=f"""
        <tr>
          <td class="havlo-pad-x" style="padding:24px 48px 0 48px;font-family:Arial,Helvetica,sans-serif;">
            <p class="havlo-subheading" style="margin:0 0 12px 0;">Hi {safe_name},</p>
            <h1 class="havlo-heading" style="margin:0 0 12px 0;color:#556274;">Your proposal status has changed.</h1>
            <p class="havlo-body-copy" style="margin:0 0 12px 0;">
              Your CustomOffer submission <strong style="color:#111111;">{safe_reference}</strong> is now marked as <strong style="color:#111111;">{safe_status}</strong>.
            </p>
          </td>
        </tr>
        <tr>
          <td class="havlo-pad-x" style="padding:0 48px 34px 48px;font-family:Arial,Helvetica,sans-serif;">
            <div style="text-align:left;margin-bottom:18px;">{_email_button_html(status_url, "View proposal status")}</div>
            <p class="havlo-body-copy" style="margin:0;">We'll keep you updated as soon as anything changes on the seller side.</p>
          </td>
        </tr>
        """,
    )
    plain_body = (
        f"Hi {first_name or 'there'},\n\n"
        f"Your CustomOffer submission {reference} is now marked as {status_label}.\n\n"
        f"Track status here:\n{status_url}\n"
    )
    return _send_sync(
        to_email=to_email,
        subject=f"[CustomOffer] Status update - {reference}",
        html_body=html_body,
        plain_body=plain_body,
    )
    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>CustomOffer status update</title></head>
<body style="margin:0;padding:0;background:#f4f4f5;font-family:Arial,sans-serif;">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#f4f4f5;padding:40px 20px;">
  <tr><td align="center">
    <table width="600" cellpadding="0" cellspacing="0" style="background:#ffffff;border-radius:10px;overflow:hidden;max-width:600px;width:100%;">
      <tr><td style="background:#000000;padding:24px 32px;">
        <span style="color:#ffffff;font-size:20px;font-weight:700;letter-spacing:-0.5px;">CustomOffer</span>
        <span style="color:#a3a3a3;font-size:13px;margin-left:8px;">by HAVLO</span>
      </td></tr>
      <tr><td style="padding:34px 32px;">
        <h1 style="margin:0 0 12px;font-size:26px;font-weight:800;color:#111827;">Your proposal status has changed.</h1>
        <p style="margin:0 0 16px;color:#4b5563;line-height:1.6;">Hi {safe_name}, your CustomOffer submission <strong style="color:#111827;">{safe_reference}</strong> is now marked as <strong style="color:#111827;">{safe_status}</strong>.</p>
        <div style="margin:28px 0;">
          <a href="{safe_status_url}" style="display:inline-block;background:#000000;color:#ffffff;text-decoration:none;padding:14px 28px;border-radius:6px;font-weight:600;font-size:14px;">View proposal status</a>
        </div>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>"""
    plain_body = (
        f"Hi {first_name or 'there'},\n\n"
        f"Your CustomOffer submission {reference} is now marked as {status_label}.\n\n"
        f"Track status here:\n{status_url}\n"
    )
    return _send_sync(
        to_email=to_email,
        subject=f"[CustomOffer] Status update - {reference}",
        html_body=html_body,
        plain_body=plain_body,
    )


async def send_custom_offer_status_update(
    to_email: str,
    first_name: str,
    reference: str,
    status_label: str,
    status_url: str,
) -> bool:
    return await asyncio.to_thread(
        send_custom_offer_status_update_sync,
        to_email,
        first_name,
        reference,
        status_label,
        status_url,
    )


async def send_inbox_notification(
    to_email: str,
    first_name: str,
    sender_name: str,
    snippet: str,
    inbox_url: str,
) -> bool:
    return await asyncio.to_thread(
        send_inbox_notification_sync, to_email, first_name, sender_name, snippet, inbox_url
    )


def diagnostics() -> dict:
    """Expose minimal config status (no secret material) for /diag endpoints."""
    s = get_settings()
    return {
        "configured": _is_configured(),
        "from_set": bool(s.EMAIL_FROM),
        "from_name_set": bool(s.EMAIL_FROM_NAME),
        "reply_to_set": bool(s.EMAIL_REPLY_TO),
        "support_email_set": bool(s.SUPPORT_EMAIL),
        "key_present": bool(s.RESEND_API_KEY),
        "from_email": s.EMAIL_FROM or None,
        "provider": "resend",
        "preview_templates": preview_template_names(),
        "social_links": {
            "facebook": s.EMAIL_SOCIAL_FACEBOOK_URL,
            "instagram": s.EMAIL_SOCIAL_INSTAGRAM_URL,
            "x": s.EMAIL_SOCIAL_X_URL,
        },
    }


def is_configured() -> bool:
    return _is_configured()


def send_test_email(to_email: str) -> bool:
    """Used by /diag/email/test to verify Resend credentials end-to-end."""
    return _send_sync(
        to_email=to_email,
        subject="Havlo email test",
        html_body="<p>This is a Havlo email integration test. If you can read this, Resend is wired up correctly.</p>",
        plain_body="This is a Havlo email integration test. If you can read this, Resend is wired up correctly.",
    )


def send_product_access_magic_link_sync(
    to_email: str,
    *,
    scope_label: str,
    magic_link: str,
    first_name: str = "",
) -> bool:
    plain_body = (
        f"Hi {first_name or 'there'},\n\n"
        f"Use this secure magic link to access your {scope_label} updates:\n"
        f"{magic_link}\n\n"
        "This link expires in 30 minutes and can only be used once.\n"
    )
    return _send_sync(
        to_email=to_email,
        subject=f"[{scope_label}] Your secure sign-in link",
        html_body=_product_access_magic_link_html(to_email, scope_label, magic_link, first_name=first_name),
        plain_body=plain_body,
    )


async def send_product_access_magic_link(
    to_email: str,
    *,
    scope_label: str,
    magic_link: str,
    first_name: str = "",
) -> bool:
    return await asyncio.to_thread(
        send_product_access_magic_link_sync,
        to_email,
        scope_label=scope_label,
        magic_link=magic_link,
        first_name=first_name,
    )


def send_password_reset_otp_sync(
    to_email: str,
    otp_code: str,
    *,
    first_name: str = "",
) -> bool:
    plain_body = (
        f"Hi {first_name or 'there'},\n\n"
        f"Use this one-time code to reset your Havlo password for {to_email}:\n\n"
        f"{otp_code}\n\n"
        "This code expires in 15 minutes and can only be used once.\n"
    )
    return _send_sync(
        to_email=to_email,
        subject="[Havlo] Your password reset code",
        html_body=_password_reset_otp_html(to_email, otp_code, first_name=first_name),
        plain_body=plain_body,
    )


async def send_password_reset_otp(
    to_email: str,
    otp_code: str,
    *,
    first_name: str = "",
) -> bool:
    return await asyncio.to_thread(
        send_password_reset_otp_sync,
        to_email,
        otp_code,
        first_name=first_name,
    )


def send_stale_listing_report_ready_sync(
    to_email: str,
    first_name: str,
    reference: str,
) -> bool:
    """Send a report-ready notification to the homeowner."""
    report_url = f"https://heyhavlo.com/stale-listings/report/{reference}"
    brand = _email_brand()
    html_body = _email_shell_html(
        title="Your StaleListings report is ready",
        preheader="Your StaleListings property assessment report is ready.",
        brand=brand,
        show_hero=True,
        body_html=f"""
        <tr>
          <td class="havlo-pad-x" style="padding:24px 48px 0 48px;font-family:Arial,Helvetica,sans-serif;">
            <p class="havlo-subheading" style="margin:0 0 12px 0;">Hi {_html_lib.escape(first_name)},</p>
            <h1 class="havlo-heading" style="margin:0 0 12px 0;color:#556274;">Your report is ready.</h1>
            <p class="havlo-body-copy" style="margin:0 0 14px 0;">
              Your StaleListings property assessment has been reviewed and your personalised report is now available.
            </p>
            <p style="margin:0 0 18px 0;font-size:14px;line-height:24px;color:#556274;">Reference: <strong style="color:#111111;">{_html_lib.escape(reference)}</strong></p>
          </td>
        </tr>
        <tr>
          <td class="havlo-pad-x" style="padding:0 48px 34px 48px;font-family:Arial,Helvetica,sans-serif;">
            <div style="text-align:left;margin-bottom:18px;">{_email_button_html(report_url, "View my report")}</div>
            <p class="havlo-body-copy" style="margin:0 0 10px 0;">Inside your report you'll find your listing score, key findings, and a prioritised action plan.</p>
            <p class="havlo-body-copy" style="margin:0;font-size:13px;line-height:22px;">If the button doesn't work, copy and paste this link into your browser:<br /><a href="{_html_lib.escape(report_url)}" style="color:#3247E5;text-decoration:none;">{_html_lib.escape(report_url)}</a></p>
          </td>
        </tr>
        """,
    )
    plain_body = (
        f"Hi {first_name},\n\n"
        f"Your StaleListings property assessment report is ready.\n\n"
        f"Reference: {reference}\n\n"
        f"View your report here:\n{report_url}\n\n"
        "© 2026 Havlo Ltd. StaleListings by Havlo."
    )
    return _send_sync(
        to_email=to_email,
        subject=f"[StaleListings] Your report is ready — {reference}",
        html_body=html_body,
        plain_body=plain_body,
    )
    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Your StaleListings Report is Ready</title></head>
<body style="margin:0;padding:0;background:#f4f4f5;font-family:Arial,sans-serif;">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#f4f4f5;padding:40px 20px;">
  <tr><td align="center">
    <table width="600" cellpadding="0" cellspacing="0" style="background:#ffffff;border-radius:8px;overflow:hidden;max-width:600px;width:100%;">
      <tr><td style="background:#000000;padding:24px 32px;">
        <span style="color:#ffffff;font-size:20px;font-weight:700;letter-spacing:-0.5px;">StaleListings</span>
        <span style="color:#9ca3af;font-size:13px;margin-left:8px;">by HAVLO</span>
      </td></tr>
      <tr><td style="padding:40px 32px;">
        <h1 style="margin:0 0 16px;font-size:24px;font-weight:700;color:#111827;">Your report is ready, {_html_lib.escape(first_name)}.</h1>
        <p style="margin:0 0 24px;color:#6b7280;line-height:1.6;">Your StaleListings property assessment has been reviewed and your personalised report is now available. Click below to view your full report, including your listing score, key findings, and prioritised action plan.</p>
        <p style="margin:0 0 8px;color:#9ca3af;font-size:13px;">Reference: <strong style="color:#111827;">{_html_lib.escape(reference)}</strong></p>
        <div style="margin:32px 0;">
          <a href="{report_url}" style="background:#000000;color:#ffffff;text-decoration:none;padding:14px 32px;border-radius:6px;font-weight:600;font-size:15px;display:inline-block;">View My Report →</a>
        </div>
        <p style="margin:0;color:#9ca3af;font-size:13px;line-height:1.5;">If the button doesn't work, copy and paste this link into your browser:<br><a href="{report_url}" style="color:#6d28d9;">{report_url}</a></p>
      </td></tr>
      <tr><td style="padding:24px 32px;border-top:1px solid #e5e7eb;">
        <p style="margin:0;color:#9ca3af;font-size:12px;">© 2026 Havlo Ltd. All rights reserved. StaleListings is a service by Havlo.</p>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>"""

    plain_body = (
        f"Hi {first_name},\n\n"
        f"Your StaleListings property assessment report is ready.\n\n"
        f"Reference: {reference}\n\n"
        f"View your report here:\n{report_url}\n\n"
        f"© 2026 Havlo Ltd. StaleListings by Havlo."
    )

    return _send_sync(
        to_email=to_email,
        subject=f"[StaleListings] Your report is ready — {reference}",
        html_body=html_body,
        plain_body=plain_body,
    )


async def send_stale_listing_report_ready(
    to_email: str,
    first_name: str,
    reference: str,
) -> bool:
    return await asyncio.to_thread(
        send_stale_listing_report_ready_sync, to_email, first_name, reference
    )


def send_stale_prospect_letter_sync(
    *,
    to_email: str,
    property_address: str,
    property_code: str,
    preview_url: str,
    letter_pdf_path: str,
) -> bool:
    """Send a generated stale-listing prospect letter PDF to the admin inbox."""
    try:
        from app.services.stale_prospect_service import attachment_from_file

        attachments = [attachment_from_file(letter_pdf_path)]
    except Exception as exc:
        logger.error(
            "Refusing to send stale prospect email without its PDF "
            "(property_code=%s, path=%r): %s",
            property_code,
            letter_pdf_path,
            exc,
            exc_info=True,
        )
        return False

    attachment = attachments[0]
    logger.info(
        "Prepared stale prospect PDF attachment "
        "(property_code=%s, filename=%s, base64_chars=%d)",
        property_code,
        attachment["filename"],
        len(attachment["content"]),
    )

    brand = _email_brand()
    fields = {
        "Property": property_address,
        "Property ID": property_code,
        "Preview URL": preview_url,
        "Letter PDF": letter_pdf_path,
    }
    html_body = _email_shell_html(
        title="StaleListings prospect letter ready",
        preheader="A prospect letter is ready for print and post.",
        brand=brand,
        show_hero=False,
        body_html=f"""
        <tr>
          <td class="havlo-pad-x" style="padding:24px 48px 0 48px;font-family:Arial,Helvetica,sans-serif;">
            <p style="margin:0 0 10px 0;font-size:12px;line-height:16px;font-weight:800;letter-spacing:0.6px;color:#8C133B;text-transform:uppercase;">Internal prospecting</p>
            <h1 class="havlo-heading" style="margin:0 0 10px 0;color:#556274;">Prospect letter ready</h1>
            <p class="havlo-body-copy" style="margin:0 0 18px 0;">
              A stale-listing prospect has been assessed and the personalised letter PDF is attached for manual print and postage.
            </p>
          </td>
        </tr>
        <tr>
          <td class="havlo-pad-x" style="padding:0 48px 14px 48px;">{_email_value_table_html(fields)}</td>
        </tr>
        <tr>
          <td class="havlo-pad-x" style="padding:0 48px 34px 48px;font-family:Arial,Helvetica,sans-serif;">
            <div style="text-align:left;margin-bottom:18px;">{_email_button_html(preview_url, "Open homeowner preview")}</div>
            <p class="havlo-body-copy" style="margin:0;font-size:13px;line-height:22px;">Property ID: {_html_lib.escape(property_code)}. The QR code in the attached PDF points to the same preview.</p>
          </td>
        </tr>
        """,
    )
    plain_body = (
        "StaleListings prospect letter ready.\n\n"
        f"Property: {property_address}\n"
        f"Property ID: {property_code}\n"
        f"Preview URL: {preview_url}\n"
        f"Letter PDF: {letter_pdf_path}\n"
    )
    return _send_sync(
        to_email=to_email,
        subject=f"[StaleListings] Prospect letter ready - {property_code}",
        html_body=html_body,
        plain_body=plain_body,
        attachments=attachments,
    )


def send_stale_listing_agent_notification_sync(
    first_name: str,
    last_name: str,
    email: str,
    reference: str,
    package: str,
    property_address: str,
    listing_url: str,
    review_url: str | None = None,
    to_email: str | None = None,
) -> bool:
    """Notify the admin agent that a new AI report is ready for review."""
    s = get_settings()
    resolved_to_email = (to_email or s.ADMIN_NOTIFY_EMAIL or "").strip()
    if not resolved_to_email:
        logger.info("Skipping agent notification (ADMIN_NOTIFY_EMAIL empty).")
        return False

    frontend_url = getattr(s, "FRONTEND_URL", None) or "https://heyhavlo.com"
    admin_url = (review_url or f"{frontend_url.rstrip('/')}/dashboard/stale-listings").strip()

    package_labels = {
        "quick_insight": "Quick Insight (£79.99)",
        "professional_review": "Professional Review (£299.99)",
        "premium_strategy": "Premium Strategy (£1,499.99)",
    }
    package_label = package_labels.get(package, package)
    brand = _email_brand()

    rows_html = ""
    fields = {
        "Client": f"{first_name} {last_name}",
        "Email": email,
        "Reference": reference,
        "Package": package_label,
        "Property Address": property_address or "Not provided",
        "Listing URL": listing_url or "Not provided",
    }
    for i, (k, v) in enumerate(fields.items()):
        bg = "#f9fafb" if i % 2 == 0 else "#ffffff"
        rows_html += f"""<tr style="background:{bg};">
          <td style="padding:10px 16px;font-size:13px;color:#6b7280;width:38%;border-bottom:1px solid #f0f0f0;">{_html_lib.escape(k)}</td>
          <td style="padding:10px 16px;font-size:13px;color:#111827;font-weight:600;border-bottom:1px solid #f0f0f0;">{_html_lib.escape(v)}</td>
        </tr>"""

    html_body = _email_shell_html(
        title="New StaleListings assessment",
        preheader="A new StaleListings assessment needs review.",
        brand=brand,
        show_hero=False,
        body_html=f"""
        <tr>
          <td class="havlo-pad-x" style="padding:24px 48px 0 48px;font-family:Arial,Helvetica,sans-serif;">
            <p style="margin:0 0 10px 0;font-size:12px;line-height:16px;font-weight:800;letter-spacing:0.6px;color:#8C133B;text-transform:uppercase;">Internal alert</p>
            <h1 class="havlo-heading" style="margin:0 0 10px 0;color:#556274;">New assessment needs review</h1>
            <p class="havlo-body-copy" style="margin:0 0 18px 0;">
              A new StaleListings assessment has been submitted and the AI report has been generated. Review it in the dashboard before sending it to the client.
            </p>
          </td>
        </tr>
        <tr>
          <td class="havlo-pad-x" style="padding:0 48px 14px 48px;">{_email_value_table_html(fields)}</td>
        </tr>
        <tr>
          <td class="havlo-pad-x" style="padding:0 48px 34px 48px;font-family:Arial,Helvetica,sans-serif;">
            <div style="text-align:left;margin-bottom:18px;">{_email_button_html(admin_url, "Review in dashboard")}</div>
            <p class="havlo-body-copy" style="margin:0;font-size:13px;line-height:22px;">Reference: {_html_lib.escape(reference)} · Sent automatically when an AI report is generated.</p>
          </td>
        </tr>
        """,
    )
    plain_body = (
        f"New StaleListings assessment needs review.\n\n"
        f"Client: {first_name} {last_name}\n"
        f"Email: {email}\n"
        f"Reference: {reference}\n"
        f"Package: {package_label}\n"
        f"Property: {property_address or 'Not provided'}\n\n"
        f"Review in dashboard: {admin_url}\n"
    )
    return _send_sync(
        to_email=resolved_to_email,
        subject=f"[StaleListings] New assessment needs review — {reference}",
        html_body=html_body,
        plain_body=plain_body,
    )


async def send_stale_listing_agent_notification(
    first_name: str,
    last_name: str,
    email: str,
    reference: str,
    package: str,
    property_address: str,
    listing_url: str,
) -> bool:
    return await asyncio.to_thread(
        send_stale_listing_agent_notification_sync,
        first_name, last_name, email, reference, package, property_address, listing_url,
    )


# ── StaleListings pre-purchase / cart-abandonment email drip ───────────────
# Twelve emails sent after the "Your Details" step is submitted without
# checkout completing — 30 min, 6h, 24h, 2d, 4d, 7d, 10d, 14d, 21d, 30d, 45d,
# 60d later (schedule + send loop: app/services/stale_prospect_abandonment.py).
# Distinct branded shell from _email_shell_html above — this series has its
# own hero banner, a centred logo lockup, and a bottom "StaleListings"
# watermark per the Figma reference, rather than the generic Havlo hero.
#
# NOTE: the hero banner (dark purple diagonal split, dot-grid pattern, B&W
# house photo, purple wedge accent) is not yet a real asset in this repo.
# It's referenced below as email-assets/stale-listings-abandonment-hero.png
# and needs to be added to havlo_frontend/public/email-assets/ before these
# emails go out for real — see brand["abandonment_hero_url"].

def _stale_abandonment_brand(frontend_base_url: str | None = None, *, preview: bool = False) -> dict[str, str]:
    brand = _email_brand(frontend_base_url, preview=preview)
    brand["abandonment_hero_url"] = _email_asset_url(
        "email-assets/stale-listings-abandonment-hero.png",
        preview=preview,
        frontend_base_url=frontend_base_url,
    )
    return brand


def _stale_abandonment_hero_html(brand: dict[str, str]) -> str:
    return f"""
        <tr>
          <td style="padding:0;line-height:0;font-size:0;">
            <img src="{brand['abandonment_hero_url']}" alt="Clear answers. Better results. Some listings just need a second look."
                 width="600" style="display:block;width:100%;max-width:600px;height:auto;" />
          </td>
        </tr>
    """


def _stale_abandonment_stars_html() -> str:
    star_cell = (
        '<td width="26" height="26" style="width:26px;height:26px;background:#00B67A;border-radius:3px;'
        'text-align:center;vertical-align:middle;font-size:14px;line-height:26px;color:#FFFFFF;font-family:Arial,Helvetica,sans-serif;">&#9733;</td>'
    )
    spacer = '<td width="4" style="width:4px;font-size:0;line-height:0;">&nbsp;</td>'
    stars_row = spacer.join([star_cell] * 5)
    return f"""
    <p style="margin:0 0 6px 0;font-size:19px;font-weight:800;color:#111111;text-align:center;font-family:Arial,Helvetica,sans-serif;">Excellent</p>
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:0 auto 8px auto;"><tr>{stars_row}</tr></table>
    <p style="margin:0;font-size:12px;color:#667085;text-align:center;font-family:Arial,Helvetica,sans-serif;">Trusted by property owners</p>
    """


_STALE_ABANDONMENT_TESTIMONIALS: tuple[tuple[str, str], ...] = (
    (
        "After 3 months with barely any viewings, StaleListings helped us spot issues with our photos and "
        "pricing strategy. We updated the listing and received two offers within weeks",
        "Sarah M.",
    ),
    (
        "Our estate agent was great, but having an extra layer of analysis made a huge difference. The "
        "recommendations were detailed, practical, and easy to implement.",
        "James & Olivia R.",
    ),
    (
        "What I liked most was that we didn't need to change agents. We simply used the recommendations "
        "alongside our current estate agent and improved the listing.",
        "Michael T.",
    ),
)


def _stale_abandonment_testimonials_html() -> str:
    # 208px is a calibrated fixed height, not a percentage. Equal-height
    # cards would normally use height:100% on the inner table so it fills
    # its (row-equalized) outer <td>, but that's unreliable here: a table
    # row's height only becomes "definite" for percentage-resolution when
    # it's set explicitly, not when it's merely equalized to the tallest
    # cell's content — Chromium (and Outlook) leave shorter cells' inner
    # tables at their own natural height regardless of height:100%, tested
    # directly in-browser. Since the three testimonials never vary, a fixed
    # height calibrated to the tallest of them at this font-size/width is
    # the reliable option; revisit this number if the testimonial copy
    # below changes enough to need more room.
    cells = []
    for index, (quote, attribution) in enumerate(_STALE_ABANDONMENT_TESTIMONIALS):
        # Straight quotes, not curly — matches the reference exactly. The
        # first testimonial has no closing quote mark in the reference
        # design too (consistent across the original mockup and the
        # follow-up reference screenshot), so that's replicated as-is.
        closing_quote = '"' if index != 0 else ""
        # Quote and attribution are two separate rows (not one flowing
        # block) so the attribution can be valign="bottom" — that's what
        # keeps "— Name" on the same baseline across all three cards
        # regardless of how many lines each quote wraps to, instead of it
        # just trailing wherever the (shorter) quote happens to end.
        cells.append(f"""
          <td class="hv-testimonial-col" valign="top" style="width:33.33%;padding:0 3px;">
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="hv-testimonial-card" style="background:#F5F6F8;border-radius:8px;height:208px;">
              <tr>
                <td valign="top" style="padding:14px 14px 0 14px;font-family:Arial,Helvetica,sans-serif;font-size:12px;line-height:18px;color:#333E48;">
                  "{_html_lib.escape(quote)}{closing_quote}
                </td>
              </tr>
              <tr>
                <td valign="bottom" style="padding:10px 14px 14px 14px;">
                  <p style="margin:0;font-weight:700;color:#111111;font-size:12px;">&mdash; {_html_lib.escape(attribution)}</p>
                </td>
              </tr>
            </table>
          </td>
        """)
    return f"""
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="hv-testimonial-table">
      <tr>{"".join(cells)}</tr>
    </table>
    """


def _stale_abandonment_list_card_html(items: list[tuple[str, str, str]]) -> str:
    """Numbered PRICING/PRESENTATION/POSITIONING-style card used by emails 2 & 9."""
    rows = []
    for index, (number, label, description) in enumerate(items):
        border = "border-bottom:1px solid #E5E7EB;" if index < len(items) - 1 else ""
        rows.append(f"""
          <tr>
            <td width="30" valign="top" style="padding:14px 0;{border}font-family:Arial,Helvetica,sans-serif;font-size:13px;font-weight:800;color:#A409D2;">{_html_lib.escape(number)}</td>
            <td valign="top" style="padding:14px 0;{border}font-family:Arial,Helvetica,sans-serif;">
              <p style="margin:0 0 4px 0;font-size:11px;font-weight:800;letter-spacing:.04em;text-transform:uppercase;color:#111111;">{_html_lib.escape(label)}</p>
              <p style="margin:0;font-size:13px;line-height:20px;color:#556274;">{_html_lib.escape(description)}</p>
            </td>
          </tr>
        """)
    return f"""
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#F5F6F8;border-radius:10px;margin:0 0 26px 0;">
      <tr>
        <td style="padding:8px 22px;">
          <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
            {"".join(rows)}
          </table>
        </td>
      </tr>
    </table>
    """


def _stale_abandonment_watermark_html() -> str:
    return """
    <tr>
      <td style="padding:0;">
        <div class="hv-watermark-wrap" style="height:96px;overflow:hidden;">
          <p class="hv-watermark-text" style="margin:0;font-size:104px;line-height:1;font-weight:800;letter-spacing:-2px;color:#F1F1F3;font-family:Arial,Helvetica,sans-serif;white-space:nowrap;">StaleListings</p>
        </div>
      </td>
    </tr>
    """


def _stale_abandonment_shell_html(
    *,
    title: str,
    preheader: str,
    body_html: str,
    brand: dict[str, str],
    unsubscribe_url: str,
    company_line: str = "",
) -> str:
    company_html = (
        '<tr><td align="center" style="padding:10px 0 0 0;font-family:Arial,Helvetica,sans-serif;font-size:11px;'
        f'line-height:16px;color:#98A2B3;">{_html_lib.escape(company_line)}</td></tr>'
        if company_line else ""
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{_html_lib.escape(title)}</title>
<style>
  body {{ margin:0; padding:0; background:#F5F6F8; }}
  table {{ border-collapse:collapse; }}
  img {{ border:0; outline:none; text-decoration:none; display:block; }}
  a {{ color:#A409D2; text-decoration:none; }}
  .hv-card {{ width:600px; max-width:600px; table-layout:fixed; }}
  .hv-pad-x {{ padding-left:44px; padding-right:44px; }}
  @media only screen and (max-width: 480px) {{
    .hv-card {{ width:100% !important; max-width:100% !important; }}
    .hv-pad-x {{ padding-left:20px !important; padding-right:20px !important; }}
    .hv-testimonial-col {{ display:block !important; width:100% !important; padding:0 0 10px 0 !important; height:auto !important; }}
    .hv-testimonial-col table {{ height:auto !important; }}
    .hv-testimonial-table {{ display:block !important; }}
    .hv-watermark-wrap {{ height:57px !important; }}
    .hv-watermark-text {{ font-size:62px !important; }}
  }}
</style>
</head>
<body style="margin:0;padding:0;background:#F5F6F8;font-family:Arial,Helvetica,sans-serif;color:#111111;">
<div style="display:none;max-height:0;overflow:hidden;mso-hide:all;font-size:1px;line-height:1px;color:#F5F6F8;">
  {_html_lib.escape(preheader)}
</div>

<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#F5F6F8">
  <tr>
    <td align="center" style="padding:36px 16px 22px;">

      <table role="presentation" class="hv-card" cellpadding="0" cellspacing="0" border="0" style="width:600px;max-width:600px;margin:0 auto 18px auto;">
        <tr>
          <td align="center" style="padding:0 0 4px 0;">
            <img src="{brand['logo_url']}" alt="Havlo" width="140" style="display:block;width:140px;max-width:220px;height:auto;margin:0 auto;" />
          </td>
        </tr>
        <tr>
          <td align="center" style="padding:2px 0 0 0;font-family:Arial,Helvetica,sans-serif;font-size:16px;color:#111111;">
            StaleListings
          </td>
        </tr>
      </table>

      <table role="presentation" class="hv-card" cellpadding="0" cellspacing="0" border="0"
             style="background:#FFFFFF;border:1px solid rgba(207,207,206,0.24);border-radius:14px;overflow:hidden;width:600px;max-width:600px;">
        {_stale_abandonment_hero_html(brand)}
        {body_html}
        <tr>
          <td class="hv-pad-x" style="padding:0 44px 24px 44px;">
            <hr style="border:none;border-top:1px solid #ECECEC;margin:0 0 20px 0;" />
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
              <tr>
                <td align="center" style="padding:0 0 16px 0;">{_email_social_buttons_html(brand)}</td>
              </tr>
              <tr>
                <td align="center" style="font-family:Arial,Helvetica,sans-serif;font-size:13px;line-height:22px;color:#556274;">
                  If you ever need support, we're always here:
                  <a href="mailto:{brand['support_email_escaped']}" style="color:#A409D2;text-decoration:none;">{brand['support_email_escaped']}</a>
                </td>
              </tr>
              <tr>
                <td align="center" style="padding:10px 0 0 0;font-family:Arial,Helvetica,sans-serif;font-size:12px;line-height:18px;color:#111111;font-weight:700;">
                  Copyright &copy;Havlo. All rights reserved.
                </td>
              </tr>
              {company_html}
              <tr>
                <td align="center" style="padding:10px 0 0 0;font-family:Arial,Helvetica,sans-serif;font-size:11px;line-height:16px;color:#98A2B3;">
                  <a href="{_html_lib.escape(unsubscribe_url)}" style="color:#98A2B3;text-decoration:underline;">Unsubscribe from these reminders</a>
                </td>
              </tr>
            </table>
          </td>
        </tr>
        {_stale_abandonment_watermark_html()}
      </table>
    </td>
  </tr>
</table>
</body>
</html>
"""


def _stale_abandonment_format_price(amount: float) -> str:
    # Prices are whole pounds now (prospect_unlock_price): "£49", not "£49.00".
    if float(amount).is_integer():
        return f"£{amount:,.0f}"
    return f"£{amount:,.2f}"


def _stale_abandonment_paragraph(html: str) -> str:
    return (
        f'<p style="margin:0 0 14px 0;font-family:Arial,Helvetica,sans-serif;'
        f'font-size:14px;line-height:24px;color:#556274;">{html}</p>'
    )


def _stale_abandonment_stage_content(stage: int, *, price_html: str, price_text: str) -> dict:
    """Static copy + layout for each of the twelve stages. Returns
    subject / heading / cta_label / content_html (the paragraphs-or-list-card
    block that sits between the headline and the CTA button).

    Content transcribed from the Figma reference (Email 1.png .. Email
    12.png). Two deliberate departures from the raw reference files, per
    product decision:
      - Emails 4 & 7 (case-study copy): dropped the raw "[Seller Name]...
        [X months]" template-annotation line that appeared above the
        concrete named example in the mockup, and de-duplicated Email 4's
        repeated closing line — both read as mockup export artifacts, not
        intended copy.
      - Price mentions that quote the recipient's own assessment cost
        (stages 1, 5, 6) use their actual tiered price (price_html) rather
        than the mockup's hardcoded "£499.99". Email 4's anecdote about
        another customer (John) no longer quotes a price: since prices
        follow the asking price, any figure there would mislead.
    """
    if stage == 1:
        return {
            "subject": "Your assessment is waiting",
            "heading": "Your assessment is waiting",
            "cta_label": "Unlock My Full Assessment",
            "content_html": (
                _stale_abandonment_paragraph(
                    "Looks like you started telling us about your property but didn't get to checkout."
                )
                + _stale_abandonment_paragraph(
                    f"Your assessment ({price_html}, one-off) will show you exactly why your listing isn't "
                    "getting the attention it should — not just a score, but real recommendations on what to fix."
                )
            ),
        }
    if stage == 2:
        return {
            "subject": "See what's holding you back",
            "heading": "See what's holding you back",
            "cta_label": "Complete my checkout",
            "content_html": (
                _stale_abandonment_paragraph(
                    "A quick word on what's waiting for you once you check out: a clear breakdown of what's "
                    "likely holding your listing back — pricing, presentation, positioning, or something else "
                    "— plus specific recommendations, not just a generic \"your listing is stale\" flag."
                )
                + _stale_abandonment_list_card_html([
                    ("01", "PRICING", "How your asking price compares to comparable local sales"),
                    ("02", "PRESENTATION", "Whether your photos and listing copy are doing the property justice"),
                    ("03", "POSITIONING", "Where your listing sits against newer competition nearby"),
                ])
            ),
        }
    if stage == 3:
        return {
            "subject": "What's stopping the viewings?",
            "heading": "What's stopping the viewings?",
            "cta_label": "Complete my checkout",
            "content_html": (
                _stale_abandonment_paragraph(
                    "Most stale listings come down to one of a handful of things: the price drifted out of "
                    "step with the local market, the photos aren't doing the property justice, or the listing "
                    "simply got buried under newer ones."
                )
                + _stale_abandonment_paragraph(
                    "Your assessment will tell you which of these (if any) applies to your property specifically."
                )
            ),
        }
    if stage == 4:
        return {
            "subject": "From stuck to sold",
            "heading": "From stuck to sold",
            "cta_label": "Complete my checkout",
            "content_html": (
                _stale_abandonment_paragraph(
                    "John's property had been sitting on the market for 7 months with barely any viewings."
                )
                + _stale_abandonment_paragraph(
                    "Their Havlo assessment flagged pricing 8% above comparable sales, they made the "
                    "change, and had an offer within 3 weeks."
                )
                + _stale_abandonment_paragraph("Worth finding out what your own assessment would flag.")
            ),
        }
    if stage == 5:
        return {
            "subject": f"Why {price_text}?",
            "heading": f"Why {price_text}?",
            "cta_label": "Complete my checkout",
            "content_html": (
                _stale_abandonment_paragraph(
                    "Fair question. This isn't an automated score — it's a proper review of your listing "
                    "against comparable local sales, your pricing, your presentation, and what's realistically "
                    "holding back viewings, done by someone who actually looks at it, with clear "
                    "recommendations at the end."
                )
                + _stale_abandonment_paragraph(
                    f"That's what the {price_html} covers: a specific, actionable answer instead of a guess."
                )
            ),
        }
    if stage == 6:
        return {
            "subject": "Time isn't helping your listing",
            "heading": "Time isn't helping your listing",
            "cta_label": "Complete my checkout",
            "content_html": (
                _stale_abandonment_paragraph(
                    "The longer a listing sits without action, the more buyers assume something's wrong with "
                    "it — even if nothing is."
                )
                + _stale_abandonment_paragraph(
                    "Properties that get a fix early tend to sell faster and closer to asking price than ones "
                    "that just sit and wait."
                )
                + _stale_abandonment_paragraph(
                    f"Against the cost of another month or two of sitting unsold, {price_html} for a clear "
                    "answer on what to change is a small ask."
                )
            ),
        }
    if stage == 7:
        return {
            "subject": "The right change made the difference",
            "heading": "The right change made the difference",
            "cta_label": "Complete my checkout",
            "content_html": (
                _stale_abandonment_paragraph("Diane had gone 12 weeks without a single viewing.")
                + _stale_abandonment_paragraph(
                    "Their assessment showed the listing description and photos were not compelling, they "
                    "adjusted it, and viewings picked up almost immediately."
                )
                + _stale_abandonment_paragraph(
                    "You've already started yours — worth finishing the checkout to see what it says about "
                    "your property."
                )
            ),
        }
    if stage == 8:
        return {
            "subject": "You're almost there",
            "heading": "You're almost there",
            "cta_label": "Complete my checkout",
            "content_html": (
                _stale_abandonment_paragraph("We hear this a lot — people assume it's a long form. It isn't.")
                + _stale_abandonment_paragraph(
                    "Most people get through the remaining details and checkout in under two minutes from "
                    "where you left off."
                )
                + _stale_abandonment_paragraph("No need to start over, your details are saved.")
            ),
        }
    if stage == 9:
        return {
            "subject": "Here's what you'll get",
            "heading": "Here's what you'll get",
            "cta_label": "Complete my checkout",
            "content_html": _stale_abandonment_list_card_html([
                ("01", "PRICING REVIEW", "Your listing's price checked against comparable local sales"),
                ("02", "PRESENTATION REVIEW", "A look at your photos and listing copy"),
                ("03", "PLAIN-ENGLISH SUMMARY", "What's likely holding back viewings — and what to do about it"),
            ]),
        }
    if stage == 10:
        return {
            "subject": "What if nothing changes?",
            "heading": "What if nothing changes?",
            "cta_label": "Complete my checkout",
            "content_html": (
                _stale_abandonment_paragraph(
                    "No pressure — but it's worth asking yourself: if nothing changes, does the listing get "
                    "more views next month than it did this month?"
                )
                + _stale_abandonment_paragraph("Usually not.")
                + _stale_abandonment_paragraph("The assessment is the fastest way to find out what to actually change.")
            ),
        }
    if stage == 11:
        return {
            "subject": "Pick up where you left off",
            "heading": "Pick up where you left off",
            "cta_label": "Complete my checkout",
            "content_html": (
                _stale_abandonment_paragraph(
                    "Everything you entered is still sitting there — you're not starting from scratch."
                )
                + _stale_abandonment_paragraph(
                    "A couple of minutes finishes off the checkout and you'll have real answers on why your "
                    "property isn't moving."
                )
            ),
        }
    if stage == 12:
        return {
            "subject": "Whenever you're ready",
            "heading": "Whenever you're ready",
            "cta_label": "Complete my checkout",
            "content_html": (
                _stale_abandonment_paragraph(
                    "This is the last weekly reminder about your unfinished checkout — we don't want to "
                    "clutter your inbox if it's not the right time."
                )
                + _stale_abandonment_paragraph(
                    "Your details are still saved if you ever want to pick it back up, and we'll check in "
                    "again down the line."
                )
                + _stale_abandonment_paragraph(
                    "If your listing's still not moving, the assessment is right here whenever you're ready."
                )
            ),
        }
    raise ValueError(f"Unknown abandonment stage: {stage}")


def _stale_abandonment_body_html(*, first_name: str, heading: str, content_html: str, cta_url: str, cta_label: str) -> str:
    return f"""
        <tr>
          <td class="hv-pad-x" style="padding:30px 44px 0 44px;">
            <p style="margin:0 0 10px 0;font-family:Arial,Helvetica,sans-serif;font-size:13px;color:#556274;">
              Hi {_html_lib.escape(first_name)},
            </p>
            <h1 style="margin:0 0 12px 0;font-family:Arial,Helvetica,sans-serif;font-size:24px;line-height:30px;font-weight:800;letter-spacing:-.02em;color:#111111;">
              {_html_lib.escape(heading)}
            </h1>
            {content_html}
          </td>
        </tr>
        <tr>
          <td class="hv-pad-x" align="center" style="padding:6px 44px 26px 44px;">
            {_email_button_html(cta_url, f"{cta_label} ›", accent="#000000", text_color="#FFFFFF")}
          </td>
        </tr>
        <tr>
          <td class="hv-pad-x" style="padding:0 44px 22px 44px;">
            {_stale_abandonment_stars_html()}
          </td>
        </tr>
        <tr>
          <td class="hv-pad-x" style="padding:0 44px 8px 44px;">
            {_stale_abandonment_testimonials_html()}
          </td>
        </tr>
    """


def send_stale_prospect_abandonment_email_sync(
    *,
    to_email: str,
    first_name: str,
    stage: int,
    asking_price: float | None,
    property_code: str,
    unsubscribe_url: str,
    frontend_base_url: str | None = None,
    audience: str | None = None,
    landing_path: str = "/stale-listings/prospect",
    price: float | None = None,
) -> bool:
    """Send one stage of the pre-purchase / cart-abandonment drip.
    landing_path is the funnel page the button opens (analyst_review.funnel_path).
    price is the lead's own report price (unlock_price_for); today's price if
    not given.

    Called by app/services/stale_prospect_abandonment.py's send loop — never
    call this directly from a request handler for a stage a prospect may
    already have received; the loop is what enforces one-send-per-stage via
    StaleProspectAbandonmentEmail's unique (prospect_id, stage) constraint.
    """
    from app.services import year_end_offer
    from app.services.stale_prospect_service import prospect_unlock_price

    if price is None:
        price = year_end_offer.today(prospect_unlock_price(asking_price, audience))
    price_text = _stale_abandonment_format_price(price)
    price_html = f'<strong style="color:#111111;">{price_text}</strong>'
    config = _stale_abandonment_stage_content(stage, price_html=price_html, price_text=price_text)

    brand = _stale_abandonment_brand(frontend_base_url)
    base_url = _frontend_base_url(override=frontend_base_url)
    cta_url = f"{base_url}{landing_path}?code={quote(property_code)}"

    body_html = _stale_abandonment_body_html(
        first_name=first_name or "there",
        heading=config["heading"],
        content_html=config["content_html"],
        cta_url=cta_url,
        cta_label=config["cta_label"],
    )
    html_body = _stale_abandonment_shell_html(
        title=config["subject"],
        preheader=config["heading"],
        body_html=body_html,
        brand=brand,
        unsubscribe_url=unsubscribe_url,
    )
    plain_body = (
        f"Hi {first_name or 'there'},\n\n"
        f"{config['heading']}\n\n"
        f"{config['cta_label']}: {cta_url}\n\n"
        f"Unsubscribe from these reminders: {unsubscribe_url}\n\n"
        "Copyright ©Havlo. All rights reserved."
    )
    return _send_sync(
        to_email=to_email,
        subject=config["subject"],
        html_body=html_body,
        plain_body=plain_body,
        unsubscribe_url=unsubscribe_url,
        utm_campaign="abandonment",
        utm_content=f"stage_{stage}",
    )


# ── Meta-ads funnel emails (app/services/ads_nurture.py) ──────────────────
# The property-link reminders and the vendor / agent pre-purchase nurture
# flows. Same branded shell as the abandonment drip above; the copy comes
# word for word from app/services/ads_email_content/*.json.


def _ads_flow_paragraphs_html(paragraphs: list[str]) -> str:
    return "".join(_stale_abandonment_paragraph(_html_lib.escape(p)) for p in paragraphs if p.strip())


def _ads_flow_note_html(note: str, link_text: str, link_url: str) -> str:
    """The "Property sold?" line, with its link on link_text."""
    escaped = _html_lib.escape(note)
    phrase = _html_lib.escape(link_text)
    if link_text and link_url and phrase in escaped:
        link = (
            f'<a href="{_html_lib.escape(link_url)}" style="color:#A409D2;text-decoration:underline;">{phrase}</a>'
        )
        escaped = escaped.replace(phrase, link, 1)
    return (
        '<p style="margin:0;font-family:Arial,Helvetica,sans-serif;font-size:12px;line-height:19px;color:#98A2B3;">'
        f"{escaped}</p>"
    )


def send_ads_flow_email_sync(
    *,
    to_email: str,
    first_name: str,
    subject: str,
    preheader: str,
    paragraphs: list[str],
    cta_label: str,
    cta_url: str,
    unsubscribe_url: str,
    after_cta: list[str] | None = None,
    sign_off: bool = True,
    signature: bool = False,
    note: str | None = None,
    note_link_text: str = "",
    note_link_url: str = "",
    social_proof: bool = True,
    frontend_base_url: str | None = None,
    utm_campaign: str = "ads_flow",
    utm_content: str | None = None,
) -> bool:
    """Send one email of an ads funnel flow. The send loops in
    app/services/ads_nurture.py record each send so a stage never goes twice;
    don't call this from a request handler for a stage that may have gone."""
    brand = _stale_abandonment_brand(frontend_base_url)
    name = first_name or "there"
    closing = ""
    if after_cta:
        closing += _ads_flow_paragraphs_html(after_cta)
    if sign_off:
        closing += _stale_abandonment_paragraph("Regards,<br />The Havlo Team")
    if signature:
        closing += _stale_abandonment_paragraph('<strong style="color:#111111;">Havlo</strong><br />Property Listing Intelligence')
    if note:
        closing += _ads_flow_note_html(note, note_link_text, note_link_url)
    body_html = f"""
        <tr>
          <td class="hv-pad-x" style="padding:30px 44px 0 44px;">
            <p style="margin:0 0 10px 0;font-family:Arial,Helvetica,sans-serif;font-size:13px;color:#556274;">
              Hi {_html_lib.escape(name)},
            </p>
            <h1 style="margin:0 0 12px 0;font-family:Arial,Helvetica,sans-serif;font-size:24px;line-height:30px;font-weight:800;letter-spacing:-.02em;color:#111111;">
              {_html_lib.escape(subject)}
            </h1>
            {_ads_flow_paragraphs_html(paragraphs)}
          </td>
        </tr>
        <tr>
          <td class="hv-pad-x" align="center" style="padding:6px 44px 22px 44px;">
            {_email_button_html(cta_url, f"{cta_label} ›", accent="#000000", text_color="#FFFFFF")}
          </td>
        </tr>
        <tr>
          <td class="hv-pad-x" style="padding:0 44px 22px 44px;">
            {closing}
          </td>
        </tr>
    """
    if social_proof:
        body_html += f"""
        <tr>
          <td class="hv-pad-x" style="padding:0 44px 22px 44px;">
            {_stale_abandonment_stars_html()}
          </td>
        </tr>
        <tr>
          <td class="hv-pad-x" style="padding:0 44px 8px 44px;">
            {_stale_abandonment_testimonials_html()}
          </td>
        </tr>
        """
    html_body = _stale_abandonment_shell_html(
        title=subject,
        preheader=preheader,
        body_html=body_html,
        brand=brand,
        unsubscribe_url=unsubscribe_url,
    )
    lines = [f"Hi {name},", "", *[p for p in paragraphs if p.strip()], "", f"{cta_label}: {cta_url}", ""]
    if after_cta:
        lines += [*after_cta, ""]
    if sign_off:
        lines += ["Regards,", "The Havlo Team", ""]
    if signature:
        lines += ["Havlo", "Property Listing Intelligence", ""]
    if note:
        lines += [f"{note} {note_link_url}".strip(), ""]
    lines += [f"Unsubscribe: {unsubscribe_url}", "", "Copyright ©Havlo. All rights reserved."]
    return _send_sync(
        to_email=to_email, subject=subject, html_body=html_body, plain_body="\n".join(lines),
        unsubscribe_url=unsubscribe_url, utm_campaign=utm_campaign, utm_content=utm_content,
    )


# ── The £29 year-end flow (app/services/year_end_flow.py) ─────────────────

COMPANY_LINE = "Havlo Ltd, Company No. 15369975, 2nd Floor, Berkeley Square, London, W1J 6BD"


def _year_end_blocks_html(blocks: list[dict[str, str]]) -> str:
    out: list[str] = []
    bullets: list[str] = []

    def flush() -> None:
        if bullets:
            out.append('<ul style="margin:0 0 14px 0;padding:0 0 0 20px;">' + "".join(bullets) + "</ul>")
            bullets.clear()

    for block in blocks:
        lead = f'<strong style="color:#111111;">{_html_lib.escape(block["lead"])}</strong> ' if block.get("lead") else ""
        text = lead + _html_lib.escape(block["text"])
        if block["kind"] == "bullet":
            bullets.append(
                '<li style="margin:0 0 8px 0;font-family:Arial,Helvetica,sans-serif;font-size:14px;'
                f'line-height:24px;color:#556274;">{text}</li>'
            )
        else:
            flush()
            out.append(_stale_abandonment_paragraph(text))
    flush()
    return "".join(out)


def year_end_email_html(
    *, first_name: str, subject: str, preview: str, blocks: list[dict[str, str]], button: str,
    after: list[dict[str, str]], checkout_url: str, unsubscribe_url: str, frontend_base_url: str | None = None,
) -> str:
    body_html = f"""
        <tr>
          <td class="hv-pad-x" style="padding:30px 44px 0 44px;">
            {_stale_abandonment_paragraph(f"Hi {_html_lib.escape(first_name)},")}
            {_year_end_blocks_html(blocks)}
          </td>
        </tr>
        <tr>
          <td class="hv-pad-x" align="center" style="padding:6px 44px 22px 44px;">
            {_email_button_html(checkout_url, button, accent="#FFD60A", text_color="#141414")}
          </td>
        </tr>
        <tr>
          <td class="hv-pad-x" style="padding:0 44px 22px 44px;">
            {_year_end_blocks_html(after)}
          </td>
        </tr>
    """
    return _stale_abandonment_shell_html(
        title=subject, preheader=preview, body_html=body_html, brand=_stale_abandonment_brand(frontend_base_url),
        unsubscribe_url=unsubscribe_url, company_line=COMPANY_LINE,
    )


def send_year_end_email_sync(
    *, to_email: str, from_name: str, utm_campaign: str, utm_content: str, **email: Any,
) -> bool:
    """One email of the year-end flow. Only its send loop should call this: it
    claims each send so a stage never goes twice."""
    def lines(blocks: list[dict[str, str]]) -> list[str]:
        return [("- " if b["kind"] == "bullet" else "") + (f'{b["lead"]} ' if b.get("lead") else "") + b["text"]
                for b in blocks]

    plain = [f'Hi {email["first_name"]},', "", *lines(email["blocks"]), "",
             f'{email["button"]}: {email["checkout_url"]}', "", *lines(email["after"]), "",
             f'Unsubscribe: {email["unsubscribe_url"]}', COMPANY_LINE]
    return _send_sync(
        to_email=to_email, subject=email["subject"], html_body=year_end_email_html(**email),
        plain_body="\n".join(plain), unsubscribe_url=email["unsubscribe_url"],
        utm_campaign=utm_campaign, utm_content=utm_content, from_name=from_name,
    )


# ── StaleListings post-purchase nurture / upsell email drip ("phase two") ──
# Twelve emails counted from unlocked_at (when payment_status becomes
# "completed") rather than contact_details_submitted_at: immediately, then
# day 7, 14, 21, 25, 29, 35, 39, 43, 49, 53, 56 (schedule + send loop:
# app/services/stale_prospect_post_purchase.py). Shares the exact same
# branded shell/testimonials/stars/watermark as the abandonment drip above
# (_stale_abandonment_shell_html etc. — generic despite the name).
#
# Stages 4-12 pitch the £1,499.99 Premium Strategy report (SL_PACKAGES
# ["premium_strategy"]["amount"] in app/routers/stale_listings.py — keep in
# sync if that price ever changes). There is deliberately no checkout flow
# for that upgrade yet on an already-unlocked prospect, so those CTAs go to
# a pre-filled support mailto rather than a broken "buy" button, per product
# decision — swap in a real checkout URL here once that flow exists.
#
# Same two departures from the raw reference as the abandonment drip: the
# "[Seller Name]... [X weeks]" template-annotation lines in stages 6 & 10
# are dropped (kept only the concrete named example), and stage 10's "sold
# within 5  of implementing it" (missing unit, double space in the source)
# is completed to "sold within 5 weeks of implementing it".

_STALE_PREMIUM_PRICE_HTML = '<strong style="color:#111111;">£1,499.99</strong>'


def _stale_post_purchase_stage_content(stage: int, *, price_html: str, price_text: str) -> dict:
    if stage == 1:
        return {
            "subject": "Your Property Assessment Report Is Ready",
            "heading": "Your Property Assessment Report Is Ready",
            "cta_label": "View My Property Assessment",
            "cta_kind": "report",
            "content_html": (
                _stale_abandonment_paragraph(
                    "Thanks for your payment — your assessment is complete and the full breakdown is "
                    "attached/available in your account: what's likely holding your listing back, and what "
                    "we'd recommend changing first."
                )
                + _stale_abandonment_paragraph("Have a read through and let us know if anything's unclear.")
            ),
        }
    if stage == 2:
        return {
            "subject": "Any Questions So Far?",
            "heading": "Any Questions So Far?",
            "cta_label": "View my assessment",
            "cta_kind": "report",
            "content_html": (
                _stale_abandonment_paragraph(
                    "Just checking in — have you had a chance to go through your recommendations yet?"
                )
                + _stale_abandonment_paragraph(
                    "Happy to clarify anything, whether it's the pricing comparison, the presentation notes, "
                    "or anything else in there."
                )
            ),
        }
    if stage == 3:
        return {
            "subject": "Putting Your Plan Into Action",
            "heading": "Putting Your Plan Into Action",
            "cta_label": "Review my recommendations",
            "cta_kind": "report",
            "content_html": (
                _stale_abandonment_paragraph(
                    "A couple of weeks on from your assessment — have you started making any of the changes "
                    "we recommended?"
                )
                + _stale_abandonment_paragraph(
                    "Even small ones (updated photos, a price adjustment) tend to move the needle faster than "
                    "people expect."
                )
            ),
        }
    if stage == 4:
        return {
            "subject": "When You Need a Deeper Plan",
            "heading": "When You Need a Deeper Plan",
            "cta_label": "Learn about the premium report",
            "cta_kind": "contact",
            "content_html": (
                _stale_abandonment_paragraph(
                    "Your assessment gives you a clear one-time read on what's wrong and what to do about it."
                )
                + _stale_abandonment_paragraph(
                    "For sellers who want more than that — ongoing strategy as the market shifts, not just a "
                    f"single snapshot — we also offer a premium strategy report at {_STALE_PREMIUM_PRICE_HTML}."
                )
                + _stale_abandonment_paragraph(
                    "Not something everyone needs, but worth knowing it's there if your situation's more "
                    "complex than a single fix."
                )
            ),
        }
    if stage == 5:
        return {
            "subject": "Are You Seeing Progress?",
            "heading": "Are You Seeing Progress?",
            "cta_label": "Learn about the premium report",
            "cta_kind": "contact",
            "content_html": (
                _stale_abandonment_paragraph(
                    "Checking in again — any change in viewings or interest since you acted on your assessment?"
                )
                + _stale_abandonment_paragraph(
                    "If things are still slow, that's often a sign there's more going on than a single-point "
                    "fix can address, which is exactly the gap the premium report is built for."
                )
            ),
        }
    if stage == 6:
        return {
            "subject": "When the First Fix Isn't Enough",
            "heading": "When the First Fix Isn't Enough",
            "cta_label": "Learn about the premium report",
            "cta_kind": "contact",
            "content_html": (
                _stale_abandonment_paragraph(
                    "Brenda completed their assessment, made the initial changes, but still weren't getting "
                    "traction."
                )
                + _stale_abandonment_paragraph(
                    "The premium strategy report gave them specific deeper insight (a full repositioning plan "
                    "across pricing, timing, and agent strategy), and they had an offer within 4 weeks. Worth "
                    "considering if your assessment fix alone hasn't been enough."
                )
            ),
        }
    if stage == 7:
        return {
            "subject": "What More Do You Get?",
            "heading": "What More Do You Get?",
            "cta_label": "Compare the premium report",
            "cta_kind": "contact",
            "content_html": (
                _stale_abandonment_paragraph(
                    f"Good question we get a lot. Your {price_html} assessment is a one-time diagnostic — "
                    "what's wrong, and what to fix."
                )
                + _stale_abandonment_paragraph(
                    f"The {_STALE_PREMIUM_PRICE_HTML} premium report goes further: a full strategic plan "
                    "covering pricing, positioning, timing, and ongoing guidance as your listing moves through "
                    "the market, not just a single snapshot in time."
                )
            ),
        }
    if stage == 8:
        return {
            "subject": "Your Market Keeps Moving",
            "heading": "Your Market Keeps Moving",
            "cta_label": "Learn about the premium report",
            "cta_kind": "contact",
            "content_html": (
                _stale_abandonment_paragraph(
                    "It's been a couple of months since your assessment — worth knowing that local market "
                    "conditions shift, and a plan built once can go stale just like a listing can."
                )
                + _stale_abandonment_paragraph(
                    "If you're still not seeing the traction you want, the premium report accounts for that "
                    "ongoing movement rather than a single point-in-time fix."
                )
            ),
        }
    if stage == 9:
        return {
            "subject": "Is It Worth the Upgrade?",
            "heading": "Is It Worth the Upgrade?",
            "cta_label": "Learn about the premium report",
            "cta_kind": "contact",
            "content_html": (
                _stale_abandonment_paragraph(
                    "Fair to ask. The honest answer: if your assessment fix already worked, you don't need it "
                    "— no pressure to upgrade."
                )
                + _stale_abandonment_paragraph(
                    "But if your listing's still sitting after acting on the recommendations, the cost of "
                    f"several more months unsold is usually far higher than {_STALE_PREMIUM_PRICE_HTML}, and "
                    "the report is built specifically to close whatever gap the one-off assessment couldn't."
                )
            ),
        }
    if stage == 10:
        return {
            "subject": "From Stuck to Sold",
            "heading": "From Stuck to Sold",
            "cta_label": "Learn about the premium report",
            "cta_kind": "contact",
            "content_html": (
                _stale_abandonment_paragraph(
                    "Edward had tried the assessment recommendations for 7 weeks with limited movement."
                )
                + _stale_abandonment_paragraph(
                    "The premium report identified more, and their listing sold within 5 weeks of "
                    "implementing it. If your situation sounds familiar, this might be the next step."
                )
            ),
        }
    if stage == 11:
        return {
            "subject": "Ready for the Next Step?",
            "heading": "Ready for the Next Step?",
            "cta_label": "Get my premium report",
            "cta_kind": "contact",
            "content_html": (
                _stale_abandonment_paragraph(
                    "No pressure, but since we haven't heard that your listing's sold yet — if the assessment "
                    "recommendations alone haven't fully solved it, the premium strategy report is built for "
                    "exactly that situation."
                )
                + _stale_abandonment_paragraph(
                    f"{_STALE_PREMIUM_PRICE_HTML}, one-off, and gives you an ongoing plan rather than a single fix."
                )
            ),
        }
    if stage == 12:
        return {
            "subject": "Where Do Things Stand?",
            "heading": "Where Do Things Stand?",
            "cta_label": "Get my premium report",
            "cta_kind": "contact",
            "content_html": (
                _stale_abandonment_paragraph(
                    "It's been three months since your assessment — we'd love to know how things stand."
                )
                + _stale_abandonment_paragraph("If your listing's sold, congratulations, and thanks for using Havlo.")
                + _stale_abandonment_paragraph(
                    "If it's still on the market, the premium strategy report is there whenever you want a "
                    "deeper plan, and we're always happy to talk it through directly."
                )
            ),
        }
    raise ValueError(f"Unknown post-purchase stage: {stage}")


def send_stale_prospect_post_purchase_email_sync(
    *,
    to_email: str,
    first_name: str,
    stage: int,
    asking_price: float | None,
    property_code: str,
    unsubscribe_url: str,
    frontend_base_url: str | None = None,
    audience: str | None = None,
    report_path: str = "/stale-listings/prospect/report",
    price: float | None = None,
) -> bool:
    """Send one stage of the post-purchase nurture / upsell drip. price is
    the lead's own report price (unlock_price_for); today's if not given.

    Called by app/services/stale_prospect_post_purchase.py's send loop —
    never call this directly for a stage a prospect may already have
    received; the loop enforces one-send-per-stage via
    StaleProspectPostPurchaseEmail's unique (prospect_id, stage) constraint.
    """
    from app.services import year_end_offer
    from app.services.stale_prospect_service import prospect_unlock_price

    if price is None:
        price = year_end_offer.today(prospect_unlock_price(asking_price, audience))
    price_text = _stale_abandonment_format_price(price)
    price_html = f'<strong style="color:#111111;">{price_text}</strong>'
    config = _stale_post_purchase_stage_content(stage, price_html=price_html, price_text=price_text)

    brand = _stale_abandonment_brand(frontend_base_url)
    base_url = _frontend_base_url(override=frontend_base_url)
    if config["cta_kind"] == "report":
        # report_path: the analyst-review page for its sellers (analyst_review.funnel_path).
        cta_url = f"{base_url}{report_path}?code={quote(property_code)}"
    else:
        support_email = (get_settings().SUPPORT_EMAIL or "hello@heyhavlo.com").strip()
        mailto_subject = quote(f"Premium Strategy report — property {property_code}")
        mailto_body = quote(
            "Hi Havlo team,\n\nI'd like to find out more about the Premium Strategy report for my property "
            f"(code {property_code}).\n\nThanks,"
        )
        cta_url = f"mailto:{support_email}?subject={mailto_subject}&body={mailto_body}"

    body_html = _stale_abandonment_body_html(
        first_name=first_name or "there",
        heading=config["heading"],
        content_html=config["content_html"],
        cta_url=cta_url,
        cta_label=config["cta_label"],
    )
    html_body = _stale_abandonment_shell_html(
        title=config["subject"],
        preheader=config["heading"],
        body_html=body_html,
        brand=brand,
        unsubscribe_url=unsubscribe_url,
    )
    plain_body = (
        f"Hi {first_name or 'there'},\n\n"
        f"{config['heading']}\n\n"
        f"{config['cta_label']}: {cta_url}\n\n"
        f"Unsubscribe from these reminders: {unsubscribe_url}\n\n"
        "Copyright ©Havlo. All rights reserved."
    )
    return _send_sync(
        to_email=to_email,
        subject=config["subject"],
        html_body=html_body,
        plain_body=plain_body,
        unsubscribe_url=unsubscribe_url,
        utm_campaign="post_purchase",
        utm_content=f"stage_{stage}",
    )


def send_analyst_report_ready_email_sync(
    *,
    to_email: str,
    first_name: str,
    property_address: str,
    report_url: str,
    unsubscribe_url: str,
    audience: str | None = None,
    frontend_base_url: str | None = None,
) -> bool:
    """"Your report is ready", for an analyst-review funnel (/review/...) customer whose
    analyst-reviewed report has just been released (app/services/
    analyst_review.py). Transactional: it delivers what they paid for, so
    it goes out whatever their marketing-email preference."""
    address = (property_address or "your property").strip().rstrip(".")
    address_html = f'<strong style="color:#111111;">{_html_lib.escape(address)}</strong>'
    if audience == "agent":
        subject = "Your analyst-reviewed listing report is ready"
        lead = (
            f"Your Havlo analyst has finished reviewing {address_html}. The full report is ready: what may be "
            "holding the listing back, how it compares with the competition, and the changes worth taking to "
            "your vendor."
        )
    else:
        subject = "Your analyst-reviewed property report is ready"
        lead = (
            f"Your Havlo analyst has finished reviewing {address_html}. Your full report is ready: what may be "
            "holding your sale back, how your listing compares with the competition, and a 30-day action plan "
            "you can share with your estate agent."
        )
    content_html = (
        _stale_abandonment_paragraph(lead)
        + _stale_abandonment_paragraph(
            "Open it with the button below. The link is personal to you, so keep this email to come back to it."
        )
        + _stale_abandonment_paragraph("If anything in it is unclear, just reply to this email.")
    )
    heading = "Your report is ready"
    cta_label = "View my report"
    brand = _stale_abandonment_brand(frontend_base_url)
    body_html = _stale_abandonment_body_html(
        first_name=first_name or "there",
        heading=heading,
        content_html=content_html,
        cta_url=report_url,
        cta_label=cta_label,
    )
    html_body = _stale_abandonment_shell_html(
        title=subject,
        preheader=f"Your analyst has finished reviewing {address}.",
        body_html=body_html,
        brand=brand,
        unsubscribe_url=unsubscribe_url,
    )
    plain_body = (
        f"Hi {first_name or 'there'},\n\n"
        f"Your Havlo analyst has finished reviewing {address}. Your full report is ready.\n\n"
        f"{cta_label}: {report_url}\n\n"
        "If anything in it is unclear, just reply to this email.\n\n"
        "Copyright ©Havlo. All rights reserved."
    )
    return _send_sync(to_email=to_email, subject=subject, html_body=html_body, plain_body=plain_body,
                      utm_campaign="analyst_report_ready")


# Sync helpers exposed for FastAPI BackgroundTasks (which prefer sync callables).
__all__ = [
    "send_welcome_email",
    "send_welcome_email_sync",
    "send_inbox_notification",
    "send_inbox_notification_sync",
    "send_stale_prospect_abandonment_email_sync",
    "send_stale_prospect_post_purchase_email_sync",
    "send_analyst_report_ready_email_sync",
    "send_product_access_magic_link",
    "send_product_access_magic_link_sync",
    "send_stale_prospect_letter_sync",
    "send_password_reset_otp",
    "send_password_reset_otp_sync",
    "send_test_email",
    "diagnostics",
    "is_configured",
]


# ── Agent campaign follow-ups (one sequence per estate agency) ─────────────
# Schedule and send loop: app/services/agent_followups.py. Same branded shell
# as the owner drips above, but without the homeowner testimonials, and every
# CTA opens the agency's /check/agent portfolio rather than one property.

def _stale_agent_followup_content(stage: int, *, brand: str, count: int, price_text: str, agent_code: str) -> dict:
    listings = f"{count} stale listing{'s' if count != 1 else ''}"
    p = _stale_abandonment_paragraph
    brand_html = _html_lib.escape(brand)
    if stage == 1:
        return {
            "subject": f"The assessments for {brand}'s {listings}",
            "heading": "Your listings' assessments are ready",
            "cta_label": "View your listings",
            "content_html": p(
                f"Thanks for taking a look. We've prepared an independent assessment for each of {brand_html}'s "
                f"<strong style=\"color:#111111;\">{listings}</strong>: how its price sits against recent recorded "
                "sales nearby, what may be putting buyers off, and a practical plan to get it moving."
            ),
        }
    if stage == 2:
        return {
            "subject": "What's holding your listings back?",
            "heading": "What's holding your listings back?",
            "cta_label": "See the findings",
            "content_html": p("Each assessment looks at the three things that most often keep a home on the market:")
            + _stale_abandonment_list_card_html([
                ("01", "Price against the evidence", "How the asking price compares with what similar homes nearby actually sold for."),
                ("02", "Presentation", "Photos, description and floorplan, as buyers scrolling Rightmove see them."),
                ("03", "Competition", "The other homes buyers are weighing it against right now."),
            ]),
        }
    if stage == 3:
        return {
            "subject": "Evidence for your next vendor conversation",
            "heading": "Evidence for your next vendor conversation",
            "cta_label": "Open the assessments",
            "content_html": p(
                "When a home has been on the market a while, vendors start asking what could be done differently. "
                "Each assessment gives you independent, data-backed findings to support the price and presentation "
                "changes you recommend &mdash; it's built to work alongside you, not replace you."
            ),
        }
    if stage == 4:
        return {
            "subject": f"{listings[0].upper() + listings[1:]}, one place",
            "heading": f"All {listings}, in one place",
            "cta_label": "View your portfolio",
            "content_html": p(
                f"Every stale listing we found for {brand_html} is waiting in your portfolio. Unlock the full report "
                f"for any property for <strong style=\"color:#111111;\">{_html_lib.escape(price_text)}</strong> and "
                "share it with the vendor."
            ),
        }
    if stage == 5:
        return {
            "subject": "Still on the market?",
            "heading": "Still on the market?",
            "cta_label": "Check your listings",
            "content_html": p(
                "The longer a home sits, the harder it can be to win back buyer attention. If any of your listings are "
                "still with you, their assessments are ready whenever you are."
            ),
        }
    if stage == 6:
        return {
            "subject": "Your listings' assessments",
            "heading": "One last reminder",
            "cta_label": "View your listings",
            "content_html": p(
                "This is our last reminder about your stale-listing assessments. Your agency code "
                f"<strong style=\"color:#111111;\">{_html_lib.escape(agent_code)}</strong> keeps working at "
                "heyhavlo.com/check/agent whenever you'd like to come back."
            ),
        }
    raise ValueError(f"Unknown agent follow-up stage: {stage}")


def send_stale_agent_followup_email_sync(
    *,
    to_email: str,
    first_name: str,
    stage: int,
    brand: str,
    listing_count: int,
    agent_code: str,
    portfolio_url: str,
    unsubscribe_url: str,
    frontend_base_url: str | None = None,
    price: float | None = None,
) -> bool:
    """One stage of the agency follow-up sequence. Only the send loop in
    app/services/agent_followups.py should call this: it records each
    (agency, stage) so nothing is sent twice. price is the agency's own
    per-property price (unlock_price_for); today's if not given."""
    from app.services import year_end_offer
    from app.services.stale_prospect_service import UNLOCK_PRICE

    price_text = _stale_abandonment_format_price(year_end_offer.today(UNLOCK_PRICE) if price is None else price)
    config = _stale_agent_followup_content(
        stage, brand=brand, count=listing_count, price_text=price_text, agent_code=agent_code
    )
    brand_theme = _stale_abandonment_brand(frontend_base_url)
    body_html = f"""
        <tr>
          <td class="hv-pad-x" style="padding:30px 44px 0 44px;">
            <p style="margin:0 0 10px 0;font-family:Arial,Helvetica,sans-serif;font-size:13px;color:#556274;">
              Hi {_html_lib.escape(first_name or 'there')},
            </p>
            <h1 style="margin:0 0 12px 0;font-family:Arial,Helvetica,sans-serif;font-size:24px;line-height:30px;font-weight:800;letter-spacing:-.02em;color:#111111;">
              {_html_lib.escape(config['heading'])}
            </h1>
            {config['content_html']}
          </td>
        </tr>
        <tr>
          <td class="hv-pad-x" align="center" style="padding:6px 44px 30px 44px;">
            {_email_button_html(portfolio_url, f"{config['cta_label']} ›", accent="#000000", text_color="#FFFFFF")}
          </td>
        </tr>
    """
    html_body = _stale_abandonment_shell_html(
        title=config["subject"],
        preheader=config["heading"],
        body_html=body_html,
        brand=brand_theme,
        unsubscribe_url=unsubscribe_url,
    )
    plain_body = (
        f"Hi {first_name or 'there'},\n\n"
        f"{config['heading']}\n\n"
        f"{config['cta_label']}: {portfolio_url}\n\n"
        f"Unsubscribe from these reminders: {unsubscribe_url}\n\n"
        "Copyright ©Havlo. All rights reserved."
    )
    return _send_sync(
        to_email=to_email, subject=config["subject"], html_body=html_body, plain_body=plain_body,
        unsubscribe_url=unsubscribe_url, utm_campaign="agent_followup", utm_content=f"stage_{stage}",
    )


def send_property_code_capacity_alert_sync(*, to_email: str, used: int, total: int, per_day: float) -> bool:
    """Internal alert from property_code_capacity: most of the 4-digit
    owner property codes are in use."""
    free = max(total - used, 0)
    percent = round(100 * used / total) if total else 100
    days_left = int(free / per_day) if per_day > 0 else None
    runway = (
        f"At the last 30 days' rate (about {per_day:.0f} new letters a day), the rest will run out in about {days_left} days."
        if days_left is not None else "No new codes have been used in the last 30 days."
    )
    fields = {
        "Codes in use": f"{used:,} of {total:,} ({percent}%)",
        "Codes free": f"{free:,}",
        "Used per day (30-day average)": f"{per_day:.1f}",
        "Estimated days left": str(days_left) if days_left is not None else "—",
    }
    summary = (
        f"{percent}% of the 4-digit property codes are now in use. {runway} "
        "New letters are still being issued; once codes run low, the time to find a free one grows "
        "and eventually letters can't be created. Archiving old prospects frees their codes, or the "
        "codes can move to 5 digits."
    )
    body_html = f"""
    <tr>
      <td class="havlo-pad-x" style="padding:24px 48px 0 48px;font-family:Arial,Helvetica,sans-serif;">
        <p style="margin:0 0 10px 0;font-size:12px;line-height:16px;font-weight:800;letter-spacing:0.6px;color:#8C133B;text-transform:uppercase;">Internal alert</p>
        <h1 class="havlo-heading" style="margin:0 0 10px 0;color:#111111;">Property codes are {percent}% used</h1>
        <p class="havlo-body-copy" style="margin:0 0 18px 0;">{_html_lib.escape(summary)}</p>
      </td>
    </tr>
    <tr>
      <td class="havlo-pad-x" style="padding:0 48px 34px 48px;">{_email_value_table_html(fields)}</td>
    </tr>
    """
    html_body = _email_shell_html(
        title=f"Property codes are {percent}% used",
        preheader=f"{used:,} of {total:,} property codes in use.",
        body_html=body_html,
        brand=_email_brand(),
        show_hero=False,
    )
    plain_body = f"Property codes are {percent}% used\n\n{summary}\n\n" + "\n".join(f"{k}: {v}" for k, v in fields.items())
    return _send_sync(
        to_email=to_email,
        subject=f"[Havlo] Property codes are {percent}% used",
        html_body=html_body,
        plain_body=plain_body,
    )
