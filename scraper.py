import json
import re
from datetime import datetime
import requests
from bs4 import BeautifulSoup

CANDIDATE_URLS = [
    "https://scoreboard.homestead.com/boys/daysked.htm",
    "https://scoreboard.homestead.com/files/boysscores1.htm",
]
OUTPUT_FILE = "games_2026_27.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; IndianaHSHoopsMap/1.0)"}

BAD_WORDS = ("score", "schedule", "teams", "ranking", "home", "visitor", "away", "date")


def is_valid_team_name(text: str) -> bool:
    if not text:
        return False
    if len(text) < 2 or len(text) > 45:
        return False
    if not any(ch.isalpha() for ch in text):
        return False
    if text.lower().strip() in BAD_WORDS:
        return False
    return True


def normalize_date(raw_date: str) -> str:
    raw = raw_date.strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}$", raw):
        return raw

    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%m/%d", "%b %d, %Y", "%b %d", "%B %d"):
        try:
            dt = datetime.strptime(raw, fmt)
            if dt.year == 1900:
                year = 2026 if dt.month >= 10 else 2027
                dt = dt.replace(year=year)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue

    return datetime.utcnow().strftime("%Y-%m-%d")


def parse_schedule_rows(soup: BeautifulSoup) -> list:
    games = []
    seen = set()

    # 1. Try standard table rows
    for table in soup.find_all("table"):
        for row in table.find_all("tr", recursive=False):
            cols = [
                td.get_text(" ", strip=True)
                for td in row.find_all("td", recursive=False)
            ]
            if len(cols) < 3:
                continue

            away, home, info = cols[0], cols[1], cols[2]
            date_str = datetime.utcnow().strftime("%Y-%m-%d")

            if len(cols) >= 4 and re.search(r"\d", cols[0]):
                date_str = normalize_date(cols[0])
                away, home, info = cols[1], cols[2], cols[3]

            if not (is_valid_team_name(away) and is_valid_team_name(home)):
                continue
            if away.lower() == home.lower():
                continue

            key = (date_str, away.lower(), home.lower())
            if key in seen:
                continue
            seen.add(key)

            has_score = bool(re.search(r"\b\d+-\d+\b", info))
            games.append({
                "date": date_str,
                "away": away,
                "home": home,
                "time": "FINAL" if has_score else info,
                "result": info if has_score else None,
                "tag": "Live Sync",
                "scraped_at": datetime.utcnow().isoformat() + "Z",
            })

    return games


def fetch_games():
    games = []
    source_used = CANDIDATE_URLS[0]

    for target_url in CANDIDATE_URLS:
        try:
            response = requests.get(target_url, headers=HEADERS, timeout=20)
            if response.status_code != 200:
                print(f"Skipped {target_url} (HTTP {response.status_code})")
                continue

            soup = BeautifulSoup(response.text, "html.parser")
            found = parse_schedule_rows(soup)
            print(
                f"Checked {target_url} ({len(response.text)} bytes) | "
                f"Clean game rows parsed: {len(found)}"
            )

            if found:
                games = found
                source_used = target_url
                break

            # Print a short sample of the page's text so we can see its exact layout
            lines = [line.strip() for line in soup.get_text("\n").splitlines() if line.strip()]
            print(f"  Sample lines from {target_url}:")
            for line in lines[:25]:
                print("   ", line)
        except Exception as exc:
            print(f"Error fetching {target_url}: {exc}")

    if not games:
        print("0 valid game rows found — keeping existing games_2026_27.json intact.")
        return

    payload = {
        "last_updated": datetime.utcnow().isoformat() + "Z",
        "source": source_used,
        "count": len(games),
        "games": games,
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print(f"Saved {len(games)} clean games to {OUTPUT_FILE}")


if __name__ == "__main__":
    fetch_games()
