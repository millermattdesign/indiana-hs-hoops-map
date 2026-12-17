import json
from datetime import datetime
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

# John Harrell's Boys Basketball Hub & Scoreboard
URL = "https://indianahsbasketball.homestead.com/boys.html"
SCOREBOARD_URLS = [
    "https://scoreboard.homestead.com/boys/teams.htm",
    "https://indianahsbasketball.homestead.com/boys.html",
]
OUTPUT_FILE = "games_2026_27.json"


def parse_table_rows(soup):
    """Extract candidate game/schedule rows from any HTML table."""
    games = []
    for row in soup.select("table tr"):
        cols = [td.get_text(" ", strip=True) for td in row.find_all("td")]
        if len(cols) >= 3 and any(ch.isalpha() for ch in cols[0]):
            games.append({
                "away": cols[0],
                "home": cols[1],
                "info": cols[2],
                "scraped_at": datetime.utcnow().isoformat() + "Z"
            })
    return games


def fetch_games():
    """Fetch schedule/score rows from John Harrell's pages and export to JSON."""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; IndianaHSHoopsMap/1.0)"}
    games = []
    source_used = URL

    for target_url in SCOREBOARD_URLS:
        try:
            response = requests.get(target_url, headers=headers, timeout=20)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")
            tables = soup.select("table")
            found = parse_table_rows(soup)
            print(f"Checked {target_url} ({len(response.text)} bytes) | Tables: {len(tables)} | Rows parsed: {len(found)}")

            if found:
                games = found
                source_used = target_url
                break

            # Print first 15 schedule/score links to help pinpoint the exact daily schedule URL
            links = []
            for a in soup.find_all("a", href=True):
                text = a.get_text(" ", strip=True)
                href = urljoin(target_url, a["href"])
                if any(k in (text + href).lower() for k in ("sched", "score", "daily", "game", "boy")):
                    links.append(f"{text} -> {href}")
            if links:
                print("Sample links found on page:")
                for item in links[:15]:
                    print("  ", item)
        except Exception as exc:
            print(f"Error fetching {target_url}: {exc}")

    # Never overwrite an existing games_2026_27.json with 0 rows
    if not games:
        print("0 rows found — keeping existing games_2026_27.json intact.")
        return

    # Package metadata alongside the games list for the map's live-sync badge
    payload = {
        "last_updated": datetime.utcnow().isoformat() + "Z",
        "source": source_used,
        "count": len(games),
        "games": games
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print(f"Saved {len(games)} rows to {OUTPUT_FILE}")


if __name__ == "__main__":
    fetch_games()
