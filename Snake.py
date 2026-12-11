"""Pixel Snake — a zero-dependency Python web server and pixel-art Snake game.

Run with:
    python Snake.py
Optional flags:
    --port 8000       Port to bind (auto-selects next free port if busy)
    --no-browser      Do not automatically open the browser
"""

from __future__ import annotations

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
import webbrowser

APP_DIR = Path(__file__).resolve().parent
DATA_FILE = APP_DIR / "snake_data.json"

MIN_GRID = 4
MAX_GRID = 40
MIN_SPEED_MS = 40
MAX_SPEED_MS = 1000
INITIAL_SNAKE_LENGTH = 3

STANDARD_SIZES = [
    (6, 6),
    (8, 8),
    (10, 10),
    (12, 12),
    (14, 14),
]

SPEEDS = {
    "low": {"key": "low", "label": "Low", "sub": "3.8/s", "ms": 260, "rank": 1},
    "medium": {"key": "medium", "label": "Medium", "sub": "5.3/s", "ms": 190, "rank": 2},
    "high": {"key": "high", "label": "High", "sub": "7.7/s", "ms": 130, "rank": 3},
    "extreme": {"key": "extreme", "label": "Extreme", "sub": "11.4/s", "ms": 88, "rank": 4},
}

# 20 achievements ordered strictly from easiest (1) to hardest (20).
ACHIEVEMENTS = [
    {
        "id": "first_crunch",
        "order": 1,
        "title": "First Crunch",
        "description": "Eat your first red apple in any game.",
        "tier": "Starter",
    },
    {
        "id": "snack_time",
        "order": 2,
        "title": "Snack Time",
        "description": "Reach a score of 5 in a single game.",
        "tier": "Starter",
    },
    {
        "id": "custom_architect",
        "order": 3,
        "title": "Custom Architect",
        "description": "Finish a round on a custom non-square m x n grid (m != n).",
        "tier": "Starter",
    },
    {
        "id": "appetite_rising",
        "order": 4,
        "title": "Appetite Rising",
        "description": "Reach a score of 10 in a single game.",
        "tier": "Starter",
    },
    {
        "id": "cozy_six",
        "order": 5,
        "title": "Cozy Six",
        "description": "Score 15+ on a 6x6 board at Low speed (or faster).",
        "tier": "Bronze",
    },
    {
        "id": "speed_walker",
        "order": 6,
        "title": "Speed Walker",
        "description": "Score 10+ on Medium speed (or faster).",
        "tier": "Bronze",
    },
    {
        "id": "octo_nibbler",
        "order": 7,
        "title": "Octo Nibbler",
        "description": "Score 20+ on an 8x8 board at Low speed (or faster).",
        "tier": "Bronze",
    },
    {
        "id": "apple_collector_50",
        "order": 8,
        "title": "Fifty Strong",
        "description": "Eat 50 apples across all games combined.",
        "tier": "Bronze",
    },
    {
        "id": "quick_reflexes",
        "order": 9,
        "title": "Quick Reflexes",
        "description": "Score 15+ on High speed (or faster).",
        "tier": "Silver",
    },
    {
        "id": "deca_master",
        "order": 10,
        "title": "Deca Master",
        "description": "Score 35+ on a 10x10 board at Medium speed (or faster).",
        "tier": "Silver",
    },
    {
        "id": "full_6x6",
        "order": 11,
        "title": "6x6 Perfection",
        "description": "Full score (33/33) on a 6x6 board at Low speed (or faster).",
        "tier": "Silver",
    },
    {
        "id": "extreme_survivor",
        "order": 12,
        "title": "Extreme Survivor",
        "description": "Score 15+ on Extreme speed.",
        "tier": "Silver",
    },
    {
        "id": "dozen_dash",
        "order": 13,
        "title": "Dozen Dash",
        "description": "Score 50+ on a 12x12 board at Medium speed (or faster).",
        "tier": "Gold",
    },
    {
        "id": "full_8x8",
        "order": 14,
        "title": "8x8 Perfection",
        "description": "Full score (61/61) on an 8x8 board at Medium speed (or faster).",
        "tier": "Gold",
    },
    {
        "id": "apple_hoarder_250",
        "order": 15,
        "title": "Apple Hoarder",
        "description": "Eat 250 apples across all games combined.",
        "tier": "Gold",
    },
    {
        "id": "high_centurion",
        "order": 16,
        "title": "High-Speed Pro",
        "description": "Score 60+ on High speed (or faster).",
        "tier": "Gold",
    },
    {
        "id": "full_10x10",
        "order": 17,
        "title": "10x10 Perfection",
        "description": "Full score (97/97) on a 10x10 board at Medium speed (or faster).",
        "tier": "Platinum",
    },
    {
        "id": "extreme_ace",
        "order": 18,
        "title": "Extreme Ace",
        "description": "Score 40+ on Extreme speed.",
        "tier": "Platinum",
    },
    {
        "id": "full_12x12",
        "order": 19,
        "title": "12x12 Perfection",
        "description": "Full score (141/141) on a 12x12 board at High speed (or faster).",
        "tier": "Legend",
    },
    {
        "id": "full_14x14",
        "order": 20,
        "title": "14x14 Grand Serpent",
        "description": "Full score (193/193) on a 14x14 board at High speed (or faster).",
        "tier": "Legend",
    },
]

_STATE_LOCK = threading.Lock()


def default_state() -> dict:
    """Return a fresh persistence payload."""
    return {
        "total_apples": 0,
        "games_played": 0,
        "best_score": 0,
        "high_scores": {},
        "unlocked": [],
        "preferences": {
            "theme": "light",
            "muted": False,
        },
        "reported_runs": {},
    }


def _sanitize_state(raw: object) -> dict:
    """Normalize loaded JSON data into a valid state dictionary."""
    base = default_state()
    if not isinstance(raw, dict):
        return base
    base["total_apples"] = max(0, int(raw.get("total_apples", 0) or 0))
    base["games_played"] = max(0, int(raw.get("games_played", 0) or 0))
    base["best_score"] = max(0, int(raw.get("best_score", 0) or 0))

    hs = raw.get("high_scores")
    if isinstance(hs, dict):
        base["high_scores"] = {
            str(k): max(0, int(v or 0)) for k, v in hs.items()
        }

    valid_ids = {a["id"] for a in ACHIEVEMENTS}
    unlocked = raw.get("unlocked")
    if isinstance(unlocked, list):
        base["unlocked"] = [aid for aid in unlocked if aid in valid_ids]

    prefs = raw.get("preferences")
    if isinstance(prefs, dict):
        theme = prefs.get("theme")
        base["preferences"]["theme"] = theme if theme in ("light", "dark") else "light"
        base["preferences"]["muted"] = bool(prefs.get("muted", False))

    runs = raw.get("reported_runs")
    if isinstance(runs, dict):
        # Keep only the most recent 50 run checkpoints to bound file size.
        items = list(runs.items())[-50:]
        base["reported_runs"] = {
            str(k): max(0, int(v or 0)) for k, v in items
        }

    return base


def load_state(data_file: Path = DATA_FILE) -> dict:
    """Load saved progress from disk."""
    if not data_file.exists():
        return default_state()
    try:
        with data_file.open("r", encoding="utf-8") as fh:
            return _sanitize_state(json.load(fh))
    except (OSError, ValueError, TypeError):
        return default_state()


def save_state(state: dict, data_file: Path = DATA_FILE) -> None:
    """Atomically write state JSON to disk."""
    tmp = data_file.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2)
    os.replace(tmp, data_file)


def max_possible_score(cols: int, rows: int) -> int:
    """Return the maximum apple score for a board of cols x rows."""
    return max(0, cols * rows - INITIAL_SNAKE_LENGTH)


def target_apple_count(cols: int, rows: int) -> int:
    """Return simultaneous apples on grid: floor(cells / 30), minimum 1."""
    return max(1, (cols * rows) // 30)


def resolve_speed_rank(speed_key: str, custom_ms: int | None = None) -> int:
    """Return achievement speed rank (0..4) for standard or custom speed."""
    if speed_key in SPEEDS:
        return SPEEDS[speed_key]["rank"]
    if speed_key == "custom" and custom_ms is not None:
        if custom_ms <= SPEEDS["extreme"]["ms"]:
            return 4
        if custom_ms <= SPEEDS["high"]["ms"]:
            return 3
        if custom_ms <= SPEEDS["medium"]["ms"]:
            return 2
        if custom_ms <= SPEEDS["low"]["ms"]:
            return 1
        return 0
    return 1


def evaluate_achievements(
    total_apples: int,
    cols: int,
    rows: int,
    speed_key: str,
    score: int,
    game_ended: bool,
    already_unlocked: set[str],
    custom_ms: int | None = None,
) -> list[str]:
    """Return newly unlocked achievement IDs in order from easiest to hardest."""
    speed_rank = resolve_speed_rank(speed_key, custom_ms)
    checks = {
        "first_crunch": score >= 1,
        "snack_time": score >= 5,
        "custom_architect": cols != rows and game_ended,
        "appetite_rising": score >= 10,
        "cozy_six": cols == 6 and rows == 6 and speed_rank >= 1 and score >= 15,
        "speed_walker": speed_rank >= 2 and score >= 10,
        "octo_nibbler": cols == 8 and rows == 8 and speed_rank >= 1 and score >= 20,
        "apple_collector_50": total_apples >= 50,
        "quick_reflexes": speed_rank >= 3 and score >= 15,
        "deca_master": cols == 10 and rows == 10 and speed_rank >= 2 and score >= 35,
        "full_6x6": cols == 6 and rows == 6 and speed_rank >= 1 and score >= max_possible_score(6, 6),
        "extreme_survivor": speed_rank >= 4 and score >= 15,
        "dozen_dash": cols == 12 and rows == 12 and speed_rank >= 2 and score >= 50,
        "full_8x8": cols == 8 and rows == 8 and speed_rank >= 2 and score >= max_possible_score(8, 8),
        "apple_hoarder_250": total_apples >= 250,
        "high_centurion": speed_rank >= 3 and score >= 60,
        "full_10x10": cols == 10 and rows == 10 and speed_rank >= 2 and score >= max_possible_score(10, 10),
        "extreme_ace": speed_rank >= 4 and score >= 40,
        "full_12x12": cols == 12 and rows == 12 and speed_rank >= 3 and score >= max_possible_score(12, 12),
        "full_14x14": cols == 14 and rows == 14 and speed_rank >= 3 and score >= max_possible_score(14, 14),
    }
    newly_unlocked = []
    for ach in ACHIEVEMENTS:
        aid = ach["id"]
        if aid not in already_unlocked and checks.get(aid, False):
            newly_unlocked.append(aid)
    return newly_unlocked


def apply_progress(payload: dict, data_file: Path = DATA_FILE) -> dict:
    """Validate a progress update, persist state, and return updated view + unlocks."""
    cols = int(payload.get("cols", 10))
    rows = int(payload.get("rows", 10))
    if not (MIN_GRID <= cols <= MAX_GRID and MIN_GRID <= rows <= MAX_GRID):
        raise ValueError(f"Grid dimensions must be between {MIN_GRID} and {MAX_GRID}.")

    speed_key = str(payload.get("speed", "medium"))
    custom_ms: int | None = None
    if speed_key == "custom":
        raw_ms = payload.get("custom_ms")
        if raw_ms is None:
            raise ValueError("Custom speed requires custom_ms.")
        custom_ms = int(raw_ms)
        if not (MIN_SPEED_MS <= custom_ms <= MAX_SPEED_MS):
            raise ValueError(f"Custom speed interval must be between {MIN_SPEED_MS} and {MAX_SPEED_MS} ms.")
    elif speed_key not in SPEEDS:
        raise ValueError("Invalid speed selection.")

    score = max(0, min(int(payload.get("score", 0)), max_possible_score(cols, rows)))
    game_ended = bool(payload.get("game_ended", False))
    run_id = str(payload.get("run_id", "default"))[:64]

    with _STATE_LOCK:
        state = load_state(data_file)
        prev_reported = state["reported_runs"].get(run_id, 0)
        delta = max(0, score - prev_reported)
        state["reported_runs"][run_id] = max(prev_reported, score)
        if len(state["reported_runs"]) > 50:
            oldest_key = next(iter(state["reported_runs"]))
            state["reported_runs"].pop(oldest_key, None)

        state["total_apples"] += delta
        if game_ended:
            state["games_played"] += 1
        state["best_score"] = max(state["best_score"], score)

        board_key = f"{cols}x{rows}:{speed_key}"
        state["high_scores"][board_key] = max(state["high_scores"].get(board_key, 0), score)

        already = set(state["unlocked"])
        newly_unlocked = evaluate_achievements(
            total_apples=state["total_apples"],
            cols=cols,
            rows=rows,
            speed_key=speed_key,
            score=score,
            game_ended=game_ended,
            already_unlocked=already,
            custom_ms=custom_ms,
        )
        state["unlocked"].extend(newly_unlocked)
        save_state(state, data_file)

    return {
        "state": public_state(state),
        "newly_unlocked": newly_unlocked,
    }


def public_state(state: dict) -> dict:
    """Return the client-facing state payload."""
    return {
        "total_apples": state["total_apples"],
        "games_played": state["games_played"],
        "best_score": state["best_score"],
        "high_scores": state["high_scores"],
        "unlocked": state["unlocked"],
        "preferences": state["preferences"],
        "achievements": ACHIEVEMENTS,
        "speeds": SPEEDS,
        "standard_sizes": STANDARD_SIZES,
        "limits": {
            "min_grid": MIN_GRID,
            "max_grid": MAX_GRID,
            "min_speed_ms": MIN_SPEED_MS,
            "max_speed_ms": MAX_SPEED_MS,
            "initial_length": INITIAL_SNAKE_LENGTH,
        },
    }


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Pixel Snake — Googly Eyes Edition</title>
<style>
  :root {
    --bg: #f4efe6;
    --panel: #fffdf8;
    --panel-alt: #f0e8da;
    --border: #3a4a3d;
    --shadow: #b8c2b2;
    --text: #223026;
    --muted: #5a6b5d;
    --accent: #2f9e44;
    --accent-hover: #2b8a3e;
    --accent-soft: #d3f9d8;
    --danger: #e03131;
    --gold: #e67700;
    --grid-a: #e6f4d7;
    --grid-b: #daf0c4;
    --board-frame: #46604a;
    --badge-bg: #ebe3d3;
  }

  [data-theme="dark"] {
    --bg: #121622;
    --panel: #1b2234;
    --panel-alt: #242d44;
    --border: #5c7299;
    --shadow: #090c14;
    --text: #edf3ff;
    --muted: #9eb0d1;
    --accent: #38d96c;
    --accent-hover: #2bc25c;
    --accent-soft: #173c2b;
    --danger: #ff5c5c;
    --gold: #ffbe3b;
    --grid-a: #1a2336;
    --grid-b: #1f2a40;
    --board-frame: #4d648d;
    --badge-bg: #27324b;
  }

  * {
    box-sizing: border-box;
    border-radius: 0 !important;
  }

  body {
    margin: 0;
    padding: 18px;
    background: var(--bg);
    color: var(--text);
    font-family: "Consolas", "Courier New", monospace;
    line-height: 1.4;
    transition: background-color 0.15s ease, color 0.15s ease;
  }

  .app-shell {
    max-width: 1180px;
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    gap: 16px;
  }

  .pixel-box {
    background: var(--panel);
    border: 3px solid var(--border);
    box-shadow: 4px 4px 0 var(--shadow);
  }

  header.topbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 14px 18px;
  }

  .brand {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  .brand-icon {
    width: 36px;
    height: 36px;
    background: #40c057;
    border: 3px solid #1b7a2b;
    position: relative;
    flex-shrink: 0;
  }

  .brand-icon::before,
  .brand-icon::after {
    content: "";
    position: absolute;
    top: 6px;
    width: 9px;
    height: 9px;
    background: #ffffff;
    box-shadow: inset -3px -3px 0 #111111;
  }
  .brand-icon::before { left: 4px; }
  .brand-icon::after { right: 4px; }

  .brand h1 {
    margin: 0;
    font-size: 1.35rem;
    letter-spacing: 1px;
    text-transform: uppercase;
  }

  .brand p {
    margin: 0;
    font-size: 0.78rem;
    color: var(--muted);
  }

  .top-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }

  button, input {
    font-family: inherit;
    font-weight: 700;
  }

  .btn {
    cursor: pointer;
    padding: 8px 12px;
    border: 3px solid var(--border);
    background: var(--panel-alt);
    color: var(--text);
    box-shadow: 3px 3px 0 var(--shadow);
    font-size: 0.85rem;
    text-transform: uppercase;
    transition: transform 0.05s ease;
  }

  .btn:hover {
    filter: brightness(1.05);
  }

  .btn:active {
    transform: translate(2px, 2px);
    box-shadow: 1px 1px 0 var(--shadow);
  }

  .btn-primary {
    background: var(--accent);
    color: #0b2412;
    border-color: #164e21;
  }

  .btn-primary:hover {
    background: var(--accent-hover);
  }

  .btn-active {
    background: var(--accent-soft);
    border-color: var(--accent);
    color: var(--text);
  }

  .btn-danger {
    background: var(--danger);
    color: #ffffff;
    border-color: #6b1111;
  }

  .workspace {
    display: grid;
    grid-template-columns: minmax(320px, 1.15fr) minmax(300px, 0.85fr);
    gap: 16px;
    align-items: start;
  }

  @media (max-width: 900px) {
    .workspace {
      grid-template-columns: 1fr;
    }
  }

  .game-card {
    padding: 16px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }

  .hud-bar {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 8px;
  }

  @media (max-width: 520px) {
    .hud-bar {
      grid-template-columns: repeat(2, 1fr);
    }
  }

  .hud-stat {
    background: var(--panel-alt);
    border: 2px solid var(--border);
    padding: 8px 10px;
    text-align: center;
  }

  .hud-label {
    display: block;
    font-size: 0.7rem;
    color: var(--muted);
    text-transform: uppercase;
  }

  .hud-value {
    font-size: 1.1rem;
    font-weight: 700;
  }

  .stage-wrap {
    position: relative;
    display: flex;
    justify-content: center;
    align-items: center;
    background: var(--panel-alt);
    border: 3px solid var(--border);
    padding: 14px;
    min-height: 360px;
  }

  canvas#snakeCanvas {
    display: block;
    border: 4px solid var(--board-frame);
    image-rendering: pixelated;
    max-width: 100%;
    height: auto;
    background: var(--grid-a);
  }

  .overlay {
    position: absolute;
    inset: 14px;
    background: rgba(15, 22, 18, 0.76);
    color: #ffffff;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: 20px;
    gap: 10px;
  }

  .overlay.hidden {
    display: none;
  }

  .overlay-card {
    background: var(--panel);
    color: var(--text);
    border: 3px solid var(--border);
    box-shadow: 5px 5px 0 rgba(0, 0, 0, 0.45);
    padding: 18px 22px;
    max-width: 340px;
    width: 100%;
  }

  .overlay-card h2 {
    margin: 0 0 6px 0;
    font-size: 1.25rem;
    text-transform: uppercase;
  }

  .overlay-card p {
    margin: 0 0 14px 0;
    font-size: 0.85rem;
    color: var(--muted);
  }

  .controls-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }

  .dpad {
    display: grid;
    grid-template-columns: repeat(3, 44px);
    grid-template-rows: repeat(2, 40px);
    gap: 4px;
  }

  .dpad .up { grid-column: 2; grid-row: 1; }
  .dpad .left { grid-column: 1; grid-row: 2; }
  .dpad .down { grid-column: 2; grid-row: 2; }
  .dpad .right { grid-column: 3; grid-row: 2; }

  .dpad button {
    padding: 0;
    font-size: 1rem;
  }

  .hint-list {
    font-size: 0.8rem;
    color: var(--muted);
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  .kbd {
    display: inline-block;
    padding: 1px 6px;
    border: 2px solid var(--border);
    background: var(--panel-alt);
    color: var(--text);
    font-size: 0.75rem;
  }

  .sidebar {
    display: flex;
    flex-direction: column;
    gap: 16px;
  }

  .section-card {
    padding: 14px 16px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }

  .section-title {
    margin: 0;
    font-size: 1rem;
    text-transform: uppercase;
    display: flex;
    align-items: center;
    justify-content: space-between;
    border-bottom: 2px solid var(--border);
    padding-bottom: 6px;
  }

  .group-label {
    font-size: 0.78rem;
    text-transform: uppercase;
    color: var(--muted);
    margin-bottom: 6px;
    display: block;
  }

  .chip-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(76px, 1fr));
    gap: 8px;
  }

  .custom-grid-form {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }

  .custom-field {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 0.82rem;
  }

  .custom-field input {
    width: 66px;
    padding: 7px 8px;
    border: 3px solid var(--border);
    background: var(--panel-alt);
    color: var(--text);
    font-size: 0.9rem;
  }

  .error-msg {
    color: var(--danger);
    font-size: 0.78rem;
    min-height: 1em;
  }

  .rule-note {
    background: var(--panel-alt);
    border-left: 4px solid var(--danger);
    padding: 8px 10px;
    font-size: 0.78rem;
    color: var(--muted);
  }

  .progress-track {
    width: 100%;
    height: 16px;
    background: var(--panel-alt);
    border: 2px solid var(--border);
    overflow: hidden;
  }

  .progress-fill {
    height: 100%;
    width: 0%;
    background: var(--accent);
    transition: width 0.25s ease;
  }

  .ach-list {
    display: flex;
    flex-direction: column;
    gap: 8px;
    max-height: 390px;
    overflow-y: auto;
    padding-right: 4px;
  }

  .ach-item {
    display: grid;
    grid-template-columns: 38px 1fr auto;
    gap: 10px;
    align-items: center;
    padding: 8px 10px;
    border: 2px solid var(--border);
    background: var(--panel-alt);
    opacity: 0.72;
  }

  .ach-item.unlocked {
    opacity: 1;
    background: var(--accent-soft);
    border-color: var(--accent);
  }

  .ach-num {
    width: 34px;
    height: 34px;
    display: flex;
    align-items: center;
    justify-content: center;
    border: 2px solid var(--border);
    background: var(--badge-bg);
    font-size: 0.8rem;
    font-weight: 700;
  }

  .ach-item.unlocked .ach-num {
    background: var(--accent);
    color: #0b2412;
    border-color: #164e21;
  }

  .ach-title {
    font-size: 0.85rem;
    font-weight: 700;
  }

  .ach-desc {
    font-size: 0.74rem;
    color: var(--muted);
  }

  .ach-tier {
    font-size: 0.68rem;
    text-transform: uppercase;
    padding: 2px 6px;
    border: 2px solid var(--border);
    background: var(--panel);
  }

  .toast-stack {
    position: fixed;
    right: 18px;
    bottom: 18px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    z-index: 50;
    pointer-events: none;
  }

  .toast {
    background: var(--panel);
    color: var(--text);
    border: 3px solid var(--gold);
    box-shadow: 4px 4px 0 var(--shadow);
    padding: 10px 14px;
    min-width: 240px;
    max-width: 320px;
  }

  .toast strong {
    display: block;
    color: var(--gold);
    font-size: 0.78rem;
    text-transform: uppercase;
  }
</style>
</head>
<body>
  <div class="app-shell">
    <header class="pixel-box topbar">
      <div class="brand">
        <div class="brand-icon" aria-hidden="true"></div>
        <div>
          <h1>Pixel Snake</h1>
          <p>Square Pixels &bull; Googly Eyes &bull; No Wall Warp</p>
        </div>
      </div>
      <div class="top-actions">
        <button id="pauseBtn" class="btn" type="button">Pause (P)</button>
        <button id="restartBtn" class="btn btn-primary" type="button">New Game (R)</button>
        <button id="soundBtn" class="btn" type="button">Sound: ON</button>
        <button id="themeBtn" class="btn" type="button">Theme: Cozy</button>
      </div>
    </header>

    <main class="workspace">
      <!-- Left: Game Stage -->
      <section class="pixel-box game-card">
        <div class="hud-bar">
          <div class="hud-stat">
            <span class="hud-label">Score</span>
            <span id="scoreVal" class="hud-value">0</span>
          </div>
          <div class="hud-stat">
            <span class="hud-label">Board Best</span>
            <span id="boardBestVal" class="hud-value">0</span>
          </div>
          <div class="hud-stat">
            <span class="hud-label">Full Goal</span>
            <span id="fullGoalVal" class="hud-value">97</span>
          </div>
          <div class="hud-stat">
            <span class="hud-label">Total Apples</span>
            <span id="totalApplesVal" class="hud-value">0</span>
          </div>
        </div>

        <div class="stage-wrap">
          <canvas id="snakeCanvas" width="400" height="400"></canvas>
          <div id="stageOverlay" class="overlay">
            <div class="overlay-card">
              <h2 id="overlayTitle">Ready to Slither!</h2>
              <p id="overlayMsg">Eat the red pixel dots. Avoid walls and your own green tail.</p>
              <button id="overlayActionBtn" class="btn btn-primary" type="button">Start Game</button>
            </div>
          </div>
        </div>

        <div class="controls-row">
          <div class="dpad" aria-label="On-screen controls">
            <button class="btn up" data-dir="UP" type="button" title="Up">&uarr;</button>
            <button class="btn left" data-dir="LEFT" type="button" title="Left">&larr;</button>
            <button class="btn down" data-dir="DOWN" type="button" title="Down">&darr;</button>
            <button class="btn right" data-dir="RIGHT" type="button" title="Right">&rarr;</button>
          </div>
          <div class="hint-list">
            <div>Move: <span class="kbd">Arrows</span> or <span class="kbd">W</span> <span class="kbd">A</span> <span class="kbd">S</span> <span class="kbd">D</span></div>
            <div>Pause: <span class="kbd">Space</span> or <span class="kbd">P</span> &nbsp;&bull;&nbsp; Restart: <span class="kbd">R</span></div>
            <div>Current Board: <strong id="boardBadge">10 &times; 10</strong> &bull; Apples: <strong id="appleCountBadge">3</strong> &bull; Speed: <strong id="speedBadge">Medium</strong></div>
          </div>
        </div>
      </section>

      <!-- Right: Settings & Achievements -->
      <aside class="sidebar">
        <section class="pixel-box section-card">
          <h2 class="section-title">Board &amp; Speed</h2>

          <div>
            <span class="group-label">Standard Speeds</span>
            <div id="speedButtons" class="chip-grid"></div>
          </div>

          <div>
            <span class="group-label">Custom Speed (1&ndash;25 moves/sec)</span>
            <form id="customSpeedForm" class="custom-grid-form">
              <label class="custom-field">
                Speed (/s):
                <input id="customSpeedRate" type="number" min="1" max="25" step="0.5" value="5" required />
              </label>
              <button id="applyCustomSpeedBtn" class="btn btn-primary" type="submit">Apply Speed</button>
              <span id="customSpeedMsHint" style="font-size:0.75rem;color:var(--muted);">200 ms/step</span>
            </form>
            <div id="speedError" class="error-msg"></div>
          </div>

          <div>
            <span class="group-label">Standard Board Sizes</span>
            <div id="sizeButtons" class="chip-grid"></div>
          </div>

          <div>
            <span class="group-label">Custom Grid (m &times; n, 4&ndash;40)</span>
            <form id="customGridForm" class="custom-grid-form">
              <label class="custom-field">
                m (Cols):
                <input id="customCols" type="number" min="4" max="40" value="10" required />
              </label>
              <label class="custom-field">
                n (Rows):
                <input id="customRows" type="number" min="4" max="40" value="10" required />
              </label>
              <button class="btn btn-primary" type="submit">Apply m &times; n</button>
            </form>
            <div id="gridError" class="error-msg"></div>
          </div>

          <div class="rule-note">
            No wall wrapping: hitting any outer edge or your own body ends the run immediately.
          </div>
        </section>

        <section class="pixel-box section-card">
          <h2 class="section-title">
            <span>Achievements</span>
            <span id="achCountText">0 / 20</span>
          </h2>
          <div class="progress-track">
            <div id="achProgressFill" class="progress-fill"></div>
          </div>
          <div id="achList" class="ach-list"></div>
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
            <span style="font-size:0.75rem; color:var(--muted);">Saved locally in snake_data.json</span>
            <button id="resetProgressBtn" class="btn btn-danger" type="button" style="padding:5px 10px; font-size:0.75rem;">Reset Progress</button>
          </div>
        </section>
      </aside>
    </main>
  </div>

  <div id="toastStack" class="toast-stack" aria-live="polite"></div>

<script>
(() => {
  const INITIAL_STATE = __INITIAL_STATE_JSON__;

  // --- Audio Engine (8-bit Web Audio Beeps) ---
  class PixelAudio {
    constructor() {
      this.ctx = null;
      this.muted = Boolean(INITIAL_STATE.preferences.muted);
    }
    ensureCtx() {
      if (!this.ctx && (window.AudioContext || window.webkitAudioContext)) {
        const Ctx = window.AudioContext || window.webkitAudioContext;
        this.ctx = new Ctx();
      }
      if (this.ctx && this.ctx.state === "suspended") {
        this.ctx.resume().catch(() => {});
      }
    }
    tone(freq, duration, type = "square", gain = 0.06, delay = 0) {
      if (this.muted) return;
      this.ensureCtx();
      if (!this.ctx) return;
      const now = this.ctx.currentTime + delay;
      const osc = this.ctx.createOscillator();
      const vol = this.ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, now);
      vol.gain.setValueAtTime(gain, now);
      vol.gain.exponentialRampToValueAtTime(0.001, now + duration);
      osc.connect(vol);
      vol.connect(this.ctx.destination);
      osc.start(now);
      osc.stop(now + duration);
    }
    eat() {
      this.tone(520, 0.06, "square", 0.05, 0);
      this.tone(780, 0.08, "square", 0.05, 0.05);
    }
    crash() {
      this.tone(220, 0.12, "sawtooth", 0.07, 0);
      this.tone(130, 0.22, "sawtooth", 0.07, 0.11);
    }
    win() {
      [523, 659, 784, 1046].forEach((f, idx) => this.tone(f, 0.12, "square", 0.06, idx * 0.09));
    }
    achievement() {
      [660, 880, 1174].forEach((f, idx) => this.tone(f, 0.10, "square", 0.05, idx * 0.07));
    }
  }

  const audio = new PixelAudio();

  // --- App State ---
  const state = {
    cols: 10,
    rows: 10,
    speedKey: "medium",
    customMs: 200,
    theme: INITIAL_STATE.preferences.theme || "light",
    totalApples: INITIAL_STATE.total_apples || 0,
    highScores: INITIAL_STATE.high_scores || {},
    unlocked: new Set(INITIAL_STATE.unlocked || []),
    achievements: INITIAL_STATE.achievements || [],
    speeds: INITIAL_STATE.speeds,
    standardSizes: INITIAL_STATE.standard_sizes,
    limits: INITIAL_STATE.limits,
    // Active run state
    runId: "",
    status: "ready", // ready | running | paused | dead | won
    snake: [],
    dir: { x: 1, y: 0 },
    inputQueue: [],
    apples: [],
    score: 0,
    tickCount: 0,
    timerId: null,
  };

  // --- DOM References ---
  const canvas = document.getElementById("snakeCanvas");
  const ctx = canvas.getContext("2d");
  const scoreVal = document.getElementById("scoreVal");
  const boardBestVal = document.getElementById("boardBestVal");
  const fullGoalVal = document.getElementById("fullGoalVal");
  const totalApplesVal = document.getElementById("totalApplesVal");
  const boardBadge = document.getElementById("boardBadge");
  const appleCountBadge = document.getElementById("appleCountBadge");
  const speedBadge = document.getElementById("speedBadge");
  const stageOverlay = document.getElementById("stageOverlay");
  const overlayTitle = document.getElementById("overlayTitle");
  const overlayMsg = document.getElementById("overlayMsg");
  const overlayActionBtn = document.getElementById("overlayActionBtn");
  const pauseBtn = document.getElementById("pauseBtn");
  const restartBtn = document.getElementById("restartBtn");
  const soundBtn = document.getElementById("soundBtn");
  const themeBtn = document.getElementById("themeBtn");
  const speedButtons = document.getElementById("speedButtons");
  const customSpeedForm = document.getElementById("customSpeedForm");
  const customSpeedRateInput = document.getElementById("customSpeedRate");
  const applyCustomSpeedBtn = document.getElementById("applyCustomSpeedBtn");
  const customSpeedMsHint = document.getElementById("customSpeedMsHint");
  const speedError = document.getElementById("speedError");
  const sizeButtons = document.getElementById("sizeButtons");
  const customGridForm = document.getElementById("customGridForm");
  const customColsInput = document.getElementById("customCols");
  const customRowsInput = document.getElementById("customRows");
  const gridError = document.getElementById("gridError");
  const achCountText = document.getElementById("achCountText");
  const achProgressFill = document.getElementById("achProgressFill");
  const achList = document.getElementById("achList");
  const resetProgressBtn = document.getElementById("resetProgressBtn");
  const toastStack = document.getElementById("toastStack");

  // --- Helpers ---
  function newRunId() {
    return "run_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 7);
  }

  function fullBoardScore() {
    return Math.max(0, state.cols * state.rows - state.limits.initial_length);
  }

  function targetAppleCount() {
    return Math.max(1, Math.floor((state.cols * state.rows) / 30));
  }

  function currentSpeedMs() {
    if (state.speedKey === "custom") {
      return state.customMs;
    }
    return state.speeds[state.speedKey].ms;
  }

  function currentSpeedLabel() {
    if (state.speedKey === "custom") {
      const rate = (1000 / state.customMs).toFixed(1).replace(/\.0$/, "");
      return `Custom (${rate}/s)`;
    }
    return state.speeds[state.speedKey].label;
  }

  function boardKey() {
    return `${state.cols}x${state.rows}:${state.speedKey}`;
  }

  function computeCellSize() {
    const maxDim = Math.max(state.cols, state.rows);
    const targetPx = 448;
    const raw = Math.floor(targetPx / maxDim);
    // Prefer multiples of 8 when grid fits comfortably so 8x8 pixel art stays razor-sharp.
    if (raw >= 16) {
      return Math.floor(raw / 8) * 8;
    }
    return Math.max(10, raw);
  }

  function resizeCanvas() {
    const cell = computeCellSize();
    canvas.width = state.cols * cell;
    canvas.height = state.rows * cell;
    state.cellSize = cell;
  }

  function refillApples() {
    const needed = targetAppleCount();
    if (state.apples.length >= needed) return;
    const occupied = new Set(state.snake.map((s) => `${s.x},${s.y}`));
    state.apples.forEach((a) => occupied.add(`${a.x},${a.y}`));

    const free = [];
    for (let y = 0; y < state.rows; y++) {
      for (let x = 0; x < state.cols; x++) {
        if (!occupied.has(`${x},${y}`)) {
          free.push({ x, y });
        }
      }
    }
    while (state.apples.length < needed && free.length > 0) {
      const idx = Math.floor(Math.random() * free.length);
      state.apples.push(free[idx]);
      free.splice(idx, 1);
    }
  }

  function resetGame(autoStart = false) {
    stopLoop();
    resizeCanvas();
    const midY = Math.floor(state.rows / 2);
    // Start length 3 in the left-center moving right.
    const headX = Math.min(state.cols - 2, Math.max(2, Math.floor(state.cols / 2) - 1));
    state.snake = [
      { x: headX, y: midY },
      { x: headX - 1, y: midY },
      { x: headX - 2, y: midY },
    ];
    state.dir = { x: 1, y: 0 };
    state.inputQueue = [];
    state.score = 0;
    state.tickCount = 0;
    state.runId = newRunId();
    state.apples = [];
    refillApples();
    state.status = autoStart ? "running" : "ready";
    updateHUD();
    updateOverlay();
    draw();
    if (autoStart) {
      startLoop();
    }
  }

  function startLoop() {
    stopLoop();
    state.timerId = setInterval(stepGame, currentSpeedMs());
  }

  function stopLoop() {
    if (state.timerId !== null) {
      clearInterval(state.timerId);
      state.timerId = null;
    }
  }

  function startOrResume() {
    if (state.status === "ready") {
      state.status = "running";
      updateOverlay();
      startLoop();
    } else if (state.status === "paused") {
      state.status = "running";
      updateOverlay();
      startLoop();
    } else if (state.status === "dead" || state.status === "won") {
      resetGame(true);
    }
  }

  function togglePause() {
    if (state.status === "running") {
      state.status = "paused";
      stopLoop();
      updateOverlay();
    } else if (state.status === "paused") {
      state.status = "running";
      updateOverlay();
      startLoop();
    } else if (state.status === "ready") {
      startOrResume();
    }
  }

  function queueDirection(dirName) {
    const vectors = {
      UP: { x: 0, y: -1 },
      DOWN: { x: 0, y: 1 },
      LEFT: { x: -1, y: 0 },
      RIGHT: { x: 1, y: 0 },
    };
    const nextVec = vectors[dirName];
    if (!nextVec) return;

    if (state.status === "ready") {
      // Allow starting right away with a valid non-reversing key.
      if (!(nextVec.x === -state.dir.x && nextVec.y === -state.dir.y)) {
        state.inputQueue = [nextVec];
      }
      startOrResume();
      return;
    }

    if (state.status !== "running") return;

    const lastVec = state.inputQueue.length > 0
      ? state.inputQueue[state.inputQueue.length - 1]
      : state.dir;

    if (nextVec.x === lastVec.x && nextVec.y === lastVec.y) return;
    if (nextVec.x === -lastVec.x && nextVec.y === -lastVec.y) return;
    if (state.inputQueue.length < 2) {
      state.inputQueue.push(nextVec);
    }
  }

  function stepGame() {
    if (state.status !== "running") return;
    state.tickCount += 1;

    if (state.inputQueue.length > 0) {
      state.dir = state.inputQueue.shift();
    }

    const head = state.snake[0];
    const nextHead = { x: head.x + state.dir.x, y: head.y + state.dir.y };

    // Strict wall collision (no warping)
    if (nextHead.x < 0 || nextHead.x >= state.cols || nextHead.y < 0 || nextHead.y >= state.rows) {
      endGame("dead", "Bonk! You hit the wall.");
      return;
    }

    const eatenIndex = state.apples.findIndex((a) => a.x === nextHead.x && a.y === nextHead.y);
    const eating = eatenIndex !== -1;
    // Tail cell vacates on non-eating move, so exclude the very last segment when not eating.
    const bodyToCheck = eating ? state.snake : state.snake.slice(0, -1);
    const hitSelf = bodyToCheck.some((seg) => seg.x === nextHead.x && seg.y === nextHead.y);
    if (hitSelf) {
      endGame("dead", "Ouch! You bit your own green tail.");
      return;
    }

    state.snake.unshift(nextHead);
    if (eating) {
      state.apples.splice(eatenIndex, 1);
      state.score += 1;
      audio.eat();
      if (state.score >= fullBoardScore()) {
        state.apples = [];
        endGame("won", `Board cleared! Perfect ${state.score}/${fullBoardScore()}!`);
        return;
      }
      refillApples();
      syncProgress(false);
    } else {
      state.snake.pop();
    }

    updateHUD();
    draw();
  }

  function endGame(resultStatus, message) {
    stopLoop();
    state.status = resultStatus;
    if (resultStatus === "won") {
      audio.win();
    } else {
      audio.crash();
    }
    updateHUD();
    updateOverlay(message);
    draw();
    syncProgress(true);
  }

  async function syncProgress(gameEnded) {
    try {
      const res = await fetch("/api/progress", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          run_id: state.runId,
          cols: state.cols,
          rows: state.rows,
          speed: state.speedKey,
          custom_ms: state.speedKey === "custom" ? state.customMs : null,
          score: state.score,
          game_ended: gameEnded,
        }),
      });
      if (!res.ok) return;
      const data = await res.json();
      if (data.state) {
        state.totalApples = data.state.total_apples;
        state.highScores = data.state.high_scores || {};
        state.unlocked = new Set(data.state.unlocked || []);
        updateHUD();
        renderAchievements();
      }
      if (Array.isArray(data.newly_unlocked) && data.newly_unlocked.length > 0) {
        audio.achievement();
        data.newly_unlocked.forEach((aid) => {
          const ach = state.achievements.find((a) => a.id === aid);
          if (ach) showToast(`Achievement #${ach.order} Unlocked!`, ach.title);
        });
      }
    } catch (_) {
      // Non-fatal if server request is interrupted
    }
  }

  async function savePreferences() {
    try {
      await fetch("/api/preferences", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          theme: state.theme,
          muted: audio.muted,
        }),
      });
    } catch (_) {}
  }

  // --- Drawing (100% Pixel Squares + Googly Eyes + Red Dot Apples) ---
  function getCssVar(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  function draw() {
    const cell = state.cellSize;
    const gridA = getCssVar("--grid-a");
    const gridB = getCssVar("--grid-b");

    // 1. Checkerboard pixel grid
    for (let y = 0; y < state.rows; y++) {
      for (let x = 0; x < state.cols; x++) {
        ctx.fillStyle = (x + y) % 2 === 0 ? gridA : gridB;
        ctx.fillRect(x * cell, y * cell, cell, cell);
      }
    }

    // 2. Red dot pixel apples
    state.apples.forEach((apple) => {
      drawRedDotApple(apple.x * cell, apple.y * cell, cell);
    });

    // 3. Green pixel snake (draw tail -> head so head stays crisp on top)
    for (let i = state.snake.length - 1; i >= 0; i--) {
      const seg = state.snake[i];
      const px = seg.x * cell;
      const py = seg.y * cell;
      if (i === 0) {
        drawSnakeHead(px, py, cell);
      } else {
        drawSnakeSegment(px, py, cell, i === state.snake.length - 1, i);
      }
    }
  }

  function drawRedDotApple(px, py, cell) {
    const u = cell / 8;
    const snap = (v) => Math.round(v);
    // Crisp 6x6 pixelated red dot with notched corners
    ctx.fillStyle = "#b51d1d";
    ctx.fillRect(px + snap(u * 1), py + snap(u * 2), snap(u * 6), snap(u * 4));
    ctx.fillRect(px + snap(u * 2), py + snap(u * 1), snap(u * 4), snap(u * 6));

    ctx.fillStyle = "#f03e3e";
    ctx.fillRect(px + snap(u * 1.5), py + snap(u * 2), snap(u * 5), snap(u * 4));
    ctx.fillRect(px + snap(u * 2), py + snap(u * 1.5), snap(u * 4), snap(u * 5));

    // Pixel shine square
    ctx.fillStyle = "#ffc9c9";
    ctx.fillRect(px + snap(u * 2.2), py + snap(u * 2.2), Math.max(2, snap(u * 1.3)), Math.max(2, snap(u * 1.3)));
  }

  function drawSnakeSegment(px, py, cell, isTail, index) {
    const pad = isTail ? Math.max(2, Math.floor(cell * 0.16)) : Math.max(1, Math.floor(cell * 0.06));
    const size = cell - pad * 2;
    // Outer green border
    ctx.fillStyle = "#1b7a2b";
    ctx.fillRect(px + pad, py + pad, size, size);

    // Inner bright green square
    const innerPad = Math.max(1, Math.floor(cell * 0.09));
    ctx.fillStyle = index % 2 === 0 ? "#40c057" : "#37b24d";
    ctx.fillRect(
      px + pad + innerPad,
      py + pad + innerPad,
      Math.max(2, size - innerPad * 2),
      Math.max(2, size - innerPad * 2)
    );

    // Subtle square highlight pixel
    const dot = Math.max(2, Math.floor(cell * 0.15));
    ctx.fillStyle = "#8ce99a";
    ctx.fillRect(px + pad + innerPad + 1, py + pad + innerPad + 1, dot, dot);
  }

  function drawSnakeHead(px, py, cell) {
    const margin = Math.max(1, Math.floor(cell * 0.03));
    const size = cell - margin * 2;
    // Head base (rich green square)
    ctx.fillStyle = "#166525";
    ctx.fillRect(px + margin, py + margin, size, size);

    const border = Math.max(1, Math.floor(cell * 0.08));
    ctx.fillStyle = "#51cf66";
    ctx.fillRect(
      px + margin + border,
      py + margin + border,
      Math.max(4, size - border * 2),
      Math.max(4, size - border * 2)
    );

    // Googly eyes oriented by movement direction
    const eyeSize = Math.max(4, Math.floor(cell * 0.34));
    const pupilSize = Math.max(2, Math.floor(eyeSize * 0.48));
    const edgeOffset = Math.max(2, Math.floor(cell * 0.12));

    let eyes = [];
    if (state.dir.x === 1) {
      eyes = [
        { x: px + cell - edgeOffset - eyeSize, y: py + edgeOffset },
        { x: px + cell - edgeOffset - eyeSize, y: py + cell - edgeOffset - eyeSize },
      ];
    } else if (state.dir.x === -1) {
      eyes = [
        { x: px + edgeOffset, y: py + edgeOffset },
        { x: px + edgeOffset, y: py + cell - edgeOffset - eyeSize },
      ];
    } else if (state.dir.y === -1) {
      eyes = [
        { x: px + edgeOffset, y: py + edgeOffset },
        { x: px + cell - edgeOffset - eyeSize, y: py + edgeOffset },
      ];
    } else {
      eyes = [
        { x: px + edgeOffset, y: py + cell - edgeOffset - eyeSize },
        { x: px + cell - edgeOffset - eyeSize, y: py + cell - edgeOffset - eyeSize },
      ];
    }

    // Compute pupil gaze toward nearest apple + slight playful googly wobble
    const head = state.snake[0];
    let lookX = state.dir.x;
    let lookY = state.dir.y;
    if (state.apples.length > 0) {
      let nearest = state.apples[0];
      let bestDist = Math.abs(nearest.x - head.x) + Math.abs(nearest.y - head.y);
      for (let i = 1; i < state.apples.length; i++) {
        const cand = state.apples[i];
        const dist = Math.abs(cand.x - head.x) + Math.abs(cand.y - head.y);
        if (dist < bestDist) {
          bestDist = dist;
          nearest = cand;
        }
      }
      lookX = Math.sign(nearest.x - head.x);
      lookY = Math.sign(nearest.y - head.y);
    }

    eyes.forEach((eye, idx) => {
      // Eye dark pixel border
      ctx.fillStyle = "#112214";
      ctx.fillRect(eye.x - 1, eye.y - 1, eyeSize + 2, eyeSize + 2);
      // White sclera square
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(eye.x, eye.y, eyeSize, eyeSize);

      const maxTravel = Math.max(0, eyeSize - pupilSize);
      let gx = lookX;
      let gy = lookY;
      // Googly quirk: slightly cross/wobble the two pupils on odd ticks or on crash
      if (state.status === "dead") {
        gx = idx === 0 ? -1 : 1;
        gy = idx === 0 ? 1 : -1;
      } else if (state.tickCount % 4 === (idx === 0 ? 1 : 3)) {
        gy = gy === 0 ? (idx === 0 ? -1 : 1) : gy;
      }

      const pxOffset = Math.round(((gx + 1) / 2) * maxTravel);
      const pyOffset = Math.round(((gy + 1) / 2) * maxTravel);
      ctx.fillStyle = "#111111";
      ctx.fillRect(eye.x + pxOffset, eye.y + pyOffset, pupilSize, pupilSize);
    });
  }

  // --- UI Rendering ---
  function updateHUD() {
    scoreVal.textContent = String(state.score);
    const localBest = state.highScores[boardKey()] || 0;
    boardBestVal.textContent = String(Math.max(localBest, state.score));
    fullGoalVal.textContent = String(fullBoardScore());
    totalApplesVal.textContent = String(state.totalApples);
    boardBadge.textContent = `${state.cols} × ${state.rows}`;
    appleCountBadge.textContent = String(targetAppleCount());
    speedBadge.textContent = currentSpeedLabel();
    pauseBtn.textContent = state.status === "paused" ? "Resume (P)" : "Pause (P)";
  }

  function updateOverlay(customMessage = "") {
    if (state.status === "running") {
      stageOverlay.classList.add("hidden");
      return;
    }
    stageOverlay.classList.remove("hidden");
    if (state.status === "ready") {
      overlayTitle.textContent = "Ready to Slither!";
      overlayMsg.textContent = `Board ${state.cols}×${state.rows} (${targetAppleCount()} apple${targetAppleCount() > 1 ? "s" : ""}) on ${currentSpeedLabel()} speed. Press Space, an arrow key, or Start!`;
      overlayActionBtn.textContent = "Start Game";
    } else if (state.status === "paused") {
      overlayTitle.textContent = "Game Paused";
      overlayMsg.textContent = "Take a breather! Press Space or P to jump back in.";
      overlayActionBtn.textContent = "Resume";
    } else if (state.status === "dead") {
      overlayTitle.textContent = "Game Over!";
      overlayMsg.textContent = `${customMessage} Final score: ${state.score} / ${fullBoardScore()}.`;
      overlayActionBtn.textContent = "Play Again";
    } else if (state.status === "won") {
      overlayTitle.textContent = "Perfect Clear!";
      overlayMsg.textContent = customMessage || `You filled the entire ${state.cols}×${state.rows} board!`;
      overlayActionBtn.textContent = "Play Again";
    }
  }

  function renderControls() {
    // Speeds
    speedButtons.innerHTML = "";
    Object.values(state.speeds).forEach((sp) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn" + (state.speedKey === sp.key ? " btn-active" : "");
      btn.innerHTML = `${sp.label}<br><span style="font-size:0.68rem;opacity:0.8">${sp.sub}</span>`;
      btn.addEventListener("click", () => {
        speedError.textContent = "";
        state.speedKey = sp.key;
        renderControls();
        resetGame(false);
      });
      speedButtons.appendChild(btn);
    });
    applyCustomSpeedBtn.className = "btn " + (state.speedKey === "custom" ? "btn-active" : "btn-primary");

    // Standard Sizes
    sizeButtons.innerHTML = "";
    state.standardSizes.forEach(([c, r]) => {
      const btn = document.createElement("button");
      btn.type = "button";
      const active = state.cols === c && state.rows === r;
      btn.className = "btn" + (active ? " btn-active" : "");
      btn.textContent = `${c}×${r}`;
      btn.addEventListener("click", () => {
        gridError.textContent = "";
        state.cols = c;
        state.rows = r;
        customColsInput.value = String(c);
        customRowsInput.value = String(r);
        renderControls();
        resetGame(false);
      });
      sizeButtons.appendChild(btn);
    });
  }

  function renderAchievements() {
    const unlockedCount = state.unlocked.size;
    const total = state.achievements.length;
    achCountText.textContent = `${unlockedCount} / ${total}`;
    achProgressFill.style.width = `${Math.round((unlockedCount / Math.max(1, total)) * 100)}%`;

    achList.innerHTML = "";
    state.achievements.forEach((ach) => {
      const isUnlocked = state.unlocked.has(ach.id);
      const row = document.createElement("div");
      row.className = "ach-item" + (isUnlocked ? " unlocked" : "");
      row.innerHTML = `
        <div class="ach-num">${isUnlocked ? "★" : String(ach.order).padStart(2, "0")}</div>
        <div>
          <div class="ach-title">${ach.order}. ${ach.title}</div>
          <div class="ach-desc">${ach.description}</div>
        </div>
        <span class="ach-tier">${ach.tier}</span>
      `;
      achList.appendChild(row);
    });
  }

  function applyTheme() {
    document.documentElement.setAttribute("data-theme", state.theme);
    themeBtn.textContent = state.theme === "light" ? "Theme: Cozy" : "Theme: Arcade";
    draw();
  }

  function applySoundLabel() {
    soundBtn.textContent = audio.muted ? "Sound: OFF" : "Sound: ON";
  }

  function showToast(heading, body) {
    const card = document.createElement("div");
    card.className = "toast";
    card.innerHTML = `<strong>${heading}</strong><div>${body}</div>`;
    toastStack.appendChild(card);
    setTimeout(() => {
      card.remove();
    }, 3600);
  }

  // --- Event Wiring ---
  window.addEventListener("keydown", (e) => {
    if (document.activeElement && document.activeElement.tagName === "INPUT") {
      return;
    }
    const keyMap = {
      ArrowUp: "UP",
      KeyW: "UP",
      ArrowDown: "DOWN",
      KeyS: "DOWN",
      ArrowLeft: "LEFT",
      KeyA: "LEFT",
      ArrowRight: "RIGHT",
      KeyD: "RIGHT",
    };
    if (keyMap[e.code]) {
      e.preventDefault();
      queueDirection(keyMap[e.code]);
      return;
    }
    if (e.code === "Space" || e.code === "KeyP") {
      e.preventDefault();
      if (state.status === "ready" || state.status === "dead" || state.status === "won") {
        startOrResume();
      } else {
        togglePause();
      }
      return;
    }
    if (e.code === "KeyR") {
      e.preventDefault();
      resetGame(false);
    }
  });

  document.querySelectorAll(".dpad button").forEach((btn) => {
    btn.addEventListener("click", () => queueDirection(btn.dataset.dir));
  });

  overlayActionBtn.addEventListener("click", startOrResume);
  pauseBtn.addEventListener("click", togglePause);
  restartBtn.addEventListener("click", () => resetGame(true));

  themeBtn.addEventListener("click", () => {
    state.theme = state.theme === "light" ? "dark" : "light";
    applyTheme();
    savePreferences();
  });

  soundBtn.addEventListener("click", () => {
    audio.muted = !audio.muted;
    applySoundLabel();
    savePreferences();
  });

  customSpeedRateInput.addEventListener("input", () => {
    const rate = parseFloat(customSpeedRateInput.value);
    if (Number.isFinite(rate) && rate >= 1 && rate <= 25) {
      customSpeedMsHint.textContent = `${Math.round(1000 / rate)} ms/step`;
    } else {
      customSpeedMsHint.textContent = "1–25 /s";
    }
  });

  customSpeedForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const rate = parseFloat(customSpeedRateInput.value);
    if (!Number.isFinite(rate) || rate < 1 || rate > 25) {
      speedError.textContent = "Please enter a speed between 1 and 25 moves/sec.";
      return;
    }
    const ms = Math.max(state.limits.min_speed_ms, Math.min(state.limits.max_speed_ms, Math.round(1000 / rate)));
    speedError.textContent = "";
    state.speedKey = "custom";
    state.customMs = ms;
    customSpeedMsHint.textContent = `${ms} ms/step`;
    renderControls();
    resetGame(false);
  });

  customGridForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const m = parseInt(customColsInput.value, 10);
    const n = parseInt(customRowsInput.value, 10);
    const minG = state.limits.min_grid;
    const maxG = state.limits.max_grid;
    if (!Number.isInteger(m) || !Number.isInteger(n) || m < minG || m > maxG || n < minG || n > maxG) {
      gridError.textContent = `Please enter integers between ${minG} and ${maxG} for both m and n.`;
      return;
    }
    gridError.textContent = "";
    state.cols = m;
    state.rows = n;
    renderControls();
    resetGame(false);
  });

  resetProgressBtn.addEventListener("click", async () => {
    if (!confirm("Reset all saved high scores, total apples, and 20 achievements?")) {
      return;
    }
    try {
      const res = await fetch("/api/reset", { method: "POST" });
      if (!res.ok) return;
      const data = await res.json();
      state.totalApples = data.state.total_apples;
      state.highScores = data.state.high_scores || {};
      state.unlocked = new Set(data.state.unlocked || []);
      updateHUD();
      renderAchievements();
      showToast("Progress Reset", "All scores and achievements were cleared.");
    } catch (_) {}
  });

  // --- Boot ---
  applySoundLabel();
  renderControls();
  renderAchievements();
  resetGame(false);
  applyTheme();
})();
</script>
</body>
</html>
"""


def render_html(data_file: Path = DATA_FILE) -> bytes:
    """Render the single-page HTML app with initial persisted state injected."""
    with _STATE_LOCK:
        state = load_state(data_file)
    payload_json = json.dumps(public_state(state)).replace("</", "<\\/")
    html = HTML_TEMPLATE.replace("__INITIAL_STATE_JSON__", payload_json)
    return html.encode("utf-8")


class SnakeRequestHandler(BaseHTTPRequestHandler):
    """HTTP request handler serving the Snake website and JSON API."""

    data_file: Path = DATA_FILE

    def log_message(self, format: str, *args) -> None:
        # Keep console output clean and readable.
        pass

    def _send_json(self, status: HTTPStatus, body: dict) -> None:
        encoded = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(min(length, 65536))
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            page = render_html(self.data_file)
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            return

        if self.path == "/api/state":
            with _STATE_LOCK:
                state = load_state(self.data_file)
            self._send_json(HTTPStatus.OK, {"state": public_state(state)})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:
        if self.path == "/api/progress":
            try:
                payload = self._read_json_body()
                result = apply_progress(payload, self.data_file)
                self._send_json(HTTPStatus.OK, result)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        if self.path == "/api/preferences":
            try:
                payload = self._read_json_body()
                with _STATE_LOCK:
                    state = load_state(self.data_file)
                    theme = payload.get("theme")
                    if theme in ("light", "dark"):
                        state["preferences"]["theme"] = theme
                    if "muted" in payload:
                        state["preferences"]["muted"] = bool(payload["muted"])
                    save_state(state, self.data_file)
                self._send_json(HTTPStatus.OK, {"preferences": state["preferences"]})
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        if self.path == "/api/reset":
            with _STATE_LOCK:
                fresh = default_state()
                # Preserve visual theme/mute preferences on progress reset.
                current = load_state(self.data_file)
                fresh["preferences"] = current["preferences"]
                save_state(fresh, self.data_file)
            self._send_json(HTTPStatus.OK, {"state": public_state(fresh)})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})


def create_server(port: int = 8000, data_file: Path = DATA_FILE) -> ThreadingHTTPServer:
    """Create the HTTP server, falling back to an OS-assigned port if busy."""
    handler_cls = type(
        "ConfiguredSnakeHandler",
        (SnakeRequestHandler,),
        {"data_file": data_file},
    )
    try:
        return ThreadingHTTPServer(("127.0.0.1", port), handler_cls)
    except OSError:
        return ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Pixel Snake web game server.")
    parser.add_argument("--port", type=int, default=8000, help="Port to bind (default: 8000)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")
    args = parser.parse_args()

    server = create_server(port=args.port, data_file=DATA_FILE)
    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}"
    print(f"Pixel Snake is running at {url}")
    print("Press Ctrl+C to stop the server.")

    if not args.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Pixel Snake server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
