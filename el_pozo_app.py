import streamlit as st
import pandas as pd
import requests
from html.parser import HTMLParser

st.set_page_config(
    page_title="EL POZO v2.0 Multi-Sport Model",
    page_icon="🐐",
    layout="wide",
)

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Plus+Jakarta+Sans:wght@600;700&family=JetBrains+Mono:wght@400;500&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }
    h1, h2, h3, .stSubheader {
        font-family: 'Plus Jakarta Sans', sans-serif !important;
        letter-spacing: -0.02em;
    }
    input, .stDataFrame, code {
        font-family: 'JetBrains Mono', monospace !important;
        font-variant-numeric: tabular-nums;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

ESPN_TEAM_URLS = {
    "NBA": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams?limit=50",
    "CBB": "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/teams?groups=50&limit=500",
    "NFL": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams?limit=100",
    "CFB": "https://site.api.espn.com/apis/site/v2/sports/football/college-football/teams?groups=80&limit=500",
}

ESPN_STANDINGS_URLS = {
    "NBA": "https://site.api.espn.com/apis/v2/sports/basketball/nba/standings",
    "NFL": "https://site.api.espn.com/apis/v2/sports/football/nfl/standings",
}

ESPN_STATS_BASE = {
    "NBA": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams",
    "CBB": "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/teams",
    "NFL": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams",
    "CFB": "https://site.api.espn.com/apis/site/v2/sports/football/college-football/teams",
}

TEAMRANKINGS_URLS = {
    "NBA_PACE": "https://www.teamrankings.com/nba/stat/possessions-per-game",
    "CBB_PACE": "https://www.teamrankings.com/ncaa-basketball/stat/possessions-per-game",
    "CBB_PPG": "https://www.teamrankings.com/ncaa-basketball/stat/points-per-game",
    "CBB_OPP": "https://www.teamrankings.com/ncaa-basketball/stat/opponent-points-per-game",
}

NBA_TR_ALIASES = {
    "Atlanta Hawks": "Atlanta",
    "Boston Celtics": "Boston",
    "Brooklyn Nets": "Brooklyn",
    "Charlotte Hornets": "Charlotte",
    "Chicago Bulls": "Chicago",
    "Cleveland Cavaliers": "Cleveland",
    "Dallas Mavericks": "Dallas",
    "Denver Nuggets": "Denver",
    "Detroit Pistons": "Detroit",
    "Golden State Warriors": "Golden State",
    "Houston Rockets": "Houston",
    "Indiana Pacers": "Indiana",
    "LA Clippers": "LA Clippers",
    "Los Angeles Clippers": "LA Clippers",
    "Los Angeles Lakers": "LA Lakers",
    "Memphis Grizzlies": "Memphis",
    "Miami Heat": "Miami",
    "Milwaukee Bucks": "Milwaukee",
    "Minnesota Timberwolves": "Minnesota",
    "New Orleans Pelicans": "New Orleans",
    "New York Knicks": "New York",
    "Oklahoma City Thunder": "Okla City",
    "Orlando Magic": "Orlando",
    "Philadelphia 76ers": "Philadelphia",
    "Phoenix Suns": "Phoenix",
    "Portland Trail Blazers": "Portland",
    "Sacramento Kings": "Sacramento",
    "San Antonio Spurs": "San Antonio",
    "Toronto Raptors": "Toronto",
    "Utah Jazz": "Utah",
    "Washington Wizards": "Washington",
}


class _TableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_table = False
        self.in_row = False
        self.in_cell = False
        self.rows = []
        self._cur_row = []
        self._cur_cell = []

    def handle_starttag(self, tag, attrs):
        if tag == "table" and not self.in_table:
            self.in_table = True
        elif self.in_table and tag == "tr":
            self.in_row = True
            self._cur_row = []
        elif self.in_row and tag in ("td", "th"):
            self.in_cell = True
            self._cur_cell = []

    def handle_endtag(self, tag):
        if self.in_cell and tag in ("td", "th"):
            self.in_cell = False
            self._cur_row.append("".join(self._cur_cell).strip())
        elif self.in_row and tag == "tr":
            self.in_row = False
            if self._cur_row:
                self.rows.append(self._cur_row)
        elif self.in_table and tag == "table":
            self.in_table = False

    def handle_data(self, data):
        if self.in_cell:
            self._cur_cell.append(data)


# ---------------------------------------------------------------------------
# Live Data Loaders
# ---------------------------------------------------------------------------
@st.cache_data(ttl=3600, show_spinner=False)
def fetch_nba_team_stats(season: str = "2026-27"):
    try:
        from nba_api.stats.endpoints import leaguedashteamstats

        base = leaguedashteamstats.LeagueDashTeamStats(
            season=season, per_mode_detailed="PerGame",
            measure_type_detailed_defense="Base", timeout=4,
        ).get_data_frames()[0]
        opp = leaguedashteamstats.LeagueDashTeamStats(
            season=season, per_mode_detailed="PerGame",
            measure_type_detailed_defense="Opponent", timeout=4,
        ).get_data_frames()[0]
        adv = leaguedashteamstats.LeagueDashTeamStats(
            season=season, per_mode_detailed="PerGame",
            measure_type_detailed_defense="Advanced", timeout=4,
        ).get_data_frames()[0]

        merged = (
            base[["TEAM_ID", "TEAM_NAME", "GP", "PTS"]]
            .merge(opp[["TEAM_ID", "OPP_PTS"]], on="TEAM_ID")
            .merge(adv[["TEAM_ID", "PACE"]], on="TEAM_ID")
            .rename(columns={"TEAM_NAME": "Team", "PTS": "PPG", "OPP_PTS": "Opp_PPG", "PACE": "Pace"})
        )
        return merged.sort_values("Team").reset_index(drop=True), None
    except Exception as exc:
        return None, str(exc)


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_nhl_live_stats():
    teams = {}
    try:
        r = requests.get("https://api-web.nhle.com/v1/standings/now", timeout=10)
        r.raise_for_status()
        for row in r.json().get("standings", []):
            name = row.get("teamName", {}).get("default")
            gp = row.get("gamesPlayed", 0)
            gf = row.get("goalFor", 0)
            ga = row.get("goalAgainst", 0)
            if name and gp > 0:
                teams[name] = {
                    "GF": gf / gp, "GA": ga / gp,
                    "SF": 29.5, "SA": 29.5, "PP": 21.0, "PK": 79.0,
                }
    except Exception as exc:
        return {}, str(exc)

    try:
        s_url = "https://api.nhle.com/stats/rest/en/team/summary?cayenneExp=seasonId=20262027"
        sr = requests.get(s_url, timeout=10)
        if sr.status_code == 200:
            for item in sr.json().get("data", []):
                tname = item.get("teamFullName")
                if tname in teams:
                    if item.get("shotsForPerGame"):
                        teams[tname]["SF"] = float(item["shotsForPerGame"])
                    if item.get("shotsAgainstPerGame"):
                        teams[tname]["SA"] = float(item["shotsAgainstPerGame"])
                    if item.get("powerPlayPct") is not None:
                        teams[tname]["PP"] = float(item["powerPlayPct"]) * 100.0
                    if item.get("penaltyKillPct") is not None:
                        teams[tname]["PK"] = float(item["penaltyKillPct"]) * 100.0
    except Exception:
        pass

    return dict(sorted(teams.items())), None


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_teamrankings_stat(url: str):
    try:
        headers = {"User-Agent": "Mozilla/5.0 (compatible; ElPozoModel/2.0)"}
        resp = requests.get(url, headers=headers, timeout=12)
        resp.raise_for_status()
        parser = _TableParser()
        parser.feed(resp.text)
        out = {}
        for row in parser.rows[1:]:
            if len(row) >= 3:
                team = row[1].strip()
                val_str = row[2].strip().replace("%", "")
                try:
                    out[team] = float(val_str)
                except ValueError:
                    continue
        return out, None
    except Exception as exc:
        return {}, str(exc)


def match_teamrankings_value(espn_name: str, tr_dict: dict, default: float, is_nba: bool = False) -> float:
    if not tr_dict:
        return default
    if is_nba and espn_name in NBA_TR_ALIASES:
        alias = NBA_TR_ALIASES[espn_name]
        if alias in tr_dict:
            return tr_dict[alias]
    if espn_name in tr_dict:
        return tr_dict[espn_name]
    low = espn_name.lower()
    best_key, best_len = None, 0
    for k in tr_dict:
        kl = k.lower()
        if low.startswith(kl) and len(kl) > best_len:
            best_key, best_len = k, len(kl)
    return tr_dict[best_key] if best_key else default


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_espn_standings_ppg(league: str):
    url = ESPN_STANDINGS_URLS.get(league)
    if not url:
        return {}, "No standings URL"
    try:
        resp = requests.get(url, timeout=12)
        resp.raise_for_status()
        data = resp.json()
        out = {}
        for child in data.get("children", []):
            for entry in child.get("standings", {}).get("entries", []):
                team_info = entry.get("team", {})
                name = team_info.get("displayName")
                tid = team_info.get("id")
                stats = {s.get("name"): s.get("value") for s in entry.get("stats", []) if s.get("name") is not None}
                ppg = stats.get("avgPointsFor")
                opp_ppg = stats.get("avgPointsAgainst")
                if ppg is None and stats.get("pointsFor") and stats.get("gamesPlayed"):
                    ppg = float(stats["pointsFor"]) / float(stats["gamesPlayed"])
                if opp_ppg is None and stats.get("pointsAgainst") and stats.get("gamesPlayed"):
                    opp_ppg = float(stats["pointsAgainst"]) / float(stats["gamesPlayed"])
                if name and ppg is not None and opp_ppg is not None:
                    out[name] = {"id": tid, "PPG": float(ppg), "Opp_PPG": float(opp_ppg)}
        return dict(sorted(out.items())), None
    except Exception as exc:
        return {}, str(exc)


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_espn_teams(league: str):
    url = ESPN_TEAM_URLS[league]
    try:
        resp = requests.get(url, timeout=12)
        resp.raise_for_status()
        data = resp.json()
        teams = {}
        for item in data["sports"][0]["leagues"][0]["teams"]:
            t = item.get("team", {})
            if t.get("displayName") and t.get("id"):
                teams[t["displayName"]] = t["id"]
        return dict(sorted(teams.items())), None
    except Exception as exc:
        return {}, str(exc)


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_espn_team_stats(league: str, team_id: str):
    url = f"{ESPN_STATS_BASE[league]}/{team_id}/statistics"
    try:
        resp = requests.get(url, timeout=12)
        resp.raise_for_status()
        data = resp.json()
        stats_map = {}
        for cat in data.get("results", {}).get("stats", {}).get("categories", []):
            for stat in cat.get("stats", []):
                if stat.get("name") is not None and stat.get("value") is not None:
                    stats_map[stat["name"]] = float(stat["value"])
        return stats_map, None
    except Exception as exc:
        return {}, str(exc)


def pick_stat(stats_map: dict, keys: list, default: float):
    for k in keys:
        if k in stats_map:
            return float(stats_map[k]), True
    return default, False


# ---------------------------------------------------------------------------
# Core Math: Basketball + CBB BartTorvik Cross-Check
# ---------------------------------------------------------------------------
def run_basketball_model(a_ppg, a_opp, a_pace, b_ppg, b_opp, b_pace):
    a_off_ppp = a_ppg / a_pace
    a_def_ppp = a_opp / a_pace
    b_off_ppp = b_ppg / b_pace
    b_def_ppp = b_opp / b_pace
    shared_pace = (a_pace + b_pace) / 2.0

    m_a_a = (a_ppg + b_opp) / 2.0
    m_a_b = (b_ppg + a_opp) / 2.0

    m_b_a = shared_pace * ((a_off_ppp + b_def_ppp) / 2.0)
    m_b_b = shared_pace * ((b_off_ppp + a_def_ppp) / 2.0)

    m_c_a = ((a_pace * a_off_ppp) + (a_pace * b_def_ppp)) / 2.0
    m_c_b = ((b_pace * b_off_ppp) + (b_pace * a_def_ppp)) / 2.0

    methods = [
        ("Method A (Diagonal Avg)", m_a_a, m_a_b),
        ("Method B (Shared Pace)", m_b_a, m_b_b),
        ("Method C (Team Pace)", m_c_a, m_c_b),
    ]
    cons_a = (m_a_a + m_b_a + m_c_a) / 3.0
    cons_b = (m_a_b + m_b_b + m_c_b) / 3.0

    derived = {
        "a_off_ppp": a_off_ppp, "a_def_ppp": a_def_ppp,
        "b_off_ppp": b_off_ppp, "b_def_ppp": b_def_ppp,
        "shared_pace": shared_pace,
    }
    return methods, (cons_a, cons_b), derived


def run_cbb_barttorvik(a_adjo, a_adjd, a_adjt, b_adjo, b_adjd, b_adjt):
    exp_poss_add = a_adjt + b_adjt - 68.0
    exp_poss_mult = (a_adjt * b_adjt) / 68.0

    a_add = ((a_adjo * b_adjd) / 106.0) * (exp_poss_add / 100.0)
    b_add = ((b_adjo * a_adjd) / 106.0) * (exp_poss_add / 100.0)

    a_mult = ((a_adjo * b_adjd) / 106.0) * (exp_poss_mult / 100.0)
    b_mult = ((b_adjo * a_adjd) / 106.0) * (exp_poss_mult / 100.0)

    return {
        "exp_poss_add": exp_poss_add,
        "exp_poss_mult": exp_poss_mult,
        "a_add": a_add, "b_add": b_add,
        "margin_add": a_add - b_add, "total_add": a_add + b_add,
        "a_mult": a_mult, "b_mult": b_mult,
        "margin_mult": a_mult - b_mult, "total_mult": a_mult + b_mult,
    }


# ---------------------------------------------------------------------------
# Core Math: Football (NFL & NCAAF)
# ---------------------------------------------------------------------------
def run_football_model(
    a_ppg, a_opp, a_off_plays, a_def_plays, a_off_ypp, a_def_ypp,
    b_ppg, b_opp, b_off_plays, b_def_plays, b_off_ypp, b_def_ypp,
):
    exp_snaps_a = (a_off_plays + b_def_plays) / 2.0
    exp_snaps_b = (b_off_plays + a_def_plays) / 2.0
    exp_ypp_a = (a_off_ypp + b_def_ypp) / 2.0
    exp_ypp_b = (b_off_ypp + a_def_ypp) / 2.0

    a_off_ppy = a_ppg / (a_off_plays * a_off_ypp)
    b_off_ppy = b_ppg / (b_off_plays * b_off_ypp)
    a_def_ppy = a_opp / (a_def_plays * a_def_ypp)
    b_def_ppy = b_opp / (b_def_plays * b_def_ypp)

    a_off_ppp = a_ppg / a_off_plays
    b_off_ppp = b_ppg / b_off_plays
    a_def_ppp = a_opp / a_def_plays
    b_def_ppp = b_opp / b_def_plays

    m_a_a = (a_ppg + b_opp) / 2.0
    m_a_b = (b_ppg + a_opp) / 2.0

    m_b_a = exp_snaps_a * exp_ypp_a * ((a_off_ppy + b_def_ppy) / 2.0)
    m_b_b = exp_snaps_b * exp_ypp_b * ((b_off_ppy + a_def_ppy) / 2.0)

    m_c_a = exp_snaps_a * ((a_off_ppp + b_def_ppp) / 2.0)
    m_c_b = exp_snaps_b * ((b_off_ppp + a_def_ppp) / 2.0)

    methods = [
        ("Method A (Diagonal Avg)", m_a_a, m_a_b),
        ("Method B (Volume x Yards)", m_b_a, m_b_b),
        ("Method C (Snap Efficiency)", m_c_a, m_c_b),
    ]
    cons_a = (m_a_a + m_b_a + m_c_a) / 3.0
    cons_b = (m_a_b + m_b_b + m_c_b) / 3.0

    derived = {
        "exp_snaps_a": exp_snaps_a, "exp_snaps_b": exp_snaps_b,
        "exp_ypp_a": exp_ypp_a, "exp_ypp_b": exp_ypp_b,
    }
    return methods, (cons_a, cons_b), derived


# ---------------------------------------------------------------------------
# Core Math & 4 Rules: Hockey (NHL v2.0)
# ---------------------------------------------------------------------------
def nhl_required_margin(odds: int) -> float:
    if odds >= -114:
        return 0.20
    if odds >= -144:
        return 0.30
    if odds >= -169:
        return 0.45
    return 0.58


def run_nhl_model(
    a_gf, a_ga, a_sf, a_sa, a_pp, a_pk,
    b_gf, b_ga, b_sf, b_sa, b_pp, b_pk,
    a_goalie_adj, b_goalie_adj,
):
    LEAGUE_AVG_GA = 3.05

    m_a_a = (a_gf + b_ga) / 2.0 + a_goalie_adj
    m_a_b = (b_gf + a_ga) / 2.0 + b_goalie_adj

    m_b_a = (a_gf * (b_ga / LEAGUE_AVG_GA)) + a_goalie_adj
    m_b_b = (b_gf * (a_ga / LEAGUE_AVG_GA)) + b_goalie_adj

    exp_sf_a = (a_sf + b_sa) / 2.0
    exp_sf_b = (b_sf + a_sa) / 2.0
    st_edge_a = ((a_pp - (100.0 - b_pk)) / 100.0) * 0.35
    st_edge_b = ((b_pp - (100.0 - a_pk)) / 100.0) * 0.35

    m_c_a = ((m_a_a + m_b_a) / 2.0) * (exp_sf_a / max(a_sf, 1.0)) + st_edge_a
    m_c_b = ((m_a_b + m_b_b) / 2.0) * (exp_sf_b / max(b_sf, 1.0)) + st_edge_b

    methods = [
        ("Method A (Baseline Avg)", m_a_a, m_a_b),
        ("Method B (Multiplicative 3.05)", m_b_a, m_b_b),
        ("Method C (Shot-Vol & Special Teams)", m_c_a, m_c_b),
    ]
    cons_a = (m_a_a + m_b_a + m_c_a) / 3.0
    cons_b = (m_a_b + m_b_b + m_c_b) / 3.0

    return methods, (cons_a, cons_b), {
        "exp_sf_a": exp_sf_a, "exp_sf_b": exp_sf_b,
        "st_edge_a": st_edge_a, "st_edge_b": st_edge_b,
    }


def evaluate_nhl_betting(methods, consensus, team_a_name, team_b_name, team_a_ml, team_b_ml, posted_total):
    TOTAL_BAR = 0.50
    rows, margins_a, totals = [], [], []

    for label, s_a, s_b in methods:
        m_a = s_a - s_b
        tot = s_a + s_b
        margins_a.append(m_a)
        totals.append(tot)
        rows.append({
            "Method": label,
            f"{team_a_name}": round(s_a, 2),
            f"{team_b_name}": round(s_b, 2),
            f"Margin ({team_a_name})": round(m_a, 2),
            "Total": round(tot, 2),
            "Over Cush": round(tot - posted_total, 2),
            "Under Cush": round(posted_total - tot, 2),
        })

    cons_a, cons_b = consensus
    cons_m = cons_a - cons_b
    cons_t = cons_a + cons_b
    rows.append({
        "Method": "3-Method Consensus",
        f"{team_a_name}": round(cons_a, 2),
        f"{team_b_name}": round(cons_b, 2),
        f"Margin ({team_a_name})": round(cons_m, 2),
        "Total": round(cons_t, 2),
        "Over Cush": round(cons_t - posted_total, 2),
        "Under Cush": round(posted_total - cons_t, 2),
    })

    req_a = nhl_required_margin(team_a_ml)
    req_b = nhl_required_margin(team_b_ml)

    a_pass = all(m >= req_a for m in margins_a) and cons_m >= req_a
    b_pass = all((-m) >= req_b for m in margins_a) and (-cons_m) >= req_b

    side_play, side_note = "FAIL / NO PLAY", ""
    puck_line_ok = False
    if a_pass:
        puck_line_ok = all(m >= 1.50 for m in margins_a)
        if cons_m > 0.85 and all(m >= 0.50 for m in margins_a) and -255 <= team_a_ml <= -180:
            side_play = f"PASS 3/3 — SWITCH TO {team_a_name} -0.5 (60-Min Reg) [+{cons_m:.2f} goals]"
            side_note = "Vig-Cutter triggered (> +0.85 consensus, >= +0.50 all 3, -180 to -255 ML)."
        else:
            side_play = f"PASS 3/3 — {team_a_name} ML ({team_a_ml:+d}) [+{cons_m:.2f} vs >= +{req_a:.2f} bar]"
    elif b_pass:
        puck_line_ok = all((-m) >= 1.50 for m in margins_a)
        if (-cons_m) > 0.85 and all((-m) >= 0.50 for m in margins_a) and -255 <= team_b_ml <= -180:
            side_play = f"PASS 3/3 — SWITCH TO {team_b_name} -0.5 (60-Min Reg) [+{-cons_m:.2f} goals]"
            side_note = "Vig-Cutter triggered (> +0.85 consensus, >= +0.50 all 3, -180 to -255 ML)."
        else:
            side_play = f"PASS 3/3 — {team_b_name} ML ({team_b_ml:+d}) [+{-cons_m:.2f} vs >= +{req_b:.2f} bar]"

    over_pass = all((t - posted_total) >= TOTAL_BAR for t in totals) and (cons_t - posted_total) >= TOTAL_BAR
    under_pass = all((posted_total - t) >= TOTAL_BAR for t in totals) and (posted_total - cons_t) >= TOTAL_BAR

    total_play = "FAIL / NO PLAY"
    if over_pass:
        total_play = f"PASS 3/3 — OVER {posted_total:.1f} (+{cons_t - posted_total:.2f} goals)"
    elif under_pass:
        total_play = f"PASS 3/3 — UNDER {posted_total:.1f} (+{posted_total - cons_t:.2f} goals)"

    return pd.DataFrame(rows), {
        "side_play": side_play,
        "side_note": side_note,
        "total_play": total_play,
        "puck_line_ok": puck_line_ok,
        "cons_t": cons_t,
    }


# ---------------------------------------------------------------------------
# Qualification & Unit Sizing (v2.0: 1.00u / 2.00u / 3.00u Max-Edge)
# ---------------------------------------------------------------------------
def calc_breakeven(odds: int) -> float:
    if odds < 0:
        x = abs(odds)
        return x / (x + 100.0)
    return 100.0 / (odds + 100.0)


def calc_risk_win(odds: int, base_u: float) -> str:
    if odds < 0:
        risk = base_u * (abs(odds) / 100.0)
        return f"Risk {risk:.2f}u to win {base_u:.2f}u"
    win = base_u * (odds / 100.0)
    return f"Risk {base_u:.2f}u to win {win:.2f}u"


def evaluate_betting(
    methods, consensus,
    team_a_name: str, team_b_name: str,
    team_a_spread: float, posted_total: float,
    spread_odds: int, total_odds: int,
    injury_cloud: bool,
):
    SPREAD_BAR, TOTAL_BAR = 2.80, 4.00
    rows = []
    a_pass_cnt = b_pass_cnt = over_cnt = under_cnt = 0

    for label, s_a, s_b in methods:
        margin_a = s_a - s_b
        total = s_a + s_b
        cush_a = margin_a + team_a_spread
        cush_b = -margin_a - team_a_spread
        cush_over = total - posted_total
        cush_under = posted_total - total

        if cush_a >= SPREAD_BAR:
            a_pass_cnt += 1
        if cush_b >= SPREAD_BAR:
            b_pass_cnt += 1
        if cush_over >= TOTAL_BAR:
            over_cnt += 1
        if cush_under >= TOTAL_BAR:
            under_cnt += 1

        rows.append({
            "Method": label,
            f"{team_a_name}": round(s_a, 2),
            f"{team_b_name}": round(s_b, 2),
            f"Margin ({team_a_name})": round(margin_a, 2),
            "Total": round(total, 2),
            f"{team_a_name} Spread Cush": round(cush_a, 2),
            f"{team_b_name} Spread Cush": round(cush_b, 2),
            "Over Cush": round(cush_over, 2),
            "Under Cush": round(cush_under, 2),
        })

    cons_a, cons_b = consensus
    cons_margin = cons_a - cons_b
    cons_total = cons_a + cons_b
    cons_cush_a = cons_margin + team_a_spread
    cons_cush_b = -cons_margin - team_a_spread
    cons_cush_over = cons_total - posted_total
    cons_cush_under = posted_total - cons_total

    rows.append({
        "Method": "3-Method Consensus",
        f"{team_a_name}": round(cons_a, 2),
        f"{team_b_name}": round(cons_b, 2),
        f"Margin ({team_a_name})": round(cons_margin, 2),
        "Total": round(cons_total, 2),
        f"{team_a_name} Spread Cush": round(cons_cush_a, 2),
        f"{team_b_name} Spread Cush": round(cons_cush_b, 2),
        "Over Cush": round(cons_cush_over, 2),
        "Under Cush": round(cons_cush_under, 2),
    })

    def get_spread_u(cush):
        if injury_cloud:
            return 1.0
        if cush >= 6.50:
            return 3.0
        if cush >= 4.50:
            return 2.0
        return 1.0

    def get_total_u(cush):
        if injury_cloud:
            return 1.0
        if cush >= 8.50:
            return 3.0
        if cush >= 6.00:
            return 2.0
        return 1.0

    spread_play, spread_u = "FAIL / NO PLAY", 0.0
    if a_pass_cnt == 3 and cons_cush_a >= SPREAD_BAR:
        spread_play = f"PASS 3/3 — {team_a_name} {team_a_spread:+.1f} (+{cons_cush_a:.2f} pts)"
        spread_u = get_spread_u(cons_cush_a)
    elif b_pass_cnt == 3 and cons_cush_b >= SPREAD_BAR:
        spread_play = f"PASS 3/3 — {team_b_name} {-team_a_spread:+.1f} (+{cons_cush_b:.2f} pts)"
        spread_u = get_spread_u(cons_cush_b)

    total_play, total_u = "FAIL / NO PLAY", 0.0
    if over_cnt == 3 and cons_cush_over >= TOTAL_BAR:
        total_play = f"PASS 3/3 — OVER {posted_total:.1f} (+{cons_cush_over:.2f} pts)"
        total_u = get_total_u(cons_cush_over)
    elif under_cnt == 3 and cons_cush_under >= TOTAL_BAR:
        total_play = f"PASS 3/3 — UNDER {posted_total:.1f} (+{cons_cush_under:.2f} pts)"
        total_u = get_total_u(cons_cush_under)

    def tier_label(u):
        if u == 3.0:
            return "3.00u (Max-Edge)"
        if u == 2.0:
            return "2.00u (High Conviction)"
        if u == 1.0:
            return "1.00u (Standard)" + (" [Injury Cloud]" if injury_cloud else "")
        return "0.00u"

    return pd.DataFrame(rows), {
        "spread_play": spread_play,
        "spread_tier": tier_label(spread_u),
        "spread_risk_win": calc_risk_win(spread_odds, spread_u if spread_u else 1.0),
        "spread_be": calc_breakeven(spread_odds),
        "total_play": total_play,
        "total_tier": tier_label(total_u),
        "total_risk_win": calc_risk_win(total_odds, total_u if total_u else 1.0),
        "total_be": calc_breakeven(total_odds),
        "cons_margin": cons_margin,
        "cons_total": cons_total,
    }


# ---------------------------------------------------------------------------
# UI Layout
# ---------------------------------------------------------------------------
st.title("EL POZO Unified Multi-Sport Model (v2.0)")
st.caption("3-Method Efficiency & Qualification Engine · NHL · NBA · CBB · NFL · NCAAF")

league = st.radio("Select League", ["NBA", "CBB", "NFL", "CFB", "NHL"], horizontal=True)

# ---------------- HOCKEY: NHL ----------------
if league == "NHL":
    nhl_teams, nhl_err = fetch_nhl_live_stats()
    if nhl_teams:
        st.success("Live NHL stats loaded from **NHL Official API** (`GF/GP`, `GA/GP`, `SF/GP`, `SA/GP`, `PP%`, `PK%`).")
    elif nhl_err:
        st.warning(f"Could not fetch live NHL stats ({nhl_err}). Enter stats manually below.")

    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Team A")
        if nhl_teams:
            team_a_name = st.selectbox("Select Team A", list(nhl_teams.keys()), index=0, key="nhl_a")
            ta = nhl_teams[team_a_name]
        else:
            team_a_name = st.text_input("Team A Name", value="Team A")
            ta = {"GF": 3.15, "GA": 2.85, "SF": 30.2, "SA": 28.5, "PP": 22.0, "PK": 80.0}

        a_gf = st.number_input("Team A GF/GP", value=float(ta["GF"]), step=0.05, format="%.2f", key=f"nhl_a_gf_{team_a_name}")
        a_ga = st.number_input("Team A GA/GP", value=float(ta["GA"]), step=0.05, format="%.2f", key=f"nhl_a_ga_{team_a_name}")
        a_sf = st.number_input("Team A SF/GP", value=float(ta["SF"]), step=0.1, format="%.1f", key=f"nhl_a_sf_{team_a_name}")
        a_sa = st.number_input("Team A SA/GP", value=float(ta["SA"]), step=0.1, format="%.1f", key=f"nhl_a_sa_{team_a_name}")
        a_pp = st.number_input("Team A PP%", value=float(ta["PP"]), step=0.5, format="%.1f", key=f"nhl_a_pp_{team_a_name}")
        a_pk = st.number_input("Team A PK%", value=float(ta["PK"]), step=0.5, format="%.1f", key=f"nhl_a_pk_{team_a_name}")
        a_scratch = st.checkbox(f"{team_a_name} Starter Scratched (Bump GA/GP to 3.20)")

    with col2:
        st.subheader("Team B")
        if nhl_teams:
            team_b_name = st.selectbox("Select Team B", list(nhl_teams.keys()), index=1, key="nhl_b")
            tb = nhl_teams[team_b_name]
        else:
            team_b_name = st.text_input("Team B Name", value="Team B")
            tb = {"GF": 2.95, "GA": 3.05, "SF": 29.0, "SA": 30.1, "PP": 20.0, "PK": 78.5}

        b_gf = st.number_input("Team B GF/GP", value=float(tb["GF"]), step=0.05, format="%.2f", key=f"nhl_b_gf_{team_b_name}")
        b_ga = st.number_input("Team B GA/GP", value=float(tb["GA"]), step=0.05, format="%.2f", key=f"nhl_b_ga_{team_b_name}")
        b_sf = st.number_input("Team B SF/GP", value=float(tb["SF"]), step=0.1, format="%.1f", key=f"nhl_b_sf_{team_b_name}")
        b_sa = st.number_input("Team B SA/GP", value=float(tb["SA"]), step=0.1, format="%.1f", key=f"nhl_b_sa_{team_b_name}")
        b_pp = st.number_input("Team B PP%", value=float(tb["PP"]), step=0.5, format="%.1f", key=f"nhl_b_pp_{team_b_name}")
        b_pk = st.number_input("Team B PK%", value=float(tb["PK"]), step=0.5, format="%.1f", key=f"nhl_b_pk_{team_b_name}")
        b_scratch = st.checkbox(f"{team_b_name} Starter Scratched (Bump GA/GP to 3.20)")

    st.subheader("Market Lines & Starting Goalie Guardrail")
    m1, m2, m3 = st.columns(3)
    team_a_ml = m1.number_input(f"{team_a_name} 2-Way ML", value=-135, step=5)
    team_b_ml = m2.number_input(f"{team_b_name} 2-Way ML", value=115, step=5)
    posted_total = m3.number_input("Posted Total (O/U)", value=6.0, step=0.5)

    g1, g2 = st.columns(2)
    goalie_spot = g1.selectbox(
        "Starting Goalie Matchup (~30 mins pre-puck drop)",
        [
            "Starter vs. Starter / Tandem vs. Tandem (0.00)",
            f"{team_a_name} Backup vs. {team_b_name} #1 Starter",
            f"{team_b_name} Backup vs. {team_a_name} #1 Starter",
        ],
    )
    goalie_penalty = g2.slider("Backup vs. #1 Starter Deduction (Goals)", 0.35, 0.50, 0.40, 0.05)

    a_goalie_adj = -goalie_penalty if goalie_spot.startswith(f"{team_a_name} Backup") else 0.0
    b_goalie_adj = -goalie_penalty if goalie_spot.startswith(f"{team_b_name} Backup") else 0.0

    methods, consensus, derived = run_nhl_model(
        a_gf, (3.20 if a_scratch else a_ga), a_sf, a_sa, a_pp, a_pk,
        b_gf, (3.20 if b_scratch else b_ga), b_sf, b_sa, b_pp, b_pk,
        a_goalie_adj, b_goalie_adj,
    )

    df_res, nhl_verdict = evaluate_nhl_betting(
        methods, consensus, team_a_name, team_b_name,
        int(team_a_ml), int(team_b_ml), posted_total,
    )

    st.divider()
    st.subheader("NHL Projections & 3/3 Qualification")
    st.dataframe(df_res, use_container_width=True, hide_index=True)

    v1, v2 = st.columns(2)
    with v1:
        st.markdown(f"**Side Verdict:** `{nhl_verdict['side_play']}`")
        if nhl_verdict["side_note"]:
            st.caption(nhl_verdict["side_note"])
        if not nhl_verdict["puck_line_ok"]:
            st.info("Puck-Line Guardrail: Do **not** lay `-1.5` (requires `>= 1.50` goals across all 3 methods).")
    with v2:
        st.markdown(f"**Total Verdict:** `{nhl_verdict['total_play']}`")

    with st.expander("Derived NHL Shot-Volume & Special Teams Metrics"):
        st.write(
            f"**Expected Shots:** {team_a_name} {derived['exp_sf_a']:.1f} / {team_b_name} {derived['exp_sf_b']:.1f} | "
            f"**Special Teams Edge:** {team_a_name} {derived['st_edge_a']:+.3f} / {team_b_name} {derived['st_edge_b']:+.3f} goals"
        )

# ---------------- BASKETBALL: NBA & CBB ----------------
elif league in ("NBA", "CBB"):
    df_live = None
    espn_standings, espn_teams = {}, {}
    tr_pace, tr_cbb_ppg, tr_cbb_opp = {}, {}, {}

    if league == "NBA":
        with st.sidebar:
            st.header("NBA Settings")
            season_str = st.text_input("NBA Season", value="2026-27")
            if st.button("Refresh NBA Stats", use_container_width=True):
                fetch_nba_team_stats.clear()
                fetch_espn_standings_ppg.clear()
                fetch_teamrankings_stat.clear()
        df_live, _ = fetch_nba_team_stats(season_str)
        if df_live is None:
            espn_standings, st_err = fetch_espn_standings_ppg("NBA")
            tr_pace, _ = fetch_teamrankings_stat(TEAMRANKINGS_URLS["NBA_PACE"])
            if espn_standings and tr_pace:
                st.success("Live NBA stats loaded: **PPG & Opp PPG** (ESPN Standings) + **Pace** (TeamRankings).")
            elif espn_standings:
                st.info("Live **PPG & Opp PPG** loaded (ESPN Standings). Verify Pace below.")
            else:
                st.warning(f"Could not load NBA stats ({st_err}). Enter stats manually below.")
    else:
        espn_teams, err = fetch_espn_teams("CBB")
        tr_pace, _ = fetch_teamrankings_stat(TEAMRANKINGS_URLS["CBB_PACE"])
        tr_cbb_ppg, _ = fetch_teamrankings_stat(TEAMRANKINGS_URLS["CBB_PPG"])
        tr_cbb_opp, _ = fetch_teamrankings_stat(TEAMRANKINGS_URLS["CBB_OPP"])
        if tr_pace and tr_cbb_ppg and tr_cbb_opp:
            st.success("Live CBB D-I stats loaded from **TeamRankings** (PPG, Opp PPG, Pace).")
        elif err:
            st.warning(f"Could not load CBB team list ({err}). Enter teams manually below.")

    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Team A")
        if league == "NBA" and df_live is not None:
            team_a_name = st.selectbox("Select Team A", df_live["Team"].tolist(), index=0, key="nba_a")
            row_a = df_live[df_live["Team"] == team_a_name].iloc[0]
            def_a_ppg, def_a_opp, def_a_pace = float(row_a["PPG"]), float(row_a["Opp_PPG"]), float(row_a["Pace"])
        elif league == "NBA" and espn_standings:
            team_a_name = st.selectbox("Select Team A", list(espn_standings.keys()), index=0, key="nba_espn_a")
            def_a_ppg = espn_standings[team_a_name]["PPG"]
            def_a_opp = espn_standings[team_a_name]["Opp_PPG"]
            def_a_pace = match_teamrankings_value(team_a_name, tr_pace, 99.5, is_nba=True)
        elif league == "CBB" and espn_teams:
            team_a_name = st.selectbox("Select Team A", list(espn_teams.keys()), index=0, key="cbb_a")
            def_a_ppg = match_teamrankings_value(team_a_name, tr_cbb_ppg, 76.0)
            def_a_opp = match_teamrankings_value(team_a_name, tr_cbb_opp, 70.5)
            def_a_pace = match_teamrankings_value(team_a_name, tr_pace, 68.5)
        else:
            team_a_name = st.text_input("Team A Name", value="Team A")
            def_a_ppg, def_a_opp, def_a_pace = (115.0, 112.0, 99.5) if league == "NBA" else (76.0, 70.5, 68.5)

        a_ppg = st.number_input("Team A PPG", value=float(def_a_ppg), step=0.1, format="%.2f", key=f"{league}_a_ppg_{team_a_name}")
        a_opp = st.number_input("Team A Opp PPG", value=float(def_a_opp), step=0.1, format="%.2f", key=f"{league}_a_opp_{team_a_name}")
        a_pace = st.number_input("Team A Pace", value=float(def_a_pace), step=0.1, format="%.2f", key=f"{league}_a_pace_{team_a_name}")
        a_star_out = st.number_input("Team A Injury Replacement Adj (PPG)", value=0.0, step=0.5, format="%.1f",
                                     help="-3.0 to -4.0 for one 20+ PPG star; -7.0 for 3-5 rotation players out")

    with col2:
        st.subheader("Team B")
        if league == "NBA" and df_live is not None:
            team_b_name = st.selectbox("Select Team B", df_live["Team"].tolist(), index=1, key="nba_b")
            row_b = df_live[df_live["Team"] == team_b_name].iloc[0]
            def_b_ppg, def_b_opp, def_b_pace = float(row_b["PPG"]), float(row_b["Opp_PPG"]), float(row_b["Pace"])
        elif league == "NBA" and espn_standings:
            team_b_name = st.selectbox("Select Team B", list(espn_standings.keys()), index=1, key="nba_espn_b")
            def_b_ppg = espn_standings[team_b_name]["PPG"]
            def_b_opp = espn_standings[team_b_name]["Opp_PPG"]
            def_b_pace = match_teamrankings_value(team_b_name, tr_pace, 98.5, is_nba=True)
        elif league == "CBB" and espn_teams:
            team_b_name = st.selectbox("Select Team B", list(espn_teams.keys()), index=1, key="cbb_b")
            def_b_ppg = match_teamrankings_value(team_b_name, tr_cbb_ppg, 73.5)
            def_b_opp = match_teamrankings_value(team_b_name, tr_cbb_opp, 72.0)
            def_b_pace = match_teamrankings_value(team_b_name, tr_pace, 67.8)
        else:
            team_b_name = st.text_input("Team B Name", value="Team B")
            def_b_ppg, def_b_opp, def_b_pace = (112.5, 114.0, 98.2) if league == "NBA" else (73.5, 72.0, 67.8)

        b_ppg = st.number_input("Team B PPG", value=float(def_b_ppg), step=0.1, format="%.2f", key=f"{league}_b_ppg_{team_b_name}")
        b_opp = st.number_input("Team B Opp PPG", value=float(def_b_opp), step=0.1, format="%.2f", key=f"{league}_b_opp_{team_b_name}")
        b_pace = st.number_input("Team B Pace", value=float(def_b_pace), step=0.1, format="%.2f", key=f"{league}_b_pace_{team_b_name}")
        b_star_out = st.number_input("Team B Injury Replacement Adj (PPG)", value=0.0, step=0.5, format="%.1f",
                                     help="-3.0 to -4.0 for one 20+ PPG star; -7.0 for 3-5 rotation players out")

    st.subheader("Market Lines & Context")
    m1, m2, m3, m4 = st.columns(4)
    team_a_spread = m1.number_input(f"{team_a_name} Spread", value=-3.5, step=0.5)
    posted_total = m2.number_input("Posted Total", value=226.5 if league == "NBA" else 145.5, step=0.5)
    spread_odds = m3.number_input("Spread Odds", value=-110, step=1)
    total_odds = m4.number_input("Total Odds", value=-110, step=1)

    c1, c2 = st.columns(2)
    injury_cloud = c1.checkbox("GTD / Multiple Core Starters Questionable (Caps at 1.00u)")
    b2b_note = c2.text_input("Rest / B2B / Spot Notes", placeholder="e.g., Team A on road B2B")

    methods, consensus, derived = run_basketball_model(
        a_ppg + a_star_out, a_opp, a_pace,
        b_ppg + b_star_out, b_opp, b_pace,
    )

    df_res, verdict = evaluate_betting(
        methods, consensus, team_a_name, team_b_name,
        team_a_spread, posted_total, int(spread_odds), int(total_odds), injury_cloud,
    )

    st.divider()
    st.subheader(f"{league} Projections & 3/3 Qualification")
    st.dataframe(df_res, use_container_width=True, hide_index=True)

    v1, v2 = st.columns(2)
    with v1:
        st.markdown(f"**Spread Verdict:** `{verdict['spread_play']}`")
        if "PASS" in verdict["spread_play"]:
            st.write(f"Sizing: **{verdict['spread_tier']}** | {verdict['spread_risk_win']} | Break-even: **{verdict['spread_be']*100:.2f}%**")
    with v2:
        st.markdown(f"**Total Verdict:** `{verdict['total_play']}`")
        if "PASS" in verdict["total_play"]:
            st.write(f"Sizing: **{verdict['total_tier']}** | {verdict['total_risk_win']} | Break-even: **{verdict['total_be']*100:.2f}%**")

    # CBB BartTorvik / KenPom Adjusted-Efficiency Cross-Check
    if league == "CBB":
        st.divider()
        st.subheader("CBB BartTorvik / KenPom Adjusted Cross-Check")
        bt1, bt2 = st.columns(2)
        with bt1:
            a_adjo = st.number_input(f"{team_a_name} AdjO", value=108.5, step=0.5)
            a_adjd = st.number_input(f"{team_a_name} AdjD", value=103.0, step=0.5)
            a_adjt = st.number_input(f"{team_a_name} AdjT", value=float(a_pace), step=0.2)
        with bt2:
            b_adjo = st.number_input(f"{team_b_name} AdjO", value=106.0, step=0.5)
            b_adjd = st.number_input(f"{team_b_name} AdjD", value=105.0, step=0.5)
            b_adjt = st.number_input(f"{team_b_name} AdjT", value=float(b_pace), step=0.2)

        bt = run_cbb_barttorvik(a_adjo, a_adjd, a_adjt, b_adjo, b_adjd, b_adjt)
        bt_df = pd.DataFrame([
            {
                "Tempo Model": f"Additive ({bt['exp_poss_add']:.1f} poss.)",
                team_a_name: round(bt["a_add"], 2),
                team_b_name: round(bt["b_add"], 2),
                f"Margin ({team_a_name})": round(bt["margin_add"], 2),
                "Total": round(bt["total_add"], 2),
            },
            {
                "Tempo Model": f"Multiplicative ({bt['exp_poss_mult']:.1f} poss.)",
                team_a_name: round(bt["a_mult"], 2),
                team_b_name: round(bt["b_mult"], 2),
                f"Margin ({team_a_name})": round(bt["margin_mult"], 2),
                "Total": round(bt["total_mult"], 2),
            },
        ])
        st.dataframe(bt_df, use_container_width=True, hide_index=True)

        bt_spread_cush = max(bt["margin_mult"] + team_a_spread, -bt["margin_mult"] - team_a_spread)
        bt_tot_cush = max(bt["total_mult"] - posted_total, posted_total - bt["total_mult"])
        raw_pass_s = "PASS" in verdict["spread_play"]
        raw_pass_t = "PASS" in verdict["total_play"]
        if raw_pass_s and bt_spread_cush >= 2.80:
            st.success(f"Alignment Confirmed (Spread): Raw 3/3 + BartTorvik both clear >= 2.80 (+{bt_spread_cush:.2f} pts).")
        if raw_pass_t and bt_tot_cush >= 4.00:
            st.success(f"Alignment Confirmed (Total): Raw 3/3 + BartTorvik both clear >= 4.00 (+{bt_tot_cush:.2f} pts).")

    with st.expander("Derived Efficiency Metrics & Context Caveats"):
        st.write(
            f"**Shared Pace:** {derived['shared_pace']:.2f} | "
            f"**{team_a_name} Off/Def PPP:** {derived['a_off_ppp']:.4f} / {derived['a_def_ppp']:.4f} | "
            f"**{team_b_name} Off/Def PPP:** {derived['b_off_ppp']:.4f} / {derived['b_def_ppp']:.4f}"
        )
        if b2b_note:
            st.write(f"Schedule / Spot Note: {b2b_note}")

# ---------------- FOOTBALL: NFL & CFB ----------------
else:
    espn_standings, _ = fetch_espn_standings_ppg(league) if league == "NFL" else ({}, None)
    espn_teams, err = fetch_espn_teams(league)
    if err and not espn_standings:
        st.warning(f"Could not load {league} team list ({err}). Enter teams manually below.")

    team_list = list(espn_standings.keys()) if (league == "NFL" and espn_standings) else list(espn_teams.keys())

    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Team A")
        if team_list:
            team_a_name = st.selectbox("Select Team A", team_list, index=0, key=f"{league}_a")
            tid_a = espn_standings[team_a_name]["id"] if (league == "NFL" and espn_standings) else espn_teams.get(team_a_name)
            stats_a, _ = fetch_espn_team_stats(league, tid_a) if tid_a else ({}, None)
            def_a_ppg = espn_standings[team_a_name]["PPG"] if (league == "NFL" and espn_standings) else pick_stat(stats_a, ["totalPointsPerGame", "avgPoints"], 31.5)[0]
            def_a_opp = espn_standings[team_a_name]["Opp_PPG"] if (league == "NFL" and espn_standings) else 22.0
            def_a_ypp, _ = pick_stat(stats_a, ["yardsPerPlay"], 5.6 if league == "NFL" else 6.1)
        else:
            team_a_name = st.text_input("Team A Name", value="Team A")
            def_a_ppg, def_a_opp, def_a_ypp = (25.5, 20.5, 5.6) if league == "NFL" else (31.5, 22.0, 6.1)

        a_ppg = st.number_input("Team A PPG", value=float(def_a_ppg), step=0.1, key=f"{league}_a_ppg_{team_a_name}")
        a_opp = st.number_input("Team A Opp PPG", value=float(def_a_opp), step=0.1, key=f"{league}_a_opp_{team_a_name}")
        a_off_plays = st.number_input("Team A Off Plays/G", value=64.0 if league == "NFL" else 70.0, step=0.5, key=f"{league}_a_op_{team_a_name}")
        a_def_plays = st.number_input("Team A Def Plays/G", value=62.5 if league == "NFL" else 68.0, step=0.5, key=f"{league}_a_dp_{team_a_name}")
        a_off_ypp = st.number_input("Team A Off YPP", value=float(def_a_ypp), step=0.05, key=f"{league}_a_oy_{team_a_name}")
        a_def_ypp = st.number_input("Team A Def YPP Allowed", value=5.2, step=0.05, key=f"{league}_a_dy_{team_a_name}")
        a_qb_adj = st.number_input("Team A QB/Opt-Out Adj (PPG)", value=0.0, step=0.5)

    with col2:
        st.subheader("Team B")
        if team_list:
            team_b_name = st.selectbox("Select Team B", team_list, index=1, key=f"{league}_b")
            tid_b = espn_standings[team_b_name]["id"] if (league == "NFL" and espn_standings) else espn_teams.get(team_b_name)
            stats_b, _ = fetch_espn_team_stats(league, tid_b) if tid_b else ({}, None)
            def_b_ppg = espn_standings[team_b_name]["PPG"] if (league == "NFL" and espn_standings) else pick_stat(stats_b, ["totalPointsPerGame", "avgPoints"], 27.0)[0]
            def_b_opp = espn_standings[team_b_name]["Opp_PPG"] if (league == "NFL" and espn_standings) else 24.0
            def_b_ypp, _ = pick_stat(stats_b, ["yardsPerPlay"], 5.3 if league == "NFL" else 5.5)
        else:
            team_b_name = st.text_input("Team B Name", value="Team B")
            def_b_ppg, def_b_opp, def_b_ypp = (22.5, 22.0, 5.3) if league == "NFL" else (27.0, 24.0, 5.5)

        b_ppg = st.number_input("Team B PPG", value=float(def_b_ppg), step=0.1, key=f"{league}_b_ppg_{team_b_name}")
        b_opp = st.number_input("Team B Opp PPG", value=float(def_b_opp), step=0.1, key=f"{league}_b_opp_{team_b_name}")
        b_off_plays = st.number_input("Team B Off Plays/G", value=63.0 if league == "NFL" else 69.0, step=0.5, key=f"{league}_b_op_{team_b_name}")
        b_def_plays = st.number_input("Team B Def Plays/G", value=64.0 if league == "NFL" else 69.5, step=0.5, key=f"{league}_b_dp_{team_b_name}")
        b_off_ypp = st.number_input("Team B Off YPP", value=float(def_b_ypp), step=0.05, key=f"{league}_b_oy_{team_b_name}")
        b_def_ypp = st.number_input("Team B Def YPP Allowed", value=5.4, step=0.05, key=f"{league}_b_dy_{team_b_name}")
        b_qb_adj = st.number_input("Team B QB/Opt-Out Adj (PPG)", value=0.0, step=0.5)

    st.subheader("Market Lines & Context")
    m1, m2, m3, m4 = st.columns(4)
    team_a_spread = m1.number_input(f"{team_a_name} Spread", value=-3.0, step=0.5)
    posted_total = m2.number_input("Posted Total", value=46.5 if league == "NFL" else 54.5, step=0.5)
    spread_odds = m3.number_input("Spread Odds", value=-110, step=1)
    total_odds = m4.number_input("Total Odds", value=-110, step=1)
    injury_cloud = st.checkbox("QB / Bowl Opt-Out / Core Starters Questionable (Caps at 1.00u)")
    b2b_note = st.text_input("Weather / Rest / Spot Notes", placeholder="e.g., 20 mph wind, short week")

    methods, consensus, derived = run_football_model(
        a_ppg + a_qb_adj, a_opp, a_off_plays, a_def_plays, a_off_ypp, a_def_ypp,
        b_ppg + b_qb_adj, b_opp, b_off_plays, b_def_plays, b_off_ypp, b_def_ypp,
    )

    df_res, verdict = evaluate_betting(
        methods, consensus, team_a_name, team_b_name,
        team_a_spread, posted_total, int(spread_odds), int(total_odds), injury_cloud,
    )

    st.divider()
    st.subheader(f"{league} Projections & 3/3 Qualification")
    st.dataframe(df_res, use_container_width=True, hide_index=True)

    v1, v2 = st.columns(2)
    with v1:
        st.markdown(f"**Spread Verdict:** `{verdict['spread_play']}`")
        if "PASS" in verdict["spread_play"]:
            st.write(f"Sizing: **{verdict['spread_tier']}** | {verdict['spread_risk_win']} | Break-even: **{verdict['spread_be']*100:.2f}%**")
    with v2:
        st.markdown(f"**Total Verdict:** `{verdict['total_play']}`")
        if "PASS" in verdict["total_play"]:
            st.write(f"Sizing: **{verdict['total_tier']}** | {verdict['total_risk_win']} | Break-even: **{verdict['total_be']*100:.2f}%**")

    with st.expander("Derived Efficiency Metrics & Context Caveats"):
        st.write(
            f"**Expected Snaps:** {team_a_name} {derived['exp_snaps_a']:.1f} / {team_b_name} {derived['exp_snaps_b']:.1f} | "
            f"**Expected YPP:** {team_a_name} {derived['exp_ypp_a']:.2f} / {team_b_name} {derived['exp_ypp_b']:.2f}"
        )
        if b2b_note:
            st.write(f"Schedule / Spot Note: {b2b_note}")