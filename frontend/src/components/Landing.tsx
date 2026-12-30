import type { City } from "../api/types";
import { AccountMenu } from "./AccountMenu";
import { LocationPicker } from "./LocationPicker";
import type { Navigation } from "./PageHeader";

interface Props {
  nav: Navigation;
  onSelectCity: (city: City) => void;
  /** Shown above the search field, e.g. when a shared link pointed to an unknown city. */
  notice?: string | null;
}

/** Front page: brand, tagline and the city search field, centred over a full-screen photo. */
export function Landing({ nav, onSelectCity, notice }: Props) {
  return (
    <div className="landing">
      <div className="landing-account">
        <AccountMenu tone="on-photo" onOpenLists={nav.onOpenLists} onOpenAccount={nav.onOpenAccount} />
      </div>
      <main className="landing-content">
        <h1 className="brand-title">FoodieAdvisor</h1>
        <p className="brand-tagline">Traditional restaurants close to you</p>
        {notice && (
          <p className="landing-notice" role="alert">
            {notice}
          </p>
        )}
        <LocationPicker variant="hero" selectedCity={null} onSelectCity={onSelectCity} autoFocus />
      </main>
      <footer className="landing-credits">
        City data ©{" "}
        <a href="https://www.geonames.org" target="_blank" rel="noopener noreferrer">
          GeoNames
        </a>{" "}
        · Photo by{" "}
        <a
          href="https://unsplash.com/photos/a-black-plate-sitting-on-top-of-a-table-xQl9hgWIpDY"
          target="_blank"
          rel="noopener noreferrer"
        >
          Blunimo Digital
        </a>{" "}
        on Unsplash
      </footer>
    </div>
  );
}
