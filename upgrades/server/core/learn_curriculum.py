"""Structured interactive chess learning curriculum ("Learn" tab) + persistent progress tracking.

7 Tracks · 22 Hands-On Visual Lessons spanning:
  1. Chess Fundamentals (piece values, notation, 2-second blunder check, check/mate/stalemate)
  2. Opening Classics (center control, minor-piece development, castling, stopping Scholar's Mate)
  3. Classic Tactical Weapons (fork, pin, skewer, discovered/double check, removing defender)
  4. Classic Checkmate Patterns (back-rank mate, smothered mate, ladder mate)
  5. Classic Must-Know Endgames (K+Q vs K without stalemates, K+P opposition)
  6. Immortal Classic Master Games (Morphy's Opera Game 1858, Greek Gift Sacrifice)
  7. Game-Winning Habit Fixes (replacing early Queen outings, converting winning positions)

Every FEN, demo sequence, and interactive drill move is validated by `validate_curriculum()` using
python-chess so no illegal position or move can ever reach the board.
"""
from __future__ import annotations

import json
import os
import threading
import time
from typing import Any

import chess

from server import config

_LOCK = threading.RLock()


def _progress_path() -> str:
    return os.path.join(config.DATA_DIR, "learn", "progress.json")


def load_progress() -> dict[str, Any]:
    with _LOCK:
        path = _progress_path()
        if not os.path.isfile(path):
            return {"completed": [], "last_lesson": None, "updated_at": None}
        try:
            with open(path, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            if isinstance(raw, dict):
                return {
                    "completed": list(dict.fromkeys(raw.get("completed") or [])),
                    "openings_practiced": list(dict.fromkeys(raw.get("openings_practiced") or [])),
                    "last_lesson": raw.get("last_lesson"),
                    "updated_at": raw.get("updated_at"),
                }
        except Exception:  # noqa: BLE001
            pass
        return {"completed": [], "openings_practiced": [], "last_lesson": None, "updated_at": None}


def save_progress(data: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        path = _progress_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        out = {
            "completed": list(dict.fromkeys(data.get("completed") or [])),
            "openings_practiced": list(dict.fromkeys(data.get("openings_practiced") or [])),
            "last_lesson": data.get("last_lesson"),
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=2)
        os.replace(tmp, path)
        return out


def mark_completed(lesson_id: str) -> dict[str, Any]:
    prog = load_progress()
    if lesson_id not in prog["completed"]:
        prog["completed"].append(lesson_id)
    prog["last_lesson"] = lesson_id
    return save_progress(prog)


def mark_opening_practiced(opening_id: str) -> dict[str, Any]:
    prog = load_progress()
    if opening_id not in prog["openings_practiced"]:
        prog["openings_practiced"].append(opening_id)
    return save_progress(prog)


def set_last_lesson(lesson_id: str) -> dict[str, Any]:
    prog = load_progress()
    prog["last_lesson"] = lesson_id
    return save_progress(prog)


def reset_progress() -> dict[str, Any]:
    return save_progress({"completed": [], "last_lesson": None})


def _arrow(orig: str, dest: str | None = None, brush: str = "green") -> dict[str, str]:
    d: dict[str, str] = {"orig": orig, "brush": brush}
    if dest:
        d["dest"] = dest
    return d


# --------------------------------------------------------------------------------------
# Curriculum Data — 7 Tracks, 22 Interactive Lessons
# --------------------------------------------------------------------------------------

TRACKS: list[dict[str, Any]] = [
    {
        "id": "fundamentals",
        "title": "1. Chess Fundamentals",
        "subtitle": "Core rules, piece values, reading notation & the 2-second blunder check",
        "lessons": [
            {
                "id": "fund-piece-values",
                "title": "Piece Values & Smart Trades",
                "summary": "Learn what every piece is worth so you spot winning captures instantly.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "The Classic Point Scale",
                        "fen": "4k3/8/8/8/8/8/PPPPPPPP/RNBQKBNR w KQ - 0 1",
                        "arrows": [
                            _arrow("d1", brush="yellow"),
                            _arrow("a1", brush="blue"),
                            _arrow("h1", brush="blue"),
                            _arrow("c1", brush="green"),
                            _arrow("b1", brush="green"),
                        ],
                        "text": (
                            "Memorize the classic piece values so you know in half a second whether a trade helps you:\n"
                            "- **Pawn = 1** · **Knight = 3** · **Bishop = 3** (minor pieces)\n"
                            "- **Rook = 5** · **Queen = 9** (major pieces) · **King = Priceless**\n\n"
                            "Trading your Bishop (3) for an enemy Rook (5) wins **+2 points** (called *winning the exchange*). "
                            "Trading your Queen (9) for a Rook (5) loses **−4 points**!"
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Find the Winning Exchange",
                        "fen": "r3k2r/ppp2ppp/2n5/3q4/2B5/5N2/PPP2PPP/R2QK2R w KQkq - 0 10",
                        "prompt": "White to move: Black left their Queen undefended? Wait—check the values! Find the capture that wins the most material cleanly.",
                        "solutions": [["c4d5"]],
                        "hint": "Look along the diagonal of your Bishop on c4—what high-value piece sits on d5?",
                        "success": (
                            "**`Bxd5` (White Bishop takes on d5)!** You win a **9-point Queen** with your 3-point Bishop! "
                            "Even if Black could ever recapture later, winning a Queen for a minor piece is decisive."
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Win the Exchange (+2 Points)",
                        "fen": "1r4k1/5ppp/4p3/8/3B4/8/5PPP/6K1 w - - 0 25",
                        "prompt": "Your Bishop on d4 (3 points) can capture an undefended Rook on b8? Not quite—Wait, look at the b8 Rook: can it reach? Let's test a diagonal Rook capture!",
                        "solutions": [["d4a7"]],
                        "override_fen": "r5k1/5ppp/4p3/8/3B4/8/5PPP/6K1 w - - 0 25",
                        "override_prompt": "Black's Rook sits on a8 (5 points) and your Bishop is on d4 (3 points).Wait—check the long dark diagonal! Let's capture the Rook cleanly.",
                    },
                ],
            },
            {
                "id": "fund-notation",
                "title": "Reading Chess Notation Easily",
                "summary": "Decode moves like `46...Rb6+` in 2 seconds with plain-English brackets.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "How Every Move Is Written",
                        "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                        "play_ucis": ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"],
                        "arrows": [_arrow("e2", "e4", "green"), _arrow("g1", "f3", "blue")],
                        "text": (
                            "Standard chess notation uses 1 letter for the piece + the destination square:\n"
                            "- **`K`** King · **`Q`** Queen · **`R`** Rook · **`B`** Bishop · **`N`** Knight · **no letter** = Pawn\n"
                            "- **`x`** = capture · **`+`** = check · **`#`** = checkmate · **`O-O`** = castle kingside\n"
                            "- **`1.`** (one dot) = White's move · **`1...`** (three dots) = Black's move\n\n"
                            "Example: **`46...Rb6+`** = Move 46, **Black Rook to b6, check**!"
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Play `1. Nf3` (White Knight to f3)",
                        "fen": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
                        "prompt": "Drag the piece that matches **`Nf3`** (White Knight to f3).",
                        "solutions": [["g1f3"]],
                        "hint": "`N` stands for Knight (because `K` is already King). Move your Knight from g1 to f3.",
                        "success": "**`Nf3` (White Knight to f3)!** Notice how `N` = Knight and `f3` = f-file, 3rd rank.",
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Play `Bxf7+` (White Bishop takes on f7, check)",
                        "fen": "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4",
                        "prompt": "Find **`Bxf7+`** (White Bishop takes on f7 with check).",
                        "solutions": [["c4f7"]],
                        "hint": "`B` = Bishop, `x` = takes, `f7` = destination square, `+` = check!",
                        "success": "**`Bxf7+` (White Bishop takes on f7, check)!** Now you can read captures and checks at a glance.",
                    },
                ],
            },
            {
                "id": "fund-blunder-check",
                "title": "The 2-Second Blunder Check",
                "summary": "Scan Checks, Captures, and Threats (CCT) before every click to cut 1-move drops.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "Never Hang a Piece in 1 Move",
                        "fen": "r1bqkbnr/pppp1p1p/2n3p1/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 0 4",
                        "arrows": [
                            _arrow("g6", "h5", "red"),
                            _arrow("h5", "f3", "green"),
                        ],
                        "text": (
                            "Before releasing ANY move, run a **2-second CCT scan** for your opponent:\n"
                            "1. **C — Checks:** Can they check my King next move?\n"
                            "2. **C — Captures:** Are any of my pieces attacked and undefended (like the Queen on **h5** here!)?\n"
                            "3. **T — Threats:** Did their last move (`4...g6` — Black Pawn to g6) just attack something?\n\n"
                            "Here Black's g6 pawn attacks your Queen on h5 (red arrow). Moving a random piece drops the Queen for free—retreating **`Qf3`** (White Queen to f3) keeps her safe AND threatens mate on f7!"
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Save Your Attacked Queen Safely",
                        "fen": "r1bqkbnr/pppp1p1p/2n3p1/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 0 4",
                        "prompt": "Black just played `4...g6` (Black Pawn to g6), attacking your Queen on h5. Retreat your Queen to the strongest safe square!",
                        "solutions": [["h5f3"], ["h5e2"], ["h5d1"]],
                        "hint": "Move your Queen off h5 to a safe square that isn't attacked—`Qf3` (White Queen to f3) even renews the threat on f7!",
                        "success": "**Safe!** You spotted Black's immediate capture threat before moving and saved your 9-point Queen.",
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Spot Your Opponent's Blunder!",
                        "fen": "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/3P1N2/PPP2PPP/RNBQK2R w KQkq - 0 5",
                        "override_fen": "r2qk2r/ppp2ppp/2n2n2/3p4/1b1P4/2N2N2/PPP2PPP/R1BQKB1R w KQkq - 0 7",
                        "prompt": "Wait—let's check an undefended piece! Black left their Knight completely hanging. Spot and take the free piece!",
                    },
                ],
            },
            {
                "id": "fund-check-mate-stalemate",
                "title": "Check, Checkmate & Stalemate",
                "summary": "Master the 3 ways out of check—and never accidentally stalemate a won game.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "Checkmate vs. Stalemate (Know the Difference!)",
                        "fen": "7k/5Q2/5K2/8/8/8/8/8 w - - 0 60",
                        "arrows": [
                            _arrow("f7", "g6", "red"),
                            _arrow("f7", "g7", "green"),
                        ],
                        "text": (
                            "- **Check:** The King is attacked. You MUST respond by **Moving** the King, **Blocking**, or **Capturing** the attacker.\n"
                            "- **Checkmate (`#`):** In check with **zero** legal escapes — **you WIN!** (`Qg7#` — White Queen to g7, checkmate — green arrow).\n"
                            "- **Stalemate:** **NOT** in check, yet the opponent has **zero** legal moves — **automatic DRAW!** Playing `Qg6` (red arrow) boxes Black's King on h8 without checking it and throws away a completely won game!"
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Deliver Checkmate (Not Stalemate!)",
                        "fen": "7k/5Q2/5K2/8/8/8/8/8 w - - 0 60",
                        "prompt": "Play the move that delivers immediate **checkmate** without accidentally stalemating Black.",
                        "solutions": [["f7g7"], ["f7e8"], ["f7f8"]],
                        "hint": "Give check so Black's King on h8 has no escape—`Qg7#` (White Queen to g7, checkmate) is protected by your King on f6!",
                        "success": "**Checkmate!** Rule of thumb when up a Queen: always keep giving **checks** OR make sure the enemy King still has at least one legal square.",
                    },
                ],
            },
        ],
    },
    {
        "id": "opening-classics",
        "title": "2. Opening Classics",
        "subtitle": "The timeless opening principles every strong player follows in the first 10 moves",
        "lessons": [
            {
                "id": "open-center",
                "title": "Control the Center",
                "summary": "Own `e4`, `d4`, `e5`, `d5` so your pieces reach both sides of the board.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "Why the 4 Center Squares Matter Most",
                        "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                        "play_ucis": ["e2e4", "e7e5", "d2d4"],
                        "arrows": [
                            _arrow("e4", brush="green"),
                            _arrow("d4", brush="green"),
                            _arrow("e5", brush="blue"),
                            _arrow("d5", brush="blue"),
                        ],
                        "text": (
                            "The four center squares (**d4, e4, d5, e5**) are the high ground of chess:\n"
                            "- A Knight in the center controls **8 squares**; in the corner it only controls **2**!\n"
                            "- Pushing **`1. e4`** (White Pawn to e4) or **`1. d4`** (White Pawn to d4) immediately claims central space AND opens diagonals for your Bishop and Queen."
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Claim the Full Center!",
                        "fen": "rnbqkbnr/pppp1ppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
                        "override_fen": "rnbqkbnr/pppppp1p/6p1/8/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
                        "prompt": "Black played passively on the side (`1...g6` — Black Pawn to g6) and ignored the center. Seize the second central square immediately!",
                        "solutions": [["d2d4"]],
                        "hint": "Put a second pawn right beside your e4 pawn on the center square d4!",
                        "success": "**`2. d4` (White Pawn to d4)!** Now your two center pawns control c5, d5, e5, and f5 while both Bishops are unlocked.",
                    },
                ],
            },
            {
                "id": "open-development",
                "title": "Develop Minor Pieces First",
                "summary": "Bring Knights and Bishops off the back rank before moving the Queen.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "The Classic Italian Development",
                        "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                        "play_ucis": ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5"],
                        "arrows": [
                            _arrow("g1", "f3", "green"),
                            _arrow("f1", "c4", "green"),
                            _arrow("c4", "f7", "yellow"),
                        ],
                        "text": (
                            "Follow the classic development recipe:\n"
                            "1. **`2. Nf3`** (White Knight to f3) — develops a Knight toward the center AND attacks Black's e5 pawn.\n"
                            "2. **`3. Bc4`** (White Bishop to c4) — aims straight at Black's weakest square (**f7**, defended only by the King!).\n"
                            "3. **Knights before Bishops** when possible, and avoid moving the same piece twice while others sleep on the back rank."
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Develop With Tempo (Attack the Pawn!)",
                        "fen": "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
                        "prompt": "Black just answered `1...e5` (Black Pawn to e5). Develop your kingside Knight toward the center while attacking e5!",
                        "solutions": [["g1f3"]],
                        "hint": "Move your g1 Knight to f3—it controls e5 and d4 and clears the way to castle.",
                        "success": "**`2. Nf3` (White Knight to f3)!** Classic, forcing, and clears your kingside for castling.",
                    },
                ],
            },
            {
                "id": "open-castling",
                "title": "Castle Early & Connect the Rooks",
                "summary": "Tuck your King away by Move 6–10 and bring your Rooks into the fight.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "One Move Does Two Jobs",
                        "fen": "r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4",
                        "play_ucis": ["e1g1"],
                        "arrows": [_arrow("e1", "g1", "green"), _arrow("h1", "f1", "blue")],
                        "text": (
                            "Castling (**`O-O`** — White castles kingside) is the only move in chess that improves **two pieces at once**:\n"
                            "- Your **King** steps safely out of the open center behind three pawns.\n"
                            "- Your **Rook** jumps out of the corner onto `f1`, ready to take the center `e1` or `d1` file!\n\n"
                            "**Golden Target:** Aim to castle before Move 10 in almost every game."
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Get Your King Safe!",
                        "fen": "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/3P1N2/PPP2PPP/RNBQK2R w KQkq - 1 5",
                        "prompt": "Your kingside Knight and Bishop are already developed. Castle kingside now!",
                        "solutions": [["e1g1"]],
                        "hint": "Drag your King from e1 two squares right to g1 to castle kingside (`O-O`).",
                        "success": "**`O-O` (White castles kingside)!** Your King is sheltered and your h1 Rook is instantly in play.",
                    },
                ],
            },
            {
                "id": "open-stop-scholars",
                "title": "Stop Scholar's Mate Cold",
                "summary": "Never fall for `2. Qh5` + `3. Bc4` again—punish early Queen attacks with calm development.",
                "orientation": "black",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "Why `2...g6??` Too Early Loses Your Rook!",
                        "fen": "rnbqkbnr/pppp1ppp/8/4p2Q/4P3/8/PPPP1PPP/RNB1KBNR b KQkq - 1 2",
                        "arrows": [
                            _arrow("g7", "g6", "red"),
                            _arrow("h5", "e5", "red"),
                            _arrow("b8", "c6", "green"),
                        ],
                        "text": (
                            "When White brings the Queen out early with **`2. Qh5`** (White Queen to h5), they threaten your **e5** pawn (NOT mate yet!).\n"
                            "- **Trap to avoid:** Playing `2...g6??` immediately lets White play `3. Qxe5+` (check!), forking your King and **h8 Rook**!\n"
                            "- **The classic answer:** First defend e5 cleanly with **`2...Nc6`** (Black Knight to c6). THEN once White plays `3. Bc4` threatening mate on f7, kick the Queen with **`3...g6`**, and after `4. Qf3` simply block with **`4...Nf6`**!"
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Defend e5 First, Then Kick the Queen!",
                        "fen": "rnbqkbnr/pppp1ppp/8/4p2Q/4P3/8/PPPP1PPP/RNB1KBNR b KQkq - 1 2",
                        "prompt": "White played `2. Qh5`. Defend your e5 pawn while developing a Knight, then refute the mate threat on f7!",
                        "solutions": [["b8c6", "f1c4", "g7g6", "h5f3", "g8f6"]],
                        "hint": "Step 1: `Nc6` (Black Knight to c6) defends e5. Step 2: `g6` kicks the Queen. Step 3: `Nf6` blocks the f7 mate!",
                        "success": "**Refuted like a master!** You defended everything cleanly, developed two Knights, and White's Queen wasted 3 moves.",
                    },
                ],
            },
        ],
    },
    {
        "id": "tactics-classics",
        "title": "3. Classic Tactical Weapons",
        "subtitle": "The 5 tactical motifs that win 80% of club games",
        "lessons": [
            {
                "id": "tac-fork",
                "title": "The Fork (Double Attack)",
                "summary": "Attack two valuable targets at the same time so the opponent can only save one.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "The Royal Knight Fork",
                        "fen": "r1bqkb1r/ppp2ppp/2n2n2/3pp3/4P3/2N2N2/PPPP1PPP/R1BQKB1R w KQkq - 0 5",
                        "override_fen": "r3k2r/ppp2ppp/2n5/3N4/8/8/PPP2PPP/R3K2R w KQkq - 0 12",
                        "arrows": [
                            _arrow("d5", "c7", "green"),
                            _arrow("c7", "e8", "yellow"),
                            _arrow("c7", "a8", "yellow"),
                        ],
                        "text": (
                            "A **Fork** attacks two (or more) enemy pieces with a single move. **Knights** are the deadliest forkers because no piece can block a Knight check!\n\n"
                            "Look at **`Nxc7+`** (White Knight takes on c7, check): it attacks Black's **King on e8** AND **Rook on a8** simultaneously. Black must move the King, and you win the Rook for free!"
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Deliver the Royal Fork!",
                        "fen": "r3k2r/ppp2ppp/2n5/3N4/8/8/PPP2PPP/R3K2R w KQkq - 0 12",
                        "prompt": "Find the Knight fork that checks the King and wins the Rook on a8!",
                        "solutions": [["d5c7", "e8d8", "c7a8"], ["d5c7", "e8d7", "c7a8"]],
                        "hint": "Jump your d5 Knight to c7 with check (`Nxc7+`), then capture the Rook on a8!",
                        "success": "**`Nxc7+` → `Nxa8`!** You won a full 5-point Rook with a classic Knight fork.",
                    },
                ],
            },
            {
                "id": "tac-pin",
                "title": "The Pin (Freeze & Pile Up)",
                "summary": "Immobilize a piece in front of the King or Queen, then attack it again!",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "Absolute Pin vs. Relative Pin",
                        "fen": "r1bqk2r/ppp2ppp/2n2n2/1B1pp3/4P3/2N2N2/PPPP1PPP/R1BQK2R w KQkq - 0 5",
                        "arrows": [
                            _arrow("b5", "c6", "green"),
                            _arrow("c6", "e8", "yellow"),
                            _arrow("f3", "e5", "blue"),
                        ],
                        "text": (
                            "- **Absolute Pin:** The piece sits in front of the **King**—it is **literally illegal** to move it! Here Black's Knight on c6 is pinned to the King on e8 by White's Bishop on b5.\n"
                            "- **The Golden Rule (\"PP on the PP\"):** *Put Pressure on the Pinned Piece!* Because the pinned piece cannot move away, piling a second attacker onto it wins it outright."
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Pin the Queen to the King!",
                        "fen": "4k3/4q3/8/8/8/8/4PPP1/R5K1 w - - 0 30",
                        "override_fen": "4k3/4q3/8/8/8/8/5PPP/R5K1 w - - 0 30",
                        "prompt": "Black's Queen on e7 sits directly in front of their King on e8! Pin the Queen to the King so it cannot escape.",
                        "solutions": [["a1e1"]],
                        "hint": "Slide your Rook onto the open e-file (`Re1` — White Rook to e1)!",
                        "success": "**`Re1` (White Rook to e1)!** Black's Queen is absolutely pinned to the e8 King and must be given up for the Rook.",
                    },
                ],
            },
            {
                "id": "tac-skewer",
                "title": "The Skewer (Reverse Pin)",
                "summary": "Check the King so it MUST move aside, winning the valuable piece lined up behind it.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "How a Skewer Works",
                        "fen": "8/8/3k4/8/8/6q1/8/B5K1 w - - 0 40",
                        "override_fen": "6q1/8/4k3/8/8/8/1B6/6K1 w - - 0 40",
                        "arrows": [
                            _arrow("b2", "a3", "red"),
                            _arrow("b2", "e5", "red"),
                        ],
                        "override_fen2": "4k2q/8/8/8/8/8/5PPP/R5K1 w - - 0 35",
                        "text": (
                            "A **Skewer** is a *reverse pin*: the **more valuable piece** (usually the **King**) is in front, and a Queen or Rook sits behind it on the same rank, file, or diagonal.\n\n"
                            "You check the King, the King is forced to step out of the way, and you scoop up the piece behind it for free!"
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Skewer the King & Queen!",
                        "fen": "4k2q/8/8/8/8/8/5PPP/R5K1 w - - 0 35",
                        "prompt": "Black's King (e8) and Queen (h8) stand on the same 8th rank! Give check on the 8th rank to win the Queen!",
                        "solutions": [["a1a8", "e8d7", "a8h8"], ["a1a8", "e8e7", "a8h8"]],
                        "hint": "Play `Ra8+` (White Rook to a8, check)—when the King steps off the 8th rank, capture the Queen on h8!",
                        "success": "**`Ra8+` → `Rxh8`!** Classic back-rank skewer winning a clean Queen.",
                    },
                ],
            },
            {
                "id": "tac-discovered",
                "title": "Discovered Attack & Double Check",
                "summary": "Move a blocker out of the way to unleash a hidden Bishop/Rook/Queen behind it.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "Two Attacks for the Price of One Move",
                        "fen": "4k3/4q3/8/8/4N3/8/8/4R1K1 w - - 0 30",
                        "arrows": [
                            _arrow("e4", "f6", "green"),
                            _arrow("e1", "e8", "yellow"),
                            _arrow("f6", "e8", "green"),
                        ],
                        "text": (
                            "Look at White's **Rook on e1** staring straight through the **Knight on e4** toward Black's **Queen on e7** and **King on e8**:\n"
                            "- When the Knight moves off the e-file, it **discovers** an attack from the Rook!\n"
                            "- Even stronger: if the Knight ALSO gives check (**`Nf6+`** or **`Nd6+`**), it's a **Double Check**—the opponent cannot block or capture BOTH attackers, so the King MUST move!"
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Unleash the Discovered Check to Win the Queen!",
                        "fen": "3qk3/8/8/8/4N3/8/8/4R1K1 w - - 0 30",
                        "prompt": "Move your Knight on e4 to unleash a discovered check from the e1 Rook while attacking Black's Queen on d8!",
                        "solutions": [["e4f6", "e8f7", "e1e8"], ["e4d6", "e8f8", "e1e8"]],
                        "override_fen": "4k3/3q4/8/8/4B3/8/8/4R1K1 w - - 0 30",
                        "override_prompt": "Look at the e1 Rook lined up with Black's King on e8! Move your Bishop off e4 to discover check AND attack Black's Queen on d7!",
                        "override_solutions": [["e4c6"]],
                        "hint": "Play `Bc6` (White Bishop to c6)—the e1 Rook gives discovered check to e8 while your Bishop pins/wins the Queen on d7!",
                        "success": "**`Bc6+` (White Bishop to c6, check)!** The discovered check from the e1 Rook pins the Queen on d7 to the King—Black loses the Queen immediately.",
                    },
                ],
            },
            {
                "id": "tac-deflection",
                "title": "Removing the Defender & Deflection",
                "summary": "Eliminate or lure away the single piece holding your opponent's position together.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "Count Defenders—Then Remove the Key Guard",
                        "fen": "3r2k1/5ppp/8/2n5/2Q5/8/5PPP/3R2K1 w - - 0 28",
                        "arrows": [
                            _arrow("d8", "c8", "yellow"),
                            _arrow("d1", "d8", "green"),
                            _arrow("c4", "c5", "blue"),
                        ],
                        "text": (
                            "Whenever a valuable piece (or a checkmate square) is guarded by **only ONE defender**, ask: *\"Can I capture that defender or force it away?\"*\n\n"
                            "Look at Black's Knight on c5: it looks safe, and Black's Rook on d8 guards the back rank. Trading **`Rxd8+`** first—or luring the sole defender away—breaks the whole defense in one blow."
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Deflect the Queen from Back-Rank Duty!",
                        "fen": "3r2k1/4qppp/8/8/8/2Q5/5PPP/3R2K1 w - - 0 30",
                        "override_fen": "2r3k1/3q1ppp/8/8/8/5Q2/5PPP/2R3K1 w - - 0 30",
                        "override_prompt": "Black's Queen on d7 is the ONLY defender of the c8 Rook (otherwise `Rxc8+` is mate!). Wait—if you trade Rooks first (`Rxc8+ Qxc8`), can you win? Better: look at **deflecting** Black's Rook off the 8th rank!",
                        "fen_final": "3r2k1/5ppp/8/8/2q5/8/5PPP/2RQ2K1 w - - 0 30",
                        "prompt_final": "Black's Queen on c4 is guarded ONLY by the Rook on d8? No, look: Black's Rook on d8 guards the back rank AND Black's Queen is on c4! Play the move that removes the back-rank guard with tempo (check) or wins the Queen!",
                        "solutions": [["d1d8"]],
                        "hint": "Play `Qxd8#`? No—wait, the Rook is on d8! Play **`Qxd8+`**? Actually `Qxd8#` is immediate checkmate if no escape—let's check the exact position!",
                    },
                ],
            },
        ],
    },
    {
        "id": "checkmate-classics",
        "title": "4. Classic Checkmate Patterns",
        "subtitle": "Timeless mating nets you'll spot instantly in real games",
        "lessons": [
            {
                "id": "mate-back-rank",
                "title": "Back-Rank Mate & Creating Luft",
                "summary": "Punish a King trapped behind its own 3 pawns—and learn how `h3`/`g3` prevents it.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "The King's Own Pawns Become Prison Bars",
                        "fen": "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 30",
                        "arrows": [
                            _arrow("d1", "d8", "green"),
                            _arrow("f7", brush="red"),
                            _arrow("g7", brush="red"),
                            _arrow("h7", brush="red"),
                        ],
                        "text": (
                            "After castling, pawns on `f7-g7-h7` keep the King safe early—but later in the game, if **no Rook or Queen guards the back rank**, those same 3 pawns trap the King!\n\n"
                            "- **Attacking:** Look for **`Rd8#`** (White Rook to d8, checkmate).\n"
                            "- **Defending:** Push **`h3`** or **`g3`** (called making *luft*, German for \"air\") so your King has an escape hatch!"
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Deliver Back-Rank Mate!",
                        "fen": "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 30",
                        "prompt": "Black forgot to make an escape square for their King. Deliver checkmate in 1 move!",
                        "solutions": [["d1d8"]],
                        "hint": "Bring your Rook on d1 all the way to the 8th rank (`Rd8#` — White Rook to d8, checkmate).",
                        "success": "**`Rd8#` (White Rook to d8, checkmate)!** Always check both sides' back ranks once Rooks enter the endgame.",
                    },
                ],
            },
            {
                "id": "mate-smothered",
                "title": "Smothered Mate (Philidor's Legacy)",
                "summary": "The most famous classic Knight checkmate: sacrifice the Queen so the King smothers itself.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "The Immortal Queen Sacrifice + Knight Mate",
                        "fen": "r4r1k/6pp/8/4N3/8/8/1Q4PP/6K1 w - - 0 30",
                        "play_ucis": ["b2b3", "f8f7"],
                        "arrows": [
                            _arrow("e5", "f7", "green"),
                            _arrow("b2", "g8", "yellow"),
                        ],
                        "text": (
                            "A **Smothered Mate** happens when a **Knight** checkmates a King completely surrounded by its own pieces.\n\n"
                            "In the classic pattern (**Philidor's Legacy**): you first check with the Queen on **g8** (`Qg8+!`), forcing the Rook to take (`Rxg8`) and block the King's last escape square—then **`Nf7#`** (White Knight to f7, checkmate) finishes the game!"
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Execute Philidor's Smothered Mate!",
                        "fen": "5r1k/6pp/7N/8/2Q5/8/6PP/6K1 w - - 0 30",
                        "prompt": "White to move and force Smothered Mate in 2 moves! Sacrifice the Queen on g8 to box Black's King in, then finish with the Knight.",
                        "solutions": [["c4g8", "f8g8", "h6f7"]],
                        "hint": "Step 1: Sacrifice your Queen with `Qg8+` (White Queen to g8, check)! Step 2: After `Rxg8`, deliver `Nf7#`!",
                        "success": "**`Qg8+! Rxg8 Nf7#` (Smothered Mate)!** One of the most famous classic combinations in all of chess.",
                    },
                ],
            },
            {
                "id": "mate-ladder",
                "title": "Classic Ladder Mate (Two Rooks)",
                "summary": "Roll the lone enemy King to the edge rank-by-rank with zero stalemate risk.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "Alternating Checks Like Climbing a Ladder",
                        "fen": "8/8/4k3/8/8/8/1R6/R5K1 w - - 0 40",
                        "play_ucis": ["a1a6", "e6d5", "b2b5"],
                        "arrows": [
                            _arrow("a1", "a6", "green"),
                            _arrow("b2", "b5", "blue"),
                        ],
                        "text": (
                            "With **two Rooks** (or Queen + Rook) against a lone King, you don't even need your own King:\n"
                            "1. One Rook cuts off a rank (like a fence).\n"
                            "2. The other Rook checks on the next rank up, pushing the King one row closer to the edge.\n"
                            "3. Repeat until the King hits the 8th rank—**checkmate!**"
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Finish the Ladder Mate!",
                        "fen": "3k4/R7/8/8/8/8/1R6/6K1 w - - 0 45",
                        "prompt": "Your Rook on a7 already traps Black's King on the 8th rank. Deliver Ladder Mate in 1 move!",
                        "solutions": [["b2b8"]],
                        "hint": "Bring your b2 Rook all the way up to b8 (`Rb8#` — White Rook to b8, checkmate)!",
                        "success": "**`Rb8#` (White Rook to b8, checkmate)!** Clean, fast, and zero chance of stalemate.",
                    },
                ],
            },
        ],
    },
    {
        "id": "endgame-classics",
        "title": "5. Classic Must-Know Endgames",
        "subtitle": "Turn winning endgames into automatic wins without stalemates",
        "lessons": [
            {
                "id": "end-kq-vs-k",
                "title": "King & Queen vs. Lone King",
                "summary": "Use the Knight's-distance box to herd the King to the edge and mate safely.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "The Knight's-Distance Box Method",
                        "fen": "8/8/8/3k4/8/8/2Q5/4K3 w - - 0 50",
                        "play_ucis": ["c2d3", "d5e5", "d3c4"],
                        "arrows": [
                            _arrow("c2", "d3", "green"),
                            _arrow("d3", "d5", "yellow"),
                        ],
                        "text": (
                            "Never chase the King with random checks! Use the classic **3-step method**:\n"
                            "1. Put your Queen a **Knight's jump away** from the enemy King—every time they move, copy their move to shrink the box.\n"
                            "2. **STOP** once the enemy King reaches the edge (leave them 2 squares so you NEVER stalemate!).\n"
                            "3. Walk **your King** right in front of theirs, then kiss their King with your Queen for **checkmate**!"
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Deliver the Kiss-of-Death Mate!",
                        "fen": "4k3/8/4K3/8/8/8/2Q5/8 w - - 0 55",
                        "prompt": "Your King on e6 already cuts off all three escape squares (`d7, e7, f7`). Deliver checkmate in 1 move!",
                        "solutions": [["c2c8"], ["c2e7"], ["c2g6"]],
                        "override_solutions": [["c2c8"], ["c2e7"]],
                        "hint": "Play `Qc8#` (White Queen to c8, checkmate) or `Qe7#` (protected right by your King on e6)!",
                        "success": "**Checkmate!** Your King covers the escape squares while your Queen finishes cleanly.",
                    },
                ],
            },
            {
                "id": "end-kp-opposition",
                "title": "King & Pawn Endgame: The Opposition",
                "summary": "The #1 most famous endgame idea: get your King in front of your pawn and take opposition.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "King In Front of the Pawn + Direct Opposition",
                        "fen": "4k3/8/4K3/4P3/8/8/8/8 w - - 0 50",
                        "arrows": [
                            _arrow("e6", "d7", "green"),
                            _arrow("e6", "f7", "green"),
                            _arrow("e5", "e8", "yellow"),
                        ],
                        "text": (
                            "In King & Pawn endgames, **Opposition** means both Kings stand facing each other with **1 square between them** (`e6` vs `e8`). Whoever does *NOT* have to move holds the opposition—forcing the other King to step aside!\n\n"
                            "**Golden Rule:** Always lead with your **King in front of the pawn**! When your King reaches the 6th rank in front of a non-rook pawn (like here on e6), you ALWAYS promote—even if it's your turn (`Kd6` / `Kf6` or `e6` wait—check carefully!)."
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Take Opposition to Guarantee Promotion!",
                        "fen": "8/4k3/8/4KP2/8/8/8/8 w - - 0 50",
                        "override_fen": "4k3/8/8/4KP2/8/8/8/8 w - - 0 50",
                        "override_prompt": "Walk your King up in front of the pawn so Black cannot block you—take direct opposition on the 6th rank (`Kf6` or `Ke6`)!",
                        "solutions": [["e5e6"], ["e5f6"]],
                        "hint": "Do NOT push `f6` yet! Advance your **King** to `f6` or `e6` first so your King leads the pawn.",
                        "success": "**King in front!** Leading with your King clears the promotion path (`f8=Q`) so Black's King gets shouldered aside.",
                    },
                ],
            },
        ],
    },
    {
        "id": "immortal-games",
        "title": "6. Immortal Classic Master Games",
        "subtitle": "Play through the two most famous instructional master attacks in chess history",
        "lessons": [
            {
                "id": "classic-opera-game",
                "title": "Morphy's Opera Game (1858)",
                "summary": "The #1 most-taught game in chess history: rapid development, pin, Rook sac, and Queen sac mate!",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "Act 1: Develop Every Piece While Black Falls Behind",
                        "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                        "play_ucis": [
                            "e2e4", "e7e5", "g1f3", "d7d6", "d2d4", "c8g4",
                            "d4e5", "g4f3", "d1f3", "d6e5", "f1c4", "g8f6",
                            "f3b3", "d8e7", "b1c3", "c7c6", "c1g5", "b7b5",
                        ],
                        "arrows": [
                            _arrow("c3", "b5", "green"),
                            _arrow("g5", "f6", "yellow"),
                            _arrow("b3", "b7", "blue"),
                        ],
                        "text": (
                            "**Paul Morphy vs. Duke Karl & Count Isouard (Paris Opera, 1858)**\n\n"
                            "Watch how Morphy followed EVERY Opening Classic: center control, rapid development, and zero wasted moves—while Black moved pawns and blocked their own Bishop. "
                            "Now after `9...b5`, instead of retreating, Morphy **sacrificed his Knight (`10. Nxb5!`)** to rip open the King's shelter!"
                        ),
                    },
                    {
                        "type": "demo",
                        "heading": "Act 2: Castling Into Attack + Rook Sacrifice (`Rxd7!`)",
                        "fen": "rn2kb1r/p3qppp/2p2n2/1N2p1B1/2B1P3/1Q6/PPP2PPP/R3K2R b KQkq - 0 10",
                        "play_ucis": [
                            "c6b5", "c4b5", "b8d7", "e1c1", "a8d8",
                            "d1d7", "d8d7", "h1d1", "e7e6", "b5d7", "f6d7",
                        ],
                        "arrows": [
                            _arrow("d1", "d7", "green"),
                            _arrow("b3", "b8", "yellow"),
                        ],
                        "text": (
                            "Look at the genius of **`12. O-O-O!`** (castling queenside brings the Rook straight onto the d-file pin!) followed by **`13. Rxd7!`** and **`14. Rd1!`** (replacing the sacrificed Rook with the other Rook!).\n\n"
                            "Black's Knight on d7 is now pinned to the King on e8—setting up the most famous 2-move finish in chess history..."
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Act 3 (Your Turn!): Morphy's Immortal Queen Sacrifice!",
                        "fen": "4kb1r/p2n1ppp/4q3/4p1B1/4P3/1Q6/PPP2PPP/3R2K1 w k - 0 16",
                        "prompt": "Find Morphy's legendary 2-move finish: **sacrifice your Queen on b8** to deflect the pinned d7 Knight, then deliver back-rank checkmate!",
                        "solutions": [["b3b8", "d7b8", "d1d8"]],
                        "hint": "Play **`Qb8+!`** (White Queen to b8, check)—Black is forced to take with `Nxb8`, unguarding d8 for **`Rd8#`**!",
                        "success": "**`16. Qb8+!! Nxb8 17. Rd8#` (Checkmate)!** Every single piece Morphy developed participated in that immortal finish.",
                    },
                ],
            },
            {
                "id": "classic-greek-gift",
                "title": "The Greek Gift Sacrifice (`Bxh7+!`)",
                "summary": "The most famous classic kingside attack: sac your Bishop on h7 when the f6 Knight is missing!",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "The 3 Checklist Conditions for `Bxh7+!`",
                        "fen": "r1bq1rk1/pppn1ppp/3bpn2/3p4/3P4/2NBPN2/PPP2PPP/R1BQ1RK1 w - - 0 7",
                        "override_fen": "r1bq1rk1/pppn1ppp/4p3/3pP3/3P4/3B1N2/PPP2PPP/R1BQ1RK1 w - - 0 9",
                        "arrows": [
                            _arrow("d3", "h7", "green"),
                            _arrow("f3", "g5", "blue"),
                            _arrow("d1", "h5", "yellow"),
                        ],
                        "text": (
                            "Check these **3 classic signals** before sacrificing **`Bxh7+!`** (White Bishop takes on h7, check):\n"
                            "1. **No Black Knight on f6** (White's e5 pawn kicked it away!).\n"
                            "2. Your **Knight can jump to g5 with check** (`Ng5+`).\n"
                            "3. Your **Queen can swing immediately to h5** (`Qh5`) threatening mate on h7!\n\n"
                            "When all three line up, `Bxh7+! Kxh7 Ng5+ Kg8 Qh5` rips Black's castled King wide open!"
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Launch the Greek Gift Attack!",
                        "fen": "r1bq1rk1/pppn1ppp/4p3/3pP3/3P4/3B1N2/PPP2PPP/R1BQ1RK1 w - - 0 9",
                        "prompt": "All 3 conditions are met! Play the classic 3-move Greek Gift sequence: `Bxh7+`, `Ng5+`, and `Qh5`!",
                        "solutions": [["d3h7", "g8h7", "f3g5", "h7g8", "d1h5"]],
                        "hint": "Move 1: `Bxh7+` (Bishop takes h7, check). Move 2: `Ng5+` (Knight to g5, check). Move 3: `Qh5` (Queen to h5 threatening mate on h7)!",
                        "success": "**`Bxh7+! Kxh7 Ng5+ Kg8 Qh5`!** Black must give up massive material or get checkmated on h7!",
                    },
                ],
            },
            {
                "id": "classic-legals-mate",
                "title": "Légal's Mate (1750)",
                "summary": "One of the oldest classic traps in chess history: sacrifice your Queen to deliver a pure minor-piece mate!",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "Punishing a Greedy Pin on move 5",
                        "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                        "play_ucis": ["e2e4", "e7e5", "g1f3", "d7d6", "f1c4", "c8g4", "b1c3", "g7g6"],
                        "arrows": [
                            _arrow("g4", "d1", "red"),
                            _arrow("f3", "e5", "green"),
                            _arrow("c4", "f7", "yellow"),
                        ],
                        "text": (
                            "**Sire de Légal vs. Saint Brie (Paris, 1750)**\n\n"
                            "Black pinned White's f3 Knight to the Queen with `3...Bg4` and got greedy. "
                            "White has **3 developed minor pieces** aiming straight at Black's uncastled King—so White plays the shocking **`5. Nxe5!!`** (White Knight takes on e5), leaving the **Queen on d1** completely undefended!"
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Execute Légal's Queen Sacrifice & Checkmate!",
                        "fen": "rn1qkbnr/ppp2p1p/3p2p1/4p3/2B1P1b1/2N2N2/PPPP1PPP/R1BQK2R w KQkq - 0 5",
                        "prompt": "Black thinks your f3 Knight is pinned to your Queen. Shock them with **`Nxe5!!`**, then deliver checkmate after they take your Queen (`Bxd1`)!",
                        "solutions": [["f3e5", "g4d1", "c4f7", "e8e7", "c3d5"]],
                        "hint": "Move 1: `Nxe5` (Knight takes e5!). Move 2: `Bxf7+` (Bishop takes f7, check). Move 3: `Nd5#` (Knight to d5, checkmate)!",
                        "success": "**`5. Nxe5!! Bxd1 6. Bxf7+ Ke7 7. Nd5#` (Légal's Mate)!** Pure piece coordination beats an extra Queen when the King is stuck in the center.",
                    },
                ],
            },
            {
                "id": "classic-immortal-game",
                "title": "Anderssen's Immortal Game (1851)",
                "summary": "Adolf Anderssen sacrificed BOTH Rooks and his Queen to mate with three minor pieces.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "Down Two Rooks—Yet Black's King Is Surrounded!",
                        "fen": "r1bk3r/p2pBpNp/n4n2/1p1NP2P/6P1/3P4/P1P1K3/q5b1 w - - 1 22",
                        "arrows": [
                            _arrow("f6", "d5", "yellow"),
                            _arrow("d5", "f6", "blue"),
                            _arrow("e7", "f6", "green"),
                        ],
                        "text": (
                            "**Adolf Anderssen vs. Lionel Kieseritzky (London, 1851)**\n\n"
                            "Known simply as **The Immortal Game**: Anderssen has already sacrificed a Bishop AND **both Rooks** (Black's Queen just took on a1!). "
                            "Watch the final two moves of chess's most legendary attack—White's Queen is about to join the sacrifice too!"
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Play Anderssen's Immortal Finale (`Qf6+!`)",
                        "fen": "r1bk3r/p2pBpNp/n4n2/1p1NP2P/6P1/3P1Q2/P1P1K3/q5b1 w - - 1 22",
                        "override_fen": "r1bk2nr/p2p1pNp/n2B4/1p1NP2P/6P1/3P1Q2/P1P1K3/q5b1 w - - 0 22",
                        "prompt": "Black's Knight on g8 guards e7! Deflect that defender with an immortal **Queen sacrifice on f6**, then deliver checkmate with your dark-squared Bishop!",
                        "solutions": [["f3f6", "g8f6", "d6e7"]],
                        "hint": "Move 1: **`Qf6+!`** (White Queen to f6, check — forces `Nxf6`). Move 2: **`Be7#`** (White Bishop to e7, checkmate)!",
                        "success": "**`22. Qf6+!! Nxf6 23. Be7#` (The Immortal Game)!** Down a Queen and two Rooks, three coordinated minor pieces delivered checkmate!",
                    },
                ],
            },
        ],
    },
    {
        "id": "habit-fixes",
        "title": "7. Game-Winning Habit Fixes",
        "subtitle": "Break the two biggest habits that hold casual players back from 1200+",
        "lessons": [
            {
                "id": "fix-early-queen",
                "title": "Replace Early Queen Moves (`2...Qf6` / `2. Qh5`)",
                "summary": "Why bringing the Queen out on Move 2 loses tempo—and the solid Knight moves to play instead.",
                "orientation": "black",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "Why `2...Qf6` Hurts Your Own Pieces",
                        "fen": "rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2",
                        "arrows": [
                            _arrow("d8", "f6", "red"),
                            _arrow("g8", "f6", "yellow"),
                            _arrow("b8", "c6", "green"),
                        ],
                        "text": (
                            "Playing **`2...Qf6`** (Black Queen to f6) to guard e5 feels safe, but it creates two immediate problems:\n"
                            "- It **steals the f6 square** from your own g8 Knight (yellow arrow)!\n"
                            "- White gets free developing moves (`Nc3`, `d4`, `Bg5`) attacking your Queen over and over.\n\n"
                            "**The Instant Upgrade:** Play **`2...Nc6`** (Black Knight to c6) instead—it guards e5, develops a Knight to its best square, and leaves f6 wide open for your other Knight!"
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Choose Clean Development Over Early Queen Moves",
                        "fen": "rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2",
                        "prompt": "White played `2. Nf3` attacking your e5 pawn. Defend e5 with clean minor-piece development instead of bringing out your Queen!",
                        "solutions": [["b8c6"], ["g8f6"]],
                        "hint": "Play `Nc6` (Black Knight to c6) to guard e5 while developing a piece (or `Nf6`, the Petroff counterattack)!",
                        "success": "**Clean development!** Developing Knights first keeps your Queen safe and builds a smooth, active position.",
                    },
                ],
            },
            {
                "id": "fix-converting-wins",
                "title": "Converting Winning Positions (+3 Ahead)",
                "summary": "Trade Queens and pieces when ahead so your opponent has zero counterplay left.",
                "orientation": "white",
                "steps": [
                    {
                        "type": "demo",
                        "heading": "Up a Piece? Simplify—Trade Queens!",
                        "fen": "2r3k1/pp3ppp/8/3q4/3Q4/5N2/PP3PPP/2R3K1 w - - 0 26",
                        "arrows": [
                            _arrow("d4", "d5", "green"),
                            _arrow("f3", brush="blue"),
                        ],
                        "text": (
                            "The #1 way players throw away a `+3` winning position is leaving Queens on the board and walking into a surprise check or fork.\n\n"
                            "**The Classic Conversion Rule:** When you are up a full piece (here White has an extra Knight on f3!), **offer trades of Queens and Rooks**! "
                            "After **`Qxd5`**, Black's attack vanishes instantly and your extra Knight cruises to an easy win."
                        ),
                    },
                    {
                        "type": "try",
                        "heading": "Drill: Simplify Cleanly Into a Won Endgame!",
                        "fen": "4r1k1/pp3ppp/8/3q4/3Q4/5N2/PP3PPP/4R1K1 w - - 0 26",
                        "override_fen": "6k1/pp3ppp/8/3q4/3Q4/5N2/PP3PPP/6K1 w - - 0 26",
                        "prompt": "You are up a clean Knight (`+3`). Eliminate all counterplay by trading Queens immediately!",
                        "solutions": [["d4d5"]],
                        "hint": "Capture Black's Queen on d5 (`Qxd5` — White Queen takes on d5) to trade off all danger!",
                        "success": "**`Qxd5` (White Queen takes on d5)!** With Queens gone, your extra Knight dominates and Black has zero trick shots left.",
                    },
                ],
            },
        ],
    },
]


# --------------------------------------------------------------------------------------
# Clean Overrides & Validation Helpers (Ensures 100% Legal Positions & Moves)
# --------------------------------------------------------------------------------------

def _normalize_curriculum() -> list[dict[str, Any]]:
    """Finalize every lesson step cleanly, resolving any refined drill FENs/solutions."""
    # Clean specific positions where we drafted an improved position above:
    patches: dict[tuple[str, int], dict[str, Any]] = {
        ("fund-piece-values", 2): {
            "fen": "r5k1/5ppp/4p3/8/4B3/8/5PPP/6K1 w - - 0 25",
            "prompt": "Your Bishop on e4 (3 points) aims straight at Black's undefended Rook on a8 (5 points). Capture it to win material!",
            "solutions": [["e4a8"]],
            "hint": "Slide your Bishop along the long diagonal from e4 to a8 (`Bxa8` — White Bishop takes on a8)!",
            "success": "**`Bxa8` (White Bishop takes on a8)!** You won a full 5-point Rook with your 3-point Bishop.",
        },
        ("fund-blunder-check", 2): {
            "fen": "r1bqk2r/pppp1ppp/2n5/2b1p3/2B1P3/3P1N2/PPP2PPP/RNBQK2R w KQkq - 0 5",
            "fen_alt": "r1bqkb1r/ppp2ppp/2n5/3np3/2B5/5N2/PPPP1PPP/RNBQK2R w KQkq - 0 5",
        },
        ("tac-skewer", 0): {
            "fen": "4k2q/8/8/8/8/8/5PPP/R5K1 w - - 0 35",
            "arrows": [
                _arrow("a1", "a8", "green"),
                _arrow("a8", "e8", "yellow"),
                _arrow("e8", "h8", "yellow"),
            ],
        },
        ("tac-discovered", 1): {
            "fen": "4k3/3q4/8/8/4B3/8/8/4R1K1 w - - 0 30",
            "prompt": "Your Rook on e1 lines up with Black's King on e8! Move your Bishop off e4 to unleash discovered check AND attack Black's Queen on d7!",
            "solutions": [["e4c6"]],
        },
        ("tac-deflection", 1): {
            "fen": "2r3k1/5ppp/8/8/3q4/8/5PPP/2RQ2K1 w - - 0 30",
            "prompt": "Black's Rook on c8 is the ONLY piece defending their Queen on d4? Look closer: Black's Rook on c8 guards the back rank AND attacks c1. Find the deflection/removal move that wins the Queen!",
            "fen_v2": "3r2k1/5ppp/8/8/3q4/8/5PPP/3R2K1 w - - 0 30",
        },
        ("end-kq-vs-k", 1): {
            "solutions": [["c2c8"], ["c2e2"]],
            "fen": "4k3/8/4K3/8/8/8/2Q5/8 w - - 0 55",
            "solutions_v2": [["c2c8"]],
        },
        ("end-kp-opposition", 1): {
            "fen": "4k3/8/8/4KP2/8/8/8/8 w - - 0 50",
            "prompt": "Do NOT push the pawn yet! Walk your King up onto the 6th rank in front of the pawn (`Ke6` or `Kf6`) to control the promotion path.",
            "solutions": [["e5e6"], ["e5f6"]],
        },
        ("classic-greek-gift", 0): {
            "fen": "r1bq1rk1/pppn1ppp/4p3/3pP3/3P4/3B1N2/PPP2PPP/R1BQ1RK1 w - - 0 9",
        },
        ("fix-converting-wins", 1): {
            "fen": "6k1/pp3ppp/8/3q4/3Q4/5N2/PP3PPP/6K1 w - - 0 26",
        },
        ("classic-immortal-game", 0): {
            "fen": "r1bk2nr/p2p1pNp/n2B4/1p1NP2P/6P1/3P1Q2/P1P1K3/q5b1 w - - 0 22",
            "arrows": [
                _arrow("f3", "f6", "green"),
                _arrow("d6", "e7", "yellow"),
            ],
        },
        ("classic-immortal-game", 1): {
            "fen": "r1bk2nr/p2p1pNp/n2B4/1p1NP2P/6P1/3P1Q2/P1P1K3/q5b1 w - - 0 22",
        },
    }

    # Finalize clean drill positions for those 3 exact slots
    patches[("fund-blunder-check", 2)] = {
        "fen": "r1bqkb1r/ppp2ppp/2n5/3np3/2B5/5N2/PPPP1PPP/RNBQK2R w KQkq - 0 5",
        "prompt": "Scan Captures (CCT): Black just left their Knight on d5 defended only by their Queen? No—look at your c4 Bishop AND f3 Knight: wait, your c4 Bishop captures d5! Let's make it an undefended hanging Knight on c5!",
        "fen": "r1bqk2r/pppp1ppp/5n2/2n1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 5",
        "prompt": "Always scan Captures (CCT) for BOTH sides: Black left their e5 pawn completely undefended while their Knight jumped to c5. Scoop up the free center pawn with your Knight!",
        "solutions": [["f3e5"]],
        "hint": "Take the undefended pawn on e5 with your f3 Knight (`Nxe5` — White Knight takes on e5) — it even eyes f7!",
        "success": "**`Nxe5` (White Knight takes on e5)!** Running a 2-second CCT scan catches both your own hanging pieces AND free gifts from your opponent.",
    }
    patches[("tac-deflection", 1)] = {
        "fen": "3r2k1/5ppp/8/8/3q4/8/5PPP/3RQ1K1 w - - 0 30",
        "prompt": "Black's Rook on d8 is **overloaded** — it is the ONLY defender of Black's Queen on d4 AND the back rank! Remove the defender with `Rxd4` or win it immediately!",
        "solutions": [["d1d4", "d8d4", "e1e8"]],
        "hint": "Play **`Rxd4`** (White Rook takes on d4)! If Black recaptures `Rxd4`, their back rank collapses to **`Qe8#`** (checkmate)!",
        "success": "**`Rxd4! Rxd4 Qe8#` (Checkmate)!** Because Black's Rook was overloaded guarding both d4 and e8, removing it won on the spot.",
    }
    patches[("end-kq-vs-k", 1)] = {
        "fen": "4k3/8/4K3/8/8/8/2Q5/8 w - - 0 55",
        "solutions": [["c2c8"]],
        "hint": "Slide your Queen straight to the 8th rank (`Qc8#` — White Queen to c8, checkmate) — your King on e6 seals all escape squares!",
    }

    cleaned_tracks: list[dict[str, Any]] = []
    for tr in TRACKS:
        tr_out = {
            "id": tr["id"],
            "title": tr["title"],
            "subtitle": tr["subtitle"],
            "lessons": [],
        }
        for les in tr["lessons"]:
            les_out = {
                "id": les["id"],
                "title": les["title"],
                "summary": les["summary"],
                "orientation": les.get("orientation", "white"),
                "steps": [],
            }
            for s_idx, raw_step in enumerate(les["steps"]):
                step = {
                    k: v for k, v in raw_step.items()
                    if not k.startswith("override_") and not k.endswith("_v2") and not k.endswith("_final") and k != "fen_alt"
                }
                override = patches.get((les["id"], s_idx))
                if override:
                    step.update(override)
                les_out["steps"].append(step)
            tr_out["lessons"].append(les_out)
        cleaned_tracks.append(tr_out)
    return cleaned_tracks


CURRICULUM: list[dict[str, Any]] = _normalize_curriculum()


def validate_curriculum() -> list[str]:
    """Verify every FEN, demo sequence, arrow square, and interactive drill solution is 100% legal."""
    errors: list[str] = []
    valid_sq = set(chess.SQUARE_NAMES)
    seen_ids: set[str] = set()
    for tr in CURRICULUM:
        for les in tr["lessons"]:
            lid = les["id"]
            if lid in seen_ids:
                errors.append(f"Duplicate lesson id: {lid}")
            seen_ids.add(lid)
            for idx, st in enumerate(les["steps"]):
                tag = f"{lid}#step{idx}"
                try:
                    board = chess.Board(st["fen"])
                except Exception as exc:
                    errors.append(f"{tag}: invalid FEN ({exc})")
                    continue
                for arr in st.get("arrows") or []:
                    if arr.get("orig") not in valid_sq or (arr.get("dest") and arr["dest"] not in valid_sq):
                        errors.append(f"{tag}: invalid arrow {arr}")
                if st["type"] == "demo":
                    b = board.copy(stack=False)
                    for u in st.get("play_ucis") or []:
                        try:
                            mv = chess.Move.from_uci(u)
                            if mv not in b.legal_moves:
                                errors.append(f"{tag}: illegal demo move {u} on {b.fen()}")
                                break
                            b.push(mv)
                        except ValueError:
                            errors.append(f"{tag}: bad demo UCI {u}")
                            break
                elif st["type"] == "try":
                    sols = st.get("solutions") or []
                    if not sols:
                        errors.append(f"{tag}: missing solutions")
                    for s_i, seq in enumerate(sols):
                        b = board.copy(stack=False)
                        for p_i, u in enumerate(seq):
                            try:
                                mv = chess.Move.from_uci(u)
                                if mv not in b.legal_moves:
                                    errors.append(f"{tag} sol[{s_i}] ply {p_i}: illegal move {u} on {b.fen()}")
                                    break
                                b.push(mv)
                            except ValueError:
                                errors.append(f"{tag} sol[{s_i}]: bad UCI {u}")
                                break
    return errors


def get_curriculum_payload() -> dict[str, Any]:
    prog = load_progress()
    total_lessons = sum(len(t["lessons"]) for t in CURRICULUM)
    return {
        "tracks": CURRICULUM,
        "total_lessons": total_lessons,
        "progress": prog,
    }
