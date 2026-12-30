"""The signed-in user's account and restaurant lists. Every route needs a session; every route that
changes data also needs the X-Requested-With header (see dependencies.require_app_request)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Response

from foodie_api.dependencies import current_user, get_settings, get_user_repository, require_app_request
from foodie_api.routers.auth import end_session
from foodie_api.routers.restaurants import RESTAURANT_ID_PATTERN
from foodie_api.schemas import (
    DisplayNameUpdate,
    ListCreate,
    ListItemPage,
    ListRename,
    Me,
    RestaurantMemberships,
    UserList,
    UserListCollection,
)
from foodie_api.settings import ApiSettings
from foodie_api.users import (
    MAX_ITEMS_PER_LIST,
    MAX_LISTS_PER_USER,
    ItemLimitReached,
    ListLimitReached,
    ListNameTaken,
    ListNotEditable,
    RestaurantNotFound,
    UserRepository,
)

router = APIRouter(prefix="/api/v1/me", tags=["me"])

CurrentUser = Annotated[Me, Depends(current_user)]
Users = Annotated[UserRepository, Depends(get_user_repository)]
ListId = Annotated[UUID, Path(description="List id")]
RestaurantId = Annotated[str, Path(pattern=RESTAURANT_ID_PATTERN, description="OSM short id, e.g. n123")]
APP_REQUEST = [Depends(require_app_request)]

LIST_NOT_FOUND = HTTPException(status_code=404, detail="list not found")
NAME_TAKEN = HTTPException(status_code=409, detail="you already have a list with this name")
NOT_EDITABLE = HTTPException(status_code=409, detail="the Want to go list cannot be renamed or deleted")


@router.get("", response_model=Me, responses={401: {"description": "Not signed in"}})
def get_me(user: CurrentUser) -> Me:
    return user


@router.patch("", response_model=Me, dependencies=APP_REQUEST)
def update_me(body: DisplayNameUpdate, user: CurrentUser, users: Users) -> Me:
    return users.update_display_name(user.user_id, body.display_name)


@router.delete("", status_code=204, dependencies=APP_REQUEST)
def delete_me(
    response: Response,
    user: CurrentUser,
    users: Users,
    settings: Annotated[ApiSettings, Depends(get_settings)],
) -> None:
    """Permanently deletes the account with its lists and sessions."""
    users.delete_user(user.user_id)
    end_session(response, settings)


@router.get("/lists", response_model=UserListCollection)
def get_lists(user: CurrentUser, users: Users) -> UserListCollection:
    return UserListCollection(items=users.lists(user.user_id))


@router.post("/lists", response_model=UserList, status_code=201, dependencies=APP_REQUEST)
def create_list(body: ListCreate, user: CurrentUser, users: Users) -> UserList:
    try:
        return users.create_list(user.user_id, body.name)
    except ListNameTaken as error:
        raise NAME_TAKEN from error
    except ListLimitReached as error:
        raise HTTPException(status_code=409, detail=f"at most {MAX_LISTS_PER_USER} lists") from error


@router.get("/lists/{list_id}", response_model=ListItemPage)
def get_list(list_id: ListId, user: CurrentUser, users: Users) -> ListItemPage:
    user_list = users.get_list(user.user_id, list_id)
    items = users.list_items(user.user_id, list_id)
    if user_list is None or items is None:
        raise LIST_NOT_FOUND
    return ListItemPage(list=user_list, items=items)


@router.patch("/lists/{list_id}", response_model=UserList, dependencies=APP_REQUEST)
def rename_list(list_id: ListId, body: ListRename, user: CurrentUser, users: Users) -> UserList:
    try:
        renamed = users.rename_list(user.user_id, list_id, body.name)
    except ListNameTaken as error:
        raise NAME_TAKEN from error
    except ListNotEditable as error:
        raise NOT_EDITABLE from error
    if renamed is None:
        raise LIST_NOT_FOUND
    return renamed


@router.delete("/lists/{list_id}", status_code=204, dependencies=APP_REQUEST)
def delete_list(list_id: ListId, user: CurrentUser, users: Users) -> None:
    try:
        deleted = users.delete_list(user.user_id, list_id)
    except ListNotEditable as error:
        raise NOT_EDITABLE from error
    if not deleted:
        raise LIST_NOT_FOUND


@router.put("/lists/{list_id}/items/{restaurant_id}", status_code=204, dependencies=APP_REQUEST)
def add_item(list_id: ListId, restaurant_id: RestaurantId, user: CurrentUser, users: Users) -> None:
    """Adds the restaurant to the list (no error if it is already there)."""
    try:
        added = users.add_item(user.user_id, list_id, restaurant_id)
    except RestaurantNotFound as error:
        raise HTTPException(status_code=404, detail=f"restaurant {restaurant_id} not found") from error
    except ItemLimitReached as error:
        raise HTTPException(
            status_code=409, detail=f"at most {MAX_ITEMS_PER_LIST} restaurants per list"
        ) from error
    if not added:
        raise LIST_NOT_FOUND


@router.delete("/lists/{list_id}/items/{restaurant_id}", status_code=204, dependencies=APP_REQUEST)
def remove_item(list_id: ListId, restaurant_id: RestaurantId, user: CurrentUser, users: Users) -> None:
    if not users.remove_item(user.user_id, list_id, restaurant_id):
        raise LIST_NOT_FOUND


@router.get("/restaurants/{restaurant_id}/lists", response_model=RestaurantMemberships)
def restaurant_lists(restaurant_id: RestaurantId, user: CurrentUser, users: Users) -> RestaurantMemberships:
    return RestaurantMemberships(
        restaurant_id=restaurant_id, list_ids=users.lists_containing(user.user_id, restaurant_id)
    )
