import json
import re
from datetime import datetime, timedelta
import requests
from bs4 import BeautifulSoup

SCORES_URL = "https://scoreboard.homestead.com/files/boysscores1.htm"
OUTPUT_FILE = "games_2026_27.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; IndianaHSHoopsMap/1.0)"}

DAYS_MAP = {
    "MONDAY": 0,
    "TUESDAY": 1,
    "WEDNESDAY": 2,
    "THURSDAY": 3,
    "FRIDAY": 4,
    "SATURDAY": 5,
    "SUNDAY": 6,
}


def resolve_weekday_date(day_name: str) -> str:
    """Turn 'THURSDAY' into the most recent matching YYYY-MM-DD date."""
    today = datetime.now()
    target_wd = DAYS_MAP.get(day_name.upper())
    if target_wd is None:
        return today.strftime("%Y-%m-%d")
    delta = (today.weekday() - target_wd) % 7
    dt = today - timedelta(days=delta)
    return dt.strftime("%Y-%m-%d")


def is_score(text: str) -> bool:
    return bool(re.match(r"^\d{1,3}$", text.strip()))


def is_team_name(text: str) -> bool:
    t = text.strip()
    if len(t) < 2 or len(t) > 45:
        return False
    if is_score(t):
        return False
    if t.upper() in DAYS_MAP:
        return False
    skip = (
        "MOBILE LIST",
        "POST SCORES",
        "PREDICTIONS",
        "GIRLS' SCORES",
        "LAST UPDATED",
        "ALL TIMES",
        "BOYS' BASKETBALL",
        "INDIANA HIGH SCHOOL SCORES",
    )
    if any(t.upper().startswith(s) for s in skip):
        return False
    return any(ch.isalpha() for ch in t)


def parse_boys_scores(html_text: str) -> list:
    soup = BeautifulSoup(html_text, "html.parser")
    lines = [line.strip() for line in soup.get_text("\n").splitlines() if line.strip()]

    games = []
    seen = set()
    current_date = datetime.now().strftime("%Y-%m-%d")

    i = 0
    while i < len(lines):
        line = lines[i]

        # Update date whenever we hit a day header like THURSDAY
        if line.upper() in DAYS_MAP:
            current_date = resolve_weekday_date(line)
            i += 1
            continue

        # Pattern 1: [Team 1, Score 1, Team 2, Score 2]
        if (
            i + 3 < len(lines)
            and is_team_name(lines[i])
            and is_score(lines[i + 1])
            and is_team_name(lines[i + 2])
            and is_score(lines[i + 3])
        ):
            away, away_score = lines[i], lines[i + 1]
            home, home_score = lines[i + 2], lines[i + 3]
            result_str = f"{away_score}-{home_score}"
            key = (current_date, away.lower(), home.lower())
            if key not in seen:
                seen.add(key)
                games.append({
                    "date": current_date,
                    "away": away,
                    "home": home,
                    "time": "FINAL",
                    "result": result_str,
                    "tag": "Live Sync",
                    "scraped_at": datetime.utcnow().isoformat() + "Z",
                })
            i += 4
            continue

        # Pattern 2: [Team 1, Team 2, Time/Status] for upcoming games without scores yet
        if (
            i + 2 < len(lines)
            and is_team_name(lines[i])
            and is_team_name(lines[i + 1])
            and re.search(r"(\d:\d{2}|PM|AM|EST|CST|TBD|PPD)", lines[i + 2], re.I)
        ):
            away, home, game_time = lines[i], lines[i + 1], lines[i + 2]
            key = (current_date, away.lower(), home.lower())
            if key not in seen:
                seen.add(key)
                games.append({
                    "date": current_date,
                    "away": away,
                    "home": home,
                    "time": game_time,
                    "result": None,
                    "tag": "Live Sync",
                    "scraped_at": datetime.utcnow().isoformat() + "Z",
                })
            i += 3
            continue

        i += 1

    return games


def fetch_games():
    response = requests.get(SCORES_URL, headers=HEADERS, timeout=20)
    response.raise_for_status()

    games = parse_boys_scores(response.text)
    print(f"Checked {SCORES_URL} ({len(response.text)} bytes) | Clean games parsed: {len(games)}")

    if not games:
        print("0 games parsed — keeping existing games_2026_27.json intact.")
        return

    payload = {
        "last_updated": datetime.utcnow().isoformat() + "Z",
        "source": SCORES_URL,
        "count": len(games),
        "games": games,
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print(f"Saved {len(games)} clean games to {OUTPUT_FILE}")
    for g in games[:5]:
        print(f"  {g['date']}: {g['away']} vs {g['home']} ({g['result'] or g['time']})")


if __name__ == "__main__":
    fetch_games()
