import type { City } from "../api/types";
import { LocationPicker } from "./LocationPicker";

interface Props {
  onSelectCity: (city: City) => void;
  /** Shown above the search field, e.g. when a shared link pointed to an unknown city. */
  notice?: string | null;
}

/** Front page: brand, tagline and the city search field, centred over a full-screen photo. */
export function Landing({ onSelectCity, notice }: Props) {
  return (
    <div className="landing">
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
