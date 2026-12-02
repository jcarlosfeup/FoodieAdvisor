import { useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useState } from "react";
import { ApiError, fetchCity } from "./api/client";
import type { City } from "./api/types";
import { Landing } from "./components/Landing";
import { MapExplorer } from "./components/MapExplorer";
import { readUrlState, writeUrlState } from "./lib/urlState";

/**
 * Two screens: the landing page (no city chosen) and the map explorer (?city=<geonameid>).
 * Choosing a city adds a browser history entry, so Back returns to the previous screen.
 */
export function App() {
  const [{ cityId, restaurantId }, setState] = useState(() => readUrlState());

  useEffect(() => {
    const onPopState = () => setState(readUrlState());
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const city = useQuery({
    queryKey: ["city", cityId],
    queryFn: ({ signal }) => fetchCity(cityId as number, signal),
    enabled: cityId !== null,
    staleTime: 5 * 60_000,
  });

  // A shared link to an unknown city: show the landing page with a notice and drop the id
  // from the URL (the state keeps it until the user picks another city).
  const cityNotFound = city.error instanceof ApiError && city.error.status === 404;
  useEffect(() => {
    if (cityNotFound) writeUrlState({ cityId: null, restaurantId: null }, "replace");
  }, [cityNotFound]);

  const selectCity = useCallback((next: City) => {
    const state = { cityId: next.city_id, restaurantId: null };
    writeUrlState(state, "push");
    setState(state);
  }, []);

  const goHome = useCallback(() => {
    const state = { cityId: null, restaurantId: null };
    writeUrlState(state, "push");
    setState(state);
  }, []);

  const selectRestaurant = useCallback(
    (next: string | null) => {
      const state = { cityId, restaurantId: next };
      writeUrlState(state, "replace");
      setState(state);
    },
    [cityId],
  );

  if (cityId === null || cityNotFound) {
    return (
      <Landing
        onSelectCity={selectCity}
        notice={cityNotFound ? "We couldn't find that city. Search for it below." : null}
      />
    );
  }

  return (
    <MapExplorer
      city={city.data ?? null}
      selectedId={restaurantId}
      onSelectRestaurant={selectRestaurant}
      onSelectCity={selectCity}
      onHome={goHome}
    />
  );
}
