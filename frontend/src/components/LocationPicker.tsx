import { useQuery } from "@tanstack/react-query";
import { useId, useState, type KeyboardEvent } from "react";
import { fetchCities } from "../api/client";
import type { City } from "../api/types";
import { useDebouncedValue } from "../hooks/useDebouncedValue";

interface Props {
  selectedCity: City | null;
  onSelectCity: (city: City) => void;
  /** "hero": large centred field on the landing page. "compact": inline field in the map header. */
  variant?: "hero" | "compact";
  autoFocus?: boolean;
}

/** Accessible city autocomplete (ARIA combobox pattern). */
export function LocationPicker({ selectedCity, onSelectCity, variant = "compact", autoFocus = false }: Props) {
  const [text, setText] = useState(selectedCity?.label ?? "");
  const [syncedLabel, setSyncedLabel] = useState(selectedCity?.label);
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const listId = useId();

  // When the selected city changes from outside (URL, Back/Forward, header search), show its label.
  if (selectedCity?.label !== syncedLabel) {
    setSyncedLabel(selectedCity?.label);
    setText(selectedCity?.label ?? "");
  }

  // Typing the selected label back is not a search; show the top cities instead.
  const searchTerm = text === selectedCity?.label ? "" : text.trim();
  const debouncedTerm = useDebouncedValue(searchTerm, 250);
  const cities = useQuery({
    queryKey: ["cities", debouncedTerm],
    queryFn: ({ signal }) => fetchCities({ q: debouncedTerm || undefined, limit: 10 }, signal),
    enabled: open,
    staleTime: 5 * 60_000,
  });
  // While the debounce is pending, the cached list belongs to an older term. Hide it so that
  // Enter or a click cannot pick a city that does not match what was typed.
  const settled = searchTerm === debouncedTerm;
  const options = settled ? (cities.data ?? []) : [];
  const searching = !settled || cities.isPending;

  function choose(city: City) {
    onSelectCity(city);
    setText(city.label);
    setOpen(false);
    setActiveIndex(-1);
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setOpen(true);
      setActiveIndex((index) => Math.min(index + 1, options.length - 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((index) => Math.max(index - 1, 0));
    } else if (event.key === "Enter") {
      const city = options[activeIndex] ?? (options.length === 1 ? options[0] : undefined);
      if (open && city) {
        event.preventDefault();
        choose(city);
      }
    } else if (event.key === "Escape") {
      // Keep the typed text; only close the list.
      event.preventDefault();
      setOpen(false);
      setActiveIndex(-1);
    }
  }

  const activeOption = options[activeIndex];

  return (
    <div className={`location-picker ${variant}`} role="search">
      <div className="combobox">
        <label htmlFor={`${listId}-input`} className="visually-hidden">
          City
        </label>
        <input
          id={`${listId}-input`}
          type="text"
          role="combobox"
          autoComplete="off"
          placeholder={variant === "hero" ? "Which city? Try Porto or Lisboa" : "Search another city"}
          autoFocus={autoFocus}
          aria-autocomplete="list"
          aria-expanded={open}
          aria-controls={listId}
          aria-activedescendant={open && activeOption ? `${listId}-${activeOption.city_id}` : undefined}
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            setOpen(true);
            setActiveIndex(-1);
          }}
          // Focus alone (e.g. autofocus on the landing page) does not open the list; a click,
          // typing or ArrowDown does.
          onFocus={(event) => event.target.select()}
          onClick={() => setOpen(true)}
          onBlur={() => setOpen(false)}
          onKeyDown={onKeyDown}
        />
        {open && (
          <ul id={listId} role="listbox" className="options" aria-label="Cities">
            {searching && <li className="option-status">Searching…</li>}
            {settled && cities.isError && <li className="option-status">Could not load cities</li>}
            {settled && cities.isSuccess && options.length === 0 && (
              <li className="option-status">No matching cities</li>
            )}
            {options.map((city, index) => (
              <li
                key={city.city_id}
                id={`${listId}-${city.city_id}`}
                role="option"
                aria-selected={index === activeIndex}
                className={index === activeIndex ? "option active" : "option"}
                // mousedown keeps focus in the input so onBlur does not close the list first
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => choose(city)}
              >
                <span>{city.label}</span>
                <span className="muted">{cityCountLabel(city)}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function cityCountLabel(city: City): string | number {
  if (city.restaurant_count > 0) return city.restaurant_count;
  return city.collected ? "no restaurants" : "not collected yet";
}
