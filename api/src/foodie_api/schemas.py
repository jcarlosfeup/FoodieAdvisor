"""Response models. Field names are the public API contract."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field

OSM_ATTRIBUTION = (
    "Restaurant data © OpenStreetMap contributors, ODbL (https://www.openstreetmap.org/copyright)"
)
GEONAMES_ATTRIBUTION = "City data © GeoNames, CC BY 4.0 (https://www.geonames.org)"


class Country(BaseModel):
    country_code: str
    country_name: str | None
    city_count: int
    restaurant_count: int


class City(BaseModel):
    city_id: int
    name: str
    label: str
    country_code: str
    country_name: str | None
    latitude: float
    longitude: float
    restaurant_count: int
    # False while the city's country has not been collected yet (then restaurant_count is 0).
    collected: bool


class BoundingBox(BaseModel):
    min_latitude: float
    min_longitude: float
    max_latitude: float
    max_longitude: float


class CityDetail(City):
    population: int | None
    # Box around the city's restaurants; null while the city has none (not collected yet).
    restaurant_extent: BoundingBox | None


class RestaurantSummary(BaseModel):
    restaurant_id: str
    name: str
    city_id: int
    cuisines: list[str]
    address: str | None
    latitude: float
    longitude: float


class RestaurantDetail(RestaurantSummary):
    city_name: str
    country_code: str
    country_name: str | None
    website: str | None
    phone: str | None
    opening_hours: str | None
    osm_url: str
    last_seen_at: datetime
    attribution: str = OSM_ATTRIBUTION


class CountryList(BaseModel):
    items: list[Country]
    attribution: str = GEONAMES_ATTRIBUTION


class CityList(BaseModel):
    items: list[City]
    attribution: str = GEONAMES_ATTRIBUTION


class RestaurantPage(BaseModel):
    items: list[RestaurantSummary]
    next_cursor: str | None
    attribution: str = OSM_ATTRIBUTION


class Health(BaseModel):
    status: str


# --- Accounts and lists -------------------------------------------------------------------------


def _clean_name(value: str) -> str:
    """Trim and reject empty names or control characters (names are shown in the UI)."""
    value = " ".join(value.split())
    if not value:
        raise ValueError("must not be empty")
    if any(ord(char) < 32 for char in value):
        raise ValueError("must not contain control characters")
    return value


Name = Annotated[str, Field(min_length=1, max_length=60), AfterValidator(_clean_name)]


class AuthProviders(BaseModel):
    """Which sign-in buttons the web app should offer."""

    google: bool
    dev: bool


class Me(BaseModel):
    user_id: UUID
    display_name: str
    email: str | None
    providers: list[str]
    created_at: datetime


class DisplayNameUpdate(BaseModel):
    display_name: Name


class UserList(BaseModel):
    list_id: UUID
    kind: Literal["want_to_go", "custom"]
    name: str
    item_count: int
    created_at: datetime


class ListCreate(BaseModel):
    name: Name


class ListRename(BaseModel):
    name: Name


class UserListCollection(BaseModel):
    items: list[UserList]


class ListItem(BaseModel):
    restaurant_id: str
    added_at: datetime
    # False when the restaurant is no longer in the current data (closed, or no longer matches
    # the traditional filter); then `restaurant` is null.
    available: bool
    restaurant: RestaurantSummary | None
    city_name: str | None


class ListItemPage(BaseModel):
    list: UserList
    items: list[ListItem]
    attribution: str = OSM_ATTRIBUTION


class RestaurantMemberships(BaseModel):
    """The current user's lists that contain one restaurant (drives the save buttons)."""

    restaurant_id: str
    list_ids: list[UUID]
