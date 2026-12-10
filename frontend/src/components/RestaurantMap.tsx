import L from "leaflet";
import { useEffect, useMemo, useRef, useState } from "react";
import { MapContainer, Marker, Popup, TileLayer, Tooltip, useMap } from "react-leaflet";
import type { Bounds, CityDetail, RestaurantSummary } from "../api/types";
import { buildClusterIndex, visibleFeatures } from "../lib/clusters";
import { containsPoint } from "../lib/geo";
import { RestaurantPopup } from "./RestaurantPopup";

const TILE_URL = import.meta.env.VITE_TILE_URL || "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const TILE_ATTRIBUTION =
  import.meta.env.VITE_TILE_ATTRIBUTION ||
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

const DETAIL_ZOOM = 16;
/** Zoom for a city without restaurants yet: its centre, at town scale. */
const CITY_CENTRE_ZOOM = 14;
const CITY_FIT_OPTIONS: L.FitBoundsOptions = { padding: [24, 24], maxZoom: 15 };

/** The box around the city's restaurants, or null when it has none (not collected yet). */
function cityBounds(city: CityDetail): L.LatLngBounds | null {
  const extent = city.restaurant_extent;
  if (!extent) return null;
  return L.latLngBounds([extent.min_latitude, extent.min_longitude], [extent.max_latitude, extent.max_longitude]);
}

function showCity(map: L.Map, city: CityDetail): void {
  const bounds = cityBounds(city);
  if (bounds) map.fitBounds(bounds, CITY_FIT_OPTIONS);
  else map.setView([city.latitude, city.longitude], CITY_CENTRE_ZOOM);
}

/**
 * Restaurant pin: a teardrop with a fork-and-knife glyph. Colours come from CSS
 * (.restaurant-pin), so light/dark themes and the selected state need no extra icons.
 */
const PIN_SVG = `<svg class="pin-svg" viewBox="0 0 28 36" aria-hidden="true" focusable="false">
  <path class="pin-body" d="M14 34.5S2.5 22.4 2.5 13.5a11.5 11.5 0 0 1 23 0C25.5 22.4 14 34.5 14 34.5z"/>
  <g class="pin-glyph" fill="none" stroke-linecap="round" stroke-linejoin="round">
    <path d="M10.2 7.5v4.2a1.6 1.6 0 0 0 3.2 0V7.5M11.8 7.5v12"/>
    <path d="M17.8 19.5v-12c-1.7.5-2.6 2.5-2.6 5.3 0 .8.5 1.4 1.3 1.4h1.3"/>
  </g>
</svg>`;

function pinIcon(selected: boolean): L.DivIcon {
  const [width, height] = selected ? [38, 49] : [28, 36];
  return L.divIcon({
    html: PIN_SVG,
    className: selected ? "restaurant-pin selected" : "restaurant-pin",
    iconSize: [width, height],
    iconAnchor: [width / 2, height - 1], // the pin's tip sits on the restaurant
    popupAnchor: [0, -height + 4],
    tooltipAnchor: [0, -height + 4],
  });
}

const PIN_ICON = pinIcon(false);
const SELECTED_PIN_ICON = pinIcon(true);

/** Tracks FocusSelected's fly-to, shared with the selected pin. */
interface Flight {
  start: () => void;
  end: () => void;
  active: () => boolean;
}

export interface MapView {
  bounds: Bounds;
  zoom: number;
}

interface Props {
  restaurants: RestaurantSummary[];
  /** The current view as last reported through onViewChange (null before the map is ready). */
  view: MapView | null;
  selected: { restaurantId: string; latitude: number; longitude: number } | null;
  city: CityDetail;
  onViewChange: (view: MapView) => void;
  onSelect: (restaurantId: string) => void;
}

export function RestaurantMap({ restaurants, view, selected, city, onViewChange, onSelect }: Props) {
  // The map opens already showing the city (its restaurants, or its centre when it has none);
  // FitCity handles later city changes.
  const [initialView] = useState(() => {
    const bounds = cityBounds(city);
    return bounds
      ? { bounds, boundsOptions: CITY_FIT_OPTIONS }
      : { center: L.latLng(city.latitude, city.longitude), zoom: CITY_CENTRE_ZOOM };
  });
  // Whether FocusSelected is flying to the selected restaurant; its card waits for the landing.
  const flying = useRef(false);
  const flight = useMemo<Flight>(
    () => ({
      start: () => {
        flying.current = true;
      },
      end: () => {
        flying.current = false;
      },
      active: () => flying.current,
    }),
    [],
  );
  return (
    <MapContainer {...initialView} className="map" aria-label="Restaurant map">
      <TileLayer url={TILE_URL} attribution={TILE_ATTRIBUTION} maxZoom={19} />
      <ViewWatcher onViewChange={onViewChange} />
      <FitCity city={city} />
      {/* Before ClusterLayer: its effect starts the flight before the selected pin opens its card. */}
      <FocusSelected selected={selected} flight={flight} />
      {view && (
        <ClusterLayer
          restaurants={restaurants}
          view={view}
          selectedId={selected?.restaurantId ?? null}
          flight={flight}
          onSelect={onSelect}
        />
      )}
    </MapContainer>
  );
}

function toBounds(map: L.Map): Bounds {
  const bounds = map.getBounds();
  return {
    min_latitude: bounds.getSouth(),
    min_longitude: bounds.getWest(),
    max_latitude: bounds.getNorth(),
    max_longitude: bounds.getEast(),
  };
}

/**
 * Reports the visible area after every pan/zoom (and once on load).
 *
 * The listener is attached once and never re-subscribed. Re-subscribing on each render (as
 * useMapEvents does with an inline handler object) leaves a gap during React's commit in which
 * a synchronous fitBounds/setView from a sibling effect fires moveend with nobody listening.
 */
function ViewWatcher({ onViewChange }: { onViewChange: (view: MapView) => void }) {
  const map = useMap();
  const callback = useRef(onViewChange);
  useEffect(() => {
    callback.current = onViewChange;
  }, [onViewChange]);
  useEffect(() => {
    const report = () => callback.current({ bounds: toBounds(map), zoom: map.getZoom() });
    map.on("moveend", report);
    map.whenReady(report);
    return () => {
      map.off("moveend", report);
    };
  }, [map]);
  return null;
}

/** Shows the chosen city (fitted to its restaurants, or centred) whenever the city changes. */
function FitCity({ city }: { city: CityDetail }) {
  const map = useMap();
  const cityId = city.city_id;
  useEffect(() => {
    showCity(map, city);
    // Only refit when a different city is chosen, not on every re-render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cityId, map]);
  return null;
}

/**
 * Brings the selected restaurant into view when it is off-screen or the map is zoomed out. While
 * the flight lasts, `flight.active()` is true, so the selected pin opens its card only after
 * landing (the card's auto-pan would otherwise interrupt the animation).
 */
function FocusSelected({ selected, flight }: { selected: Props["selected"]; flight: Flight }) {
  const map = useMap();
  const key = selected ? `${selected.restaurantId}` : null;
  useEffect(() => {
    if (!selected) return;
    const inView = containsPoint(toBounds(map), selected.latitude, selected.longitude);
    if (inView && map.getZoom() >= 15) return;
    flight.start();
    map.once("moveend", flight.end);
    map.flyTo([selected.latitude, selected.longitude], Math.max(map.getZoom(), DETAIL_ZOOM), { duration: 0.6 });
    return () => {
      map.off("moveend", flight.end);
      flight.end();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, map]);
  return null;
}

function clusterIcon(count: number): L.DivIcon {
  const size = count < 10 ? 34 : count < 100 ? 42 : 50;
  return L.divIcon({
    html: `<span>${count}</span>`,
    className: "cluster-icon",
    iconSize: [size, size],
  });
}

function ClusterLayer({
  restaurants,
  view,
  selectedId,
  flight,
  onSelect,
}: {
  restaurants: RestaurantSummary[];
  view: MapView;
  selectedId: string | null;
  flight: Flight;
  onSelect: (restaurantId: string) => void;
}) {
  const map = useMap();

  // The selected restaurant is drawn on its own (never hidden inside a cluster).
  const index = useMemo(
    () => buildClusterIndex(restaurants.filter((r) => r.restaurant_id !== selectedId)),
    [restaurants, selectedId],
  );
  const byId = useMemo(() => new Map(restaurants.map((r) => [r.restaurant_id, r])), [restaurants]);
  const features = useMemo(
    () =>
      visibleFeatures(
        index,
        [view.bounds.min_longitude, view.bounds.min_latitude, view.bounds.max_longitude, view.bounds.max_latitude],
        view.zoom,
      ),
    [index, view],
  );

  const selectedRestaurant = selectedId ? byId.get(selectedId) : undefined;

  return (
    <>
      {features.map((feature) => {
        if (feature.kind === "cluster") {
          const expand = () =>
            map.flyTo(
              [feature.latitude, feature.longitude],
              Math.min(index.getClusterExpansionZoom(feature.id), 18),
              { duration: 0.5 },
            );
          return (
            <Marker
              key={`cluster-${feature.id}`}
              position={[feature.latitude, feature.longitude]}
              icon={clusterIcon(feature.count)}
              title={`${feature.count} restaurants`}
              eventHandlers={{ click: expand, keydown: onActivateKey(expand) }}
            />
          );
        }
        const restaurant = byId.get(feature.restaurantId);
        return (
          <Marker
            key={feature.restaurantId}
            position={[feature.latitude, feature.longitude]}
            icon={PIN_ICON}
            riseOnHover
            eventHandlers={{
              click: () => onSelect(feature.restaurantId),
              keydown: onActivateKey(() => onSelect(feature.restaurantId)),
              add: (event) => labelPin(event.target, restaurant?.name),
            }}
          >
            {restaurant && <Tooltip direction="top">{restaurant.name}</Tooltip>}
          </Marker>
        );
      })}
      {selectedRestaurant && (
        <SelectedPin
          key={`selected-${selectedRestaurant.restaurant_id}`}
          restaurant={selectedRestaurant}
          flight={flight}
        />
      )}
    </>
  );
}

/** Gives a pin an accessible name (Leaflet makes markers focusable elements with role="button"). */
function labelPin(marker: L.Marker, name: string | undefined): void {
  if (name) marker.getElement()?.setAttribute("aria-label", name);
}

/**
 * Enter/Space on a focused marker. Leaflet gives markers role="button" but leaves the keys to the
 * browser, which only "clicks" native buttons, so keyboard users could not open a pin or cluster.
 */
function onActivateKey(action: () => void) {
  return (event: L.LeafletKeyboardEvent) => {
    const { key } = event.originalEvent;
    if (key === "Enter" || key === " ") {
      event.originalEvent.preventDefault();
      action();
    }
  };
}

/**
 * The selected restaurant: a larger pin with its card (name, details, Google Maps link). The card
 * opens when the pin appears (a new selection), right away or after FocusSelected's flight. Doing
 * it here, in the pin's own effect, keeps it correct when React remounts the pin (StrictMode) and
 * when a shared link's restaurant loads after the map. While the card is closed, the name stays
 * visible as a label; CSS hides the label while the card is open. (Toggling the label from React
 * state on popupopen/popupclose fed Leaflet events back into effects and looped.)
 */
function SelectedPin({ restaurant, flight }: { restaurant: RestaurantSummary; flight: Flight }) {
  const map = useMap();
  const markerRef = useRef<L.Marker | null>(null);
  // Keep the position and the card element stable across renders. react-leaflet compares props by
  // identity: a new [lat, lon] moves the marker and a new children element calls popup.update().
  // Both re-run the card's auto-pan, which cancels the running pan and fires moveend synchronously;
  // moveend updates the map view state and re-renders, giving an endless render loop.
  const { latitude, longitude } = restaurant;
  const position = useMemo<L.LatLngTuple>(() => [latitude, longitude], [latitude, longitude]);
  const card = useMemo(() => <RestaurantPopup restaurant={restaurant} />, [restaurant]);
  useEffect(() => {
    const openCard = () => markerRef.current?.openPopup();
    if (!flight.active()) {
      openCard();
      return;
    }
    map.once("moveend", openCard);
    return () => {
      map.off("moveend", openCard);
    };
  }, [map, flight]);
  return (
    <Marker
      ref={markerRef}
      position={position}
      icon={SELECTED_PIN_ICON}
      zIndexOffset={1000}
      eventHandlers={{
        add: (event) => labelPin(event.target, restaurant.name),
      }}
    >
      <Popup className="restaurant-popup" minWidth={220} maxWidth={280} autoPanPadding={[24, 24]}>
        {card}
      </Popup>
      <Tooltip direction="top" permanent className="selected-pin-label">
        {restaurant.name}
      </Tooltip>
    </Marker>
  );
}
