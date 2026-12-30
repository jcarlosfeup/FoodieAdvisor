"""Accounts, sign-in and lists end to end: real PostGIS (app schema + dbt-built mart), fake Google."""

from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from foodie_api.main import create_app
from foodie_api.settings import ApiSettings

from .fake_oidc import FakeOidc

pytestmark = pytest.mark.integration

APP_REQUEST = {"X-Requested-With": "FoodieAdvisor"}
PUBLIC_URL = "http://testserver"


@pytest.fixture(scope="module")
def fake_google():
    return FakeOidc()


@pytest.fixture(scope="module")
def app(mart_database_url, fake_google):
    settings = ApiSettings(
        database_url=mart_database_url, app_public_url=PUBLIC_URL, auth_dev_login=True, _env_file=None
    )
    return create_app(settings, auth_providers={"google": fake_google.provider()})


@pytest.fixture
def client(app):
    """A fresh browser (own cookie jar) per test."""
    with TestClient(app, follow_redirects=False) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def db(mart_database_url):
    engine = create_engine(mart_database_url)
    yield engine
    engine.dispose()


def dev_sign_in(client, name):
    response = client.post("/api/v1/auth/dev/login", json={"display_name": name}, headers=APP_REQUEST)
    assert response.status_code == 200, response.text
    return response.json()


def want_to_go(client):
    lists = client.get("/api/v1/me/lists").json()["items"]
    return next(item for item in lists if item["kind"] == "want_to_go")


# --- Google sign-in -------------------------------------------------------------------------------


def google_sign_in(client, fake_google, return_to="/?city=2735943", **claims):
    start = client.get("/api/v1/auth/google/login", params={"return_to": return_to})
    assert start.status_code == 302
    code, state = fake_google.authorize(start.headers["location"], **claims)
    return client.get("/api/v1/auth/google/callback", params={"code": code, "state": state}), state, code


def test_google_sign_in_creates_the_user_with_a_want_to_go_list(client, fake_google):
    response, _, _ = google_sign_in(
        client, fake_google, sub="g-ana", name="Ana Silva", email="ana@example.com"
    )

    assert response.status_code == 302
    assert response.headers["location"] == "/?city=2735943"
    cookie = response.headers["set-cookie"]
    assert "foodie_session=" in cookie and "HttpOnly" in cookie and "samesite=lax" in cookie.lower()

    me = client.get("/api/v1/me").json()
    assert (me["display_name"], me["email"], me["providers"]) == ("Ana Silva", "ana@example.com", ["google"])
    assert [(item["kind"], item["name"]) for item in client.get("/api/v1/me/lists").json()["items"]] == [
        ("want_to_go", "Want to go")
    ]


def test_signing_in_again_finds_the_same_user(app, fake_google):
    with TestClient(app, follow_redirects=False) as first, TestClient(app, follow_redirects=False) as second:
        google_sign_in(first, fake_google, sub="g-bruno", name="Bruno")
        google_sign_in(second, fake_google, sub="g-bruno", name="Bruno")
        assert first.get("/api/v1/me").json()["user_id"] == second.get("/api/v1/me").json()["user_id"]
        assert len(second.get("/api/v1/me/lists").json()["items"]) == 1


def test_login_redirect_carries_state_nonce_and_pkce(client):
    location = client.get("/api/v1/auth/google/login").headers["location"]
    query = parse_qs(urlparse(location).query)
    assert query["redirect_uri"] == [f"{PUBLIC_URL}/api/v1/auth/google/callback"]
    assert {"state", "nonce", "code_challenge"} <= query.keys()


def test_a_callback_cannot_be_replayed(client, fake_google):
    first, state, _ = google_sign_in(client, fake_google, sub="g-carla")
    assert first.headers["location"] == "/?city=2735943"
    code, _ = fake_google.authorize(
        client.get("/api/v1/auth/google/login").headers["location"], sub="g-carla"
    )
    replay = client.get("/api/v1/auth/google/callback", params={"code": code, "state": state})
    assert replay.headers["location"] == "/?signin=failed"


@pytest.mark.parametrize(
    "params",
    [{"state": "forged", "code": "x"}, {"error": "access_denied"}, {}],
    ids=["unknown-state", "cancelled", "empty"],
)
def test_failed_callbacks_redirect_to_an_explanation_without_a_session(client, params):
    response = client.get("/api/v1/auth/google/callback", params=params)
    assert response.headers["location"] == "/?signin=failed"
    assert "set-cookie" not in response.headers
    assert client.get("/api/v1/me").status_code == 401


def test_return_to_outside_the_site_is_ignored(client, fake_google):
    response, _, _ = google_sign_in(client, fake_google, return_to="https://evil.example/", sub="g-dora")
    assert response.headers["location"] == "/"


def test_unconfigured_provider_is_not_found(client):
    assert client.get("/api/v1/auth/facebook/login").status_code == 404


def test_providers_tell_the_app_which_buttons_to_show(client):
    assert client.get("/api/v1/auth/providers").json() == {"google": True, "dev": True}


# --- sessions and CSRF --------------------------------------------------------------------------


def test_me_requires_a_session_and_is_never_cached(client):
    response = client.get("/api/v1/me")
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"


def test_changes_need_the_app_header(client):
    assert client.post("/api/v1/auth/dev/login", json={"display_name": "Eva"}).status_code == 403
    dev_sign_in(client, "Eva")
    assert client.post("/api/v1/me/lists", json={"name": "Trip"}).status_code == 403
    assert client.delete("/api/v1/me").status_code == 403


def test_logout_ends_the_session(client):
    dev_sign_in(client, "Filipa")
    assert client.post("/api/v1/auth/logout", headers=APP_REQUEST).status_code == 204
    assert client.get("/api/v1/me").status_code == 401


# --- profile ------------------------------------------------------------------------------------


def test_display_name_can_be_changed_and_is_cleaned(client):
    dev_sign_in(client, "Gil")
    response = client.patch("/api/v1/me", json={"display_name": "  Gil   Vicente "}, headers=APP_REQUEST)
    assert response.json()["display_name"] == "Gil Vicente"
    assert client.patch("/api/v1/me", json={"display_name": "   "}, headers=APP_REQUEST).status_code == 422
    assert client.patch("/api/v1/me", json={"display_name": "x" * 61}, headers=APP_REQUEST).status_code == 422


def test_deleting_the_account_removes_everything(client, db):
    me = dev_sign_in(client, "Helena")
    created = client.post("/api/v1/me/lists", json={"name": "Lisbon trip"}, headers=APP_REQUEST).json()
    client.put(f"/api/v1/me/lists/{created['list_id']}/items/n1", headers=APP_REQUEST)

    response = client.delete("/api/v1/me", headers=APP_REQUEST)

    assert response.status_code == 204
    assert (
        'foodie_session=""' in response.headers["set-cookie"] or "Max-Age=0" in response.headers["set-cookie"]
    )
    assert client.get("/api/v1/me").status_code == 401
    with db.connect() as connection:
        for table in ("users", "user_identities", "sessions", "lists"):
            count = connection.execute(
                text(f"SELECT count(*) FROM app.{table} WHERE user_id = :u"), {"u": me["user_id"]}
            ).scalar_one()
            assert count == 0, table
        assert (
            connection.execute(
                text("SELECT count(*) FROM app.list_items WHERE list_id = :l"), {"l": created["list_id"]}
            ).scalar_one()
            == 0
        )


# --- lists --------------------------------------------------------------------------------------


def test_custom_lists_can_be_created_renamed_and_deleted(client):
    dev_sign_in(client, "Ines")
    created = client.post("/api/v1/me/lists", json={"name": "Date night"}, headers=APP_REQUEST)
    assert created.status_code == 201
    list_id = created.json()["list_id"]

    assert (
        client.post("/api/v1/me/lists", json={"name": "date NIGHT"}, headers=APP_REQUEST).status_code == 409
    )
    renamed = client.patch(f"/api/v1/me/lists/{list_id}", json={"name": "Anniversary"}, headers=APP_REQUEST)
    assert renamed.json()["name"] == "Anniversary"
    names = [item["name"] for item in client.get("/api/v1/me/lists").json()["items"]]
    assert names == ["Want to go", "Anniversary"]  # Want to go first, then alphabetical

    assert client.delete(f"/api/v1/me/lists/{list_id}", headers=APP_REQUEST).status_code == 204
    assert client.get(f"/api/v1/me/lists/{list_id}").status_code == 404


def test_want_to_go_cannot_be_renamed_or_deleted(client):
    dev_sign_in(client, "Joana")
    list_id = want_to_go(client)["list_id"]
    assert (
        client.patch(f"/api/v1/me/lists/{list_id}", json={"name": "X"}, headers=APP_REQUEST).status_code
        == 409
    )
    assert client.delete(f"/api/v1/me/lists/{list_id}", headers=APP_REQUEST).status_code == 409


def test_restaurants_can_be_saved_listed_and_removed(client):
    dev_sign_in(client, "Kiko")
    list_id = want_to_go(client)["list_id"]

    assert client.put(f"/api/v1/me/lists/{list_id}/items/n1", headers=APP_REQUEST).status_code == 204
    assert (
        client.put(f"/api/v1/me/lists/{list_id}/items/n1", headers=APP_REQUEST).status_code == 204
    )  # idempotent
    assert client.put(f"/api/v1/me/lists/{list_id}/items/w3", headers=APP_REQUEST).status_code == 204

    page = client.get(f"/api/v1/me/lists/{list_id}").json()
    assert page["list"]["item_count"] == 2
    assert [item["restaurant_id"] for item in page["items"]] == ["w3", "n1"]  # newest first
    first = page["items"][1]
    assert first["available"] is True
    assert (first["restaurant"]["name"], first["city_name"]) == ("Tasca A", "Porto")
    assert client.get("/api/v1/me/restaurants/n1/lists").json()["list_ids"] == [list_id]

    assert client.delete(f"/api/v1/me/lists/{list_id}/items/n1", headers=APP_REQUEST).status_code == 204
    assert client.get("/api/v1/me/restaurants/n1/lists").json()["list_ids"] == []


def test_unknown_restaurants_cannot_be_saved(client):
    dev_sign_in(client, "Lara")
    list_id = want_to_go(client)["list_id"]
    assert client.put(f"/api/v1/me/lists/{list_id}/items/n999999", headers=APP_REQUEST).status_code == 404
    assert client.put(f"/api/v1/me/lists/{list_id}/items/bad-id", headers=APP_REQUEST).status_code == 422


def test_saved_restaurants_that_leave_the_data_are_marked_unavailable(client, db):
    dev_sign_in(client, "Manel")
    list_id = want_to_go(client)["list_id"]
    with db.begin() as connection:  # n5 is in raw but not current, so it is not in the mart
        connection.execute(
            text("INSERT INTO app.list_items (list_id, restaurant_id) VALUES (:l, 'n5')"), {"l": list_id}
        )
    [item] = client.get(f"/api/v1/me/lists/{list_id}").json()["items"]
    assert (item["restaurant_id"], item["available"], item["restaurant"]) == ("n5", False, None)


def test_users_cannot_see_or_change_each_others_lists(app):
    with TestClient(app) as owner, TestClient(app) as other:
        dev_sign_in(owner, "Nuno")
        dev_sign_in(other, "Olga")
        list_id = want_to_go(owner)["list_id"]
        owner.put(f"/api/v1/me/lists/{list_id}/items/n1", headers=APP_REQUEST)

        assert other.get(f"/api/v1/me/lists/{list_id}").status_code == 404
        assert other.put(f"/api/v1/me/lists/{list_id}/items/n2", headers=APP_REQUEST).status_code == 404
        assert other.delete(f"/api/v1/me/lists/{list_id}/items/n1", headers=APP_REQUEST).status_code == 404
        assert other.get("/api/v1/me/restaurants/n1/lists").json()["list_ids"] == []
        assert owner.get(f"/api/v1/me/lists/{list_id}").json()["list"]["item_count"] == 1


def test_dev_login_is_off_unless_enabled(mart_database_url):
    settings = ApiSettings(database_url=mart_database_url, _env_file=None)
    with TestClient(create_app(settings, auth_providers={})) as client:
        response = client.post("/api/v1/auth/dev/login", json={"display_name": "Pedro"}, headers=APP_REQUEST)
        assert response.status_code == 404
        assert client.get("/api/v1/auth/providers").json() == {"google": False, "dev": False}
