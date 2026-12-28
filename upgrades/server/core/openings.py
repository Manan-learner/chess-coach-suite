"""Local ECO/opening name lookup, so games whose PGN lacks Opening/ECO headers still get
named (e.g. Chess.com exports — Lichess ships the names, Chess.com bulk exports often don't).

Engine-free and deterministic, like the motif heuristics in `motifs.py`. We vendor the
Lichess `chess-openings` dataset (`server/data/eco/{a..e}.tsv`, ~3.7k named lines) and key it
by board EPD (FEN minus the move/halfmove counters) so transpositions collapse to the same
position. Classification walks a game's positions in play order and keeps the DEEPEST match —
the most specific named line the game actually reached. Same dataset Lichess uses, so names
match what you'd see there.
"""

from __future__ import annotations

import csv
import functools
import io
from pathlib import Path
from typing import Optional

import chess
import chess.pgn

_DATA = Path(__file__).resolve().parent.parent / "data" / "eco"


@functools.lru_cache(maxsize=1)
def _book() -> dict[str, tuple[str, str]]:
    """EPD (position key) -> (eco, name). Built once, lazily, on first lookup.

    Replays each line's movetext to its final position; ~3.7k short lines, a one-time
    ~100-300ms cost paid by the first game that needs classifying, then cached for the process.
    Best-effort: a missing/corrupt data dir yields an empty book (callers degrade to no name).
    """
    book: dict[str, tuple[str, str]] = {}
    if not _DATA.is_dir():
        return book
    for tsv in sorted(_DATA.glob("*.tsv")):
        try:
            with tsv.open(encoding="utf-8") as fh:
                reader = csv.reader(fh, delimiter="\t")
                for row in reader:
                    if len(row) != 3 or row[0] == "eco":  # skip header / malformed rows
                        continue
                    eco, name, movetext = row
                    game = chess.pgn.read_game(io.StringIO(movetext))
                    if game is None:
                        continue
                    board = game.end().board()
                    book[board.epd()] = (eco, name)
        except (OSError, ValueError):
            continue
    return book


def is_named_position(board: chess.Board) -> bool:
    return board.epd() in _book()


def classify_from_fens(fens: list[str]) -> tuple[Optional[str], Optional[str]]:
    """Deepest (eco, name) match across a game's positions, or (None, None).

    `fens` are positions in play order — pass `ReviewSession.timeline` FENs straight in
    (no re-parse, no engine). Overwriting on every hit leaves the deepest match.
    """
    book = _book()
    if not book:
        return (None, None)
    best: tuple[Optional[str], Optional[str]] = (None, None)
    for fen in fens:
        try:
            epd = chess.Board(fen).epd()
        except ValueError:
            continue
        hit = book.get(epd)
        if hit:
            best = hit
    return best


# --------------------------------------------------------------------------------------
# Full Book Openings Catalog & Explorer (all ~3,733 Lichess CC0 ECO lines A00–E99)
# --------------------------------------------------------------------------------------

@functools.lru_cache(maxsize=1)
def _catalog_index() -> tuple[list[dict], dict[str, dict], dict[tuple[str, ...], list[dict]]]:
    """Parse all vendored ECO TSVs once into searchable book entries + prefix continuation tree."""
    entries: list[dict] = []
    by_id: dict[str, dict] = {}
    by_prefix: dict[tuple[str, ...], list[dict]] = {}
    if not _DATA.is_dir():
        return entries, by_id, by_prefix

    idx = 0
    for tsv in sorted(_DATA.glob("*.tsv")):
        vol = tsv.stem.upper()
        try:
            with tsv.open(encoding="utf-8") as fh:
                reader = csv.reader(fh, delimiter="\t")
                for row in reader:
                    if len(row) != 3 or row[0] == "eco":
                        continue
                    eco, name, movetext = row[0].strip(), row[1].strip(), row[2].strip()
                    game = chess.pgn.read_game(io.StringIO(movetext))
                    if game is None:
                        continue
                    moves_uci = [mv.uci() for mv in game.mainline_moves()]
                    if not moves_uci:
                        continue
                    idx += 1
                    oid = f"{eco}-{idx:04d}"
                    entry = {
                        "id": oid,
                        "eco": eco,
                        "vol": vol,
                        "name": name,
                        "pgn": movetext,
                        "plies": len(moves_uci),
                        "ucis": tuple(moves_uci),
                    }
                    entries.append(entry)
                    by_id[oid] = entry
        except (OSError, ValueError):
            continue

    # Index direct child continuations (1–2 plies deeper) for opening-tree exploration
    uci_to_entry: dict[tuple[str, ...], dict] = {}
    for e in entries:
        uci_to_entry.setdefault(e["ucis"], e)
    for e in entries:
        u = e["ucis"]
        for cut in (1, 2):
            if len(u) > cut:
                parent_u = u[:-cut]
                if parent_u in uci_to_entry:
                    by_prefix.setdefault(parent_u, []).append(e)
                    break

    return entries, by_id, by_prefix


def catalog_summary() -> dict:
    entries, _, _ = _catalog_index()
    counts: dict[str, int] = {}
    for e in entries:
        counts[e["vol"]] = counts.get(e["vol"], 0) + 1
    return {"total": len(entries), "by_volume": counts}


def search_openings(q: str = "", vol: str = "", limit: int = 60, offset: int = 0) -> dict:
    """Instant search & ECO volume filter across all 3,733 book openings."""
    entries, _, _ = _catalog_index()
    q_norm = (q or "").strip().lower()
    vol_norm = (vol or "").strip().upper()
    terms = [t for t in q_norm.split() if t]

    matched: list[tuple[int, int, str, dict]] = []
    for e in entries:
        if vol_norm and e["vol"] != vol_norm:
            continue
        if terms:
            hay = f"{e['eco']} {e['name']} {e['pgn']}".lower()
            if not all(t in hay for t in terms):
                continue
            # Rank exact ECO / prefix name matches and foundational (shorter) lines first
            name_low = e["name"].lower()
            if e["eco"].lower() == q_norm or name_low == q_norm:
                rank = 0
            elif name_low.startswith(q_norm):
                rank = 1
            elif ":" not in e["name"]:
                rank = 2
            else:
                rank = 3
        else:
            rank = 0 if ":" not in e["name"] else 1
        matched.append((rank, e["plies"], e["eco"], e))

    matched.sort(key=lambda item: (item[0], item[1], item[2], item[3]["name"]))
    total = len(matched)
    page = matched[offset : offset + max(1, min(limit, 200))]
    return {
        "total": total,
        "catalog_total": len(entries),
        "offset": offset,
        "items": [
            {
                "id": item[3]["id"],
                "eco": item[3]["eco"],
                "vol": item[3]["vol"],
                "name": item[3]["name"],
                "pgn": item[3]["pgn"],
                "plies": item[3]["plies"],
            }
            for item in page
        ],
    }


def opening_detail(opening_id: str) -> Optional[dict]:
    """Full step-by-step board states, bracketed plain-English moves, and sub-variations."""
    from server.core import instant_explain

    entries, by_id, by_prefix = _catalog_index()
    entry = by_id.get(opening_id)
    if not entry:
        return None

    board = chess.Board()
    steps = [
        {
            "ply": 0,
            "move_number": 0,
            "color": "white",
            "uci": None,
            "san": None,
            "label": "Starting position",
            "plain": "Starting position",
            "fen": board.fen(),
            "last_move": None,
        }
    ]
    for ply, uci in enumerate(entry["ucis"], 1):
        mv = chess.Move.from_uci(uci)
        num = board.fullmove_number
        color = "white" if board.turn == chess.WHITE else "black"
        san = board.san(mv)
        label = f"{num}. {san}" if color == "white" else f"{num}...{san}"
        plain = instant_explain._plain_move_text(board, mv)
        board.push(mv)
        steps.append(
            {
                "ply": ply,
                "move_number": num,
                "color": color,
                "uci": uci,
                "san": san,
                "label": label,
                "plain": plain,
                "fen": board.fen(),
                "last_move": [uci[:2], uci[2:4]],
            }
        )

    # Child book continuations branching from this exact position
    children = by_prefix.get(entry["ucis"], [])
    children_sorted = sorted(children, key=lambda c: (c["plies"], c["name"]))[:14]
    continuations = [
        {
            "id": c["id"],
            "eco": c["eco"],
            "name": c["name"],
            "pgn": c["pgn"],
            "plies": c["plies"],
        }
        for c in children_sorted
    ]

    # Direct parent opening (1 or 2 plies earlier) if named
    uci_map = {e["ucis"]: e for e in entries}
    parent = None
    for cut in (1, 2):
        if len(entry["ucis"]) > cut:
            p = uci_map.get(entry["ucis"][:-cut])
            if p:
                parent = {"id": p["id"], "eco": p["eco"], "name": p["name"]}
                break

    return {
        "id": entry["id"],
        "eco": entry["eco"],
        "vol": entry["vol"],
        "name": entry["name"],
        "pgn": entry["pgn"],
        "plies": entry["plies"],
        "ucis": list(entry["ucis"]),
        "steps": steps,
        "parent": parent,
        "continuations": continuations,
    }
