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
        # Do not print response bodies: they may contain account/session details.
        raise RuntimeError(
            f"{label}: expected HTTP {expected}, received HTTP {response.status_code}"
        )
    print(f"PASS  {label} (HTTP {expected})")


def main() -> int:
    email = input("Dedicated Appwrite test-user email: ").strip()
    password = getpass.getpass("Appwrite test-user password (hidden): ")
    if not email or not password:
        print("FAIL  Email and password are required.")
        return 1

    headers = {"X-Appwrite-Project": APPWRITE_PROJECT_ID}
    try:
        with httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0), follow_redirects=False) as client:
            # Confirm the protected API rejects requests without credentials.
            anonymous = client.get(f"{DWANI_API_URL}/v1/usage/me")
            require_status(anonymous, 401, "Dwani rejects anonymous API request")

            # Sign in through Appwrite Auth. The session cookie stays in this
            # client and is never forwarded to Dwani.
            login = client.post(
                f"{APPWRITE_ENDPOINT}/account/sessions/email",
                headers=headers,
                json={"email": email, "password": password},
            )
            require_status(login, 201, "Appwrite test-user sign-in")

            # The current Appwrite session cookie identifies the session.
            jwt_response = client.post(
                f"{APPWRITE_ENDPOINT}/account/jwts",
                headers=headers,
                json={},
            )
            require_status(jwt_response, 201, "Appwrite short-lived JWT creation")
            token = jwt_response.json().get("jwt")
            if not isinstance(token, str) or not token:
                raise RuntimeError("Appwrite JWT response did not contain a token.")

            auth_headers = {"Authorization": f"Bearer {token}"}
            usage = client.get(f"{DWANI_API_URL}/v1/usage/me", headers=auth_headers)
            require_status(usage, 200, "Dwani validates real Appwrite JWT and returns user usage")
            usage_payload = usage.json()
            required = {"periodStart", "periodEnd", "requestCount", "audioDurationMs"}
            if not required.issubset(usage_payload):
                raise RuntimeError("Dwani usage response is missing expected contract fields.")
            print("PASS  Authenticated usage response matches the API contract")

            consent = client.get(
                f"{DWANI_API_URL}/v1/privacy/cloud-audio-consent",
                headers=auth_headers,
            )
            require_status(consent, 200, "Dwani authorizes consent endpoint for the signed-in user")
            if "accepted" not in consent.json():
                raise RuntimeError("Consent response is missing the accepted field.")
            print("PASS  Authenticated consent response matches the API contract")

            invalid = client.get(
                f"{DWANI_API_URL}/v1/usage/me",
                headers={"Authorization": "Bearer deliberately-invalid-test-token"},
            )
            require_status(invalid, 401, "Dwani rejects an invalid Appwrite JWT")

            print("\nAUTH SMOKE TEST PASSED: real Appwrite user authentication is working.")
            print("The JWT and password were not printed or saved.")
            return 0
    except httpx.HTTPError as exc:
        print(f"FAIL  Network error: {type(exc).__name__}")
        return 1
    except RuntimeError as exc:
        print(f"FAIL  {exc}")
        return 1
    finally:
        # Drop local references; the JWT is never persisted.
        password = ""
        token = ""


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nInterrupted. No credentials were saved.")
        raise SystemExit(130)
