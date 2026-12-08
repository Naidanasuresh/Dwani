"""Live Appwrite user-JWT -> Dwani API authentication smoke test.

Prompts for a dedicated Appwrite test user's credentials without echoing the
password. The short-lived JWT is kept in memory and is never printed or saved.
"""
from __future__ import annotations

import getpass
import os

import httpx


APPWRITE_ENDPOINT = os.getenv(
    "APPWRITE_ENDPOINT", "https://sgp.cloud.appwrite.io/v1"
).rstrip("/")
APPWRITE_PROJECT_ID = os.getenv("APPWRITE_PROJECT_ID", "dwani")
DWANI_API_URL = os.getenv("DWANI_API_URL", "http://127.0.0.1:8787").rstrip("/")


def require_status(response: httpx.Response, expected: int, label: str) -> None:
    if response.status_code != expected:
        raise RuntimeError(
            f"{label}: expected HTTP {expected}, received HTTP {response.status_code}"
        )
    print(f"PASS  {label} (HTTP {expected})")


def safe_api_error(response: httpx.Response) -> str:
    """Return only the API's sanitized error code/message, never request data."""
    try:
        payload = response.json()
        # Dwani's HTTPException handler emits a flattened {code, message} body.
        # Also accept FastAPI's conventional nested {detail: {...}} shape.
        detail = payload.get("detail", payload)
        if isinstance(detail, dict):
            code = detail.get("code", "UNKNOWN")
            message = detail.get("message", "No diagnostic message")
            return f"{code}: {message}"
    except (ValueError, AttributeError):
        pass
    return "No structured diagnostic detail"


def main() -> int:
    email = input("Dedicated Appwrite test-user email: ").strip()
    password = getpass.getpass("Appwrite test-user password (hidden): ")
    if not email or not password:
        print("FAIL  Email and password are required.")
        return 1

    headers = {"X-Appwrite-Project": APPWRITE_PROJECT_ID}
    token = ""
    try:
        with httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0), follow_redirects=False) as client:
            anonymous = client.get(f"{DWANI_API_URL}/v1/usage/me")
            require_status(anonymous, 401, "Dwani rejects anonymous API request")

            login = client.post(
                f"{APPWRITE_ENDPOINT}/account/sessions/email",
                headers=headers,
                json={"email": email, "password": password},
            )
            require_status(login, 201, "Appwrite test-user sign-in")

            jwt_response = client.post(
                f"{APPWRITE_ENDPOINT}/account/jwts",
                headers=headers,
                json={},
            )
            require_status(jwt_response, 201, "Appwrite short-lived JWT creation")
            token = jwt_response.json().get("jwt", "")
            if not isinstance(token, str) or not token:
                raise RuntimeError("Appwrite JWT response did not contain a token.")

            # Isolate Appwrite token validation from Dwani's database/profile work.
            # Use a fresh client so the email-session cookie from sign-in is
            # not sent alongside X-Appwrite-JWT (Appwrite rejects both together).
            with httpx.Client(
                timeout=httpx.Timeout(15.0, connect=5.0),
                follow_redirects=False,
            ) as jwt_client:
                direct_account = jwt_client.get(
                    f"{APPWRITE_ENDPOINT}/account",
                    headers={
                        "X-Appwrite-Project": APPWRITE_PROJECT_ID,
                        "X-Appwrite-JWT": token,
                    },
                )
            if direct_account.status_code == 200:
                account_id = direct_account.json().get("$id")
                if not isinstance(account_id, str) or not account_id:
                    raise RuntimeError("Appwrite account validation returned no user ID.")
                print("PASS  Appwrite directly validates the generated user JWT (HTTP 200)")
            else:
                # Only status and generic Appwrite error type are shown; no body/token.
                try:
                    provider_error = direct_account.json().get("type", "unknown")
                except ValueError:
                    provider_error = "unknown"
                raise RuntimeError(
                    f"Appwrite direct JWT validation failed: HTTP {direct_account.status_code}, "
                    f"provider error type {provider_error}"
                )

            auth_headers = {"Authorization": f"Bearer {token}"}
            usage = client.get(f"{DWANI_API_URL}/v1/usage/me", headers=auth_headers)
            if usage.status_code != 200:
                raise RuntimeError(
                    f"Dwani authenticated usage request returned HTTP {usage.status_code}; "
                    f"{safe_api_error(usage)}"
                )
            print("PASS  Dwani validates real Appwrite JWT and returns user usage (HTTP 200)")
            usage_payload = usage.json()
            required = {"periodStart", "periodEnd", "requestCount", "audioDurationMs"}
            if not required.issubset(usage_payload):
                raise RuntimeError("Dwani usage response is missing expected contract fields.")
            print("PASS  Authenticated usage response matches the API contract")

            consent = client.get(
                f"{DWANI_API_URL}/v1/privacy/cloud-audio-consent",
                headers=auth_headers,
            )
            if consent.status_code != 200:
                raise RuntimeError(
                    f"Dwani consent request returned HTTP {consent.status_code}; "
                    f"{safe_api_error(consent)}"
                )
            if "accepted" not in consent.json():
                raise RuntimeError("Consent response is missing the accepted field.")
            print("PASS  Authenticated consent endpoint returns the signed-in user's state (HTTP 200)")

            # Granting consent must require an explicit disclosure version.
            missing_version = client.put(
                f"{DWANI_API_URL}/v1/privacy/cloud-audio-consent",
                headers=auth_headers,
                json={"accepted": True},
            )
            require_status(
                missing_version, 400,
                "Dwani rejects consent grants without a disclosure version",
            )

            grant = client.put(
                f"{DWANI_API_URL}/v1/privacy/cloud-audio-consent",
                headers=auth_headers,
                json={"accepted": True, "disclosureVersion": "dwani-cloud-audio-v1"},
            )
            if grant.status_code != 200 or grant.json().get("accepted") is not True:
                raise RuntimeError(
                    f"Dwani consent grant failed: HTTP {grant.status_code}; {safe_api_error(grant)}"
                )
            print("PASS  Authenticated user can grant versioned cloud-audio consent (HTTP 200)")

            granted = client.get(
                f"{DWANI_API_URL}/v1/privacy/cloud-audio-consent",
                headers=auth_headers,
            )
            if granted.status_code != 200 or granted.json().get("accepted") is not True:
                raise RuntimeError("Granted cloud-audio consent was not persisted.")
            if granted.json().get("disclosureVersion") != "dwani-cloud-audio-v1":
                raise RuntimeError("Persisted consent disclosure version does not match.")
            print("PASS  Consent grant and disclosure version persist across requests")

            revoke = client.put(
                f"{DWANI_API_URL}/v1/privacy/cloud-audio-consent",
                headers=auth_headers,
                json={"accepted": False},
            )
            if revoke.status_code != 200 or revoke.json().get("accepted") is not False:
                raise RuntimeError(
                    f"Dwani consent revocation failed: HTTP {revoke.status_code}; {safe_api_error(revoke)}"
                )
            print("PASS  Authenticated user can revoke cloud-audio consent (HTTP 200)")

            revoked = client.get(
                f"{DWANI_API_URL}/v1/privacy/cloud-audio-consent",
                headers=auth_headers,
            )
            if revoked.status_code != 200 or revoked.json().get("accepted") is not False:
                raise RuntimeError("Consent revocation was not persisted.")
            print("PASS  Consent revocation persists across requests")

            invalid = client.get(
                f"{DWANI_API_URL}/v1/usage/me",
                headers={"Authorization": "Bearer deliberately-invalid-test-token"},
            )
            require_status(invalid, 401, "Dwani rejects an invalid Appwrite JWT")

            print("\nAUTH + CONSENT SMOKE TEST PASSED: Appwrite authentication and consent lifecycle are working.")
            print("The JWT and password were not printed or saved.")
            return 0
    except httpx.HTTPError as exc:
        print(f"FAIL  Network error: {type(exc).__name__}")
        return 1
    except RuntimeError as exc:
        print(f"FAIL  {exc}")
        return 1
    finally:
        password = ""
        token = ""


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nInterrupted. No credentials were saved.")
        raise SystemExit(130)
