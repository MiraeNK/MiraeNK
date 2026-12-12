#!/usr/bin/env python3
"""Generate lowlighter/metrics-inspired dark SVG cards for MiraeNK."""

from collections import Counter
from datetime import datetime, timedelta, timezone
import html
import json
import os
from pathlib import Path
import urllib.request

USERNAME = os.environ.get("GITHUB_USER", "MiraeNK")
ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    followers {
      totalCount
    }
    contributionsCollection {
      totalCommitContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
    repositories(
      first: 30
      ownerAffiliations: OWNER
      isFork: false
      orderBy: {field: PUSHED_AT, direction: DESC}
    ) {
      totalCount
      nodes {
        name
        stargazerCount
        languages(first: 8, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
        defaultBranchRef {
          target {
            ... on Commit {
              history(first: 25) {
                nodes {
                  committedDate
                }
              }
            }
          }
        }
      }
    }
  }
}
"""


def fetch_github_data(token: str) -> dict:
    payload = json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": USERNAME}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "MiraeNK-Metrics-Generator/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        raise RuntimeError(f"GitHub GraphQL errors: {data['errors']}")
    return data["data"]["user"]


def shade_hex(hex_color: str, factor: float) -> str:
    h = hex_color.lstrip("#")
    r = max(0, min(255, int(int(h[0:2], 16) * factor)))
    g = max(0, min(255, int(int(h[2:4], 16) * factor)))
    b = max(0, min(255, int(int(h[4:6], 16) * factor)))
    return f"#{r:02x}{g:02x}{b:02x}"


def compute_metrics(user: dict) -> dict:
    cc = user.get("contributionsCollection") or {}
    cal = cc.get("contributionCalendar") or {}
    weeks = cal.get("weeks") or []
    all_days = [day for wk in weeks for day in (wk.get("contributionDays") or [])]

    # Longest streak and current streak over the calendar window
    longest_streak = 0
    running = 0
    for d in all_days:
        if d["contributionCount"] > 0:
            running += 1
            if running > longest_streak:
                longest_streak = running
        else:
            running = 0

    current_streak = 0
    if all_days:
        idx = len(all_days) - 1
        if all_days[idx]["contributionCount"] == 0 and idx > 0:
            idx -= 1
        while idx >= 0 and all_days[idx]["contributionCount"] > 0:
            current_streak += 1
            idx -= 1

    repos_info = user.get("repositories") or {}
    repo_nodes = repos_info.get("nodes") or []
    total_repos = repos_info.get("totalCount", len(repo_nodes))
    total_stars = sum(r.get("stargazerCount", 0) for r in repo_nodes)

    lang_sizes: Counter[str] = Counter()
    lang_colors: dict[str, str] = {}
    wib = timezone(timedelta(hours=7))
    hour_counts = [0] * 24
    weekday_counts = [0] * 7

    for repo in repo_nodes:
        edges = (repo.get("languages") or {}).get("edges") or []
        for edge in edges:
            node = edge.get("node") or {}
            name = node.get("name")
            if name:
                lang_sizes[name] += edge.get("size", 0)
                lang_colors[name] = node.get("color") or "#8b949e"

        ref = repo.get("defaultBranchRef") or {}
        target = ref.get("target") or {}
        history = (target.get("history") or {}).get("nodes") or []
        for commit in history:
            ts = commit.get("committedDate")
            if not ts:
                continue
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(wib)
            hour_counts[dt.hour] += 1
            weekday_counts[dt.weekday()] += 1

    total_lang_bytes = sum(lang_sizes.values())
    sorted_langs = lang_sizes.most_common()
    top_langs = []
    other_bytes = 0
    for idx, (name, size) in enumerate(sorted_langs):
        if idx < 5:
            pct = (size / total_lang_bytes * 100.0) if total_lang_bytes else 0.0
            top_langs.append({"name": name, "size": size, "pct": pct, "color": lang_colors[name]})
        else:
            other_bytes += size
    if other_bytes > 0 and total_lang_bytes > 0:
        top_langs.append(
            {
                "name": "Other",
                "size": other_bytes,
                "pct": other_bytes / total_lang_bytes * 100.0,
                "color": "#6e7681",
            }
        )

    peak_hour = max(range(24), key=lambda h: hour_counts[h]) if any(hour_counts) else 21
    if 21 <= peak_hour or peak_hour <= 4:
        habit_tag = "tea-fueled night ops"
    elif 5 <= peak_hour <= 11:
        habit_tag = "morning tea & ROS nodes"
    elif 12 <= peak_hour <= 17:
        habit_tag = "afternoon tea & debugging"
    else:
        habit_tag = "evening tank maintenance"

    return {
        "total_contribs": cal.get("totalContributions", 0),
        "total_commits": cc.get("totalCommitContributions", 0),
        "longest_streak": longest_streak,
        "current_streak": current_streak,
        "total_repos": total_repos,
        "total_stars": total_stars,
        "followers": (user.get("followers") or {}).get("totalCount", 0),
        "weeks_26": weeks[-26:],
        "langs": top_langs,
        "lang_count": len(sorted_langs),
        "hour_counts": hour_counts,
        "peak_hour": peak_hour,
        "habit_tag": habit_tag,
    }


def iso_color_and_height(count: int) -> tuple[str, float]:
    if count <= 0:
        return "#1b212b", 3.5
    if count <= 2:
        return "#4a5d3d", 7.5
    if count <= 5:
        return "#b5892e", 11.5
    if count <= 9:
        return "#c83e4d", 15.5
    return "#f0c85a", 20.0


def render_isocalendar(m: dict) -> str:
    weeks = m["weeks_26"]
    tw = 10.0  # isometric half-width
    th = 5.0   # isometric half-height
    dx = 10.6
    dy = 4.4
    origin_x = 96.0
    origin_y = 74.0

    voxels = []
    for col, wk in enumerate(weeks):
        days = wk.get("contributionDays") or []
        for row, day in enumerate(days):
            cnt = day.get("contributionCount", 0)
            base_color, h = iso_color_and_height(cnt)
            top_c = base_color
            left_c = shade_hex(base_color, 0.78)
            right_c = shade_hex(base_color, 0.58)

            cx = origin_x + (col - row) * dx
            cy = origin_y + (col + row) * dy
            top_y = cy - h

            # Top diamond
            p_top = f"{cx:.1f},{top_y - th:.1f} {cx + tw:.1f},{top_y:.1f} {cx:.1f},{top_y + th:.1f} {cx - tw:.1f},{top_y:.1f}"
            # Left face
            p_left = f"{cx - tw:.1f},{top_y:.1f} {cx:.1f},{top_y + th:.1f} {cx:.1f},{cy + th:.1f} {cx - tw:.1f},{cy:.1f}"
            # Right face
            p_right = f"{cx:.1f},{top_y + th:.1f} {cx + tw:.1f},{top_y:.1f} {cx + tw:.1f},{cy:.1f} {cx:.1f},{cy + th:.1f}"

            voxels.append(
                f'<polygon points="{p_left}" fill="{left_c}"/>'
                f'<polygon points="{p_right}" fill="{right_c}"/>'
                f'<polygon points="{p_top}" fill="{top_c}"/>'
            )

    stats = [
        ("COMMITS (1Y)", str(m["total_commits"])),
        ("BEST STREAK", f"{m['longest_streak']}d"),
        ("REPOS", str(m["total_repos"])),
        ("STARS", str(m["total_stars"])),
    ]
    stat_svg = []
    for i, (label, val) in enumerate(stats):
        sx = 22 + i * 102
        stat_svg.append(
            f'<text x="{sx}" y="238" class="stat-label">{html.escape(label)}</text>'
            f'<text x="{sx}" y="255" class="stat-val">{html.escape(val)}</text>'
        )

    return f"""<svg viewBox="0 0 440 270" width="100%" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Isometric Commit Calendar">
  <style>
    .hdr {{ font-family: Consolas, 'Courier New', monospace; font-size: 11px; font-weight: 700; letter-spacing: 1.4px; fill: #d4af37; }}
    .sub {{ font-family: 'Segoe UI', Helvetica, Arial, sans-serif; font-size: 11px; fill: #8b949e; }}
    .pill {{ font-family: Consolas, 'Courier New', monospace; font-size: 10.5px; fill: #f2e9dc; font-weight: 700; }}
    .stat-label {{ font-family: Consolas, 'Courier New', monospace; font-size: 9.5px; fill: #8b949e; letter-spacing: 0.8px; }}
    .stat-val {{ font-family: 'Segoe UI', Helvetica, Arial, sans-serif; font-size: 14px; font-weight: 700; fill: #f2e9dc; }}
  </style>
  <rect x="0.5" y="0.5" width="439" height="269" rx="10" fill="#0d1117" stroke="#21262d" stroke-width="1"/>
  <text x="20" y="28" class="hdr">ISOMETRIC COMMIT CALENDAR</text>
  <text x="20" y="44" class="sub">last 26 weeks &#183; {html.escape(USERNAME)}</text>
  <rect x="316" y="16" width="104" height="22" rx="11" fill="#1c1115" stroke="#a62639" stroke-width="1"/>
  <text x="368" y="31" text-anchor="middle" class="pill">{m['total_contribs']} contribs</text>

  <g>
    {"".join(voxels)}
  </g>

  <line x1="20" y1="220" x2="420" y2="220" stroke="#21262d" stroke-width="1"/>
  {"".join(stat_svg)}
</svg>
"""


def render_habits(m: dict) -> str:
    # Languages bar (width=400, x=20, y=50, height=10)
    langs = m["langs"]
    bar_x = 20.0
    bar_w = 400.0
    segments = []
    cur_x = bar_x
    for i, lang in enumerate(langs):
        seg_w = (lang["pct"] / 100.0) * bar_w
        if i == len(langs) - 1:
            seg_w = max(0.0, (bar_x + bar_w) - cur_x)
        segments.append(
            f'<rect x="{cur_x:.2f}" y="50" width="{seg_w:.2f}" height="10" fill="{html.escape(lang["color"])}"/>'
        )
        cur_x += seg_w

    legend = []
    for idx, lang in enumerate(langs[:6]):
        col = idx % 2
        row = idx // 2
        lx = 22 + col * 204
        ly = 79 + row * 18
        legend.append(
            f'<circle cx="{lx}" cy="{ly - 3.5}" r="4" fill="{html.escape(lang["color"])}"/>'
            f'<text x="{lx + 10}" y="{ly}" class="lang-name">{html.escape(lang["name"])}</text>'
            f'<text x="{lx + 185}" y="{ly}" text-anchor="end" class="lang-pct">{lang["pct"]:.1f}%</text>'
        )

    # Hourly commit bars (WIB / UTC+7)
    hours = m["hour_counts"]
    max_h = max(hours) if any(hours) else 1
    peak_h = m["peak_hour"]
    bars = []
    base_y = 236.0
    max_bar_h = 46.0
    slot_w = 400.0 / 24.0
    for h in range(24):
        cnt = hours[h]
        bh = 3.0 if cnt == 0 else max(6.0, (cnt / max_h) * max_bar_h)
        bx = 20.0 + h * slot_w + 2.0
        bw = slot_w - 4.0
        by = base_y - bh
        if h == peak_h and cnt > 0:
            fill = "#d4af37"
        elif cnt > 0:
            fill = "#c83e4d" if cnt >= max_h * 0.6 else "#4a5d3d"
        else:
            fill = "#1c222b"
        bars.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2" fill="{fill}"/>')

    ticks = [(0, "00"), (6, "06"), (12, "12"), (18, "18"), (23, "23")]
    tick_svg = []
    for h, lbl in ticks:
        tx = 20.0 + h * slot_w + slot_w / 2.0
        tick_svg.append(f'<text x="{tx:.1f}" y="252" text-anchor="middle" class="tick">{lbl}</text>')

    return f"""<svg viewBox="0 0 440 270" width="100%" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Languages and Coding Habits">
  <defs>
    <clipPath id="langBarClip">
      <rect x="20" y="50" width="400" height="10" rx="5"/>
    </clipPath>
  </defs>
  <style>
    .hdr {{ font-family: Consolas, 'Courier New', monospace; font-size: 11px; font-weight: 700; letter-spacing: 1.4px; fill: #d4af37; }}
    .sub {{ font-family: 'Segoe UI', Helvetica, Arial, sans-serif; font-size: 11px; fill: #8b949e; }}
    .lang-name {{ font-family: 'Segoe UI', Helvetica, Arial, sans-serif; font-size: 11.5px; fill: #e6edf3; font-weight: 600; }}
    .lang-pct {{ font-family: Consolas, 'Courier New', monospace; font-size: 11px; fill: #8b949e; }}
    .tick {{ font-family: Consolas, 'Courier New', monospace; font-size: 9.5px; fill: #6e7681; }}
  </style>
  <rect x="0.5" y="0.5" width="439" height="269" rx="10" fill="#0d1117" stroke="#21262d" stroke-width="1"/>

  <text x="20" y="28" class="hdr">LANGUAGES ACTIVITY</text>
  <text x="420" y="28" text-anchor="end" class="sub">{m['lang_count']} languages</text>
  <g clip-path="url(#langBarClip)">
    <rect x="20" y="50" width="400" height="10" fill="#1c222b"/>
    {"".join(segments)}
  </g>
  {"".join(legend)}

  <line x1="20" y1="136" x2="420" y2="136" stroke="#21262d" stroke-width="1"/>

  <text x="20" y="158" class="hdr">CODING HABITS (WIB / UTC+7)</text>
  <text x="20" y="174" class="sub">Peak: {peak_h:02d}:00 WIB &#8212; {html.escape(m['habit_tag'])}</text>

  <line x1="20" y1="236" x2="420" y2="236" stroke="#21262d" stroke-width="1"/>
  {"".join(bars)}
  {"".join(tick_svg)}
</svg>
"""


def render_achievements(m: dict) -> str:
    cards = [
        {
            "rank": "S",
            "color": "#d4af37",
            "bg": "#2b2410",
            "title": "Fleet Commander (Panzer Vor!)",
            "desc": f"ROS 2 · VDA 5050 · PLC · {m['total_repos']} repos shipped",
            "pct": min(100, max(55, m["total_repos"] * 3)),
        },
        {
            "rank": "A",
            "color": "#c83e4d",
            "bg": "#2b1217",
            "title": "Proverb Collector",
            "desc": f"{m['total_contribs']} contributions this year (still sipping tea)",
            "pct": min(100, max(35, int(m["total_contribs"] / 3))),
        },
        {
            "rank": "A",
            "color": "#6b9955",
            "bg": "#182414",
            "title": "Polyglot Tank Crew",
            "desc": f"{m['lang_count']} languages deployed across robots, ERP & RF",
            "pct": min(100, max(45, m["lang_count"] * 7)),
        },
        {
            "rank": "B",
            "color": "#58a6ff",
            "bg": "#111e2e",
            "title": "Nocturnal Mechanic",
            "desc": f"Peak commit hour {m['peak_hour']:02d}:00 WIB · sanity held by sketching",
            "pct": min(100, max(40, 50 + m["longest_streak"] * 3)),
        },
    ]

    tiles = []
    for idx, c in enumerate(cards):
        col = idx % 2
        row = idx // 2
        tx = 20 + col * 438
        ty = 46 + row * 70
        bar_w = int(328 * (c["pct"] / 100.0))
        tiles.append(
            f'<g>'
            f'<rect x="{tx}" y="{ty}" width="418" height="60" rx="8" fill="#131820" stroke="#262c36" stroke-width="1"/>'
            f'<polygon points="{tx+32},{ty+12} {tx+49},{ty+21} {tx+49},{ty+39} {tx+32},{ty+48} {tx+15},{ty+39} {tx+15},{ty+21}" '
            f'fill="{c["bg"]}" stroke="{c["color"]}" stroke-width="1.5"/>'
            f'<text x="{tx+32}" y="{ty+35}" text-anchor="middle" class="rank" fill="{c["color"]}">{c["rank"]}</text>'
            f'<text x="{tx+64}" y="{ty+24}" class="ach-title">{html.escape(c["title"])}</text>'
            f'<text x="{tx+64}" y="{ty+40}" class="ach-desc">{html.escape(c["desc"])}</text>'
            f'<rect x="{tx+64}" y="{ty+48}" width="328" height="4" rx="2" fill="#21262d"/>'
            f'<rect x="{tx+64}" y="{ty+48}" width="{bar_w}" height="4" rx="2" fill="{c["color"]}"/>'
            f'</g>'
        )

    return f"""<svg viewBox="0 0 896 196" width="100%" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Sensha-do Engineer Achievements">
  <style>
    .hdr {{ font-family: Consolas, 'Courier New', monospace; font-size: 11px; font-weight: 700; letter-spacing: 1.5px; fill: #d4af37; }}
    .tag {{ font-family: Consolas, 'Courier New', monospace; font-size: 10px; letter-spacing: 1px; fill: #8b949e; }}
    .rank {{ font-family: Georgia, 'Times New Roman', serif; font-size: 15px; font-weight: 700; }}
    .ach-title {{ font-family: 'Segoe UI', Helvetica, Arial, sans-serif; font-size: 13px; font-weight: 700; fill: #f2e9dc; }}
    .ach-desc {{ font-family: 'Segoe UI', Helvetica, Arial, sans-serif; font-size: 11px; fill: #9aa5b5; }}
  </style>
  <rect x="0.5" y="0.5" width="895" height="195" rx="10" fill="#0d1117" stroke="#21262d" stroke-width="1"/>
  <text x="20" y="28" class="hdr">SENSHA-D&#332; // ENGINEER ACHIEVEMENTS</text>
  <text x="876" y="28" text-anchor="end" class="tag">ST. GLORIANA DIVISION</text>
  {"".join(tiles)}
</svg>
"""


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        raise SystemExit("GITHUB_TOKEN environment variable is required")

    user = fetch_github_data(token)
    metrics = compute_metrics(user)

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    (ASSETS_DIR / "metrics-isocalendar.svg").write_text(render_isocalendar(metrics), encoding="utf-8")
    (ASSETS_DIR / "metrics-habits.svg").write_text(render_habits(metrics), encoding="utf-8")
    (ASSETS_DIR / "metrics-achievements.svg").write_text(render_achievements(metrics), encoding="utf-8")
    print(
        f"Generated metrics SVGs for {USERNAME}: "
        f"contribs={metrics['total_contribs']}, repos={metrics['total_repos']}, "
        f"peak={metrics['peak_hour']:02d}:00 WIB ({metrics['habit_tag']})"
    )


if __name__ == "__main__":
    main()
