import json
import os
import re
import time
import requests

GAMES_FILE = "games_2026_27.json"
COORDS_FILE = "school_coords.json"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
HEADERS = {"User-Agent": "IndianaHSHoopsMap/1.0 (school-geocoder)"}


def norm_key(name: str) -> str:
    s = name.strip().lower()
    s = re.sub(r"\b(high school|hs)\b", "", s)
    return re.sub(r"[^a-z0-9]+", "", s)


def load_existing_coords() -> dict:
    if os.path.exists(COORDS_FILE):
        with open(COORDS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_coords(coords: dict):
    with open(COORDS_FILE, "w", encoding="utf-8") as f:
        json.dump(coords, f, indent=2, sort_keys=True)


def geocode_school(school_name: str) -> dict | None:
    # Try "School Name High School, Indiana" first, then "School Name, Indiana"
    queries = [
        f"{school_name} High School, Indiana, USA",
        f"{school_name}, Indiana, USA",
    ]
    for q in queries:
        try:
            resp = requests.get(
                NOMINATIM_URL,
                params={"q": q, "format": "json", "limit": 1},
                headers=HEADERS,
                timeout=15,
            )
            if resp.status_code != 200:
                continue
            results = resp.json()
            if results:
                hit = results[0]
                return {
                    "name": school_name,
                    "lat": round(float(hit["lat"]), 5),
                    "lng": round(float(hit["lon"]), 5),
                    "address": hit.get("display_name", f"{school_name}, Indiana"),
                }
        except Exception as exc:
            print(f"  Error geocoding '{q}': {exc}")
        time.sleep(1.1)
    return None


def main():
    with open(GAMES_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    games = data.get("games", []) if isinstance(data, dict) else data
    unique_names = sorted({g["home"].strip() for g in games if g.get("home")} | {g["away"].strip() for g in games if g.get("away")})
    print(f"Found {len(unique_names)} unique schools in {GAMES_FILE}")

    coords = load_existing_coords()
    print(f"Loaded {len(coords)} existing coordinates from {COORDS_FILE}")

    added = 0
    missed = []

    for idx, name in enumerate(unique_names, 1):
        key = norm_key(name)
        if key in coords:
            continue

        # Skip obvious out-of-state opponents like "St. Francis DeSales (Ill.)"
        if re.search(r"\((Ill|Ky|Ohio|Mich|OH|KY|IL|MI)\.?\)", name, re.I):
            continue

        print(f"[{idx}/{len(unique_names)}] Geocoding: {name}...")
        info = geocode_school(name)
        if info:
            coords[key] = info
            added += 1
            print(f"  -> {info['lat']}, {info['lng']}")
        else:
            missed.append(name)
            print("  -> NOT FOUND")

        # Save progress every 20 schools
        if added > 0 and added % 20 == 0:
            save_coords(coords)

        time.sleep(1.1)

    save_coords(coords)
    print(f"\nDone! Added {added} new schools. Total saved: {len(coords)}")
    if missed:
        print(f"Missed ({len(missed)}): {', '.join(missed[:15])}")


if __name__ == "__main__":
    main()
