-- Application data written by the API: user accounts, sign-in sessions and saved restaurant lists.
-- Not part of the raw/core/mart pipeline: dbt never reads or writes the `app` schema, and list
-- items reference restaurants by their stable OSM short id (no foreign key into mart, which dbt
-- rebuilds; a restaurant that leaves the mart is shown as "no longer listed").

CREATE SCHEMA IF NOT EXISTS app;

-- One row per person. Profile data is kept minimal: a display name and the sign-in email.
CREATE TABLE IF NOT EXISTS app.users (
    user_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    display_name TEXT NOT NULL CHECK (char_length(display_name) BETWEEN 1 AND 60),
    email TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- How a user signs in: the identity provider and its stable subject id (OpenID Connect `sub`).
-- A user can have several identities (e.g. Google now, Facebook later). 'dev' is the opt-in
-- development login (AUTH_DEV_LOGIN), never enabled in production.
CREATE TABLE IF NOT EXISTS app.user_identities (
    provider TEXT NOT NULL CHECK (provider IN ('google', 'dev')),
    subject TEXT NOT NULL,
    user_id UUID NOT NULL REFERENCES app.users (user_id) ON DELETE CASCADE,
    email TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_login_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (provider, subject)
);

CREATE INDEX IF NOT EXISTS idx_user_identities_user ON app.user_identities (user_id);

-- Signed-in browser sessions. Only a SHA-256 hash of the cookie token is stored, so a database
-- leak does not reveal usable session cookies.
CREATE TABLE IF NOT EXISTS app.sessions (
    token_hash TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES app.users (user_id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_user ON app.sessions (user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires ON app.sessions (expires_at);

-- Pending sign-ins: the OAuth `state` (hashed), PKCE verifier and OpenID nonce between the
-- redirect to the provider and its callback. Single use, short-lived.
CREATE TABLE IF NOT EXISTS app.oauth_states (
    state_hash TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    code_verifier TEXT NOT NULL,
    nonce TEXT NOT NULL,
    return_to TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_oauth_states_expires ON app.oauth_states (expires_at);

-- Restaurant lists: every user has exactly one 'want_to_go' list (created with the account) and
-- any number of 'custom' lists with their own names.
CREATE TABLE IF NOT EXISTS app.lists (
    list_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES app.users (user_id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('want_to_go', 'custom')),
    name TEXT NOT NULL CHECK (char_length(name) BETWEEN 1 AND 60),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_lists_one_want_to_go ON app.lists (user_id) WHERE kind = 'want_to_go';
CREATE UNIQUE INDEX IF NOT EXISTS uq_lists_user_name ON app.lists (user_id, lower(name));

CREATE TABLE IF NOT EXISTS app.list_items (
    list_id UUID NOT NULL REFERENCES app.lists (list_id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL CHECK (restaurant_id ~ '^[nwr][0-9]{1,19}$'),
    added_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (list_id, restaurant_id)
);

CREATE INDEX IF NOT EXISTS idx_list_items_restaurant ON app.list_items (restaurant_id);
