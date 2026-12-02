import requests
from flask import current_app


class EmailNotConfigured(Exception):
    pass


class EmailDeliveryError(Exception):
    pass


def send_transactional_email(to_email, to_name, subject, text_content, html_content):
    api_key = current_app.config["BREVO_API_KEY"]
    sender_email = current_app.config["EMAIL_FROM"]
    if not api_key or not sender_email:
        raise EmailNotConfigured

    payload = {
        "sender": {"name": current_app.config["EMAIL_FROM_NAME"], "email": sender_email},
        "to": [{"email": to_email, "name": to_name}],
        "subject": subject,
        "textContent": text_content,
        "htmlContent": html_content,
    }
    try:
        response = requests.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={"api-key": api_key, "accept": "application/json", "content-type": "application/json"},
            json=payload,
            timeout=current_app.config["EMAIL_API_TIMEOUT_SECONDS"],
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        response = exc.response
        if response is not None:
            try:
                body = response.json()
                error_code = body.get("code", "unknown") if isinstance(body, dict) else "unknown"
                message = body.get("message", "No error message returned") if isinstance(body, dict) else "Unexpected error response"
            except ValueError:
                error_code = "unknown"
                message = "Brevo returned a non-JSON error response"
            current_app.logger.warning(
                "Brevo transactional email request rejected (HTTP %s, code=%s): %s",
                response.status_code,
                error_code,
                message,
            )
        else:
            current_app.logger.warning(
                "Brevo transactional email request failed before receiving a response (%s).",
                type(exc).__name__,
            )
        raise EmailDeliveryError from exc
