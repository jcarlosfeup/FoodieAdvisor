import { useState, type FormEvent } from "react";
import { useCreateList, useLists, useMe, useMemberships, useToggleSaved } from "../api/account";
import { ApiError } from "../api/client";
import { SignInOptions } from "./SignInOptions";

interface Props {
  restaurantId: string;
  /** Compact (pin card): only the Want to go toggle. Full (details panel): also custom lists. */
  compact?: boolean;
}

/** "Want to go" toggle and "Add to list" picker for one restaurant. */
export function SaveButtons({ restaurantId, compact = false }: Props) {
  const me = useMe();
  const [askSignIn, setAskSignIn] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const lists = useLists();
  const memberships = useMemberships(restaurantId);
  const toggle = useToggleSaved();

  if (!me.data) {
    return (
      <div className="save-buttons">
        <button type="button" className="button save-toggle" onClick={() => setAskSignIn((value) => !value)}>
          <BookmarkIcon filled={false} />
          Want to go
        </button>
        {askSignIn && <SignInOptions prompt="Sign in to save restaurants to your lists." />}
      </div>
    );
  }

  const wantToGo = lists.data?.find((list) => list.kind === "want_to_go");
  const savedIn = new Set(memberships.data?.list_ids ?? []);
  const ready = Boolean(wantToGo) && memberships.isSuccess;
  const saved = wantToGo ? savedIn.has(wantToGo.list_id) : false;
  const customLists = (lists.data ?? []).filter((list) => list.kind === "custom");
  const inCustom = customLists.filter((list) => savedIn.has(list.list_id)).length;

  return (
    <div className="save-buttons">
      <button
        type="button"
        className={saved ? "button save-toggle saved" : "button save-toggle"}
        aria-pressed={saved}
        disabled={!ready || toggle.isPending}
        onClick={() => wantToGo && toggle.mutate({ listId: wantToGo.list_id, restaurantId, saved: !saved })}
      >
        <BookmarkIcon filled={saved} />
        {saved ? "On your Want to go list" : "Want to go"}
      </button>
      {!compact && (
        <button
          type="button"
          className="button"
          aria-expanded={pickerOpen}
          disabled={!ready}
          onClick={() => setPickerOpen((value) => !value)}
        >
          {inCustom > 0 ? `In ${inCustom} list${inCustom === 1 ? "" : "s"}` : "Add to list"}
        </button>
      )}
      {!compact && pickerOpen && (
        <ListPicker
          restaurantId={restaurantId}
          lists={customLists}
          savedIn={savedIn}
          onToggle={(listId, next) => toggle.mutate({ listId, restaurantId, saved: next })}
        />
      )}
      {toggle.isError && <p role="alert">Could not update your list. Try again.</p>}
    </div>
  );
}

function ListPicker({
  restaurantId,
  lists,
  savedIn,
  onToggle,
}: {
  restaurantId: string;
  lists: { list_id: string; name: string }[];
  savedIn: ReadonlySet<string>;
  onToggle: (listId: string, saved: boolean) => void;
}) {
  const createList = useCreateList();
  const [name, setName] = useState("");

  function onCreate(event: FormEvent) {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) return;
    createList.mutate(trimmed, {
      onSuccess: (list) => {
        setName("");
        onToggle(list.list_id, true); // a new list starts with this restaurant
      },
    });
  }

  const nameTaken = createList.error instanceof ApiError && createList.error.status === 409;
  return (
    <fieldset className="list-picker">
      <legend className="visually-hidden">Your lists</legend>
      {lists.length === 0 && <p className="muted">No lists yet. Create one below.</p>}
      {lists.map((list) => (
        <label key={list.list_id} className="list-picker-option">
          <input
            type="checkbox"
            checked={savedIn.has(list.list_id)}
            onChange={(event) => onToggle(list.list_id, event.target.checked)}
          />
          {list.name}
        </label>
      ))}
      <form className="list-picker-new" onSubmit={onCreate} aria-label={`New list with ${restaurantId}`}>
        <label className="visually-hidden" htmlFor={`new-list-${restaurantId}`}>
          New list name
        </label>
        <input
          id={`new-list-${restaurantId}`}
          value={name}
          maxLength={60}
          placeholder="New list, e.g. Lisbon trip"
          onChange={(event) => setName(event.target.value)}
        />
        <button type="submit" className="button" disabled={!name.trim() || createList.isPending}>
          Create
        </button>
      </form>
      {createList.isError && (
        <p role="alert">{nameTaken ? "You already have a list with this name." : "Could not create the list."}</p>
      )}
    </fieldset>
  );
}

function BookmarkIcon({ filled }: { filled: boolean }) {
  return (
    <svg className="bookmark-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path
        d="M6 3.5h12a1 1 0 0 1 1 1V21l-7-4.5L5 21V4.5a1 1 0 0 1 1-1z"
        fill={filled ? "currentColor" : "none"}
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinejoin="round"
      />
    </svg>
  );
}
