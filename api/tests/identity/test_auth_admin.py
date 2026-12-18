"""`AuthAdminClient`: the account email from the local Auth admin API (M2c-1 spec 7.2)."""

from __future__ import annotations

import uuid

import pytest
from pydantic import AnyHttpUrl, SecretStr
from tests.db_harness import MakeUser, Stack

from app.config import Settings
from app.identity import AuthAdminError, open_auth_admin

pytestmark = pytest.mark.db

WRONG_KEY = "not-the-service-role-key"
UNREACHABLE_URL = "http://127.0.0.1:1"


def test_user_email_of_existing_and_missing_user(
    stack_settings: Settings, make_user: MakeUser
) -> None:
    user = make_user()

    with open_auth_admin(stack_settings) as admin:
        assert admin.user_email(user.id) == user.email
        assert admin.user_email(uuid.uuid4()) is None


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
) -> None:
    user = make_user()
    settings = stack_settings.model_copy(update=update)

    with open_auth_admin(settings) as admin, pytest.raises(AuthAdminError) as caught:
        admin.user_email(user.id)

    error = caught.value
    assert error.status_code == status_code
    text = f"{error} {error!r} {admin!r}"
    for secret in (WRONG_KEY, stack.service_role_key, stack.api_url, UNREACHABLE_URL, user.email):
        assert secret not in text
    assert str(user.id) not in text
    # A transport error (whose text may name the URL) is neither chained nor shown as context.
    assert error.__cause__ is None
    assert error.__context__ is None or error.__suppress_context__
