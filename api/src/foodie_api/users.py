"""Accounts, sessions and restaurant lists in the `app` schema (written by the API).

All SQL is parameterized. Related writes share one transaction (engine.begin()). Every list query
is scoped by user_id, so a user can never read or change another user's lists.
"""

from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol
from uuid import UUID

from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import IntegrityError

from foodie_api.auth.oidc import Identity
from foodie_api.schemas import ListItem, Me, RestaurantSummary, UserList

MAX_LISTS_PER_USER = 50
MAX_ITEMS_PER_LIST = 1000
WANT_TO_GO_NAME = "Want to go"


class ListNameTaken(Exception):
    pass


class ListLimitReached(Exception):
    pass


class ItemLimitReached(Exception):
    pass


class ListNotEditable(Exception):
    """The default 'Want to go' list cannot be renamed or deleted."""


class RestaurantNotFound(Exception):
    pass


@dataclass(frozen=True)
class PendingSignIn:
    provider: str
    code_verifier: str
    nonce: str
    return_to: str


class UserRepository(Protocol):
    def save_pending_sign_in(self, state_hash: str, pending: PendingSignIn, ttl: timedelta) -> None: ...
    def take_pending_sign_in(self, state_hash: str) -> PendingSignIn | None: ...
    def sign_in(self, identity: Identity) -> UUID: ...
    def create_session(self, user_id: UUID, token_hash: str, ttl: timedelta) -> None: ...
    def delete_session(self, token_hash: str) -> None: ...
    def user_for_session(self, token_hash: str) -> Me | None: ...
    def update_display_name(self, user_id: UUID, display_name: str) -> Me: ...
    def delete_user(self, user_id: UUID) -> None: ...
    def lists(self, user_id: UUID) -> list[UserList]: ...
    def get_list(self, user_id: UUID, list_id: UUID) -> UserList | None: ...
    def create_list(self, user_id: UUID, name: str) -> UserList: ...
    def rename_list(self, user_id: UUID, list_id: UUID, name: str) -> UserList | None: ...
    def delete_list(self, user_id: UUID, list_id: UUID) -> bool: ...
    def list_items(self, user_id: UUID, list_id: UUID) -> list[ListItem] | None: ...
    def add_item(self, user_id: UUID, list_id: UUID, restaurant_id: str) -> bool: ...
    def remove_item(self, user_id: UUID, list_id: UUID, restaurant_id: str) -> bool: ...
    def lists_containing(self, user_id: UUID, restaurant_id: str) -> list[UUID]: ...


_LIST_COLUMNS = """
    l.list_id, l.kind, l.name, l.created_at,
    (SELECT count(*) FROM app.list_items i WHERE i.list_id = l.list_id) AS item_count
"""


def _default_display_name(identity: Identity) -> str:
    name = " ".join((identity.name or "").split())[:60]
    if name:
        return name
    if identity.email:
        return identity.email.split("@", 1)[0][:60] or "Foodie"
    return "Foodie"


class PostgresUserRepository:
    def __init__(self, engine: Engine):
        self.engine = engine

    # --- sign-in -----------------------------------------------------------------------------

    def save_pending_sign_in(self, state_hash: str, pending: PendingSignIn, ttl: timedelta) -> None:
        with self.engine.begin() as connection:
            # Housekeeping: abandoned sign-ins and expired sessions.
            connection.execute(text("DELETE FROM app.oauth_states WHERE expires_at < now()"))
            connection.execute(text("DELETE FROM app.sessions WHERE expires_at < now()"))
            connection.execute(
                text("""
                    INSERT INTO app.oauth_states
                        (state_hash, provider, code_verifier, nonce, return_to, expires_at)
                    VALUES (:state_hash, :provider, :code_verifier, :nonce, :return_to, now() + :ttl)
                """),
                {
                    "state_hash": state_hash,
                    "provider": pending.provider,
                    "code_verifier": pending.code_verifier,
                    "nonce": pending.nonce,
                    "return_to": pending.return_to,
                    "ttl": ttl,
                },
            )

    def take_pending_sign_in(self, state_hash: str) -> PendingSignIn | None:
        """Single use: the row is deleted whether or not it is still valid."""
        with self.engine.begin() as connection:
            row = connection.execute(
                text("""
                    DELETE FROM app.oauth_states WHERE state_hash = :state_hash
                    RETURNING provider, code_verifier, nonce, return_to, expires_at > now() AS valid
                """),
                {"state_hash": state_hash},
            ).first()
        if row is None or not row.valid:
            return None
        return PendingSignIn(row.provider, row.code_verifier, row.nonce, row.return_to)

    def sign_in(self, identity: Identity) -> UUID:
        """Find the user behind this identity, or create one (with their 'Want to go' list)."""
        with self.engine.begin() as connection:
            user_id = connection.execute(
                text("""
                    UPDATE app.user_identities
                    SET last_login_at = now(), email = coalesce(:email, email)
                    WHERE provider = :provider AND subject = :subject
                    RETURNING user_id
                """),
                {"provider": identity.provider, "subject": identity.subject, "email": identity.email},
            ).scalar_one_or_none()
            if user_id is not None:
                if identity.email:
                    connection.execute(
                        text("UPDATE app.users SET email = :email WHERE user_id = :user_id"),
                        {"email": identity.email, "user_id": user_id},
                    )
                return user_id
            user_id = connection.execute(
                text("INSERT INTO app.users (display_name, email) VALUES (:name, :email) RETURNING user_id"),
                {"name": _default_display_name(identity), "email": identity.email},
            ).scalar_one()
            connection.execute(
                text("""
                    INSERT INTO app.user_identities (provider, subject, user_id, email)
                    VALUES (:provider, :subject, :user_id, :email)
                """),
                {
                    "provider": identity.provider,
                    "subject": identity.subject,
                    "user_id": user_id,
                    "email": identity.email,
                },
            )
            connection.execute(
                text("INSERT INTO app.lists (user_id, kind, name) VALUES (:user_id, 'want_to_go', :name)"),
                {"user_id": user_id, "name": WANT_TO_GO_NAME},
            )
            return user_id

    # --- sessions ----------------------------------------------------------------------------

    def create_session(self, user_id: UUID, token_hash: str, ttl: timedelta) -> None:
        with self.engine.begin() as connection:
            connection.execute(
                text("""
                    INSERT INTO app.sessions (token_hash, user_id, expires_at)
                    VALUES (:token_hash, :user_id, now() + :ttl)
                """),
                {"token_hash": token_hash, "user_id": user_id, "ttl": ttl},
            )

    def delete_session(self, token_hash: str) -> None:
        with self.engine.begin() as connection:
            connection.execute(
                text("DELETE FROM app.sessions WHERE token_hash = :token_hash"), {"token_hash": token_hash}
            )

    def user_for_session(self, token_hash: str) -> Me | None:
        with self.engine.connect() as connection:
            row = (
                connection.execute(
                    text("""
                        SELECT u.user_id, u.display_name, u.email, u.created_at,
                               array(SELECT i.provider FROM app.user_identities i
                                     WHERE i.user_id = u.user_id ORDER BY i.provider) AS providers
                        FROM app.sessions s
                        JOIN app.users u USING (user_id)
                        WHERE s.token_hash = :token_hash AND s.expires_at > now()
                    """),
                    {"token_hash": token_hash},
                )
                .mappings()
                .first()
            )
        return Me.model_validate(dict(row)) if row else None

    # --- profile -----------------------------------------------------------------------------

    def update_display_name(self, user_id: UUID, display_name: str) -> Me:
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE app.users SET display_name = :name, updated_at = now() WHERE user_id = :user_id"
                ),
                {"name": display_name, "user_id": user_id},
            )
            return self._me(connection, user_id)

    def delete_user(self, user_id: UUID) -> None:
        """Removes the account and, by cascade, its identities, sessions, lists and list items."""
        with self.engine.begin() as connection:
            connection.execute(text("DELETE FROM app.users WHERE user_id = :user_id"), {"user_id": user_id})

    @staticmethod
    def _me(connection: Connection, user_id: UUID) -> Me:
        row = (
            connection.execute(
                text("""
                    SELECT u.user_id, u.display_name, u.email, u.created_at,
                           array(SELECT i.provider FROM app.user_identities i
                                 WHERE i.user_id = u.user_id ORDER BY i.provider) AS providers
                    FROM app.users u WHERE u.user_id = :user_id
                """),
                {"user_id": user_id},
            )
            .mappings()
            .one()
        )
        return Me.model_validate(dict(row))

    # --- lists -------------------------------------------------------------------------------

    def lists(self, user_id: UUID) -> list[UserList]:
        with self.engine.connect() as connection:
            rows = connection.execute(
                text(f"""
                    SELECT {_LIST_COLUMNS} FROM app.lists l
                    WHERE l.user_id = :user_id
                    ORDER BY l.kind = 'want_to_go' DESC, lower(l.name), l.list_id
                """),
                {"user_id": user_id},
            ).mappings()
            return [UserList.model_validate(dict(row)) for row in rows]

    def get_list(self, user_id: UUID, list_id: UUID) -> UserList | None:
        with self.engine.connect() as connection:
            return self._get_list(connection, user_id, list_id)

    @staticmethod
    def _get_list(connection: Connection, user_id: UUID, list_id: UUID) -> UserList | None:
        row = (
            connection.execute(
                text(
                    f"SELECT {_LIST_COLUMNS} FROM app.lists l "
                    "WHERE l.user_id = :user_id AND l.list_id = :list_id"
                ),
                {"user_id": user_id, "list_id": list_id},
            )
            .mappings()
            .first()
        )
        return UserList.model_validate(dict(row)) if row else None

    def create_list(self, user_id: UUID, name: str) -> UserList:
        try:
            with self.engine.begin() as connection:
                # Serialize list creation per user so the limit check cannot be raced.
                connection.execute(
                    text("SELECT 1 FROM app.users WHERE user_id = :user_id FOR UPDATE"), {"user_id": user_id}
                )
                count = connection.execute(
                    text("SELECT count(*) FROM app.lists WHERE user_id = :user_id"), {"user_id": user_id}
                ).scalar_one()
                if count >= MAX_LISTS_PER_USER:
                    raise ListLimitReached
                list_id = connection.execute(
                    text(
                        "INSERT INTO app.lists (user_id, kind, name) "
                        "VALUES (:user_id, 'custom', :name) RETURNING list_id"
                    ),
                    {"user_id": user_id, "name": name},
                ).scalar_one()
                return self._get_list(connection, user_id, list_id)  # type: ignore[return-value]
        except IntegrityError as error:
            raise ListNameTaken from error

    def rename_list(self, user_id: UUID, list_id: UUID, name: str) -> UserList | None:
        try:
            with self.engine.begin() as connection:
                current = self._get_list(connection, user_id, list_id)
                if current is None:
                    return None
                if current.kind != "custom":
                    raise ListNotEditable
                connection.execute(
                    text("UPDATE app.lists SET name = :name, updated_at = now() WHERE list_id = :list_id"),
                    {"name": name, "list_id": list_id},
                )
                return self._get_list(connection, user_id, list_id)
        except IntegrityError as error:
            raise ListNameTaken from error

    def delete_list(self, user_id: UUID, list_id: UUID) -> bool:
        with self.engine.begin() as connection:
            current = self._get_list(connection, user_id, list_id)
            if current is None:
                return False
            if current.kind != "custom":
                raise ListNotEditable
            connection.execute(text("DELETE FROM app.lists WHERE list_id = :list_id"), {"list_id": list_id})
            return True

    # --- list items --------------------------------------------------------------------------

    def list_items(self, user_id: UUID, list_id: UUID) -> list[ListItem] | None:
        with self.engine.connect() as connection:
            if self._get_list(connection, user_id, list_id) is None:
                return None
            rows = connection.execute(
                text("""
                    SELECT i.restaurant_id, i.added_at,
                           r.restaurant_id IS NOT NULL AS available,
                           r.name, r.city_id, r.cuisines, r.address, r.latitude, r.longitude, r.city_name
                    FROM app.list_items i
                    LEFT JOIN mart.restaurant_search r USING (restaurant_id)
                    WHERE i.list_id = :list_id
                    ORDER BY i.added_at DESC, i.restaurant_id
                """),
                {"list_id": list_id},
            ).mappings()
            items = []
            for row in rows:
                restaurant = (
                    RestaurantSummary(
                        restaurant_id=row["restaurant_id"],
                        name=row["name"],
                        city_id=row["city_id"],
                        cuisines=row["cuisines"],
                        address=row["address"],
                        latitude=row["latitude"],
                        longitude=row["longitude"],
                    )
                    if row["available"]
                    else None
                )
                items.append(
                    ListItem(
                        restaurant_id=row["restaurant_id"],
                        added_at=row["added_at"],
                        available=row["available"],
                        restaurant=restaurant,
                        city_name=row["city_name"],
                    )
                )
            return items

    def add_item(self, user_id: UUID, list_id: UUID, restaurant_id: str) -> bool:
        """Idempotent. False when the list is not the user's; raises when the restaurant is unknown."""
        with self.engine.begin() as connection:
            owned = connection.execute(
                text("SELECT 1 FROM app.lists WHERE list_id = :list_id AND user_id = :user_id FOR UPDATE"),
                {"list_id": list_id, "user_id": user_id},
            ).first()
            if owned is None:
                return False
            exists = connection.execute(
                text("SELECT 1 FROM mart.restaurant_search WHERE restaurant_id = :restaurant_id"),
                {"restaurant_id": restaurant_id},
            ).first()
            if exists is None:
                raise RestaurantNotFound
            count = connection.execute(
                text("SELECT count(*) FROM app.list_items WHERE list_id = :list_id"), {"list_id": list_id}
            ).scalar_one()
            if count >= MAX_ITEMS_PER_LIST:
                already = connection.execute(
                    text("SELECT 1 FROM app.list_items WHERE list_id = :list_id AND restaurant_id = :r"),
                    {"list_id": list_id, "r": restaurant_id},
                ).first()
                if already is None:
                    raise ItemLimitReached
            connection.execute(
                text("""
                    INSERT INTO app.list_items (list_id, restaurant_id) VALUES (:list_id, :restaurant_id)
                    ON CONFLICT (list_id, restaurant_id) DO NOTHING
                """),
                {"list_id": list_id, "restaurant_id": restaurant_id},
            )
            connection.execute(
                text("UPDATE app.lists SET updated_at = now() WHERE list_id = :list_id"), {"list_id": list_id}
            )
            return True

    def remove_item(self, user_id: UUID, list_id: UUID, restaurant_id: str) -> bool:
        """Idempotent. False only when the list is not the user's."""
        with self.engine.begin() as connection:
            owned = connection.execute(
                text("SELECT 1 FROM app.lists WHERE list_id = :list_id AND user_id = :user_id"),
                {"list_id": list_id, "user_id": user_id},
            ).first()
            if owned is None:
                return False
            connection.execute(
                text(
                    "DELETE FROM app.list_items WHERE list_id = :list_id AND restaurant_id = :restaurant_id"
                ),
                {"list_id": list_id, "restaurant_id": restaurant_id},
            )
            return True

    def lists_containing(self, user_id: UUID, restaurant_id: str) -> list[UUID]:
        with self.engine.connect() as connection:
            return list(
                connection.execute(
                    text("""
                        SELECT l.list_id FROM app.lists l
                        JOIN app.list_items i USING (list_id)
                        WHERE l.user_id = :user_id AND i.restaurant_id = :restaurant_id
                        ORDER BY l.list_id
                    """),
                    {"user_id": user_id, "restaurant_id": restaurant_id},
                ).scalars()
            )
