"""tools/colony_intel.py — pulls colony/competitor data and generates a PDF report.

Data sources, cheapest/most-reliable first:
  1. Public REST API (no token): user/find, user/rooms, user/stats, leaderboard/find.
     Works for ANY player, including ones who never shared a token with us.
  2. Authenticated REST API (SCREEPS_TOKEN via token_source.load_token()):
     user/memory (reads OUR OWN Memory tree), game/map-stats (RCL + owner for any
     room), game/room-overview (per-room time series for any room, interval stats).
  3. teamNet (read from OUR own Memory.teamNet, written by sys.teamnet.js): the
     richest source for allies — Casualkilla420 and Psyche publish full roomsInfo,
     economy, creep rosters, death logs, and intel scans into our Memory because
     sys.teamnet.js already negotiates and ingests it. This is NOT available for
     players outside the alliance (we can't read a non-ally's private Memory).

What this tool CANNOT get for anyone, ally or not, without more in-game code:
  - CPU bucket/usage for non-allies (teamNet exposes it for allies only)
  - Combat logs beyond what teamNet's warlog records
  - Market/credits for non-allies

Usage:
    python tools/colony_intel.py report                     # full PDF, all known players
    python tools/colony_intel.py report --out my_report.pdf
    python tools/colony_intel.py pull                        # just print collected data as JSON
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent))

from screeps_api import ScreepsClient, ScreepsAuthError
from token_source import load_token, TokenSourceError

PUBLIC_BASE = "https://screeps.com"
_last_public_request = 0.0
OUT_DEFAULT = Path(__file__).parent.parent / "colony_report.pdf"

# Players to compare. Edit this list to add/remove players.
PLAYERS = ["Raithe", "Psyche", "Casualkilla420"]


# ── Public (unauthenticated) API helpers ─────────────────────────────────

def _public_get(path: str, params: dict) -> dict:
    global _last_public_request
    gap = 0.5 - (time.monotonic() - _last_public_request)
    if gap > 0:
        time.sleep(gap)
    resp = httpx.get(f"{PUBLIC_BASE}{path}", params=params, timeout=15.0)
    _last_public_request = time.monotonic()
    resp.raise_for_status()
    return resp.json()


def find_user(username: str) -> dict | None:
    data = _public_get("/api/user/find", {"username": username})
    return data.get("user") if data.get("ok") == 1 else None


def user_rooms(user_id: str) -> dict:
    data = _public_get("/api/user/rooms", {"id": user_id})
    return data.get("shards", {}) if data.get("ok") == 1 else {}


def user_stats(user_id: str, interval: int) -> dict:
    data = _public_get("/api/user/stats", {"id": user_id, "interval": interval})
    return data.get("stats", {}) if data.get("ok") == 1 else {}


def leaderboard_find(username: str, season: str) -> dict | None:
    data = _public_get(
        "/api/leaderboard/find",
        {"mode": "world", "season": season, "username": username},
    )
    return data if data.get("ok") == 1 else None


def gcl_level(points: int) -> int:
    return int((points / 1_000_000) ** (1 / 2.4)) + 1


# ── Authenticated helpers (our own token) ────────────────────────────────

def make_authed_client(shard: str = "shard1") -> ScreepsClient | None:
    try:
        token = load_token()
    except TokenSourceError:
        return None
    return ScreepsClient(token, shard=shard)


def get_rcl_via_map_stats(client: ScreepsClient, shard_rooms: dict[str, list[str]]) -> dict:
    """Returns {shard/room -> {owner, level}} for every room across all shards.

    ``shard_rooms`` maps shard name to a list of room names on that shard.
    Each shard is queried with its own client so the API returns the correct
    owner/level (map-stats results are shard-scoped; mixing shards in one call
    silently returns stale or unrelated data for rooms on the wrong shard).
    """
    out: dict[str, dict] = {}
    token = client._token  # reuse the same credential, different shard per call
    for shard, rooms in shard_rooms.items():
        if not rooms:
            continue
        try:
            shard_client = ScreepsClient(token, shard=shard)
            resp = shard_client.get_map_stats(rooms)
        except (ScreepsAuthError, Exception):
            continue
        for room, info in resp.get("stats", {}).items():
            own = info.get("own")
            if own:
                out[f"{shard}/{room}"] = {"owner": own.get("user"), "rcl": own.get("level")}
    return out


def get_our_memory(client: ScreepsClient) -> dict:
    try:
        mem = client.get_user_memory("")
    except (ScreepsAuthError, Exception):
        return {}
    return mem or {}


# ── Data assembly ─────────────────────────────────────────────────────────

def collect(season: str | None = None) -> dict:
    now = datetime.now(timezone.utc)
    if season is None:
        season = now.strftime("%Y-%m")

    result = {"season": season, "generated": now.isoformat(), "players": {}}

    # Step 1-5: public API per player (works even with no token at all)
    for name in PLAYERS:
        user = find_user(name)
        if not user:
            result["players"][name] = {"error": "user not found"}
            continue
        uid = user["_id"]
        rooms = user_rooms(uid)
        daily = user_stats(uid, 1440)
        hourly = user_stats(uid, 8)
        lb = leaderboard_find(name, season)

        result["players"][name] = {
            "id": uid,
            "gcl_points": user.get("gcl", 0),
            "gcl_level": gcl_level(user.get("gcl", 0)),
            "rooms": rooms,
            "daily": daily,
            "hourly": hourly,
            "leaderboard": {"rank": lb.get("rank"), "score": lb.get("score")} if lb else None,
        }

    # Step 6: authenticated extras (RCL for every room we know about, and our
    # own Memory — which, thanks to sys.teamnet.js, also carries rich ally data).
    client = make_authed_client()
    if client:
        # Collect rooms per shard so each shard is queried with its own client.
        all_shard_rooms: dict[str, list[str]] = {}
        for p in result["players"].values():
            for shard, rooms in p.get("rooms", {}).items():
                all_shard_rooms.setdefault(shard, []).extend(rooms)
        rcl_map = get_rcl_via_map_stats(client, all_shard_rooms) if all_shard_rooms else {}

        for name, p in result["players"].items():
            if "rooms" not in p:
                continue
            # rcl_map is keyed as "shard/room".
            p["room_rcl"] = {
                room: rcl_map[f"{shard}/{room}"]["rcl"]
                for shard, shard_rooms in p["rooms"].items()
                for room in shard_rooms
                if f"{shard}/{room}" in rcl_map
            }

        our_mem = get_our_memory(client)
        result["our_memory_available"] = bool(our_mem)
        team_net = our_mem.get("teamNet", {}) if our_mem else {}
        for name in PLAYERS:
            if name in team_net and name in result["players"]:
                result["players"][name]["teamnet"] = team_net[name]
        if our_mem:
            result["players"].setdefault("Raithe", {})["own_telemetry"] = our_mem.get("telemetry", {})
    else:
        result["our_memory_available"] = False
        result["auth_note"] = "SCREEPS_TOKEN not set — RCL and teamNet data skipped. See capture_config.bat."

    return result


# ── Report generation ──────────────────────────────────────────────────

def generate_pdf(data: dict, out_path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.ticker as mticker
    import numpy as np
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.units import inch
    from reportlab.lib import colors
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Image, Table, TableStyle, PageBreak, Flowable,
    )
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

    players = data["players"]
    names = [n for n in PLAYERS if n in players and "error" not in players[n]]
    tmp_dir = out_path.parent / "_colony_intel_charts"
    tmp_dir.mkdir(exist_ok=True)

    PLAYER_COLORS = {"Raithe": "#8f18bd", "Psyche": "#077b63", "Casualkilla420": "#ffd23f"}
    colors_for = [PLAYER_COLORS.get(n, "#888888") for n in names]

    charts = []

    # Chart: daily harvest
    fig, ax = plt.subplots(figsize=(7, 3.5))
    vals = [players[n]["daily"].get("energyHarvested", 0) for n in names]
    bars = ax.bar(names, vals, color=colors_for, edgecolor="#222")
    ax.set_title("Daily Energy Harvested", fontweight="bold")
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{x/1e6:.1f}M" if x >= 1e6 else f"{x/1e3:.0f}K"))
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width()/2, b.get_height(), f"{v:,.0f}", ha="center", va="bottom", fontsize=9)
    plt.tight_layout()
    p = tmp_dir / "harvest.png"
    plt.savefig(p, dpi=150); plt.close()
    charts.append(("Energy Production", p, "Daily energy harvested per player, from /api/user/stats."))

    # Chart: RCL comparison (if we have auth data)
    rcl_vals = []
    for n in names:
        rcls = list(players[n].get("room_rcl", {}).values())
        rcl_vals.append(max(rcls) if rcls else None)
    if any(v is not None for v in rcl_vals):
        fig, ax = plt.subplots(figsize=(7, 3))
        plot_vals = [v if v is not None else 0 for v in rcl_vals]
        bars = ax.bar(names, plot_vals, color=colors_for, edgecolor="#222")
        ax.set_title("Highest Room Controller Level (RCL)", fontweight="bold")
        ax.set_ylim(0, 8)
        for b, v in zip(bars, rcl_vals):
            label = str(v) if v is not None else "?"
            ax.text(b.get_x() + b.get_width()/2, b.get_height() + 0.1, label, ha="center", va="bottom", fontsize=10)
        plt.tight_layout()
        p = tmp_dir / "rcl.png"
        plt.savefig(p, dpi=150); plt.close()
        charts.append(("Room Controller Level", p, "Highest RCL per player, from authenticated game/map-stats."))

    # Chart: energy allocation pies
    fig, axes = plt.subplots(1, len(names), figsize=(7, 3))
    if len(names) == 1:
        axes = [axes]
    cats = ["energyControl", "energyCreeps", "energyConstruction"]
    cat_labels = ["Controller", "Creeps", "Construction"]
    for ax, n in zip(axes, names):
        vals = [players[n]["daily"].get(c, 0) for c in cats]
        if sum(vals) > 0:
            ax.pie(vals, labels=cat_labels, autopct="%1.0f%%", textprops={"fontsize": 7})
        ax.set_title(n, fontsize=10, fontweight="bold")
    plt.suptitle("Energy Allocation (Daily)", fontweight="bold", y=1.02)
    plt.tight_layout()
    p = tmp_dir / "allocation.png"
    plt.savefig(p, dpi=150, bbox_inches="tight"); plt.close()
    charts.append(("Energy Allocation", p, "Where each player's daily energy goes: controller, creep bodies, or construction."))

    # Chart: creep produced vs lost
    fig, ax = plt.subplots(figsize=(7, 3.5))
    x = np.arange(len(names))
    w = 0.35
    produced = [players[n]["daily"].get("creepsProduced", 0) for n in names]
    lost = [players[n]["daily"].get("creepsLost", 0) for n in names]
    ax.bar(x - w/2, produced, w, label="Produced", color="#59a14f", edgecolor="#222")
    ax.bar(x + w/2, lost, w, label="Lost", color="#e15759", edgecolor="#222")
    ax.set_xticks(x); ax.set_xticklabels(names)
    ax.set_title("Creep Production vs Losses (Daily)", fontweight="bold")
    ax.legend()
    plt.tight_layout()
    p = tmp_dir / "creeps.png"
    plt.savefig(p, dpi=150); plt.close()
    charts.append(("Creep Roster", p, "Daily creeps produced vs lost — a high loss rate signals combat or logistics problems."))

    # Chart: leaderboard rank
    ranks = [players[n]["leaderboard"]["rank"] if players[n].get("leaderboard") else None for n in names]
    if any(r is not None for r in ranks):
        fig, ax = plt.subplots(figsize=(7, 3))
        plot_r = [r if r is not None else 99999 for r in ranks]
        bars = ax.barh(names, plot_r, color=colors_for, edgecolor="#222")
        ax.set_title(f"Leaderboard Rank — {data['season']}", fontweight="bold")
        ax.invert_xaxis()
        for b, r in zip(bars, ranks):
            label = f"#{r}" if r is not None else "unranked"
            ax.text(b.get_width(), b.get_y() + b.get_height()/2, label, ha="right", va="center", fontsize=10, color="white", fontweight="bold")
        plt.tight_layout()
        p = tmp_dir / "rank.png"
        plt.savefig(p, dpi=150); plt.close()
        charts.append(("Leaderboard Position", p, "World leaderboard rank by GCL score for this season."))

    # ── PDF assembly ──
    doc = SimpleDocTemplate(str(out_path), pagesize=letter,
                            topMargin=0.5*inch, bottomMargin=0.5*inch,
                            leftMargin=0.75*inch, rightMargin=0.75*inch)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("T", parent=styles["Title"], fontSize=20, textColor=colors.HexColor("#1a1a2e"))
    sub_style = ParagraphStyle("S", parent=styles["Normal"], fontSize=10, textColor=colors.gray, spaceAfter=16)
    head_style = ParagraphStyle("H", parent=styles["Heading2"], fontSize=13, textColor=colors.HexColor("#1a1a2e"), spaceBefore=14, spaceAfter=6)
    body_style = ParagraphStyle("B", parent=styles["Normal"], fontSize=9.5, leading=13)

    story: list[Flowable] = [
        Paragraph("Screeps Colony Intelligence Report", title_style),
        Paragraph(f"Season {data['season']} &bull; Generated {data['generated'][:19]} UTC", sub_style),
    ]

    # Overview table
    story.append(Paragraph("Player Overview", head_style))
    rows = [["Player", "GCL Pts", "GCL Lvl", "Rooms", "Rank", "RCL (max)"]]
    for n in names:
        p = players[n]
        room_list = [r for shard in p.get("rooms", {}).values() for r in shard]
        rcl = max(p.get("room_rcl", {}).values()) if p.get("room_rcl") else "?"
        lb = p.get("leaderboard")
        rank = f"#{lb['rank']}" if lb and lb.get("rank") else "?"
        rows.append([n, f"{p['gcl_points']:,}", str(p["gcl_level"]), ", ".join(room_list) or "?", rank, str(rcl)])
    t = Table(rows, colWidths=[1.1*inch, 0.9*inch, 0.7*inch, 1.6*inch, 0.7*inch, 0.9*inch])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#1a1a2e")),
        ("TEXTCOLOR", (0,0), (-1,0), colors.white),
        ("FONTSIZE", (0,0), (-1,-1), 8.5),
        ("GRID", (0,0), (-1,-1), 0.5, colors.HexColor("#ccc")),
        ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.white, colors.HexColor("#f5f5f5")]),
    ]))
    story.append(t)

    if not data.get("our_memory_available"):
        story.append(Spacer(1, 8))
        story.append(Paragraph(
            "<b>Note:</b> SCREEPS_TOKEN not set, so RCL and ally-telemetry data "
            "(from teamNet) could not be pulled. Set SCREEPS_TOKEN or edit "
            "capture_config.bat to unlock those sections.", body_style))

    for title, img_path, caption in charts:
        story.append(Spacer(1, 10))
        story.append(Paragraph(title, head_style))
        story.append(Image(str(img_path), width=6.5*inch, height=3*inch))
        story.append(Spacer(1, 4))
        story.append(Paragraph(caption, body_style))

    story.append(PageBreak())
    story.append(Paragraph("Data Gaps", head_style))
    gaps = [
        "Non-ally CPU/bucket usage — only visible for teamNet allies.",
        "Historical trend lines — API returns only latest snapshot; needs regular polling + storage to chart over time.",
        "Market/credit balances for non-allies.",
        "Combat details beyond what an ally's own warlog records.",
    ]
    for g in gaps:
        story.append(Paragraph(f"&bull; {g}", body_style))

    doc.build(story)

    for f in tmp_dir.glob("*.png"):
        f.unlink()
    tmp_dir.rmdir()


def main():
    parser = argparse.ArgumentParser(description="Screeps colony intel report generator")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_pull = sub.add_parser("pull", help="Collect data and print as JSON")
    p_pull.add_argument("--season", default=None)

    p_report = sub.add_parser("report", help="Collect data and generate PDF report")
    p_report.add_argument("--season", default=None)
    p_report.add_argument("--out", default=str(OUT_DEFAULT))

    args = parser.parse_args()

    data = collect(season=args.season)

    if args.cmd == "pull":
        print(json.dumps(data, indent=2, default=str))
    elif args.cmd == "report":
        out_path = Path(args.out)
        generate_pdf(data, out_path)
        print(f"Report saved: {out_path}")


if __name__ == "__main__":
    main()
