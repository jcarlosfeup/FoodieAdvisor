// Mirrors api/src/foodie_api/schemas.py (the public API contract).

export interface Country {
  country_code: string;
  country_name: string | null;
  city_count: number;
  restaurant_count: number;
}

export interface City {
  city_id: number;
  name: string;
  label: string;
  country_code: string;
  country_name: string | null;
  latitude: number;
  longitude: number;
  restaurant_count: number;
  /** False while the city's country has not been collected yet (restaurant_count is then 0). */
  collected: boolean;
}

export interface Bounds {
  min_latitude: number;
  min_longitude: number;
  max_latitude: number;
  max_longitude: number;
}

export interface CityDetail extends City {
  population: number | null;
  /** Box around the city's restaurants; null while the city has none (not collected yet). */
  restaurant_extent: Bounds | null;
}

export interface RestaurantSummary {
  restaurant_id: string;
  name: string;
  city_id: number;
  cuisines: string[];
  address: string | null;
  latitude: number;
  longitude: number;
}

export interface RestaurantDetail extends RestaurantSummary {
  city_name: string;
  country_code: string;
  country_name: string | null;
  website: string | null;
  phone: string | null;
  opening_hours: string | null;
  osm_url: string;
  last_seen_at: string;
  attribution: string;
}

export interface ListResponse<T> {
  items: T[];
  attribution: string;
}

export interface RestaurantPage extends ListResponse<RestaurantSummary> {
  next_cursor: string | null;
}

// --- Accounts and lists (api/src/foodie_api/schemas.py) ---

export interface AuthProviders {
  google: boolean;
  dev: boolean;
}

export interface Me {
  user_id: string;
  display_name: string;
  email: string | null;
  providers: string[];
  created_at: string;
}

export interface UserList {
  list_id: string;
  kind: "want_to_go" | "custom";
  name: string;
  item_count: number;
  created_at: string;
}

export interface ListItem {
  restaurant_id: string;
  added_at: string;
  /** False when the restaurant is no longer in the data; then `restaurant` is null. */
  available: boolean;
  restaurant: RestaurantSummary | null;
  city_name: string | null;
}

export interface ListItemPage {
  list: UserList;
  items: ListItem[];
  attribution: string;
}

export interface RestaurantMemberships {
  restaurant_id: string;
  list_ids: string[];
}
