import { useState, type FormEvent } from "react";
import { useCreateList, useDeleteList, useList, useLists, useMe, useRenameList, useToggleSaved } from "../api/account";
import { ApiError } from "../api/client";
import type { ListItem, UserList } from "../api/types";
import { formatCuisine } from "../lib/cuisine";
import { PageHeader, type Navigation } from "./PageHeader";
import { SignInOptions } from "./SignInOptions";

interface Props {
  nav: Navigation;
  /** The list shown on the right (?list=); null shows the Want to go list. */
  listId: string | null;
  onSelectList: (listId: string | null) => void;
  onOpenRestaurant: (cityId: number, restaurantId: string) => void;
}

/** "My lists": the user's lists on the left, the chosen list's restaurants on the right. */
export function ListsPage({ nav, listId, onSelectList, onOpenRestaurant }: Props) {
  const me = useMe();
  const lists = useLists();
  const current = lists.data?.find((list) => list.list_id === listId) ?? lists.data?.[0] ?? null;

  return (
    <div className="page">
      <PageHeader nav={nav} />
      <main className="page-content lists-page">
        <h1 className="page-title">My lists</h1>
        {me.isPending ? (
          <p className="muted">Loading…</p>
        ) : !me.data ? (
          <SignInOptions prompt="Sign in to see your Want to go list and your own lists." />
        ) : (
          <div className="lists-layout">
            <nav className="lists-nav" aria-label="Your lists">
              {lists.isPending && <p className="muted">Loading lists…</p>}
              <ul>
                {(lists.data ?? []).map((list) => (
                  <li key={list.list_id}>
                    <button
                      type="button"
                      className={list.list_id === current?.list_id ? "list-link active" : "list-link"}
                      aria-current={list.list_id === current?.list_id ? "page" : undefined}
                      onClick={() => onSelectList(list.list_id)}
                    >
                      <span>{list.name}</span>
                      <span className="muted">{list.item_count}</span>
                    </button>
                  </li>
                ))}
              </ul>
              <NewListForm onCreated={(list) => onSelectList(list.list_id)} />
            </nav>
            <section className="list-panel" aria-label={current?.name ?? "List"}>
              {current && (
                <ListDetail
                  key={current.list_id}
                  list={current}
                  onDeleted={() => onSelectList(null)}
                  onOpenRestaurant={onOpenRestaurant}
                />
              )}
            </section>
          </div>
        )}
      </main>
    </div>
  );
}

function NewListForm({ onCreated }: { onCreated: (list: UserList) => void }) {
  const createList = useCreateList();
  const [name, setName] = useState("");

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) return;
    createList.mutate(name.trim(), {
      onSuccess: (list) => {
        setName("");
        onCreated(list);
      },
    });
  }

  const taken = createList.error instanceof ApiError && createList.error.status === 409;
  return (
    <form className="new-list-form" onSubmit={onSubmit}>
      <label htmlFor="new-list-name">New list</label>
      <div className="inline-form">
        <input
          id="new-list-name"
          value={name}
          maxLength={60}
          placeholder="e.g. Lisbon trip"
          onChange={(event) => setName(event.target.value)}
        />
        <button type="submit" className="button primary" disabled={!name.trim() || createList.isPending}>
          Create
        </button>
      </div>
      {createList.isError && (
        <p role="alert">{taken ? "You already have a list with this name." : "Could not create the list."}</p>
      )}
    </form>
  );
}

function ListDetail({
  list,
  onDeleted,
  onOpenRestaurant,
}: {
  list: UserList;
  onDeleted: () => void;
  onOpenRestaurant: (cityId: number, restaurantId: string) => void;
}) {
  const page = useList(list.list_id);
  const rename = useRenameList();
  const remove = useDeleteList();
  const toggle = useToggleSaved();
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(list.name);
  const [confirmDelete, setConfirmDelete] = useState(false);

  function onRename(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) return;
    rename.mutate({ listId: list.list_id, name: name.trim() }, { onSuccess: () => setEditing(false) });
  }

  const custom = list.kind === "custom";
  return (
    <>
      <div className="list-heading">
        {editing ? (
          <form className="inline-form" onSubmit={onRename}>
            <label className="visually-hidden" htmlFor="rename-list">
              List name
            </label>
            <input id="rename-list" value={name} maxLength={60} onChange={(event) => setName(event.target.value)} />
            <button type="submit" className="button primary" disabled={rename.isPending}>
              Save
            </button>
            <button type="button" className="button" onClick={() => setEditing(false)}>
              Cancel
            </button>
          </form>
        ) : (
          <h2>{list.name}</h2>
        )}
        {custom && !editing && (
          <div className="list-actions">
            <button type="button" className="link-button" onClick={() => setEditing(true)}>
              Rename
            </button>
            {confirmDelete ? (
              <span className="confirm">
                Delete this list?{" "}
                <button
                  type="button"
                  className="link-button danger"
                  onClick={() => remove.mutate(list.list_id, { onSuccess: onDeleted })}
                >
                  Delete
                </button>{" "}
                <button type="button" className="link-button" onClick={() => setConfirmDelete(false)}>
                  Keep
                </button>
              </span>
            ) : (
              <button type="button" className="link-button" onClick={() => setConfirmDelete(true)}>
                Delete list
              </button>
            )}
          </div>
        )}
      </div>
      {rename.isError && <p role="alert">Could not rename the list (the name may already be in use).</p>}
      {page.isPending && <p className="muted">Loading…</p>}
      {page.isError && <p role="alert">This list could not be loaded.</p>}
      {page.data && page.data.items.length === 0 && (
        <p className="muted empty-list">
          {custom
            ? "No restaurants yet. Use “Add to list” on a restaurant to add it here."
            : "No restaurants yet. Use “Want to go” on a restaurant to save it here."}
        </p>
      )}
      {page.data && page.data.items.length > 0 && (
        <ul className="saved-list">
          {page.data.items.map((item) => (
            <SavedRestaurant
              key={item.restaurant_id}
              item={item}
              onOpen={onOpenRestaurant}
              onRemove={() => toggle.mutate({ listId: list.list_id, restaurantId: item.restaurant_id, saved: false })}
            />
          ))}
        </ul>
      )}
      {page.data && page.data.items.length > 0 && (
        <p className="attribution-note muted">Restaurant data © OpenStreetMap contributors (ODbL)</p>
      )}
    </>
  );
}

function SavedRestaurant({
  item,
  onOpen,
  onRemove,
}: {
  item: ListItem;
  onOpen: (cityId: number, restaurantId: string) => void;
  onRemove: () => void;
}) {
  const restaurant = item.restaurant;
  return (
    <li className="saved-item">
      <div className="saved-item-text">
        <span className="restaurant-name">{restaurant?.name ?? "No longer listed"}</span>
        {restaurant ? (
          <>
            <span className="restaurant-cuisines">
              {(restaurant.cuisines.length > 0 ? restaurant.cuisines.map(formatCuisine).join(" · ") : "Traditional") +
                (item.city_name ? ` · ${item.city_name}` : "")}
            </span>
            {restaurant.address && <span className="restaurant-address muted">{restaurant.address}</span>}
          </>
        ) : (
          <span className="muted">This restaurant is no longer in the data (it may have closed).</span>
        )}
      </div>
      <div className="saved-item-actions">
        {restaurant && (
          <button type="button" className="button" onClick={() => onOpen(restaurant.city_id, restaurant.restaurant_id)}>
            Show on map
          </button>
        )}
        <button type="button" className="link-button" onClick={onRemove}>
          Remove
        </button>
      </div>
    </li>
  );
}
