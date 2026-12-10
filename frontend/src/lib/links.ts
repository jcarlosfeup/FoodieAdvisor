export interface PlaceForLink {
  name: string;
  address: string | null;
  cityName?: string | null;
  latitude: number;
  longitude: number;
}

/**
 * Opens the restaurant on Google Maps: a plain search link (Google Maps URLs), so FoodieAdvisor
 * fetches and stores no Google data. Searching "name, address" (or "name, city") usually lands on
 * the place's own listing; without either, the link falls back to the coordinates.
 */
export function googleMapsUrl(place: PlaceForLink): string {
  const where = place.address || place.cityName;
  const query = where ? `${place.name}, ${where}` : `${place.latitude},${place.longitude}`;
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(query)}`;
}

/** Opens turn-by-turn directions in the user's maps app (a plain link; no map data is fetched). */
export function directionsUrl(latitude: number, longitude: number): string {
  return `https://www.google.com/maps/dir/?api=1&destination=${latitude},${longitude}`;
}

/** OSM websites are free text; only http(s) links are rendered. */
export function safeWebsite(url: string | null): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? parsed.toString() : null;
  } catch {
    return null;
  }
}

export function phoneHref(phone: string | null): string | null {
  if (!phone) return null;
  // OSM phone tags may hold several numbers separated by ";". Link the first one.
  const first = phone.split(";")[0]?.replace(/[^\d+]/g, "") ?? "";
  return first ? `tel:${first}` : null;
}
