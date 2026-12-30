/**
 * Shareable view state in the query string:
 *   ?city=<geonameid>&restaurant=<osm id>   the map
 *   ?page=lists[&list=<list id>]            My lists
 *   ?page=account                           Account
 */
export type Page = "lists" | "account";

export interface UrlState {
  cityId: number | null;
  restaurantId: string | null;
  page: Page | null;
  listId: string | null;
}

export const EMPTY_STATE: UrlState = { cityId: null, restaurantId: null, page: null, listId: null };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function readUrlState(search: string = window.location.search): UrlState {
  const params = new URLSearchParams(search);
  const city = Number(params.get("city"));
  const restaurant = params.get("restaurant");
  const page = params.get("page");
  const list = params.get("list");
  return {
    cityId: Number.isInteger(city) && city > 0 ? city : null,
    restaurantId: restaurant && /^[nwr]\d{1,19}$/.test(restaurant) ? restaurant : null,
    page: page === "lists" || page === "account" ? page : null,
    listId: list && UUID.test(list) ? list : null,
  };
}

/**
 * Mirror the view state in the URL. "push" adds a history entry (changing city or page, so Back
 * returns to the previous screen); "replace" updates it in place (selecting restaurants should
 * not fill the history). Other parameters (e.g. signin=failed) are dropped.
 */
export function writeUrlState(state: UrlState, mode: "push" | "replace" = "replace"): void {
  const params = new URLSearchParams();
  if (state.page) {
    params.set("page", state.page);
    if (state.page === "lists" && state.listId) params.set("list", state.listId);
  } else {
    if (state.cityId) params.set("city", String(state.cityId));
    if (state.restaurantId) params.set("restaurant", state.restaurantId);
  }
  const query = params.toString();
  const url = `${window.location.pathname}${query ? `?${query}` : ""}`;
  if (url === `${window.location.pathname}${window.location.search}`) return;
  if (mode === "push") window.history.pushState(null, "", url);
  else window.history.replaceState(null, "", url);
}

/** True once, when the page was opened after a failed sign-in (the API redirects to ?signin=failed). */
export function readSignInFailed(search: string = window.location.search): boolean {
  return new URLSearchParams(search).get("signin") === "failed";
}
