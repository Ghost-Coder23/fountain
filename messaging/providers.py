"""Provider connectivity checks for the school Communication Centre.

These checks authenticate with the configured provider but never send a message.
Credentials are JSON stored encrypted on the school's ChannelConfiguration.
"""
import json
import re

import requests
from django.conf import settings
from django.core.mail.backends.smtp import EmailBackend


class ProviderConfigurationError(Exception):
    pass


def _credentials(config):
    try:
        data = json.loads(config.get_credentials() or "{}")
    except (TypeError, ValueError):
        raise ProviderConfigurationError("Credentials must be valid JSON.")
    if not isinstance(data, dict):
        raise ProviderConfigurationError("Credentials must be a JSON object.")
    return data


def test_provider_connection(config):
    """Return a safe status message; never return credentials or provider payloads."""
    credentials = _credentials(config)
    provider = (config.provider or "").strip().lower()

    if config.channel == "email":
        if provider not in {"smtp", "email"}:
            raise ProviderConfigurationError("Email provider must be set to SMTP.")
        required = ("host", "username", "password")
        missing = [key for key in required if not credentials.get(key)]
        if missing:
            raise ProviderConfigurationError("SMTP credentials are missing: " + ", ".join(missing))
        try:
            backend = EmailBackend(
                host=str(credentials["host"]),
                port=int(credentials.get("port", 587)),
                username=str(credentials["username"]),
                password=str(credentials["password"]),
                use_tls=bool(credentials.get("use_tls", True)),
                use_ssl=bool(credentials.get("use_ssl", False)),
                timeout=10,
            )
            backend.open()
            backend.close()
        except Exception as exc:
            raise ProviderConfigurationError("SMTP connection failed. Check the host, port, TLS and credentials.") from exc
        return "SMTP authentication and connection succeeded. No email was sent."

    if config.channel == "whatsapp":
        if provider not in {"meta", "meta_whatsapp", "whatsapp_cloud"}:
            raise ProviderConfigurationError("WhatsApp provider must be Meta WhatsApp Cloud API.")
        token = credentials.get("access_token")
        phone_number_id = credentials.get("phone_number_id")
        version = str(credentials.get("api_version", "v23.0"))
        if not token or not phone_number_id:
            raise ProviderConfigurationError("WhatsApp credentials require access_token and phone_number_id.")
        if not re.fullmatch(r"[0-9]{5,30}", str(phone_number_id)):
            raise ProviderConfigurationError("WhatsApp phone_number_id must contain only its numeric Meta ID.")
        if not version.startswith("v") or not version[1:].replace(".", "").isdigit():
            raise ProviderConfigurationError("WhatsApp api_version must look like v23.0.")
        try:
            response = requests.get(
                f"https://graph.facebook.com/{version}/{phone_number_id}",
                params={"fields": "id,display_phone_number,verified_name"},
                headers={"Authorization": f"Bearer {token}"},
                timeout=10,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise ProviderConfigurationError("Meta could not verify this WhatsApp number and token. Check the credentials and permissions.") from exc
        return "Meta verified the WhatsApp Business phone number. No WhatsApp message was sent."

    if config.channel == "sms":
        if provider != "twilio":
            raise ProviderConfigurationError("The first SMS connector supports Twilio only.")
        account_sid = credentials.get("account_sid")
        auth_token = credentials.get("auth_token")
        if not account_sid or not auth_token:
            raise ProviderConfigurationError("Twilio credentials require account_sid and auth_token.")
        if not re.fullmatch(r"AC[0-9a-fA-F]{32}", str(account_sid)):
            raise ProviderConfigurationError("Twilio account_sid must be a valid AC-prefixed account identifier.")
        try:
            response = requests.get(
                f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}.json",
                auth=(account_sid, auth_token),
                timeout=10,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise ProviderConfigurationError("Twilio could not authenticate this account. Check the Account SID and Auth Token.") from exc
        return "Twilio account authentication succeeded. No SMS was sent."

    raise ProviderConfigurationError("Unsupported communication channel.")

def send_provider_message(config, recipient, template):
    """Send one explicitly authorised delivery and return its provider reference.

    This function is intentionally not called by campaign creation or connection
    tests. A caller must first obtain explicit administrator confirmation.
    """
    credentials = _credentials(config)
    provider = (config.provider or "").strip().lower()
    recipient = str(recipient or "").strip()
    if not recipient or len(recipient) > 254 or any(ord(character) < 32 for character in recipient):
        raise ProviderConfigurationError("The recipient address is invalid.")

    if config.channel == "email":
        if recipient.count("@") != 1 or "." not in recipient.rsplit("@", 1)[-1] or any(character.isspace() for character in recipient):
            raise ProviderConfigurationError("Enter a valid email recipient address.")
        if provider not in {"smtp", "email"}:
            raise ProviderConfigurationError("Email provider must be set to SMTP.")
        required = ("host", "username", "password")
        if any(not credentials.get(key) for key in required):
            raise ProviderConfigurationError("SMTP credentials are incomplete.")
        from_email = (config.sender_identity or credentials.get("from_email") or credentials.get("username") or "").strip()
        if not from_email:
            raise ProviderConfigurationError("Set a verified sender email address.")
        if not template.subject:
            raise ProviderConfigurationError("The email template requires a subject.")
        try:
            backend = EmailBackend(
                host=str(credentials["host"]),
                port=int(credentials.get("port", 587)),
                username=str(credentials["username"]),
                password=str(credentials["password"]),
                use_tls=bool(credentials.get("use_tls", True)),
                use_ssl=bool(credentials.get("use_ssl", False)),
                timeout=15,
            )
            from django.core.mail import EmailMessage
            message = EmailMessage(
                subject=template.subject,
                body=template.body,
                from_email=from_email,
                to=[recipient],
                connection=backend,
            )
            sent = message.send(fail_silently=False)
            if sent != 1:
                raise ProviderConfigurationError("The SMTP server did not accept the email.")
            return ""
        except ProviderConfigurationError:
            raise
        except Exception as exc:
            raise ProviderConfigurationError("Email delivery failed. Check the SMTP settings and sender identity.") from exc

    if config.channel == "sms":
        if not re.fullmatch(r"[+][1-9][0-9]{7,14}", recipient):
            raise ProviderConfigurationError("SMS recipients must use E.164 international phone format.")
        if provider != "twilio":
            raise ProviderConfigurationError("The first SMS connector supports Twilio only.")
        account_sid = credentials.get("account_sid")
        auth_token = credentials.get("auth_token")
        from_number = (config.sender_identity or credentials.get("from_number") or "").strip()
        if not account_sid or not auth_token or not from_number:
            raise ProviderConfigurationError("Twilio requires account_sid, auth_token and a sender number in E.164 format.")
        if not re.fullmatch(r"AC[0-9a-fA-F]{32}", str(account_sid)):
            raise ProviderConfigurationError("Twilio account_sid must be a valid AC-prefixed account identifier.")
        if not re.fullmatch(r"[+][1-9][0-9]{7,14}", from_number):
            raise ProviderConfigurationError("The Twilio sender number must be in E.164 format.")
        try:
            response = requests.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json",
                data={"To": recipient, "From": from_number, "Body": template.body},
                auth=(account_sid, auth_token),
                timeout=15,
            )
            response.raise_for_status()
            payload = response.json()
            return str(payload.get("sid", ""))[:180]
        except requests.RequestException as exc:
            raise ProviderConfigurationError("Twilio rejected the SMS request. Check the sender number, recipient and account permissions.") from exc
        except (TypeError, ValueError):
            raise ProviderConfigurationError("Twilio returned an unreadable delivery response.")

    if config.channel == "whatsapp":
        if not re.fullmatch(r"[1-9][0-9]{7,14}", recipient):
            raise ProviderConfigurationError("WhatsApp recipients must use international digits without a plus sign.")
        if provider not in {"meta", "meta_whatsapp", "whatsapp_cloud"}:
            raise ProviderConfigurationError("WhatsApp provider must be Meta WhatsApp Cloud API.")
        token = credentials.get("access_token")
        phone_number_id = credentials.get("phone_number_id")
        template_name = credentials.get("template_name")
        language_code = credentials.get("language_code", "en")
        version = str(credentials.get("api_version", "v23.0"))
        if not token or not phone_number_id or not template_name:
            raise ProviderConfigurationError("WhatsApp requires access_token, phone_number_id and an approved Meta template_name.")
        if not re.fullmatch(r"[0-9]{5,30}", str(phone_number_id)):
            raise ProviderConfigurationError("WhatsApp phone_number_id must contain only its numeric Meta ID.")
        if not re.fullmatch(r"[a-z0-9_]{1,512}", str(template_name)):
            raise ProviderConfigurationError("WhatsApp template_name must match the approved Meta template name.")
        if not re.fullmatch(r"[a-z]{2,3}(?:_[A-Z]{2})?", str(language_code)):
            raise ProviderConfigurationError("WhatsApp language_code is invalid.")
        if not version.startswith("v") or not version[1:].replace(".", "").isdigit():
            raise ProviderConfigurationError("WhatsApp api_version must look like v23.0.")
        template_payload = {"name": template_name, "language": {"code": language_code}}
        if (
            template.name == "Online admissions portal invitation"
            and credentials.get("admissions_portal_body_url_parameter")
        ):
            # The configured, Meta-approved template must contain one body
            # placeholder reserved for the school-specific application URL.
            template_payload["components"] = [{
                "type": "body",
                "parameters": [{"type": "text", "text": template.body}],
            }]
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": recipient,
            "type": "template",
            "template": template_payload,
        }
        try:
            response = requests.post(
                f"https://graph.facebook.com/{version}/{phone_number_id}/messages",
                json=payload,
                headers={"Authorization": f"Bearer {token}"},
                timeout=15,
            )
            response.raise_for_status()
            data = response.json()
            messages = data.get("messages") or []
            return str(messages[0].get("id", ""))[:180] if messages else ""
        except requests.RequestException as exc:
            raise ProviderConfigurationError("Meta rejected the WhatsApp message. Check the approved template, recipient consent and account permissions.") from exc
        except (TypeError, ValueError, IndexError):
            raise ProviderConfigurationError("Meta returned an unreadable WhatsApp delivery response.")

    raise ProviderConfigurationError("Unsupported communication channel.")

