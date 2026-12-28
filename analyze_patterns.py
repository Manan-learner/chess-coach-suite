"""
Long-term Chess.com opening, habit, and tilt trend analyzer.

Reads any multi-game Chess.com PGN archive and reports:
- Year-by-year Rapid rating trajectory, castling %, development @ move 10, and 1-move piece drops/game
- Most played White & Black openings with win rates
- Habit win-rate splits (0 piece drops vs >=1 drop, castled vs uncastled, early Queen habits)
- Session pacing and tilt check (post-loss score, session games 1-5 vs 6-10)
- Stalemate leaks (stalemating opponents while up >= +5 material)
"""

from __future__ import annotations

import argparse
import io
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import chess
import chess.pgn

VALS = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}


def wld(sub: list[dict]) -> str:
    w = sum(1 for g in sub if g["outcome"] == "Win")
    l = sum(1 for g in sub if g["outcome"] == "Loss")
    d = sum(1 for g in sub if g["outcome"] == "Draw")
    n = len(sub)
    score = (w + 0.5 * d) / n * 100 if n else 0.0
    return f"{n:4d}g ({w:3d}W-{l:3d}L-{d:2d}D, {score:5.1f}%)"


def analyze_archive(pgn_path: Path, username: str) -> None:
    uname = username.strip().lower()
    t0 = time.time()
    raw_text = pgn_path.read_text(encoding="utf-8")
    raw_games = [b.strip() for b in re.split(r"\r?\n\r?\n(?=\[Event )", raw_text.strip()) if b.strip()]

    records: list[dict] = []
    for raw in raw_games:
        game = chess.pgn.read_game(io.StringIO(raw))
        if not game:
            continue
        h = dict(game.headers)
        w_name = h.get("White", "").lower()
        b_name = h.get("Black", "").lower()
        if uname not in (w_name, b_name):
            continue
        is_w = w_name == uname
        pcol = chess.WHITE if is_w else chess.BLACK
        res = h.get("Result", "")
        if res == "1/2-1/2":
            outcome = "Draw"
        elif (res == "1-0" and is_w) or (res == "0-1" and not is_w):
            outcome = "Win"
        elif (res == "0-1" and is_w) or (res == "1-0" and not is_w):
            outcome = "Loss"
        else:
            continue

        elo = int(h.get("WhiteElo" if is_w else "BlackElo", 0) or 0)
        date_s = h.get("UTCDate") or h.get("Date", "")
        time_s = (h.get("StartTime") or h.get("UTCTime") or h.get("EndTime", "00:00:00")).split()[0]
        try:
            ts = datetime.strptime(f"{date_s} {time_s}", "%Y.%m.%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            ts = 0.0

        board = game.board()
        mvs = list(game.mainline_moves())
        sans: list[str] = []
        early_q = False
        castled_move = None
        minor_dev_10 = None
        hang_drops = 0

        for i, mv in enumerate(mvs):
            fm = board.fullmove_number
            mover = board.turn
            san = board.san(mv)
            sans.append(san)
            p = board.piece_at(mv.from_square)
            my_cap = board.piece_at(mv.to_square)
            my_cap_v = VALS[my_cap.piece_type] if my_cap else 0

            if mover == pcol:
                if fm <= 3 and p and p.piece_type == chess.QUEEN:
                    early_q = True
                if board.is_castling(mv) and castled_move is None:
                    castled_move = fm

            board.push(mv)

            if fm == 10 and mover == chess.BLACK:
                starts = [chess.B1, chess.C1, chess.F1, chess.G1] if is_w else [chess.B8, chess.C8, chess.F8, chess.G8]
                undev = sum(
                    1
                    for sq in starts
                    if (pc := board.piece_at(sq)) and pc.color == pcol and pc.piece_type in (chess.KNIGHT, chess.BISHOP)
                )
                minor_dev_10 = 4 - undev

            if mover == pcol and i + 1 < len(mvs):
                nxt = mvs[i + 1]
                ocap = board.piece_at(nxt.to_square)
                if ocap and ocap.color == pcol and ocap.piece_type in (2, 3, 4, 5):
                    oatt = board.piece_at(nxt.from_square)
                    recap = i + 2 < len(mvs) and mvs[i + 2].to_square == nxt.to_square
                    net = VALS[ocap.piece_type] - my_cap_v - (VALS[oatt.piece_type] if (recap and oatt) else 0)
                    if net >= 2:
                        hang_drops += 1

        term = h.get("Termination", "").lower()
        mat_diff = 0
        if "stalemate" in term:
            mvals = {1: 1, 2: 3, 3: 3, 4: 5, 5: 9, 6: 0}
            wm = sum(mvals[p.piece_type] for p in board.piece_map().values() if p.color == chess.WHITE)
            bm = sum(mvals[p.piece_type] for p in board.piece_map().values() if p.color == chess.BLACK)
            mat_diff = (wm - bm) if is_w else (bm - wm)

        m1 = sans[0] if len(sans) >= 1 else None
        m2 = sans[2] if (is_w and len(sans) >= 3) else (sans[3] if (not is_w and len(sans) >= 4) else None)
        records.append(
            {
                "ts": ts,
                "date": date_s,
                "year": date_s[:4],
                "color": "White" if is_w else "Black",
                "outcome": outcome,
                "elo": elo,
                "tc": h.get("TimeControl", ""),
                "term": term,
                "m1": m1,
                "m2": m2,
                "first4": " ".join(sans[:4]),
                "moves": board.fullmove_number,
                "early_q": early_q,
                "castled": castled_move is not None,
                "minor_dev_10": minor_dev_10,
                "hang_drops": hang_drops,
                "mat_diff": mat_diff,
            }
        )

    records.sort(key=lambda x: x["ts"])
    print(f"Analyzed {len(records)} games for '{username}' in {time.time() - t0:.2f}s")
    if not records:
        return

    print("\n=== OVERALL & COLOR SPLIT ===")
    print("  All  :", wld(records))
    print("  White:", wld([g for g in records if g["color"] == "White"]))
    print("  Black:", wld([g for g in records if g["color"] == "Black"]))

    print("\n=== YEAR-BY-YEAR PROGRESSION ===")
    for yr in sorted(set(g["year"] for g in records)):
        sub = [g for g in records if g["year"] == yr]
        rapid = [g for g in sub if g["tc"] == "600" and g["elo"] > 0]
        elos = [g["elo"] for g in (rapid or sub) if g["elo"] > 0]
        eq = sum(1 for g in sub if g["early_q"]) / len(sub) * 100
        d10 = [g["minor_dev_10"] for g in sub if g["minor_dev_10"] is not None]
        avg_d10 = sum(d10) / len(d10) if d10 else 0.0
        g15 = [g for g in sub if g["moves"] >= 15]
        cas = sum(1 for g in g15 if g["castled"]) / len(g15) * 100 if g15 else 0.0
        hd = sum(g["hang_drops"] for g in sub) / len(sub)
        elo_txt = f"{max(elos):4d} (end {elos[-1]:4d})" if elos else "n/a"
        print(
            f"  {yr}: {wld(sub)} | Peak Elo {elo_txt} | EarlyQ={eq:4.1f}% | Dev@10={avg_d10:.2f}/4 | Castled={cas:4.1f}% | Drops/g={hd:.2f}"
        )

    print("\n=== TOP WHITE MOVE-2 HABITS ===")
    w_by_m2 = defaultdict(list)
    for g in records:
        if g["color"] == "White" and g["m1"] and g["m2"]:
            w_by_m2[f"1.{g['m1']} 2.{g['m2']}"].append(g)
    for k, sub in sorted(w_by_m2.items(), key=lambda x: -len(x[1]))[:8]:
        print(f"  {k:18s}: {wld(sub)}")

    print("\n=== TOP BLACK OPENING LINES (First 2 Full Moves) ===")
    b_by_f4 = defaultdict(list)
    for g in records:
        if g["color"] == "Black" and g["first4"]:
            b_by_f4[g["first4"]].append(g)
    for k, sub in sorted(b_by_f4.items(), key=lambda x: -len(x[1]))[:8]:
        print(f"  {k:22s}: {wld(sub)}")

    print("\n=== HABIT WIN-RATE IMPACT ===")
    g15 = [g for g in records if g["moves"] >= 15]
    for label, sub in [
        ("0 net 1-move piece drops", [g for g in records if g["hang_drops"] == 0]),
        (">=1 net 1-move piece drop", [g for g in records if g["hang_drops"] >= 1]),
        ("Castled (15+ move games)", [g for g in g15 if g["castled"]]),
        ("Never castled (15+ move games)", [g for g in g15 if not g["castled"]]),
        ("Early Queen move 2-3", [g for g in records if g["early_q"]]),
        ("No early Queen move 2-3", [g for g in records if not g["early_q"]]),
    ]:
        if sub:
            print(f"  {label:34s}: {wld(sub)}")

    print("\n=== SESSION FATIGUE & TILT ===")
    after_w, after_l = [], []
    sess_buckets = defaultdict(list)
    prev_ts = None
    prev_out = None
    s_idx = 0
    for g in records:
        if g["ts"] <= 0:
            continue
        if prev_ts is not None and (g["ts"] - prev_ts) <= 3600:
            s_idx += 1
            if prev_out == "Win":
                after_w.append(g)
            elif prev_out == "Loss":
                after_l.append(g)
        else:
            s_idx = 1
        bkt = "Games 1-5" if s_idx <= 5 else ("Games 6-10" if s_idx <= 10 else "Games 11+")
        sess_buckets[bkt].append(g)
        prev_ts = g["ts"]
        prev_out = g["outcome"]
    print(f"  After a Win (same session)  : {wld(after_w)}")
    print(f"  After a Loss (same session) : {wld(after_l)}")
    for bkt in ("Games 1-5", "Games 6-10", "Games 11+"):
        if sess_buckets[bkt]:
            print(f"  Session {bkt:12s}        : {wld(sess_buckets[bkt])}")

    stales = [g for g in records if "stalemate" in g["term"]]
    thrown_stales = sum(1 for g in stales if g["mat_diff"] >= 5)
    print(f"\nStalemates: {len(stales)} total ({thrown_stales} thrown while up >= +5 material)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze long-term Chess.com opening & habit trends from a PGN archive")
    parser.add_argument("--pgn", type=Path, required=True, help="Path to multi-game PGN file")
    parser.add_argument("--username", required=True, help="Your Chess.com username")
    args = parser.parse_args()
    analyze_archive(args.pgn, args.username)


if __name__ == "__main__":
    main()
