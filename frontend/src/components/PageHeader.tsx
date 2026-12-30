import type { City } from "../api/types";
import { AccountMenu } from "./AccountMenu";
import { LocationPicker } from "./LocationPicker";

export interface Navigation {
  onHome: () => void;
  onSelectCity: (city: City) => void;
  onOpenLists: () => void;
  onOpenAccount: () => void;
}

/** Header shared by the map and account pages: brand (home), city search, account menu. */
export function PageHeader({ nav, city = null }: { nav: Navigation; city?: City | null }) {
  return (
    <header className="app-header">
      <button type="button" className="brand-link" onClick={nav.onHome} aria-label="FoodieAdvisor home">
        <span className="brand-name">FoodieAdvisor</span>
        <span className="tagline">Traditional restaurants close to you</span>
      </button>
      <div className="header-actions">
        <LocationPicker variant="compact" selectedCity={city} onSelectCity={nav.onSelectCity} />
        <AccountMenu onOpenLists={nav.onOpenLists} onOpenAccount={nav.onOpenAccount} />
      </div>
    </header>
  );
}
