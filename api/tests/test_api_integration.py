"""End to end: raw rows -> real dbt models -> API, against an isolated PostGIS database."""

import pytest
from fastapi.testclient import TestClient

from foodie_api.main import create_app
from foodie_api.settings import ApiSettings

from .conftest import GAIA, LISBON, PORTO, VIANA

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def client(mart_database_url):
    settings = ApiSettings(database_url=mart_database_url, _env_file=None)
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def ids(body):
    return [item["restaurant_id"] for item in body["items"]]


def test_ready(client):
    assert client.get("/health/ready").json() == {"status": "ready"}


def test_countries_only_list_countries_with_restaurants(client):
    items = client.get("/api/v1/countries").json()["items"]
    assert [(c["country_code"], c["city_count"], c["restaurant_count"]) for c in items] == [("PT", 3, 6)]


def city_labels(client, **params):
    return [c["label"] for c in client.get("/api/v1/cities", params=params).json()["items"]]


@pytest.mark.parametrize("search", ["PORT", "porto"])
def test_city_search_ranks_cities_with_restaurants_first(client, search):
    # Porto Alegre has no restaurants yet but Brazil has a traditional rule, so it is offered.
    # Foz do Douro (neighbourhood) and Portland (no rule for US) are never offered.
    assert city_labels(client, q=search) == ["Porto, Portugal", "Porto Alegre, Brazil"]


def test_city_search_matches_alternate_names(client):
    assert city_labels(client, q="oporto") == ["Porto, Portugal"]


def test_collected_country_offers_municipality_cities_only(client):
    # PT is collected: Viana (main city of its municipality, no restaurants) is offered and marked
    # collected; Vialonga and Paranhos are places but not a municipality's main city.
    items = client.get("/api/v1/cities", params={"q": "via"}).json()["items"]
    assert [(c["label"], c["restaurant_count"], c["collected"]) for c in items] == [
        ("Viana do Castelo, Portugal", 0, True)
    ]
    assert city_labels(client, q="paranhos") == []


def test_uncollected_country_cities_are_marked_not_collected(client):
    [porto_alegre] = client.get("/api/v1/cities", params={"q": "alegre"}).json()["items"]
    assert (porto_alegre["restaurant_count"], porto_alegre["collected"]) == (0, False)


def test_city_list_without_search_ranks_by_restaurants_then_covered_countries(client):
    assert city_labels(client) == [
        "Porto, Portugal",
        "Lisbon, Portugal",  # 1 restaurant, like Gaia, but larger
        "Vila Nova de Gaia, Portugal",
        "Viana do Castelo, Portugal",
        "Porto Alegre, Brazil",
    ]


def test_city_search_escapes_like_wildcards(client):
    assert client.get("/api/v1/cities", params={"q": "%"}).json()["items"] == []


def test_city_detail_includes_restaurant_extent(client):
    city = client.get(f"/api/v1/cities/{PORTO}").json()
    assert (city["restaurant_count"], city["collected"]) == (4, True)
    assert city["restaurant_extent"]["max_latitude"] == pytest.approx(41.16)
    assert city["restaurant_extent"]["min_longitude"] == pytest.approx(-8.72)


def test_city_without_restaurants_has_no_extent(client):
    city = client.get(f"/api/v1/cities/{VIANA}").json()
    assert (city["name"], city["restaurant_count"], city["restaurant_extent"]) == (
        "Viana do Castelo",
        0,
        None,
    )


def test_restaurants_by_city_exclude_unnamed_stale_and_city_box_only_rows(client):
    body = client.get("/api/v1/restaurants", params={"city_id": PORTO}).json()
    # Adega C, Tasca A, Tasca B, Tasca do Mar (offshore, nearest city). Not: unnamed n4, n5 (not
    # seen by the latest PT run), n9 (only seen by an old per-city run), n7 (in Gaia).
    assert ids(body) == ["w3", "n1", "n2", "n8"]
    assert body["next_cursor"] is None


def test_restaurants_are_assigned_by_municipality_not_nearest_centre(client):
    # n7 is closer to Porto's centre, but inside Gaia's municipality.
    assert ids(client.get("/api/v1/restaurants", params={"city_id": GAIA}).json()) == ["n7"]


def test_restaurants_by_bounding_box(client):
    params = {"min_lat": 41.14, "max_lat": 41.15, "min_lon": -8.62, "max_lon": -8.60}
    assert ids(client.get("/api/v1/restaurants", params=params).json()) == ["n1", "n2"]


def test_restaurants_filter_by_cuisine(client):
    params = {"city_id": PORTO, "cuisine": "regional"}
    assert ids(client.get("/api/v1/restaurants", params=params).json()) == ["n2"]


def test_restaurants_paginate_with_keyset_cursor(client):
    first = client.get("/api/v1/restaurants", params={"city_id": PORTO, "limit": 2}).json()
    second = client.get(
        "/api/v1/restaurants", params={"city_id": PORTO, "limit": 2, "cursor": first["next_cursor"]}
    ).json()
    assert ids(first) == ["w3", "n1"]
    assert ids(second) == ["n2", "n8"]
    assert second["next_cursor"] is None


def test_restaurant_detail(client):
    detail = client.get("/api/v1/restaurants/n1").json()
    assert detail["name"] == "Tasca A"
    assert detail["address"] == "Rua A 1, Porto"
    assert detail["website"] == "https://tasca-a.pt"
    assert detail["opening_hours"] == "Mo-Sa 12:00-22:00"
    assert detail["osm_url"] == "https://www.openstreetmap.org/node/1"
    assert detail["city_id"] == PORTO


def test_lisbon_restaurant_is_assigned_to_lisbon(client):
    assert ids(client.get("/api/v1/restaurants", params={"city_id": LISBON}).json()) == ["n6"]
