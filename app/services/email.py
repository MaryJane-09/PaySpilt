import httpx

from app.config import settings


class EmailDeliveryError(Exception):
    pass


def send_verification_email(email: str, full_name: str, token: str) -> None:
    if not settings.brevo_sender_email:
        raise EmailDeliveryError("Set BREVO_SENDER_EMAIL to a verified Brevo sender address")
    link = f"{settings.app_base_url.rstrip('/')}/auth/verify-email?token={token}"
    body = {
        "sender": {"name": settings.brevo_sender_name, "email": settings.brevo_sender_email},
        "to": [{"email": email, "name": full_name}],
        "subject": "Verify your PaySplit email",
        "textContent": (
            f"Hello {full_name}, verify your PaySplit email using this link: {link}\n"
            "This link expires in 24 hours. If you did not create this account, ignore this email."
        ),
    }
    try:
        response = httpx.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={"api-key": settings.brevo_api_key, "accept": "application/json"},
            json=body,
            timeout=15,
        )
    except httpx.HTTPError as exc:
        raise EmailDeliveryError("Email provider is unavailable") from exc
    if response.status_code not in (200, 201, 202):
        raise EmailDeliveryError("Email provider did not accept the message")


def send_password_reset_email(email: str, full_name: str, token: str) -> None:
    if not settings.brevo_sender_email:
        raise EmailDeliveryError("Set BREVO_SENDER_EMAIL to a verified Brevo sender address")
    body = {
        "sender": {"name": settings.brevo_sender_name, "email": settings.brevo_sender_email},
        "to": [{"email": email, "name": full_name}],
        "subject": "Reset your PaySplit password",
        "textContent": (
            f"Hello {full_name}, your PaySplit password reset token is: {token}\n"
            "Submit it to POST /auth/password-reset/confirm with your new password. "
            "The token expires in 30 minutes. If you did not request a reset, ignore this email."
        ),
    }
    try:
        response = httpx.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={"api-key": settings.brevo_api_key, "accept": "application/json"},
            json=body,
            timeout=15,
        )
    except httpx.HTTPError as exc:
        raise EmailDeliveryError("Email provider is unavailable") from exc
    if response.status_code not in (200, 201, 202):
        raise EmailDeliveryError("Email provider did not accept the message")
