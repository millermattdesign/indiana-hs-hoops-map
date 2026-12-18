import json
import re
from datetime import datetime
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

# John Harrell's Boys Basketball Hub & Scoreboard
HUB_URL = "https://indianahsbasketball.homestead.com/boys.html"
CANDIDATE_URLS = [
    "https://scoreboard.homestead.com/boys/scores.htm",
    "https://scoreboard.homestead.com/boys/schedule.htm",
    "https://scoreboard.homestead.com/boys/teams.htm",
    HUB_URL,
]
OUTPUT_FILE = "games_2026_27.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; IndianaHSHoopsMap/1.0)"}

# Words that indicate a layout cell / header rather than a real team name
BAD_WORDS = ("score", "schedule", "teams", "ranking", "home", "visitor", "away", "date")


def is_valid_team_name(text: str) -> bool:
    """Reject empty cells, giant layout-table dumps, and header labels."""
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
    """Convert dates like '12/18' or 'Dec 18' to 'YYYY-MM-DD' when possible."""
    raw = raw_date.strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}$", raw):
        return raw

    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%m/%d", "%b %d, %Y", "%b %d"):
        try:
            dt = datetime.strptime(raw, fmt)
            if dt.year == 1900:
                # 2026-27 season: Nov/Dec = 2026, Jan-Mar = 2027
                year = 2026 if dt.month >= 10 else 2027
                dt = dt.replace(year=year)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue

    return datetime.utcnow().strftime("%Y-%m-%d")


def parse_schedule_rows(soup: BeautifulSoup) -> list:
    """Extract clean game rows without flattening nested layout tables."""
    games = []
    seen = set()

    for table in soup.find_all("table"):
        for row in table.find_all("tr", recursive=False):
            cols = [
                td.get_text(" ", strip=True)
                for td in row.find_all("td", recursive=False)
            ]
            if len(cols) < 3:
                continue

            # Common 3-column format: [Away, Home, Time/Result]
            away, home, info = cols[0], cols[1], cols[2]
            date_str = datetime.utcnow().strftime("%Y-%m-%d")

            # Common 4+ column format: [Date, Away, Home, Time/Result]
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

            games.append({
                "date": date_str,
                "away": away,
                "home": home,
                "time": info if not re.search(r"\b\d+-\d+\b", info) else "FINAL",
                "result": info if re.search(r"\b\d+-\d+\b", info) else None,
                "tag": "Live Sync",
                "scraped_at": datetime.utcnow().isoformat() + "Z",
            })

    return games


def fetch_games():
    games = []
    source_used = HUB_URL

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

            # Print sample links so we can pinpoint the exact schedule page if needed
            links = []
            for a in soup.find_all("a", href=True):
                text = a.get_text(" ", strip=True)
                href = urljoin(target_url, a["href"])
                if any(k in (text + href).lower() for k in ("sched", "score", "daily", "game")):
                    links.append(f"{text} -> {href}")
            if links:
                print("  Sample links found on page:")
                for item in links[:12]:
                    print("   ", item)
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
