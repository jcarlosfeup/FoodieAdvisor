import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import type { ListItemPage } from "../api/types";
import {
  ANA,
  jsonResponse,
  LISBON_TRIP,
  mockApi,
  noContent,
  PORTO_DETAIL,
  renderWithQuery,
  restaurant,
  restaurantDetail,
  signedInRoutes,
  signedOutRoutes,
  WANT_TO_GO,
} from "../test/utils";
import { AccountMenu } from "./AccountMenu";
import { SaveButtons } from "./SaveButtons";

// Leaflet cannot render in jsdom; the map is not under test here.
vi.mock("./RestaurantMap", () => ({ RestaurantMap: () => <div data-testid="map" /> }));

const TASCA = restaurant("n1", "Tasca A", ["portuguese"], "Rua A 1, Porto");
const noop = () => {};

beforeEach(() => window.history.replaceState(null, "", "/"));

function writeCall(fetchMock: ReturnType<typeof mockApi>, method: string, path: string) {
  return fetchMock.mock.calls.find(
    ([input, init]) => (init?.method ?? "GET") === method && new URL(String(input), "http://x").pathname === path,
  );
}

describe("AccountMenu", () => {
  it("offers Google sign-in that returns to the current page", async () => {
    window.history.replaceState(null, "", "/?city=2735943&restaurant=n1");
    const user = userEvent.setup();
    mockApi(signedOutRoutes());
    renderWithQuery(<AccountMenu onOpenLists={noop} onOpenAccount={noop} />);

    await user.click(await screen.findByRole("button", { name: "Sign in" }));
    const google = await screen.findByRole("link", { name: /Continue with Google/ });
    const href = new URL(google.getAttribute("href") ?? "", "http://x");
    expect(href.pathname).toBe("/api/v1/auth/google/login");
    expect(href.searchParams.get("return_to")).toBe("/?city=2735943&restaurant=n1");
    expect(screen.queryByPlaceholderText("Test user name")).not.toBeInTheDocument();
  });

  it("signs in with the development login when the server enables it", async () => {
    const user = userEvent.setup();
    const fetchMock = mockApi({
      ...signedOutRoutes({ google: false, dev: true }),
      "POST /api/v1/auth/dev/login": { ...ANA, display_name: "Tester", providers: ["dev"] },
    });
    renderWithQuery(<AccountMenu onOpenLists={noop} onOpenAccount={noop} />);

    await user.click(await screen.findByRole("button", { name: "Sign in" }));
    expect(screen.queryByRole("link", { name: /Google/ })).not.toBeInTheDocument();
    await user.type(screen.getByPlaceholderText("Test user name"), "Tester");
    await user.click(screen.getByRole("button", { name: "Dev sign-in" }));

    expect(await screen.findByText("Tester")).toBeInTheDocument();
    const [, init] = writeCall(fetchMock, "POST", "/api/v1/auth/dev/login") ?? [];
    expect((init?.headers as Record<string, string>)["X-Requested-With"]).toBe("FoodieAdvisor");
  });

  it("shows the signed-in user's menu and signs out", async () => {
    const user = userEvent.setup();
    const onOpenLists = vi.fn();
    const fetchMock = mockApi({ ...signedInRoutes(), "POST /api/v1/auth/logout": noContent });
    renderWithQuery(<AccountMenu onOpenLists={onOpenLists} onOpenAccount={noop} />);

    await user.click(await screen.findByRole("button", { name: /Ana Silva/ }));
    expect(screen.getByText("AS")).toBeInTheDocument();
    await user.click(screen.getByRole("menuitem", { name: "My lists" }));
    expect(onOpenLists).toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: /Ana Silva/ }));
    await user.click(screen.getByRole("menuitem", { name: "Sign out" }));
    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
    expect(writeCall(fetchMock, "POST", "/api/v1/auth/logout")).toBeDefined();
  });
});

describe("SaveButtons", () => {
  it("asks visitors to sign in before saving", async () => {
    const user = userEvent.setup();
    mockApi(signedOutRoutes());
    renderWithQuery(<SaveButtons restaurantId="n1" />);

    await user.click(await screen.findByRole("button", { name: /Want to go/ }));
    expect(screen.getByText("Sign in to save restaurants to your lists.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Continue with Google/ })).toBeInTheDocument();
  });

  it("toggles the restaurant on the Want to go list", async () => {
    const user = userEvent.setup();
    let saved = false;
    const itemPath = `/api/v1/me/lists/${WANT_TO_GO.list_id}/items/n1`;
    const fetchMock = mockApi({
      ...signedInRoutes(),
      "/api/v1/me/restaurants/n1/lists": () => ({
        restaurant_id: "n1",
        list_ids: saved ? [WANT_TO_GO.list_id] : [],
      }),
      [`PUT ${itemPath}`]: () => {
        saved = true;
        return noContent();
      },
      [`DELETE ${itemPath}`]: () => {
        saved = false;
        return noContent();
      },
    });
    renderWithQuery(<SaveButtons restaurantId="n1" compact />);

    const toggle = await screen.findByRole("button", { name: "Want to go" });
    await waitFor(() => expect(toggle).toBeEnabled());
    await user.click(toggle);
    expect(await screen.findByRole("button", { name: "On your Want to go list" })).toHaveAttribute("aria-pressed", "true");
    const [, init] = writeCall(fetchMock, "PUT", itemPath) ?? [];
    expect((init?.headers as Record<string, string>)["X-Requested-With"]).toBe("FoodieAdvisor");

    await user.click(screen.getByRole("button", { name: "On your Want to go list" }));
    expect(await screen.findByRole("button", { name: "Want to go" })).toHaveAttribute("aria-pressed", "false");
    expect(writeCall(fetchMock, "DELETE", itemPath)).toBeDefined();
  });

  it("adds the restaurant to a custom list", async () => {
    const user = userEvent.setup();
    const fetchMock = mockApi({
      ...signedInRoutes(),
      "/api/v1/me/restaurants/n1/lists": { restaurant_id: "n1", list_ids: [] },
      [`PUT /api/v1/me/lists/${LISBON_TRIP.list_id}/items/n1`]: noContent,
    });
    renderWithQuery(<SaveButtons restaurantId="n1" />);

    const addToList = await screen.findByRole("button", { name: "Add to list" });
    await waitFor(() => expect(addToList).toBeEnabled());
    await user.click(addToList);
    await user.click(screen.getByRole("checkbox", { name: "Lisbon trip" }));
    await waitFor(() =>
      expect(writeCall(fetchMock, "PUT", `/api/v1/me/lists/${LISBON_TRIP.list_id}/items/n1`)).toBeDefined(),
    );
  });
});

describe("My lists page", () => {
  const page: ListItemPage = {
    list: { ...WANT_TO_GO, item_count: 2 },
    items: [
      { restaurant_id: "n1", added_at: "2026-12-14T11:00:00Z", available: true, restaurant: TASCA, city_name: "Porto" },
      { restaurant_id: "n5", added_at: "2026-12-14T10:00:00Z", available: false, restaurant: null, city_name: null },
    ],
    attribution: "",
  };

  it("shows the Want to go list, opens a restaurant on the map and removes one", async () => {
    window.history.replaceState(null, "", "/?page=lists");
    const user = userEvent.setup();
    const fetchMock = mockApi({
      ...signedInRoutes(),
      [`/api/v1/me/lists/${WANT_TO_GO.list_id}`]: page,
      [`DELETE /api/v1/me/lists/${WANT_TO_GO.list_id}/items/n1`]: noContent,
      "/api/v1/cities/2735943": PORTO_DETAIL,
      "/api/v1/restaurants/n1": restaurantDetail(TASCA),
    });
    renderWithQuery(<App />);

    expect(await screen.findByRole("heading", { level: 1, name: "My lists" })).toBeInTheDocument();
    const nav = await screen.findByRole("navigation", { name: "Your lists" });
    await waitFor(() =>
      expect(
        within(within(nav).getByRole("list"))
          .getAllByRole("button")
          .map((b) => b.textContent),
      ).toEqual(["Want to go0", "Lisbon trip1"]),
    );
    expect(await screen.findByText("Tasca A")).toBeInTheDocument();
    expect(screen.getByText("Portuguese · Porto")).toBeInTheDocument();
    expect(screen.getByText("No longer listed")).toBeInTheDocument();

    const [first] = screen.getAllByRole("listitem").filter((item) => item.className === "saved-item");
    await user.click(within(first as HTMLElement).getByRole("button", { name: "Remove" }));
    await waitFor(() =>
      expect(writeCall(fetchMock, "DELETE", `/api/v1/me/lists/${WANT_TO_GO.list_id}/items/n1`)).toBeDefined(),
    );

    await user.click(screen.getByRole("button", { name: "Show on map" }));
    expect(window.location.search).toBe("?city=2735943&restaurant=n1");
  });

  it("asks visitors to sign in", async () => {
    window.history.replaceState(null, "", "/?page=lists");
    mockApi(signedOutRoutes());
    renderWithQuery(<App />);
    expect(await screen.findByText(/Sign in to see your Want to go list/)).toBeInTheDocument();
  });
});

describe("Account page", () => {
  it("renames the user and deletes the account after confirmation", async () => {
    window.history.replaceState(null, "", "/?page=account");
    const user = userEvent.setup();
    const fetchMock = mockApi({
      ...signedInRoutes(),
      "PATCH /api/v1/me": (_url: URL, init?: RequestInit) => ({
        ...ANA,
        display_name: (JSON.parse(String(init?.body)) as { display_name: string }).display_name,
      }),
      "DELETE /api/v1/me": noContent,
    });
    renderWithQuery(<App />);

    const name = await screen.findByLabelText("Display name");
    await user.clear(name);
    await user.type(name, "Ana S.");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Saved.");
    expect(screen.getByText("Google")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Delete account…" }));
    expect(writeCall(fetchMock, "DELETE", "/api/v1/me")).toBeUndefined(); // nothing until confirmed
    await user.click(screen.getByRole("button", { name: "Yes, delete my account" }));
    await waitFor(() => expect(writeCall(fetchMock, "DELETE", "/api/v1/me")).toBeDefined());
    expect(await screen.findByRole("heading", { level: 1, name: "FoodieAdvisor" })).toBeInTheDocument();
    expect(window.location.search).toBe("");
  });
});

describe("failed sign-in", () => {
  it("explains it on the landing page and cleans the URL", async () => {
    window.history.replaceState(null, "", "/?signin=failed");
    mockApi({ ...signedOutRoutes(), "/api/v1/me": () => jsonResponse({ detail: "sign in required" }, 401) });
    renderWithQuery(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Sign-in didn't complete");
    expect(window.location.search).toBe("");
  });
});
