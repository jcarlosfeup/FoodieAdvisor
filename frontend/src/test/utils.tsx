import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { vi } from "vitest";
import type { City, CityDetail, Me, RestaurantDetail, RestaurantSummary, UserList } from "../api/types";

export function renderWithQuery(ui: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

type Handler = (url: URL, init?: RequestInit) => unknown;

/**
 * Stub global fetch with JSON responses. Routes are keyed by pathname ("/api/v1/me") or by
 * method and pathname ("PUT /api/v1/me/lists/1/items/n1"); the method-specific key wins.
 * A handler may return a Response (e.g. jsonResponse(..., 401) or new Response(null, {status: 204})).
 * Returns the mock to inspect calls.
 */
export function mockApi(routes: Record<string, Handler | unknown>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const method = (init?.method ?? "GET").toUpperCase();
    const route = routes[`${method} ${url.pathname}`] ?? (method === "GET" ? routes[url.pathname] : undefined);
    if (route === undefined) return jsonResponse({ detail: `no mock for ${method} ${url.pathname}` }, 404);
    const body = typeof route === "function" ? (route as Handler)(url, init) : route;
    if (body instanceof Response) return body;
    return jsonResponse(body);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export function noContent(): Response {
  return new Response(null, { status: 204 });
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

export const PORTO: City = {
  city_id: 2735943,
  name: "Porto",
  label: "Porto, Portugal",
  country_code: "PT",
  country_name: "Portugal",
  latitude: 41.1485,
  longitude: -8.611,
  restaurant_count: 214,
  collected: true,
};

export const LISBON: City = {
  ...PORTO,
  city_id: 2267057,
  name: "Lisbon",
  label: "Lisbon, Portugal",
  latitude: 38.725,
  longitude: -9.15,
  restaurant_count: 597,
};

export const PORTO_DETAIL: CityDetail = {
  ...PORTO,
  population: 252687,
  restaurant_extent: { min_latitude: 41.1, min_longitude: -8.68, max_latitude: 41.19, max_longitude: -8.55 },
};

/** A city in a country whose restaurants are not collected yet. */
export const VIANA: City = {
  ...PORTO,
  city_id: 2732773,
  name: "Viana do Castelo",
  label: "Viana do Castelo, Portugal",
  latitude: 41.6932,
  longitude: -8.8329,
  restaurant_count: 0,
  collected: false,
};

/** A collected municipality city that has no traditional restaurants. */
export const MONCAO: City = {
  ...PORTO,
  city_id: 2737000,
  name: "Monção",
  label: "Monção, Portugal",
  latitude: 42.0786,
  longitude: -8.4813,
  restaurant_count: 0,
};

export const MONCAO_DETAIL: CityDetail = { ...MONCAO, population: 2379, restaurant_extent: null };

export const VIANA_DETAIL: CityDetail = { ...VIANA, population: 36148, restaurant_extent: null };

export function restaurant(id: string, name: string, cuisines: string[], address: string | null = null): RestaurantSummary {
  return { restaurant_id: id, name, city_id: PORTO.city_id, cuisines, address, latitude: 41.147, longitude: -8.61 };
}

export function restaurantDetail(summary: RestaurantSummary, extra: Partial<RestaurantDetail> = {}): RestaurantDetail {
  return {
    ...summary,
    city_name: "Porto",
    country_code: "PT",
    country_name: "Portugal",
    website: null,
    phone: null,
    opening_hours: null,
    osm_url: `https://www.openstreetmap.org/node/${summary.restaurant_id.slice(1)}`,
    last_seen_at: "2026-10-20T10:00:00Z",
    attribution: "Restaurant data © OpenStreetMap contributors, ODbL",
    ...extra,
  };
}

export const ANA: Me = {
  user_id: "6b1f3c2e-1a2b-4c3d-8e9f-0a1b2c3d4e5f",
  display_name: "Ana Silva",
  email: "ana@example.com",
  providers: ["google"],
  created_at: "2026-12-14T10:00:00Z",
};

export const WANT_TO_GO: UserList = {
  list_id: "11111111-1111-4111-8111-111111111111",
  kind: "want_to_go",
  name: "Want to go",
  item_count: 0,
  created_at: "2026-12-14T10:00:00Z",
};

export const LISBON_TRIP: UserList = {
  list_id: "22222222-2222-4222-8222-222222222222",
  kind: "custom",
  name: "Lisbon trip",
  item_count: 1,
  created_at: "2026-12-14T10:05:00Z",
};

/** Routes for a signed-in user with a Want to go list and one custom list. */
export function signedInRoutes(me: Me = ANA): Record<string, unknown> {
  return {
    "/api/v1/auth/providers": { google: true, dev: false },
    "/api/v1/me": me,
    "/api/v1/me/lists": { items: [WANT_TO_GO, LISBON_TRIP] },
  };
}

/** Routes for a visitor who is not signed in. */
export function signedOutRoutes(providers = { google: true, dev: false }): Record<string, unknown> {
  return {
    "/api/v1/auth/providers": providers,
    "/api/v1/me": () => jsonResponse({ detail: "sign in required" }, 401),
  };
}

