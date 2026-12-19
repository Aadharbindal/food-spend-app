"""`AuthAdminClient`: the account email from the local Auth admin API (M2c-1 spec 7.2) and the
user's deletion (spec 7.3 step 5)."""

from __future__ import annotations

import uuid
from collections.abc import Callable

import pytest
from pydantic import AnyHttpUrl, SecretStr
from tests.db_harness import MakeUser, Stack

from app.config import Settings
from app.identity import AuthAdminClient, AuthAdminError, open_auth_admin

pytestmark = pytest.mark.db

WRONG_KEY = "not-the-service-role-key"
UNREACHABLE_URL = "http://127.0.0.1:1"

# Each Auth admin call, by name: every one hides the key, the URL and the user the same way.
CALLS: dict[str, Callable[[AuthAdminClient, uuid.UUID], object]] = {
    "user_email": AuthAdminClient.user_email,
    "delete_user": AuthAdminClient.delete_user,
}


def test_user_email_of_existing_and_missing_user(
    stack_settings: Settings, make_user: MakeUser
) -> None:
    user = make_user()

    with open_auth_admin(stack_settings) as admin:
        assert admin.user_email(user.id) == user.email
        assert admin.user_email(uuid.uuid4()) is None


def test_delete_user_twice_is_ok(stack_settings: Settings, make_user: MakeUser) -> None:
    """A user Auth no longer has (404) counts as deleted: a retried deletion finishes."""
    user = make_user()

    with open_auth_admin(stack_settings) as admin:
        admin.delete_user(user.id)
        assert admin.user_email(user.id) is None
        admin.delete_user(user.id)
        admin.delete_user(uuid.uuid4())


@pytest.mark.parametrize("call", CALLS.values(), ids=CALLS.keys())
@pytest.mark.parametrize(
    ("update", "status_code"),
    [
        # Local Auth answers 403 to a key it does not know.
        ({"supabase_service_role_key": SecretStr(WRONG_KEY)}, 403),
        ({"supabase_url": AnyHttpUrl(UNREACHABLE_URL)}, None),
    ],
    ids=["refused key", "no response"],
)
def test_auth_admin_error_hides_key_and_url(
    stack: Stack,
    stack_settings: Settings,
    make_user: MakeUser,
    update: dict[str, object],
    status_code: int | None,
    call: Callable[[AuthAdminClient, uuid.UUID], object],
) -> None:
    user = make_user()
    settings = stack_settings.model_copy(update=update)

    with open_auth_admin(settings) as admin, pytest.raises(AuthAdminError) as caught:
        call(admin, user.id)

    error = caught.value
    assert error.status_code == status_code
    text = f"{error} {error!r} {admin!r}"
    for secret in (WRONG_KEY, stack.service_role_key, stack.api_url, UNREACHABLE_URL, user.email):
        assert secret not in text
    assert str(user.id) not in text
    # A transport error (whose text may name the URL) is neither chained nor shown as context.
    assert error.__cause__ is None
    assert error.__context__ is None or error.__suppress_context__
