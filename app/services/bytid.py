import httpx
import uuid

from app.config import settings

BASE_URL = "https://api.bytid.com/v1"


class BytidError(Exception):
    pass


class BytidUnavailable(BytidError):
    pass


def _headers() -> dict[str, str]:
    if not settings.bytid_api_key:
        raise BytidUnavailable("BYTID_API_KEY is not configured")
    return {"Authorization": f"Bearer {settings.bytid_api_key}", "Accept": "application/json"}


def create_kyc_request(*, reference: str, customer_name: str, customer_email: str) -> dict:
    try:
        response = httpx.post(
            f"{BASE_URL}/kyc/requests",
            headers=_headers(),
            json={
                "reference": reference,
                "id_types": ["bvn", "nin", "bvn_igree"],
                "customer_name": customer_name,
                "customer_email": customer_email,
            },
            timeout=20,
        )
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise BytidUnavailable("Could not reach Bytid") from exc
    if response.status_code >= 500 or response.status_code == 429:
        raise BytidUnavailable("Bytid is temporarily unavailable")
    if response.status_code >= 400 or not payload.get("success"):
        message = (payload.get("error") or {}).get("message", "Bytid rejected the KYC request")
        raise BytidError(str(message))
    data = payload.get("data")
    if not isinstance(data, dict) or not data.get("id") or not data.get("url"):
        raise BytidUnavailable("Bytid returned an incomplete KYC request")
    if data.get("environment") != "sandbox":
        raise BytidError("PaySplit accepts only Bytid sandbox KYC requests")
    return data


def get_kyc_request(request_id: str) -> dict:
    try:
        response = httpx.get(
            f"{BASE_URL}/kyc/requests/{request_id}", headers=_headers(), timeout=15
        )
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise BytidUnavailable("Could not retrieve Bytid KYC status") from exc
    if response.status_code >= 500 or response.status_code == 429:
        raise BytidUnavailable("Bytid is temporarily unavailable")
    if response.status_code >= 400 or not payload.get("success"):
        message = (payload.get("error") or {}).get("message", "Bytid KYC status is unavailable")
        raise BytidError(str(message))
    data = payload.get("data")
    if not isinstance(data, dict):
        raise BytidUnavailable("Bytid returned an incomplete KYC status")
    if data.get("environment") != "sandbox":
        raise BytidError("PaySplit accepts only Bytid sandbox KYC results")
    return data


def verify_identifier_for_account_provisioning(
    *, id_type: str, id_number: str, first_name: str, last_name: str,
    expected_masked_id: str,
) -> None:
    if id_type not in {"bvn", "nin"}:
        raise BytidError("Only BVN or NIN can be used for account provisioning")
    try:
        response = httpx.post(
            f"{BASE_URL}/identity/{id_type}",
            headers=_headers(),
            json={
                "id_number": id_number,
                "first_name": first_name,
                "last_name": last_name,
                "reference": f"paysplit-provision-{uuid.uuid4().hex}",
            },
            timeout=20,
        )
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise BytidUnavailable("Could not recheck identity for account provisioning") from exc
    if response.status_code >= 500 or response.status_code == 429:
        raise BytidUnavailable("Bytid is temporarily unavailable")
    if response.status_code >= 400 or not payload.get("success"):
        message = (payload.get("error") or {}).get("message", "Bytid could not verify this identifier")
        raise BytidError(str(message))
    data = payload.get("data") or {}
    matches = data.get("field_matches") or {}
    if (
        data.get("environment") != "sandbox"
        or data.get("status") != "verified"
        or not hmac.compare_digest(str(data.get("id_number") or ""), expected_masked_id)
        or matches.get("first_name") is not True
        or matches.get("last_name") is not True
    ):
        raise BytidError("The submitted identifier does not match the verified identity")


def is_approved(data: dict) -> bool:
    verification = data.get("verification") or {}
    face_match = verification.get("face_match") or {}
    liveness = data.get("liveness") or {}
    return (
        data.get("status") == "completed"
        and data.get("outcome") == "verified"
        and verification.get("status") == "verified"
        and face_match.get("status") == "matched"
        and face_match.get("liveness") == "passed"
        and liveness.get("status") == "passed"
    )


def is_terminal(data: dict) -> bool:
    return data.get("status") == "completed"


def sync_user_status(user, data: dict) -> None:
    if is_approved(data):
        user.kyc_status = "verified"
        user.kyc_tier = max(user.kyc_tier, 1)
        user.bytid_verified_id_masked = data.get("id_number")
        id_type = data.get("id_type")
        user.bytid_verified_id_type = "bvn" if id_type == "bvn_igree" else id_type
    elif is_terminal(data):
        user.kyc_status = "rejected"
        user.bytid_verified_id_masked = None
        user.bytid_verified_id_type = None
    else:
        user.kyc_status = "pending"
