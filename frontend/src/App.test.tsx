import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import type { MapView } from "./components/RestaurantMap";
import {
  mockApi,
  PORTO,
  PORTO_DETAIL,
  renderWithQuery,
  restaurant,
  restaurantDetail,
  MONCAO,
  MONCAO_DETAIL,
  VIANA,
  VIANA_DETAIL,
} from "./test/utils";

// Leaflet needs a real browser layout; replace the map with a stub that exposes its props.
vi.mock("./components/RestaurantMap", () => ({
  RestaurantMap: (props: {
    restaurants: { restaurant_id: string }[];
    city: { name: string };
    onViewChange: (view: MapView) => void;
    onSelect: (id: string) => void;
  }) => (
    <div data-testid="map">
      <span>map city: {props.city.name}</span>
      <span>markers: {props.restaurants.map((r) => r.restaurant_id).join(",")}</span>
      <button
        onClick={() =>
          props.onViewChange({
            bounds: { min_latitude: 41.14, min_longitude: -8.62, max_latitude: 41.15, max_longitude: -8.6 },
            zoom: 15,
          })
        }
      >
        show Porto centre
      </button>
      <button
        onClick={() =>
          props.onViewChange({
            bounds: { min_latitude: 36, min_longitude: -10, max_latitude: 42, max_longitude: -6 },
            zoom: 6,
          })
        }
      >
        show all of Portugal
      </button>
      <button onClick={() => props.onSelect("n2")}>click marker n2</button>
    </div>
  ),
}));

const TASCA_A = restaurant("n1", "Tasca A", ["portuguese"], "Rua A 1, Porto");
const TASCA_B = restaurant("n2", "Tasca B", ["regional", "seafood"]);

beforeEach(() => {
  window.history.replaceState(null, "", "/");
  mockApi({
    "/api/v1/cities": (url: URL) => ({ items: url.searchParams.get("q") === "porto" ? [PORTO] : [], attribution: "" }),
    "/api/v1/cities/2735943": PORTO_DETAIL,
    "/api/v1/restaurants": { items: [TASCA_A, TASCA_B], next_cursor: null, attribution: "" },
    "/api/v1/restaurants/n2": restaurantDetail(TASCA_B, { opening_hours: "Tu-Su 12:00-23:00" }),
  });
});

async function searchAndPick(user: ReturnType<typeof userEvent.setup>, text: string, option: RegExp) {
  const input = screen.getByRole("combobox", { name: "City" });
  await user.click(input);
  await user.type(input, text);
  await user.click(await screen.findByRole("option", { name: option }));
}

describe("landing page", () => {
  it("shows only the brand, tagline and a focused city field", () => {
    renderWithQuery(<App />);
    expect(screen.getByRole("heading", { level: 1, name: "FoodieAdvisor" })).toBeInTheDocument();
    expect(screen.getByText("Traditional restaurants close to you")).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "City" })).toHaveFocus();
    expect(screen.queryByTestId("map")).not.toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "GeoNames" })).toBeInTheDocument();
  });

  it("opens the map on the chosen city, and Back returns to the landing page", async () => {
    const user = userEvent.setup();
    renderWithQuery(<App />);

    await searchAndPick(user, "porto", /Porto, Portugal/);

    expect(await screen.findByText("map city: Porto")).toBeInTheDocument();
    expect(window.location.search).toBe("?city=2735943");
    expect(screen.getByRole("combobox", { name: "City" })).toHaveValue("Porto, Portugal");

    await act(async () => {
      window.history.back();
      await new Promise((resolve) => window.addEventListener("popstate", resolve, { once: true }));
    });
    expect(await screen.findByRole("heading", { level: 1, name: "FoodieAdvisor" })).toBeInTheDocument();
    expect(screen.queryByTestId("map")).not.toBeInTheDocument();
  });

  it("opens a city that is not collected yet and says it has no restaurants yet", async () => {
    const user = userEvent.setup();
    mockApi({
      "/api/v1/cities": { items: [VIANA], attribution: "" },
      "/api/v1/cities/2732773": VIANA_DETAIL,
      "/api/v1/restaurants": { items: [], next_cursor: null, attribution: "" },
    });
    renderWithQuery(<App />);

    await searchAndPick(user, "via", /Viana do Castelo, Portugal/);
    expect(await screen.findByText("map city: Viana do Castelo")).toBeInTheDocument();
    expect(window.location.search).toBe("?city=2732773");

    await user.click(screen.getByRole("button", { name: "show Porto centre" }));
    expect(await screen.findByText("No traditional restaurants collected for Viana do Castelo yet.")).toBeInTheDocument();
  });

  it("does not call a collected city without restaurants 'not collected'", async () => {
    const user = userEvent.setup();
    mockApi({
      "/api/v1/cities": { items: [MONCAO], attribution: "" },
      "/api/v1/cities/2737000": MONCAO_DETAIL,
      "/api/v1/restaurants": { items: [], next_cursor: null, attribution: "" },
    });
    renderWithQuery(<App />);

    await searchAndPick(user, "mon", /Monção, Portugal/);
    await user.click(await screen.findByRole("button", { name: "show Porto centre" }));
    expect(await screen.findByText("No traditional restaurants in this area yet.")).toBeInTheDocument();
  });

  it("explains an unknown city from a shared link and cleans the URL", async () => {
    window.history.replaceState(null, "", "/?city=999999");
    renderWithQuery(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent("couldn't find that city");
    expect(window.location.search).toBe("");
    expect(screen.getByRole("combobox", { name: "City" })).toBeInTheDocument();
  });
});

describe("map explorer", () => {
  beforeEach(() => window.history.replaceState(null, "", "/?city=2735943"));

  it("lists, filters and selects restaurants in the map view", async () => {
    const user = userEvent.setup();
    renderWithQuery(<App />);
    await screen.findByText("map city: Porto");

    await user.click(screen.getByRole("button", { name: "show Porto centre" }));
    expect(await screen.findByRole("status")).toHaveTextContent("2 traditional restaurants in the map");
    expect(screen.getByText("markers: n1,n2")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Regional 1/ }));
    expect(screen.getByRole("status")).toHaveTextContent("1 of 2 traditional restaurants in the map");
    const list = screen.getByRole("list", { name: "Restaurants in the map" });
    expect(within(list).getAllByRole("button").map((b) => b.textContent)).toEqual([expect.stringContaining("Tasca B")]);
    expect(screen.getByText("markers: n2")).toBeInTheDocument();

    await user.click(within(list).getByRole("button", { name: /Tasca B/ }));
    expect(await screen.findByText("Tu-Su 12:00-23:00")).toBeInTheDocument();
    expect(window.location.search).toBe("?city=2735943&restaurant=n2");

    await user.click(screen.getByRole("button", { name: "Close details" }));
    expect(screen.queryByText("Tu-Su 12:00-23:00")).not.toBeInTheDocument();
    expect(window.location.search).toBe("?city=2735943");
  });

  it("asks to zoom in instead of querying a view that is too large", async () => {
    const user = userEvent.setup();
    renderWithQuery(<App />);
    await user.click(await screen.findByRole("button", { name: "show all of Portugal" }));
    expect(screen.getByRole("status")).toHaveTextContent("Zoom in on the map");
    const fetchMock = vi.mocked(fetch);
    expect(fetchMock.mock.calls.some(([url]) => String(url).startsWith("/api/v1/restaurants?"))).toBe(false);
  });

  it("selecting a marker opens its details", async () => {
    const user = userEvent.setup();
    renderWithQuery(<App />);
    await user.click(await screen.findByRole("button", { name: "show Porto centre" }));
    await user.click(screen.getByRole("button", { name: "click marker n2" }));
    expect(await screen.findByRole("heading", { name: "Tasca B" })).toBeInTheDocument();
  });

  it("restores city and restaurant from a shared link", async () => {
    window.history.replaceState(null, "", "/?city=2735943&restaurant=n2");
    renderWithQuery(<App />);
    expect(await screen.findByText("map city: Porto")).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Tasca B" })).toBeInTheDocument();
  });

  it("returns to the landing page from the brand", async () => {
    const user = userEvent.setup();
    renderWithQuery(<App />);
    await user.click(await screen.findByRole("button", { name: "FoodieAdvisor home" }));
    expect(screen.getByRole("heading", { level: 1, name: "FoodieAdvisor" })).toBeInTheDocument();
    expect(window.location.search).toBe("");
  });

  it("credits OpenStreetMap and GeoNames", async () => {
    renderWithQuery(<App />);
    expect(await screen.findByRole("link", { name: "OpenStreetMap contributors" })).toHaveAttribute(
      "href",
      "https://www.openstreetmap.org/copyright",
    );
    expect(screen.getByRole("link", { name: "GeoNames" })).toBeInTheDocument();
  });
});
