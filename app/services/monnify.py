import base64
import hashlib
import hmac
import time
from urllib.parse import urlparse

import httpx

from app.config import settings


class ProviderError(Exception):
    """The provider rejected the request."""


class ProviderUnavailable(ProviderError):
    """The provider could not be reached or gave an unreadable answer."""


def _ensure_sandbox() -> None:
    if urlparse(settings.monnify_base_url).hostname != "sandbox.monnify.com":
        raise ProviderError("PaySplit assessment builds are restricted to the Monnify sandbox")


def verify_webhook_signature(raw_body: bytes, supplied_signature: str) -> bool:
    expected = hmac.new(
        settings.monnify_secret_key.encode(), raw_body, hashlib.sha512
    ).hexdigest()
    return hmac.compare_digest(expected.lower(), supplied_signature.lower())


_token = {"value": None, "expires_at": 0.0}


def _get_token() -> str:
    if _token["value"] and time.time() < _token["expires_at"] - 60:
        return _token["value"]
    creds = f"{settings.monnify_api_key}:{settings.monnify_secret_key}"
    basic = base64.b64encode(creds.encode()).decode()
    try:
        resp = httpx.post(
            f"{settings.monnify_base_url}/api/v1/auth/login",
            headers={"Authorization": f"Basic {basic}"},
            timeout=15,
        )
        body = resp.json()["responseBody"]
        _token["value"] = body["accessToken"]
        _token["expires_at"] = time.time() + int(body["expiresIn"])
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise ProviderUnavailable("Could not authenticate with the provider") from exc
    return _token["value"]


def validate_account(account_number: str, bank_code: str) -> str:
    try:
        resp = httpx.get(
            f"{settings.monnify_base_url}/api/v2/disbursements/account/validate",
            params={"accountNumber": account_number, "bankCode": bank_code},
            headers={"Authorization": f"Bearer {_get_token()}"},
            timeout=15,
        )
        data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ProviderUnavailable("Could not reach the provider") from exc
    if resp.status_code != 200 or not data.get("requestSuccessful"):
        raise ProviderError(data.get("responseMessage", "Account could not be verified"))
    return data["responseBody"]["accountName"]


def initiate_transfer(
    *, reference: str, amount_kobo: int, bank_code: str,
    account_number: str, account_name: str, narration: str,
) -> dict:
    _ensure_sandbox()
    amount = f"{amount_kobo // 100}.{amount_kobo % 100:02d}"
    body = {
        "amount": amount,
        "reference": reference,
        "narration": narration[:100],
        "destinationBankCode": bank_code,
        "destinationAccountNumber": account_number,
        "destinationAccountName": account_name,
        "currency": "NGN",
        "sourceAccountNumber": settings.monnify_wallet_account,
    }
    try:
        response = httpx.post(
            f"{settings.monnify_base_url}/api/v2/disbursements/single",
            headers={"Authorization": f"Bearer {_get_token()}"},
            json=body,
            timeout=20,
        )
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ProviderUnavailable("Transfer result is uncertain; reconcile before retrying") from exc
    if response.status_code >= 500:
        raise ProviderUnavailable("Transfer result is uncertain; reconcile before retrying")
    if response.status_code >= 400 or not data.get("requestSuccessful"):
        raise ProviderError(data.get("responseMessage", "Transfer was rejected"))
    result = data.get("responseBody")
    if not isinstance(result, dict) or not result.get("status"):
        raise ProviderUnavailable("Transfer response was incomplete; reconcile before retrying")
    return result


def get_transfer_status(reference: str) -> dict:
    _ensure_sandbox()
    try:
        response = httpx.get(
            f"{settings.monnify_base_url}/api/v2/disbursements/single/summary",
            params={"reference": reference},
            headers={"Authorization": f"Bearer {_get_token()}"},
            timeout=15,
        )
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ProviderUnavailable("Could not reconcile transfer status") from exc
    if response.status_code >= 500:
        raise ProviderUnavailable("Could not reconcile transfer status")
    if response.status_code >= 400 or not data.get("requestSuccessful"):
        raise ProviderError(data.get("responseMessage", "Transfer status is unavailable"))
    result = data.get("responseBody")
    if not isinstance(result, dict) or not result.get("status"):
        raise ProviderUnavailable("Transfer status response was incomplete")
    return result


def authorize_transfer(reference: str, authorization_code: str) -> dict:
    _ensure_sandbox()
    try:
        response = httpx.post(
            f"{settings.monnify_base_url}/api/v2/disbursements/single/validate-otp",
            headers={"Authorization": f"Bearer {_get_token()}"},
            json={"reference": reference, "authorizationCode": authorization_code},
            timeout=15,
        )
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ProviderUnavailable("Authorization result is uncertain") from exc
    if response.status_code >= 500:
        raise ProviderUnavailable("Authorization result is uncertain")
    if response.status_code >= 400 or not data.get("requestSuccessful"):
        raise ProviderError(data.get("responseMessage", "Transfer authorization failed"))
    result = data.get("responseBody")
    if not isinstance(result, dict) or not result.get("status"):
        raise ProviderUnavailable("Authorization response was incomplete")
    return result


def create_reserved_account(
    *, account_reference: str, account_name: str, customer_name: str,
    customer_email: str, id_type: str, id_number: str,
) -> dict:
    _ensure_sandbox()
    if id_type not in {"bvn", "nin"}:
        raise ProviderError("Only BVN or NIN can be linked to a salary account")
    body = {
        "accountReference": account_reference,
        "accountName": account_name[:100],
        "currencyCode": "NGN",
        "contractCode": settings.monnify_contract_code,
        "customerEmail": customer_email,
        "customerName": customer_name[:100],
        id_type: id_number,
        "getAllAvailableBanks": True,
    }
    try:
        response = httpx.post(
            f"{settings.monnify_base_url}/api/v2/bank-transfer/reserved-accounts",
            headers={"Authorization": f"Bearer {_get_token()}"},
            json=body,
            timeout=20,
        )
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ProviderUnavailable("Salary account provisioning outcome is uncertain") from exc
    if response.status_code >= 500:
        raise ProviderUnavailable("Salary account provisioning outcome is uncertain")
    if response.status_code >= 400 or not payload.get("requestSuccessful"):
        raise ProviderError(payload.get("responseMessage", "Salary account provisioning failed"))
    result = payload.get("responseBody")
    if not isinstance(result, dict) or not isinstance(result.get("accounts"), list):
        raise ProviderUnavailable("Monnify returned an incomplete reserved account")
    return result


def get_reserved_account(account_reference: str) -> dict | None:
    _ensure_sandbox()
    try:
        response = httpx.get(
            f"{settings.monnify_base_url}/api/v2/bank-transfer/reserved-accounts/{account_reference}",
            headers={"Authorization": f"Bearer {_get_token()}"},
            timeout=15,
        )
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ProviderUnavailable("Could not retrieve reserved account status") from exc
    if response.status_code == 404:
        return None
    if response.status_code >= 500:
        raise ProviderUnavailable("Could not retrieve reserved account status")
    if response.status_code >= 400 or not payload.get("requestSuccessful"):
        raise ProviderError(payload.get("responseMessage", "Reserved account is unavailable"))
    result = payload.get("responseBody")
    if not isinstance(result, dict):
        raise ProviderUnavailable("Monnify returned an incomplete reserved account")
    return result


def verify_collection_transaction(transaction_reference: str) -> dict:
    _ensure_sandbox()
    try:
        response = httpx.get(
            f"{settings.monnify_base_url}/api/v2/merchant/transactions/query",
            params={"transactionReference": transaction_reference},
            headers={"Authorization": f"Bearer {_get_token()}"},
            timeout=15,
        )
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ProviderUnavailable("Could not confirm incoming payment") from exc
    if response.status_code >= 500:
        raise ProviderUnavailable("Could not confirm incoming payment")
    if response.status_code >= 400 or not payload.get("requestSuccessful"):
        raise ProviderError(payload.get("responseMessage", "Incoming payment is not confirmed"))
    result = payload.get("responseBody")
    if not isinstance(result, dict):
        raise ProviderUnavailable("Monnify returned an incomplete payment status")
    return result
