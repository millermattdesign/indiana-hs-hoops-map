import json
from datetime import datetime
import requests
from bs4 import BeautifulSoup

# John Harrell's Boys Basketball Hub
URL = "https://indianahsbasketball.homestead.com/boys.html"
OUTPUT_FILE = "games_2026_27.json"


def fetch_games():
    """Fetch schedule/score rows from John Harrell's hub and export to JSON."""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; IndianaHSHoopsMap/1.0)"}
    response = requests.get(URL, headers=headers, timeout=20)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    games = []

    # Parse schedule/score table rows from John Harrell's page.
    # (Selectors can be adjusted anytime if the site layout changes.)
    for row in soup.select("table tr"):
        cols = [td.get_text(" ", strip=True) for td in row.find_all("td")]
        if len(cols) >= 3 and any(ch.isalpha() for ch in cols[0]):
            games.append({
                "away": cols[0],
                "home": cols[1],
                "info": cols[2],
                "scraped_at": datetime.utcnow().isoformat() + "Z"
            })

    # Package metadata alongside the games list for the map's live-sync badge
    payload = {
        "last_updated": datetime.utcnow().isoformat() + "Z",
        "source": URL,
        "count": len(games),
        "games": games
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print(f"Saved {len(games)} rows to {OUTPUT_FILE}")


if __name__ == "__main__":
    fetch_games()
