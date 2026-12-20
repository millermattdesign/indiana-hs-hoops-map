import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

HUB_URLS = [
    "https://indianahsbasketball.homestead.com/boys.html",
    "https://scoreboard.homestead.com/boys/teams.htm#load",
]
GAMES_FILE = Path("games_2026_27.json")

# Optional: add manual overrides ONLY when Harrell's page doesn't list a host clearly
MANUAL_HOST_OVERRIDES = {
    "tny95": {"tag": "Wabash Valley Classic", "host": "Terre Haute North"},
}

MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


def normalize_key(text: str) -> str:
    text = re.sub(r"\b(high school|hs|1A|2A|3A|4A)\b", "", str(text or ""), flags=re.I)
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def infer_season_year(month: int, default_start_year: int = 2026) -> int:
    """Maps Nov/Dec to the season start year and Jan-Apr to the following year."""
    return default_start_year if month >= 11 else default_start_year + 1


def extract_dates_from_text(page_text: str) -> set[str]:
    """Extracts YYYY-MM-DD dates mentioned on Harrell's rendered tournament page."""
    dates = set()

    # Format 1: M/D/YYYY or M/D/YY or M/D
    for m in re.finditer(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", page_text):
        month, day, year_str = int(m.group(1)), int(m.group(2)), m.group(3)
        if not (1 <= month <= 12 and 1 <= day <= 31):
            continue
        if year_str:
            year = int(year_str)
            if year < 100:
                year += 2000
        else:
            year = infer_season_year(month)
        try:
            dates.add(datetime(year, month, day).strftime("%Y-%m-%d"))
        except ValueError:
            pass

    # Format 2: "Dec. 26", "December 27, 2026", "Jan 2"
    month_pat = r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+(\d{1,2})(?:,\s*(\d{4}))?\b"
    for m in re.finditer(month_pat, page_text, flags=re.I):
        month_name = m.group(1).lower().rstrip(".")
        month = MONTH_MAP.get(month_name)
        day = int(m.group(2))
        year = int(m.group(3)) if m.group(3) else infer_season_year(month)
        try:
            dates.add(datetime(year, month, day).strftime("%Y-%m-%d"))
        except ValueError:
            pass

    return dates


def discover_tournament_urls(page) -> list[str]:
    """Scans John Harrell's hub pages and collects every unique tny*.htm URL."""
    found = {}
    for hub_url in HUB_URLS:
        try:
            print(f"Scanning {hub_url} for tournament links ...")
            page.goto(hub_url, wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(1200)
            soup = BeautifulSoup(page.content(), "html.parser")

            for a in soup.find_all("a", href=True):
                href = a["href"].strip()
                m = re.search(r"(tny\d+)\.htm", href, flags=re.I)
                if m:
                    tny_id = m.group(1).lower()
                    full_url = urljoin(hub_url, href)
                    if "#load" not in full_url:
                        full_url = full_url.split("#")[0] + "#load"
                    found[tny_id] = full_url
        except Exception as e:
            print(f"  !! Could not scan {hub_url}: {e}")

    for tny_id in MANUAL_HOST_OVERRIDES:
        found.setdefault(tny_id, f"https://scoreboard.homestead.com/boys/{tny_id}.htm#load")

    urls = sorted(found.values())
    print(f"Discovered {len(urls)} tournament page(s).")
    return urls


def extract_host_from_text(page_text: str) -> str | None:
    """Pulls the host school/venue from John Harrell's rendered tournament header."""
    patterns = [
        r"(?:Host|Hosted by|Site|Location)\s*:\s*([A-Za-z0-9 .'\-&]+)",
        r"\bat\s+([A-Z][A-Za-z0-9 .'\-&]{2,40}(?:Fieldhouse|Arena|Gymnasium|Gym|High School|Center|Coliseum))",
    ]
    for pat in patterns:
        m = re.search(pat, page_text, flags=re.I)
        if m:
            return m.group(1).strip(" .,-|")
    return None


def scrape_tournament_page(page, url: str) -> dict:
    """Renders a single tny*.htm#load page and extracts title, host, teams, and dates."""
    tny_id_match = re.search(r"(tny\d+)\.htm", url, flags=re.I)
    tny_id = tny_id_match.group(1).lower() if tny_id_match else "unknown"

    page.goto(url, wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(1200)

    soup = BeautifulSoup(page.content(), "html.parser")
    text = soup.get_text("\n", strip=True)

    heading = soup.find(["h1", "h2", "h3"])
    title = heading.get_text(" ", strip=True) if heading else (
        soup.title.string.strip() if soup.title and soup.title.string else tny_id
    )

    host = extract_host_from_text(text)
    dates = extract_dates_from_text(text)

    if tny_id in MANUAL_HOST_OVERRIDES:
        title = MANUAL_HOST_OVERRIDES[tny_id].get("tag") or title
        host = MANUAL_HOST_OVERRIDES[tny_id].get("host") or host

    team_names = set()
    for a in soup.find_all("a", href=True):
        if "team" in a["href"].lower() or "teams.htm" in a["href"].lower():
            tname = a.get_text(" ", strip=True)
            if tname and len(tname) > 2:
                team_names.add(normalize_key(tname))

    return {
        "tny_id": tny_id,
        "url": url,
        "title": title,
        "host": host,
        "host_key": normalize_key(host) if host else None,
        "teams": team_names,
        "dates": dates,
    }


def main():
    if not GAMES_FILE.exists():
        print(f"Could not find {GAMES_FILE}")
        return

    data = json.loads(GAMES_FILE.read_text(encoding="utf-8"))
    games = data if isinstance(data, list) else data.get("games", [])

    tournaments = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        tournament_urls = discover_tournament_urls(page)

        for url in tournament_urls:
            print(f"Scraping {url} ...")
            try:
                info = scrape_tournament_page(page, url)
                print(
                    f"  -> {info['title']} | Host: {info['host']} | "
                    f"Teams: {len(info['teams'])} | Dates: {len(info['dates'])}"
                )
                tournaments.append(info)
            except Exception as e:
                print(f"  !! Failed on {url}: {e}")

        browser.close()

    updated_count = 0
    for g in games:
        away_k = normalize_key(g.get("away", ""))
        home_k = normalize_key(g.get("home", ""))
        game_date = str(g.get("date", "")).strip()
        tag_str = str(g.get("tag", "")).lower()

        for t in tournaments:
            tag_match = t["title"].lower() in tag_str or t["tny_id"] in tag_str
            teams_match = len(t["teams"]) >= 2 and away_k in t["teams"] and home_k in t["teams"]

            # Require the game date to match the tournament's dates when dates were found
            date_ok = (not t["dates"]) or (game_date in t["dates"])

            if tag_match or (teams_match and date_ok):
                g["tag"] = t["title"]
                if t["host_key"]:
                    g["venue"] = t["host_key"]
                    g["host_name"] = t["host"]
                updated_count += 1
                break

    if isinstance(data, dict):
        data["games"] = games
    else:
        data = games

    GAMES_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"Done! Updated {updated_count} game entries in {GAMES_FILE}.")


if __name__ == "__main__":
    main()
