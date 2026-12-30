import { useQuery } from "@tanstack/react-query";
import { fetchRestaurant } from "../api/client";
import type { RestaurantSummary } from "../api/types";
import { formatCuisine } from "../lib/cuisine";
import { googleMapsUrl } from "../lib/links";
import { SaveButtons } from "./SaveButtons";

/**
 * The card shown when a pin is clicked. It renders the list data at once and adds the details
 * (city, opening hours) when they arrive; the query is shared with the sidebar details panel.
 */
export function RestaurantPopup({ restaurant }: { restaurant: RestaurantSummary }) {
  const detail = useQuery({
    queryKey: ["restaurant", restaurant.restaurant_id],
    queryFn: ({ signal }) => fetchRestaurant(restaurant.restaurant_id, signal),
    staleTime: 5 * 60_000,
  }).data;

  const cuisines = restaurant.cuisines.length > 0 ? restaurant.cuisines.map(formatCuisine).join(" · ") : "Traditional";
  const mapsUrl = googleMapsUrl({ ...restaurant, cityName: detail?.city_name });

  return (
    <article className="pin-card" aria-label={restaurant.name}>
      <h3 className="pin-card-title">{restaurant.name}</h3>
      <p className="pin-card-meta">
        {cuisines}
        {detail?.city_name ? ` · ${detail.city_name}` : ""}
      </p>
      {restaurant.address && <p className="pin-card-line">{restaurant.address}</p>}
      {detail?.opening_hours && (
        <p className="pin-card-line">
          <span className="pin-card-label">Hours</span> {detail.opening_hours}
        </p>
      )}
      <SaveButtons restaurantId={restaurant.restaurant_id} compact />
      <a className="button primary pin-card-link" href={mapsUrl} target="_blank" rel="noopener noreferrer">
        Open in Google Maps
      </a>
    </article>
  );
}
