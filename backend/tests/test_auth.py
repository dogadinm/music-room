import re

from app.services import mailer
from tests.conftest import create_user, login

API = "/api/v1"


def _token_from_last_mail() -> str:
    match = re.search(r"token=([\w-]+)", mailer.outbox[-1].text)
    assert match
    return match.group(1)


async def test_register_requires_email_validation(client):
    body = {"email": "bob@example.com", "password": "Password1", "display_name": "Bob"}
    response = await client.post(f"{API}/auth/register", json=body)
    assert response.status_code == 201
    assert mailer.outbox[-1].to == "bob@example.com"

    response = await client.post(f"{API}/auth/login", json=body)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "email_not_verified"

    token = _token_from_last_mail()
    page = await client.get(f"{API}/auth/verify-email", params={"token": token})
    assert page.status_code == 200 and "confirmed" in page.text

    tokens = await login(client, "bob@example.com")
    assert tokens["user"]["email_verified"] is True
    # Single use
    again = await client.post(f"{API}/auth/verify-email", json={"token": token})
    assert again.status_code == 400


async def test_register_duplicate_and_weak_password(client):
    await create_user()
    dup = await client.post(
        f"{API}/auth/register",
        json={"email": "ALICE@example.com", "password": "Password1", "display_name": "A"},
    )
    assert dup.status_code in (409, 422)
    weak = await client.post(
        f"{API}/auth/register",
        json={"email": "x@example.com", "password": "onlyletters", "display_name": "Xx"},
    )
    assert weak.status_code == 422


async def test_login_wrong_password_and_lockout(client):
    await create_user()
    for _ in range(5):
        r = await client.post(
            f"{API}/auth/login", json={"email": "alice@example.com", "password": "Wrong1234"}
        )
        assert r.status_code == 401
    r = await client.post(
        f"{API}/auth/login", json={"email": "alice@example.com", "password": "Password1"}
    )
    assert r.status_code == 423


async def test_login_rate_limited_per_ip(client):
    for _ in range(10):
        await client.post(f"{API}/auth/login", json={"email": "n@example.com", "password": "x"})
    r = await client.post(f"{API}/auth/login", json={"email": "n@example.com", "password": "x"})
    assert r.status_code == 429


async def test_me_and_refresh_rotation_with_reuse_detection(client):
    await create_user()
    tokens = await login(client)
    me = await client.get(
        f"{API}/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}
    )
    assert me.status_code == 200 and me.json()["email"] == "alice@example.com"

    first = tokens["refresh_token"]
    rotated = await client.post(f"{API}/auth/refresh", json={"refresh_token": first})
    assert rotated.status_code == 200
    second = rotated.json()["refresh_token"]

    # The old token comes back (stolen copy): the whole family is revoked.
    reused = await client.post(f"{API}/auth/refresh", json={"refresh_token": first})
    assert reused.status_code == 401
    assert reused.json()["detail"]["code"] == "refresh_token_reused"
    dead = await client.post(f"{API}/auth/refresh", json={"refresh_token": second})
    assert dead.status_code == 401


async def test_unauthenticated_and_forged_tokens(client):
    assert (await client.get(f"{API}/me")).status_code == 401
    forged = await client.get(f"{API}/me", headers={"Authorization": "Bearer abc.def.ghi"})
    assert forged.status_code == 401


async def test_forgot_and_reset_password_logs_out_everywhere(client):
    await create_user()
    tokens = await login(client)
    r = await client.post(f"{API}/auth/forgot-password", json={"email": "alice@example.com"})
    assert r.status_code == 202
    unknown = await client.post(f"{API}/auth/forgot-password", json={"email": "who@example.com"})
    assert unknown.status_code == 202 and len(mailer.outbox) == 1

    token = _token_from_last_mail()
    r = await client.post(
        f"{API}/auth/reset-password", json={"token": token, "new_password": "NewPassword2"}
    )
    assert r.status_code == 200
    old_session = await client.get(
        f"{API}/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}
    )
    assert old_session.status_code == 401
    await login(client, password="NewPassword2")


async def test_reset_password_html_form(client):
    await create_user()
    await client.post(f"{API}/auth/forgot-password", json={"email": "alice@example.com"})
    token = _token_from_last_mail()
    form = await client.get(f"{API}/auth/reset-password", params={"token": token})
    assert form.status_code == 200 and "<form" in form.text
    done = await client.post(
        f"{API}/auth/reset-password/form", data={"token": token, "new_password": "Another123"}
    )
    assert done.status_code == 200
    await login(client, password="Another123")


async def test_social_signup_login_and_conflict(client):
    r = await client.post(
        f"{API}/auth/social/google", json={"token": "valid:g-1|carol@example.com|Carol"}
    )
    assert r.status_code == 200
    assert r.json()["user"]["linked_providers"] == ["google"]
    again = await client.post(
        f"{API}/auth/social/google", json={"token": "valid:g-1|carol@example.com|Carol"}
    )
    assert again.json()["user"]["id"] == r.json()["user"]["id"]

    await create_user()
    clash = await client.post(
        f"{API}/auth/social/facebook", json={"token": "valid:fb-9|alice@example.com|Alice"}
    )
    assert clash.status_code == 409
    bad = await client.post(f"{API}/auth/social/google", json={"token": "forged-token-xx"})
    assert bad.status_code == 401


async def test_link_and_unlink_social_account(client):
    await create_user()
    tokens = await login(client)
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    r = await client.post(
        f"{API}/me/social/facebook",
        json={"token": "valid:fb-1|alice@example.com|Alice"},
        headers=headers,
    )
    assert r.status_code == 200 and r.json()["linked_providers"] == ["facebook"]

    # Now the Facebook login lands on the same account.
    fb = await client.post(
        f"{API}/auth/social/facebook", json={"token": "valid:fb-1|alice@example.com|Alice"}
    )
    assert fb.json()["user"]["id"] == tokens["user"]["id"]

    r = await client.delete(f"{API}/me/social/facebook", headers=headers)
    assert r.status_code == 200 and r.json()["linked_providers"] == []


async def test_cannot_unlink_last_login_method(client):
    r = await client.post(
        f"{API}/auth/social/google", json={"token": "valid:g-2|dan@example.com|Dan"}
    )
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    r = await client.delete(f"{API}/me/social/google", headers=headers)
    assert r.status_code == 409
