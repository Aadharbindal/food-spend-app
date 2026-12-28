"""What the app relies on the sign-in service for (accounts design, section 3). The service is not
our code: these tests notice when an update, or supabase/config.jsonc, changes it."""

import secrets
import uuid
from collections.abc import Iterator

import httpx
import pytest
from tests.db_harness import HTTP_TIMEOUT_SECONDS, AuthAdmin, Stack, new_test_email

pytestmark = pytest.mark.db


class Service:
    """The service as the app talks to it, plus the codes it would send by email."""

    def __init__(self, stack: Stack) -> None:
        url = f"{stack.api_url}/auth/v1"
        key = stack.service_role_key
        self._public = httpx.Client(
            base_url=url,
            headers={"apikey": stack.publishable_key},
            timeout=HTTP_TIMEOUT_SECONDS,
        )
        self._admin = httpx.Client(
            base_url=url,
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
            timeout=HTTP_TIMEOUT_SECONDS,
        )

    def create(self, email: str, password: str, *, proven: bool) -> uuid.UUID:
        body = {"email": email, "password": password, "email_confirm": proven}
        answer = self._admin.post("/admin/users", json=body).raise_for_status()
        return uuid.UUID(answer.json()["id"])

    def log_in(self, email: str, password: str) -> httpx.Response:
        body = {"email": email, "password": password}
        return self._public.post("/token", params={"grant_type": "password"}, json=body)

    def log_in_by_code(self, email: str) -> str:
        """Signs in with the code of an email that is not sent; the access token."""
        link = self._admin.post("/admin/generate_link", json={"type": "magiclink", "email": email})
        code = link.raise_for_status().json()["email_otp"]
        body = {"type": "email", "email": email, "token": code}
        verified = self._public.post("/verify", json=body).raise_for_status()
        token: str = verified.json()["access_token"]
        return token

    def change_password(self, token: str, password: str) -> httpx.Response:
        return self._public.put(
            "/user", json={"password": password}, headers={"Authorization": f"Bearer {token}"}
        )

    def is_signed_in(self, token: str) -> bool:
        answer = self._public.get("/user", headers={"Authorization": f"Bearer {token}"})
        return answer.is_success

    def close(self) -> None:
        self._public.close()
        self._admin.close()


@pytest.fixture
def service(stack: Stack) -> Iterator[Service]:
    service = Service(stack)
    yield service
    service.close()


def new_password() -> str:
    return secrets.token_urlsafe(16)


def test_a_new_password_ends_every_other_session(service: Service, auth_admin: AuthAdmin) -> None:
    email, old, new = new_test_email(), new_password(), new_password()
    user = service.create(email, old, proven=True)
    try:
        other = service.log_in(email, old).raise_for_status().json()["access_token"]
        mine = service.log_in_by_code(email)
        assert service.is_signed_in(other)

        service.change_password(mine, new).raise_for_status()

        assert service.is_signed_in(mine)
        assert not service.is_signed_in(other)
        assert service.log_in(email, old).json()["error_code"] == "invalid_credentials"
        service.log_in(email, new).raise_for_status()
    finally:
        auth_admin.delete_user(user)


def test_a_session_opened_by_a_password_cannot_change_it_without_it(
    service: Service, auth_admin: AuthAdmin
) -> None:
    """Whoever takes a token off a phone cannot lock its owner out."""
    email, password = new_test_email(), new_password()
    user = service.create(email, password, proven=True)
    try:
        token = service.log_in(email, password).raise_for_status().json()["access_token"]
        refused = service.change_password(token, new_password())
        assert refused.json()["error_code"] == "current_password_required"
    finally:
        auth_admin.delete_user(user)


def test_a_password_from_before_the_address_was_proven_is_dropped(
    service: Service, auth_admin: AuthAdmin
) -> None:
    """Somebody registers another person's address with a password of their own, and waits."""
    email, theirs = new_test_email(), new_password()
    user = service.create(email, theirs, proven=False)
    try:
        assert service.log_in(email, theirs).json()["error_code"] == "email_not_confirmed"
        service.log_in_by_code(email)
        assert service.log_in(email, theirs).json()["error_code"] == "invalid_credentials"
    finally:
        auth_admin.delete_user(user)


def test_a_short_password_is_refused(service: Service, auth_admin: AuthAdmin) -> None:
    email = new_test_email()
    user = service.create(email, new_password(), proven=True)
    try:
        refused = service.change_password(service.log_in_by_code(email), "7-chars")
        assert refused.json()["error_code"] == "weak_password"
    finally:
        auth_admin.delete_user(user)
