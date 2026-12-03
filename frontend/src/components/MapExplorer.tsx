import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useCallback, useMemo, useState, type ReactNode } from "react";
import { fetchRestaurant, fetchRestaurantsInBounds, MAX_RESTAURANTS_PER_VIEW } from "../api/client";
import type { City, CityDetail } from "../api/types";
import { countCuisines, filterByCuisines } from "../lib/cuisine";
import { isViewTooLarge, snapBounds } from "../lib/geo";
import { CuisineFilter } from "./CuisineFilter";
import { LocationPicker } from "./LocationPicker";
import { RestaurantDetails } from "./RestaurantDetails";
import { RestaurantList } from "./RestaurantList";
import { RestaurantMap, type MapView } from "./RestaurantMap";

interface Props {
  city: CityDetail | null;
  selectedId: string | null;
  onSelectRestaurant: (restaurantId: string | null) => void;
  onSelectCity: (city: City) => void;
  onHome: () => void;
}

/** Map page: header with search, sidebar (details, filters, list) and the restaurant map. */
export function MapExplorer({ city, selectedId, onSelectRestaurant, onSelectCity, onHome }: Props) {
  const [view, setView] = useState<MapView | null>(null);
  const [cuisines, setCuisines] = useState<ReadonlySet<string>>(new Set());
  const [cuisineCityId, setCuisineCityId] = useState(city?.city_id);

  // A new city starts with no cuisine filter.
  if (city?.city_id !== cuisineCityId) {
    setCuisineCityId(city?.city_id);
    setCuisines(new Set());
  }

  const snapped = view ? snapBounds(view.bounds) : null;
  const tooLarge = snapped ? isViewTooLarge(snapped) : false;
  const restaurants = useQuery({
    queryKey: ["restaurants", snapped],
    queryFn: ({ signal }) => fetchRestaurantsInBounds(snapped!, signal),
    enabled: snapped !== null && !tooLarge,
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });

  const inView = useMemo(() => (tooLarge ? [] : (restaurants.data?.restaurants ?? [])), [restaurants.data, tooLarge]);
  const cuisineCounts = useMemo(() => countCuisines(inView), [inView]);
  const shown = useMemo(() => filterByCuisines(inView, cuisines), [inView, cuisines]);

  // Same query key as RestaurantDetails, so this shares its cache. It gives the map the
  // coordinates of a restaurant opened from a link before it is loaded in the current view.
  const selectedDetail = useQuery({
    queryKey: ["restaurant", selectedId],
    queryFn: ({ signal }) => fetchRestaurant(selectedId as string, signal),
    enabled: selectedId !== null,
    staleTime: 5 * 60_000,
  });
  const selectedSource = inView.find((r) => r.restaurant_id === selectedId) ?? selectedDetail.data;
  const selectedPoint =
    selectedId && selectedSource
      ? { restaurantId: selectedId, latitude: selectedSource.latitude, longitude: selectedSource.longitude }
      : null;

  const toggleCuisine = useCallback((cuisine: string) => {
    setCuisines((current) => {
      const next = new Set(current);
      if (next.has(cuisine)) next.delete(cuisine);
      else next.add(cuisine);
      return next;
    });
  }, []);

  return (
    <div className="explorer">
      <header className="app-header">
        <button type="button" className="brand-link" onClick={onHome} aria-label="FoodieAdvisor home">
          <span className="brand-name">FoodieAdvisor</span>
          <span className="tagline">Traditional restaurants close to you</span>
        </button>
        <LocationPicker variant="compact" selectedCity={city} onSelectCity={onSelectCity} />
      </header>

      <aside className="sidebar">
        {selectedId && <RestaurantDetails restaurantId={selectedId} onClose={() => onSelectRestaurant(null)} />}
        <ViewStatus
          cityName={city?.name ?? null}
          cityCollected={(city?.restaurant_count ?? 0) > 0}
          hasView={view !== null}
          tooLarge={tooLarge}
          loading={restaurants.isPending && !tooLarge}
          error={restaurants.isError}
          onRetry={() => void restaurants.refetch()}
          total={inView.length}
          shown={shown.length}
          truncated={restaurants.data?.truncated ?? false}
        />
        <CuisineFilter
          cuisines={cuisineCounts}
          selected={cuisines}
          onToggle={toggleCuisine}
          onClear={() => setCuisines(new Set())}
        />
        <RestaurantList restaurants={shown} selectedId={selectedId} onSelect={onSelectRestaurant} />
      </aside>

      <main className="map-area">
        {city ? (
          <RestaurantMap
            restaurants={shown}
            view={view}
            selected={selectedPoint}
            city={city}
            onViewChange={setView}
            onSelect={onSelectRestaurant}
          />
        ) : (
          <div className="map-placeholder">Loading map…</div>
        )}
        {restaurants.isFetching && !tooLarge && <div className="map-badge">Loading…</div>}
      </main>

      <footer className="app-footer">
        Restaurant data ©{" "}
        <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">
          OpenStreetMap contributors
        </a>{" "}
        (ODbL) · City data ©{" "}
        <a href="https://www.geonames.org" target="_blank" rel="noopener noreferrer">
          GeoNames
        </a>{" "}
        (CC BY 4.0)
      </footer>
    </div>
  );
}

interface ViewStatusProps {
  cityName: string | null;
  /** False for a city whose restaurants have not been collected yet. */
  cityCollected: boolean;
  hasView: boolean;
  tooLarge: boolean;
  loading: boolean;
  error: boolean;
  onRetry: () => void;
  total: number;
  shown: number;
  truncated: boolean;
}

function ViewStatus(props: ViewStatusProps) {
  const { cityName, cityCollected, hasView, tooLarge, loading, error, onRetry, total, shown, truncated } = props;
  let message: ReactNode;
  if (!hasView) message = cityName ? `Loading ${cityName}…` : "Loading map…";
  else if (tooLarge) message = "Zoom in on the map to see restaurants.";
  else if (error)
    message = (
      <>
        Restaurants could not be loaded.{" "}
        <button type="button" className="link-button" onClick={onRetry}>
          Try again
        </button>
      </>
    );
  else if (loading) message = "Loading restaurants…";
  else if (total === 0 && !cityCollected && cityName)
    message = `No traditional restaurants collected for ${cityName} yet.`;
  else if (total === 0) message = "No traditional restaurants in this area yet.";
  else
    message = (
      <>
        <strong>{shown}</strong> {shown === total ? "" : `of ${total} `}traditional restaurant{total === 1 ? "" : "s"} in
        view
        {truncated && ` (first ${MAX_RESTAURANTS_PER_VIEW}; zoom in to see all)`}
      </>
    );
  return (
    <div className="view-status">
      <p role="status" aria-live="polite">
        {message}
      </p>
    </div>
  );
}
