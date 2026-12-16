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
