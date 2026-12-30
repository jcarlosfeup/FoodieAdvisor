import { useEffect, useRef, useState } from "react";
import { useMe, useSignOut } from "../api/account";
import { initials } from "../lib/text";
import { SignInOptions } from "./SignInOptions";

interface Props {
  onOpenLists: () => void;
  onOpenAccount: () => void;
  onSignedOut?: () => void;
  /** "on-photo": light text for the landing page's dark photo. */
  tone?: "default" | "on-photo";
}

/** Header control: "Sign in" when signed out, the user's name and a menu when signed in. */
export function AccountMenu({ onOpenLists, onOpenAccount, onSignedOut, tone = "default" }: Props) {
  const me = useMe();
  const signOut = useSignOut();
  const [open, setOpen] = useState(false);
  const container = useRef<HTMLDivElement | null>(null);

  // Close on a click outside or Escape.
  useEffect(() => {
    if (!open) return;
    const onPointer = (event: MouseEvent) => {
      if (!container.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (me.isPending) return <div className={`account-menu ${tone}`} aria-hidden="true" />;
  const user = me.data ?? null;

  function go(action: () => void) {
    setOpen(false);
    action();
  }

  return (
    <div className={`account-menu ${tone}`} ref={container}>
      <button
        type="button"
        className={user ? "account-button" : "button sign-in-button"}
        aria-haspopup="true"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        {user ? (
          <>
            <span className="avatar" aria-hidden="true">
              {initials(user.display_name)}
            </span>
            <span className="account-name">{user.display_name}</span>
          </>
        ) : (
          "Sign in"
        )}
      </button>
      {open && (
        <div className="account-popover" role="menu" aria-label={user ? "Account" : "Sign in"}>
          {user ? (
            <>
              <p className="account-popover-email muted">{user.email ?? user.display_name}</p>
              <button type="button" role="menuitem" className="menu-item" onClick={() => go(onOpenLists)}>
                My lists
              </button>
              <button type="button" role="menuitem" className="menu-item" onClick={() => go(onOpenAccount)}>
                Account
              </button>
              <button
                type="button"
                role="menuitem"
                className="menu-item"
                onClick={() => go(() => signOut.mutate(undefined, { onSettled: onSignedOut }))}
              >
                Sign out
              </button>
            </>
          ) : (
            <SignInOptions prompt="Sign in to keep a Want to go list and your own restaurant lists." />
          )}
        </div>
      )}
    </div>
  );
}
