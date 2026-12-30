import { useState, type FormEvent } from "react";
import { useDeleteAccount, useMe, useUpdateDisplayName } from "../api/account";
import { PageHeader, type Navigation } from "./PageHeader";
import { SignInOptions } from "./SignInOptions";

const PROVIDER_NAMES: Record<string, string> = { google: "Google", dev: "Development login" };

/** Account settings: display name, how you sign in, and deleting the account. */
export function AccountPage({ nav, onDeleted }: { nav: Navigation; onDeleted: () => void }) {
  const me = useMe();
  return (
    <div className="page">
      <PageHeader nav={nav} />
      <main className="page-content account-page">
        <h1 className="page-title">Account</h1>
        {me.isPending ? (
          <p className="muted">Loading…</p>
        ) : !me.data ? (
          <SignInOptions prompt="Sign in to manage your account." />
        ) : (
          <AccountSettings
            key={me.data.user_id}
            displayName={me.data.display_name}
            email={me.data.email}
            providers={me.data.providers}
            onDeleted={onDeleted}
          />
        )}
      </main>
    </div>
  );
}

function AccountSettings({
  displayName,
  email,
  providers,
  onDeleted,
}: {
  displayName: string;
  email: string | null;
  providers: string[];
  onDeleted: () => void;
}) {
  const update = useUpdateDisplayName();
  const remove = useDeleteAccount();
  const [name, setName] = useState(displayName);
  const [confirming, setConfirming] = useState(false);

  function onSave(event: FormEvent) {
    event.preventDefault();
    if (name.trim()) update.mutate(name.trim());
  }

  return (
    <>
      <section className="card">
        <h2>Profile</h2>
        <form onSubmit={onSave}>
          <label htmlFor="display-name">Display name</label>
          <div className="inline-form">
            <input
              id="display-name"
              value={name}
              maxLength={60}
              onChange={(event) => setName(event.target.value)}
            />
            <button
              type="submit"
              className="button primary"
              disabled={update.isPending || !name.trim() || name.trim() === displayName}
            >
              Save
            </button>
          </div>
          {update.isSuccess && <p role="status">Saved.</p>}
          {update.isError && <p role="alert">Could not save the name.</p>}
        </form>
        <dl className="facts">
          <dt>Email</dt>
          <dd>{email ?? "—"}</dd>
          <dt>Signs in with</dt>
          <dd>{providers.map((provider) => PROVIDER_NAMES[provider] ?? provider).join(", ")}</dd>
        </dl>
      </section>
      <section className="card danger-zone">
        <h2>Delete account</h2>
        <p>
          This permanently deletes your account and all your lists. It cannot be undone. Signing in again later
          creates a new, empty account.
        </p>
        {confirming ? (
          <div className="confirm">
            <p>
              <strong>Delete your account and all your lists?</strong>
            </p>
            <button
              type="button"
              className="button danger"
              disabled={remove.isPending}
              onClick={() => remove.mutate(undefined, { onSuccess: onDeleted })}
            >
              Yes, delete my account
            </button>{" "}
            <button type="button" className="button" onClick={() => setConfirming(false)}>
              Cancel
            </button>
            {remove.isError && <p role="alert">Could not delete the account. Try again.</p>}
          </div>
        ) : (
          <button type="button" className="button danger" onClick={() => setConfirming(true)}>
            Delete account…
          </button>
        )}
      </section>
    </>
  );
}
