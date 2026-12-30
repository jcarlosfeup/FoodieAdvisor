import { useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, fetchCity } from "./api/client";
import type { City } from "./api/types";
import { AccountPage } from "./components/AccountPage";
import { Landing } from "./components/Landing";
import { ListsPage } from "./components/ListsPage";
import { MapExplorer } from "./components/MapExplorer";
import type { Navigation } from "./components/PageHeader";
import { EMPTY_STATE, readSignInFailed, readUrlState, writeUrlState, type UrlState } from "./lib/urlState";

/**
 * Four screens, chosen by the URL: the landing page (nothing chosen), the map explorer
 * (?city=<geonameid>), My lists (?page=lists) and Account (?page=account). Moving between screens
 * adds a browser history entry, so Back returns to the previous one.
 */
export function App() {
  const [state, setState] = useState(() => readUrlState());
  const { cityId, restaurantId, page, listId } = state;
  // A failed Google sign-in comes back as ?signin=failed: explain once, then clean the URL.
  const [signInFailed] = useState(() => readSignInFailed());
  useEffect(() => {
    if (signInFailed) writeUrlState(readUrlState(), "replace");
  }, [signInFailed]);

  useEffect(() => {
    const onPopState = () => setState(readUrlState());
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const city = useQuery({
    queryKey: ["city", cityId],
    queryFn: ({ signal }) => fetchCity(cityId as number, signal),
    enabled: cityId !== null && page === null,
    staleTime: 5 * 60_000,
  });

  // A shared link to an unknown city: show the landing page with a notice and drop the id
  // from the URL (the state keeps it until the user picks another city).
  const cityNotFound = city.error instanceof ApiError && city.error.status === 404;
  useEffect(() => {
    if (cityNotFound) writeUrlState(EMPTY_STATE, "replace");
  }, [cityNotFound]);

  const navigate = useCallback((next: UrlState, mode: "push" | "replace" = "push") => {
    writeUrlState(next, mode);
    setState(next);
  }, []);

  const nav: Navigation = useMemo(
    () => ({
      onHome: () => navigate(EMPTY_STATE),
      onSelectCity: (next: City) => navigate({ ...EMPTY_STATE, cityId: next.city_id }),
      onOpenLists: () => navigate({ ...EMPTY_STATE, page: "lists" }),
      onOpenAccount: () => navigate({ ...EMPTY_STATE, page: "account" }),
    }),
    [navigate],
  );

  const selectRestaurant = useCallback(
    (next: string | null) => navigate({ ...EMPTY_STATE, cityId, restaurantId: next }, "replace"),
    [cityId, navigate],
  );

  if (page === "lists") {
    return (
      <ListsPage
        nav={nav}
        listId={listId}
        onSelectList={(next) => navigate({ ...EMPTY_STATE, page: "lists", listId: next }, "replace")}
        onOpenRestaurant={(nextCity, nextRestaurant) =>
          navigate({ ...EMPTY_STATE, cityId: nextCity, restaurantId: nextRestaurant })
        }
      />
    );
  }

  if (page === "account") {
    return <AccountPage nav={nav} onDeleted={nav.onHome} />;
  }

  if (cityId === null || cityNotFound) {
    let notice: string | null = null;
    if (cityNotFound) notice = "We couldn't find that city. Search for it below.";
    else if (signInFailed) notice = "Sign-in didn't complete. Please try again.";
    return <Landing nav={nav} onSelectCity={nav.onSelectCity} notice={notice} />;
  }

  return (
    <MapExplorer
      city={city.data ?? null}
      selectedId={restaurantId}
      onSelectRestaurant={selectRestaurant}
      nav={nav}
    />
  );
}
