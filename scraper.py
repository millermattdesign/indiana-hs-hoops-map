import json
import re
import ssl
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter

TEAMS_INDEX_URL = "https://scoreboard.homestead.com/boys/teams.htm"
OUTPUT_FILE = "games_2026_27.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Referer": "https://indianahsbasketball.homestead.com/",
}

MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4,
    "nov": 11, "dec": 12,
}


class LegacySSLAdapter(HTTPAdapter):
    """Allow older/strict-EOF TLS servers like Homestead."""
    def init_poolmanager(self, *args, **kwargs):
        ctx = ssl.create_default_context()
        ctx.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
        kwargs["ssl_context"] = ctx
        return super().init_poolmanager(*args, **kwargs)


def make_session() -> requests.Session:
    s = requests.Session()
    s.mount("https://", LegacySSLAdapter())
    return s


SESSION = make_session()


def safe_get(url: str, headers=None, timeout: int = 20, retries: int = 3) -> requests.Response:
    """Fetch a URL with browser headers, retries, and HTTP fallback."""
    last_err = None
    urls_to_try = [url]
    if url.startswith("https://"):
        urls_to_try.append("http://" + url[len("https://"):])

    for target_url in urls_to_try:
        for attempt in range(1, retries + 1):
            try:
                resp = SESSION.get(target_url, headers=headers, timeout=timeout)
                resp.raise_for_status()
                return resp
            except (
                requests.exceptions.HTTPError,
                requests.exceptions.SSLError,
                requests.exceptions.ConnectionError,
                requests.exceptions.Timeout,
            ) as e:
                last_err = e
                print(f"[Attempt {attempt}/{retries}] Failed {target_url}: {e}")
                time.sleep(2 * attempt)
    raise last_err


def parse_season_date(raw: str) -> str | None:
    """Turn 'Nov. 25' or 'Feb 6' into '2026-11-25' or '2027-02-06'."""
    m = re.match(r"^(Nov|Dec|Jan|Feb|Mar|Apr)\.?\s+(\d{1,2})\b", raw.strip(), re.I)
    if not m:
        return None
    month = MONTH_MAP[m.group(1).lower()]
    day = int(m.group(2))
    year = 2026 if month >= 10 else 2027
    try:
        return datetime(year, month, day).strftime("%Y-%m-%d")
    except ValueError:
        return None


def clean_team_name(name: str) -> str:
    """Strip class tags like '4A', '3A', '2A', '1A' from the end of team names."""
    name = re.sub(r"\s+[1-4]A\s*$", "", name.strip())
    return re.sub(r"\s+", " ", name).strip()


def fetch_team_links() -> list[tuple[str, str]]:
    """Return list of (team_name, full_url) from John Harrell's teams.htm index."""
    resp = safe_get(TEAMS_INDEX_URL, headers=HEADERS, timeout=20, retries=3)
    soup = BeautifulSoup(resp.text, "html.parser")

    teams = []
    seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "logs" not in href.lower() or not href.lower().endswith(".htm"):
            continue
        name = clean_team_name(a.get_text(" ", strip=True))
        full_url = urljoin(TEAMS_INDEX_URL, href)
        if name and full_url not in seen:
            seen.add(full_url)
            teams.append((name, full_url))
    return teams


def scrape_team_page(team_name: str, url: str) -> list[dict]:
    """Parse every game (past and upcoming) from one school's season log page."""
    try:
        resp = safe_get(url, headers=HEADERS, timeout=15, retries=2)
    except Exception:
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    games = []

    for row in soup.find_all("tr"):
        cols = [td.get_text(" ", strip=True) for td in row.find_all("td")]
        if len(cols) < 2:
            continue

        date_str = parse_season_date(cols[0])
        if not date_str:
            continue

        # Identify home/away marker ("at", "N" for neutral, or blank for home)
        idx = 1
        location_marker = ""
        if idx < len(cols) and cols[idx].lower() in ("at", "@", "n", "vs", "vs."):
            location_marker = cols[idx].lower()
            idx += 1

        if idx >= len(cols):
            continue

        opponent = clean_team_name(cols[idx])
        if not opponent or opponent.lower() == team_name.lower():
            continue

        # Decide away vs home
        if location_marker in ("at", "@"):
            away, home = team_name, opponent
        else:
            away, home = opponent, team_name

        # Look for a score pair (e.g., W, 76, 29) in the remaining columns
        rest_text = " ".join(cols[idx + 1 :])
        result_str = None
        time_str = "TBD"

        score_match = re.search(r"\b([WL])\s*,?\s*(\d{1,3})\s*[-, ]\s*(\d{1,3})\b", rest_text)
        if score_match:
            w_l, s1, s2 = score_match.group(1), score_match.group(2), score_match.group(3)
            # s1 is this team's score, s2 is opponent's score
            if away == team_name:
                result_str = f"{s1}-{s2}"
            else:
                result_str = f"{s2}-{s1}"
            time_str = "FINAL"
        else:
            time_match = re.search(r"\b(\d{1,2}:\d{2}\s*(?:AM|PM)?)\b", rest_text, re.I)
            if time_match:
                time_str = time_match.group(1).upper()

        games.append({
            "date": date_str,
            "away": away,
            "home": home,
            "time": time_str,
            "result": result_str,
            "tag": "Neutral" if location_marker == "n" else "Live Sync",
        })

    return games


def fetch_all_season_games():
    start = time.time()
    try:
        teams = fetch_team_links()
    except Exception as e:
        print(f"Could not fetch teams.htm ({e}) — keeping existing {OUTPUT_FILE} intact.")
        return

    print(f"Found {len(teams)} team schedule pages on teams.htm")

    all_games = []
    seen = set()

    # Fetch 12 team pages at a time so the full ~400 teams finish quickly
    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = {pool.submit(scrape_team_page, name, url): name for name, url in teams}
        for future in as_completed(futures):
            for g in future.result():
                # Deduplicate regardless of which team's page we read first
                pair = tuple(sorted([g["away"].lower(), g["home"].lower()]))
                key = (g["date"], pair[0], pair[1])
                if key in seen:
                    continue
                seen.add(key)
                all_games.append(g)

    # Sort chronologically by date, then home team
    all_games.sort(key=lambda x: (x["date"], x["home"].lower()))

    elapsed = round(time.time() - start, 1)
    print(f"Parsed {len(all_games)} unique full-season games across {len(teams)} teams in {elapsed}s")

    if not all_games:
        print("0 games parsed — keeping existing games_2026_27.json intact.")
        return

    payload = {
        "last_updated": datetime.utcnow().isoformat() + "Z",
        "source": TEAMS_INDEX_URL,
        "team_count": len(teams),
        "count": len(all_games),
        "games": all_games,
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print(f"Saved {len(all_games)} games to {OUTPUT_FILE}")
    for g in all_games[:5]:
        print(f"  {g['date']}: {g['away']} at {g['home']} ({g['result'] or g['time']})")


if __name__ == "__main__":
    fetch_all_season_games()
