"""
Daily Chess.com PGN sync + automatic Stockfish blunder reporter.

- Queries Chess.com's official Published Data API for newly played games.
- Deduplicates by game Link URL (persisted in state.json).
- Appends new games to the master PGN archive and saves dated new-game batches.
- Whenever new games are found (or via --analyze-last N), runs Stockfish
  and writes a concise Markdown blunder & habit report to reports/latest_report.md.
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import math
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_SYNC_DIR = Path.home() / "Documents" / "ChessCoachSuite"
USER_AGENT = "ChessCoachSuiteDailySync/1.0"

LINK_RE = re.compile(r'^\[Link\s+"([^"]+)"\]', re.M)
HEADER_RE = re.compile(r'^\[(\w+)\s+"([^"]*)"\]', re.M)


def load_config(sync_dir: Path) -> dict:
    cfg_path = sync_dir / "config.json"
    if cfg_path.exists():
        return json.loads(cfg_path.read_text(encoding="utf-8"))
    return {}


def resolve_username(cli_username: str | None, sync_dir: Path) -> str:
    cfg = load_config(sync_dir)
    user = (cli_username or os.environ.get("CHESS_USERNAME") or cfg.get("username") or "").strip()
    if not user:
        raise SystemExit(
            "Chess.com username is required. Pass --username <handle>, set CHESS_USERNAME, "
            "or run setup.ps1 to create config.json."
        )
    return user.lower()


def setup_logging(sync_dir: Path) -> logging.Logger:
    sync_dir.mkdir(parents=True, exist_ok=True)
    (sync_dir / "new_games").mkdir(parents=True, exist_ok=True)
    (sync_dir / "reports").mkdir(parents=True, exist_ok=True)
    log_file = sync_dir / "sync.log"
    logger = logging.getLogger("chess_sync")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setFormatter(fmt)
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(fmt)
        logger.addHandler(fh)
        logger.addHandler(sh)
    return logger


def find_stockfish() -> str | None:
    env_path = os.environ.get("STOCKFISH_PATH")
    if env_path and Path(env_path).is_file():
        return env_path
    on_path = shutil.which("stockfish")
    if on_path:
        return on_path
    winget_root = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    if winget_root.exists():
        for exe in winget_root.rglob("*stockfish*.exe"):
            if exe.is_file():
                return str(exe)
    for candidate in ("/opt/homebrew/bin/stockfish", "/usr/local/bin/stockfish", "/usr/bin/stockfish"):
        if Path(candidate).is_file():
            return candidate
    return None


def fetch_text(url: str, retries: int = 3) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                return resp.read().decode("utf-8")
        except (urllib.error.URLError, TimeoutError) as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(1.5 * attempt)
    raise RuntimeError(f"Failed to fetch {url}: {last_err}")


def split_pgn_games(text: str) -> list[str]:
    text = text.strip()
    if not text:
        return []
    return [b.strip() for b in re.split(r"\r?\n\r?\n(?=\[Event )", text) if b.strip()]


def game_key(pgn_block: str) -> str:
    m = LINK_RE.search(pgn_block)
    if m:
        return m.group(1).strip()
    h = dict(HEADER_RE.findall(pgn_block))
    return f"{h.get('UTCDate', h.get('Date', ''))}|{h.get('EndTime', '')}|{h.get('White', '')}|{h.get('Black', '')}"


def load_state(state_file: Path, master_pgn: Path, username: str, logger: logging.Logger) -> dict:
    if state_file.exists():
        return json.loads(state_file.read_text(encoding="utf-8"))

    seen_keys: set[str] = set()
    if master_pgn.exists():
        for block in split_pgn_games(master_pgn.read_text(encoding="utf-8")):
            seen_keys.add(game_key(block))
        logger.info("Seeded state with %d existing games from %s", len(seen_keys), master_pgn)

    return {
        "username": username,
        "seen_links": sorted(seen_keys),
        "checked_archives": [],
        "last_run_utc": None,
        "total_games": len(seen_keys),
    }


def save_state(state_file: Path, state: dict) -> None:
    tmp = state_file.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(state_file)


# ---------- Stockfish Blunder Analysis ----------

def _cp_to_win(cp: int) -> float:
    c = max(-2000, min(2000, cp))
    return 50.0 + 50.0 * (2.0 / (1.0 + math.exp(-0.00368208 * c)) - 1.0)


def _move_acc(wb: float, wa: float) -> float:
    diff = max(0.0, wb - wa)
    return max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * diff) - 3.1669))


def _score_pov(score, color) -> tuple[int, int | None]:
    pov = score.pov(color)
    if pov.is_mate():
        m = pov.mate()
        cp = 10000 if m > 0 else -10000
        return cp, m
    return pov.score(mate_score=10000), None


def _analyze_one(args: tuple[int, str, str, str, int, float]) -> dict:
    import chess
    import chess.engine
    import chess.pgn

    idx, pgn_str, username, sf_path, depth, movetime = args
    game = chess.pgn.read_game(io.StringIO(pgn_str))
    h = dict(game.headers)
    is_w = h.get("White", "").lower() == username
    pcol = chess.WHITE if is_w else chess.BLACK
    color_str = "White" if is_w else "Black"
    opp = h.get("Black" if is_w else "White", "?")
    res = h.get("Result", "")
    outcome = (
        "Draw"
        if res == "1/2-1/2"
        else ("Win" if (res == "1-0" and is_w) or (res == "0-1" and not is_w) else "Loss")
    )
    elo = int(h.get("WhiteElo" if is_w else "BlackElo", 0) or 0)
    opp_elo = int(h.get("BlackElo" if is_w else "WhiteElo", 0) or 0)
    link = h.get("Link", "")

    engine = chess.engine.SimpleEngine.popen_uci(sf_path)
    engine.configure({"Threads": 1, "Hash": 32})
    limit = chess.engine.Limit(depth=depth, time=movetime)

    board = game.board()
    mvs = list(game.mainline_moves())
    info0 = engine.analyse(board, limit)
    cp_prev, m_prev = _score_pov(info0["score"], pcol)
    pv_prev = info0.get("pv", [])

    vals = {1: 1, 2: 3, 3: 3, 4: 5, 5: 9, 6: 100}
    player_moves = []
    early_q = False
    castled_move = None
    piece_drops = 0
    max_cp = cp_prev
    eval_m10 = None
    m2_san = None

    for i, mv in enumerate(mvs):
        fm = board.fullmove_number
        mover = board.turn
        san = board.san(mv)
        piece = board.piece_at(mv.from_square)
        my_cap = board.piece_at(mv.to_square)
        my_cap_val = vals[my_cap.piece_type] if my_cap else 0
        is_castle = board.is_castling(mv)

        board_before = board.copy()
        board.push(mv)

        if board.is_checkmate():
            cp_after = 10000 if mover == pcol else -10000
            m_after = 0
            pv_after = []
        else:
            info = engine.analyse(board, limit)
            cp_after, m_after = _score_pov(info["score"], pcol)
            pv_after = info.get("pv", [])

        if cp_after > max_cp:
            max_cp = cp_after
        if fm == 10 and mover == chess.BLACK:
            eval_m10 = cp_after

        if mover == pcol:
            if fm == 2:
                m2_san = san
            if fm <= 3 and piece and piece.piece_type == chess.QUEEN:
                early_q = True
            if is_castle and castled_move is None:
                castled_move = fm

            if i + 1 < len(mvs):
                nxt = mvs[i + 1]
                ocap = board.piece_at(nxt.to_square)
                if ocap and ocap.color == pcol and ocap.piece_type in (2, 3, 4, 5):
                    oatt = board.piece_at(nxt.from_square)
                    recap = i + 2 < len(mvs) and mvs[i + 2].to_square == nxt.to_square
                    net = vals[ocap.piece_type] - my_cap_val - (vals[oatt.piece_type] if (recap and oatt) else 0)
                    if net >= 2:
                        piece_drops += 1

            if san.endswith("#"):
                cpl, wdrop, acc, sev = 0, 0.0, 100.0, "ok"
            else:
                wb = _cp_to_win(cp_prev)
                wa = _cp_to_win(cp_after)
                wdrop = max(0.0, wb - wa)
                cpl = max(0, max(-1000, min(1000, cp_prev)) - max(-1000, min(1000, cp_after)))
                acc = _move_acc(wb, wa)
                if (
                    (m_after is not None and m_after < 0 and (m_prev is None or m_prev > 0))
                    or (m_prev is not None and m_prev > 0 and (m_after is None or m_after < 0))
                    or wdrop >= 20.0
                ):
                    sev = "blunder"
                elif wdrop >= 10.0:
                    sev = "mistake"
                elif wdrop >= 5.0:
                    sev = "inaccuracy"
                else:
                    sev = "ok"

            best_san = (
                board_before.san(pv_prev[0])
                if (pv_prev and pv_prev[0] in board_before.legal_moves)
                else "-"
            )
            reply_san = (
                board.san(pv_after[0])
                if (pv_after and pv_after[0] in board.legal_moves)
                else "-"
            )
            player_moves.append(
                {
                    "fm": fm,
                    "san": san,
                    "best": best_san,
                    "reply": reply_san,
                    "cp_b": cp_prev,
                    "cp_a": cp_after,
                    "m_b": m_prev,
                    "m_a": m_after,
                    "cpl": cpl,
                    "wdrop": round(wdrop, 1),
                    "acc": round(acc, 1),
                    "sev": sev,
                }
            )

        cp_prev, m_prev, pv_prev = cp_after, m_after, pv_after

    engine.quit()

    blunders = [m for m in player_moves if m["sev"] == "blunder"]
    mistakes = [m for m in player_moves if m["sev"] == "mistake"]
    acc_avg = sum(m["acc"] for m in player_moves) / len(player_moves) if player_moves else 0.0
    acpl = sum(m["cpl"] for m in player_moves) / len(player_moves) if player_moves else 0.0
    top_blunders = sorted(blunders, key=lambda m: -m["wdrop"])[:3]

    return {
        "idx": idx,
        "date": h.get("UTCDate", h.get("Date", "")),
        "color": color_str,
        "opp": opp,
        "elo": elo,
        "opp_elo": opp_elo,
        "outcome": outcome,
        "term": h.get("Termination", ""),
        "link": link,
        "moves": board.fullmove_number,
        "m2": m2_san,
        "early_q": early_q,
        "castled_move": castled_move,
        "piece_drops": piece_drops,
        "eval_m10": eval_m10,
        "thrown_win": (max_cp >= 300 and outcome != "Win"),
        "acc": round(acc_avg, 1),
        "acpl": round(acpl, 1),
        "blunders": len(blunders),
        "mistakes": len(mistakes),
        "top_blunders": top_blunders,
    }


def _fmt_eval(cp: int, mate: int | None) -> str:
    if mate is not None and mate != 0:
        return f"M{mate:+d}"
    return f"{cp / 100:+.1f}"


def generate_blunder_report(
    pgn_blocks: list[str],
    username: str,
    reports_dir: Path,
    logger: logging.Logger,
    depth: int = 13,
    movetime: float = 0.06,
    label: str = "Daily New Games",
) -> Path | None:
    sf = find_stockfish()
    if not sf:
        logger.warning("Stockfish binary not found; skipping blunder analysis.")
        return None
    try:
        import chess  # noqa: F401
    except ImportError:
        logger.warning("python-chess not installed in this Python environment; skipping blunder analysis.")
        return None

    logger.info("Running Stockfish blunder analysis on %d game(s) (depth=%d)...", len(pgn_blocks), depth)
    t0 = time.time()
    workers = min(4, len(pgn_blocks), os.cpu_count() or 2)
    tasks = [(i + 1, blk, username, sf, depth, movetime) for i, blk in enumerate(pgn_blocks)]
    if workers > 1:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            results = list(ex.map(_analyze_one, tasks))
    else:
        results = [_analyze_one(t) for t in tasks]

    elapsed = time.time() - t0
    w = sum(1 for r in results if r["outcome"] == "Win")
    l = sum(1 for r in results if r["outcome"] == "Loss")
    d = sum(1 for r in results if r["outcome"] == "Draw")
    avg_acc = sum(r["acc"] for r in results) / len(results)
    avg_acpl = sum(r["acpl"] for r in results) / len(results)
    tot_bl = sum(r["blunders"] for r in results)
    tot_mi = sum(r["mistakes"] for r in results)
    tot_drops = sum(r["piece_drops"] for r in results)
    early_q_cnt = sum(1 for r in results if r["early_q"])
    castled_cnt = sum(1 for r in results if r["castled_move"] is not None)
    thrown_cnt = sum(1 for r in results if r["thrown_win"])

    now_local = datetime.now()
    lines = [
        f"# Chess.com Stockfish Blunder Report — {now_local.strftime('%Y-%m-%d %H:%M')}",
        f"**Batch:** {label} · **Player:** `{username}` · **Engine:** Stockfish (depth {depth}, {elapsed:.1f}s)",
        "",
        "## Summary",
        f"- **Record:** **{w}W – {l}L – {d}D** ({len(results)} games)",
        f"- **Accuracy / ACPL:** **{avg_acc:.1f}%** / **{avg_acpl:.1f}**",
        f"- **Blunders / Mistakes:** **{tot_bl}** ({tot_bl/len(results):.1f}/game) / **{tot_mi}**",
        f"- **Habit Check:** Early Queen (M2–3): **{early_q_cnt}/{len(results)}** · Castled: **{castled_cnt}/{len(results)}** · 1-Move Piece Drops: **{tot_drops}** · Thrown Wins (`≥ +3.0`): **{thrown_cnt}**",
        "",
        "## Game-by-Game Scorecard",
        "| # | Date | Color | Opponent | Result | Acc | Bl / Mi | M2 | Castled | Drops | Eval@10 |",
        "| :---: | :---: | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in results:
        e10 = f"{r['eval_m10']/100:+.1f}" if r["eval_m10"] is not None else "—"
        cas = f"M{r['castled_move']}" if r["castled_move"] else "No"
        tw = " *(thrown)*" if r["thrown_win"] else ""
        lines.append(
            f"| {r['idx']} | {r['date']} | {r['color']} | {r['opp']} ({r['opp_elo']}) | {r['outcome']}{tw} | {r['acc']}% | {r['blunders']} / {r['mistakes']} | `{r['m2'] or '-'}` | {cas} | {r['piece_drops']} | {e10} |"
        )

    lines.append("")
    lines.append("## Key Blunders to Review")
    any_bl = False
    for r in results:
        if not r["top_blunders"]:
            continue
        any_bl = True
        link_md = f" ([game]({r['link']}))" if r["link"] else ""
        lines.append(f"### Game #{r['idx']}: {r['color']} vs {r['opp']} — {r['outcome']}{link_md}")
        for b in r["top_blunders"]:
            eb = _fmt_eval(b["cp_b"], b["m_b"])
            ea = _fmt_eval(b["cp_a"], b["m_a"])
            lines.append(
                f"- **Move {b['fm']}: `{b['san']}`??** *(best: `{b['best']}`, refutation: `{b['reply']}`)* · `{eb} → {ea}` (−{b['wdrop']:.0f}% win)"
            )
    if not any_bl:
        lines.append("- No major blunders detected in this batch.")

    md = "\n".join(lines) + "\n"
    report_path = reports_dir / f"report_{now_local.strftime('%Y-%m-%d_%H%M%S')}.md"
    latest_path = reports_dir / "latest_report.md"
    report_path.write_text(md, encoding="utf-8")
    latest_path.write_text(md, encoding="utf-8")
    logger.info("Saved Stockfish blunder report to %s (and %s)", report_path, latest_path)
    return report_path


def run_sync(
    username: str,
    sync_dir: Path,
    master_pgn: Path,
    full_scan: bool = False,
    analyze: bool = True,
    analyze_last: int = 0,
    depth: int = 13,
) -> int:
    logger = setup_logging(sync_dir)
    state_file = sync_dir / "state.json"
    new_games_dir = sync_dir / "new_games"
    reports_dir = sync_dir / "reports"

    if analyze_last > 0:
        if not master_pgn.exists():
            logger.error("Master PGN not found at %s", master_pgn)
            return 0
        blocks = split_pgn_games(master_pgn.read_text(encoding="utf-8"))

        def _sort_key(blk: str) -> tuple[str, str]:
            h = dict(HEADER_RE.findall(blk))
            return (h.get("UTCDate", h.get("Date", "")), h.get("EndTime", "").zfill(8))

        blocks.sort(key=_sort_key)
        sample = blocks[-analyze_last:]
        generate_blunder_report(
            sample, username, reports_dir, logger, depth=depth, label=f"Latest {len(sample)} Games"
        )
        return len(sample)

    state = load_state(state_file, master_pgn, username, logger)
    seen = set(state.get("seen_links", []))
    checked_archives = set(state.get("checked_archives", []))

    archives_url = f"https://api.chess.com/pub/player/{username}/games/archives"
    archives = json.loads(fetch_text(archives_url)).get("archives", [])
    if not archives:
        logger.info("No public archives found for %s.", username)
        return 0

    targets = (
        archives
        if full_scan
        else [a for a in archives if (a not in checked_archives) or (a in archives[-2:])]
    )

    new_blocks: list[str] = []
    for arch_url in targets:
        pgn_text = fetch_text(arch_url + "/pgn")
        for block in split_pgn_games(pgn_text):
            key = game_key(block)
            if key not in seen:
                seen.add(key)
                new_blocks.append(block)
        if arch_url != archives[-1]:
            checked_archives.add(arch_url)
        time.sleep(0.08)

    now_utc = datetime.now(timezone.utc)
    if new_blocks:
        master_pgn.parent.mkdir(parents=True, exist_ok=True)
        existing_text = master_pgn.read_text(encoding="utf-8").strip() if master_pgn.exists() else ""
        addition = "\n\n".join(new_blocks)
        combined = f"{existing_text}\n\n{addition}\n" if existing_text else f"{addition}\n"
        master_pgn.write_text(combined, encoding="utf-8")

        batch_path = new_games_dir / f"new_games_{now_utc.strftime('%Y-%m-%d_%H%M%S')}.pgn"
        batch_path.write_text(addition + "\n", encoding="utf-8")
        logger.info("Found %d new game(s) -> appended to %s and saved %s", len(new_blocks), master_pgn, batch_path)

        if analyze:
            generate_blunder_report(
                new_blocks, username, reports_dir, logger, depth=depth, label=f"{len(new_blocks)} New Game(s)"
            )
    else:
        logger.info("No new games found for %s (total tracked: %d).", username, len(seen))

    state["username"] = username
    state["seen_links"] = sorted(seen)
    state["checked_archives"] = sorted(checked_archives)
    state["last_run_utc"] = now_utc.isoformat()
    state["total_games"] = len(seen)
    save_state(state_file, state)
    return len(new_blocks)


def main() -> None:
    parser = argparse.ArgumentParser(description="Daily Chess.com PGN sync + Stockfish blunder report")
    parser.add_argument("--username", help="Chess.com username (or set CHESS_USERNAME / config.json)")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_SYNC_DIR, help="Directory for logs, state, and reports")
    parser.add_argument("--master-pgn", type=Path, help="Path to master PGN archive (default: <data-dir>/<username>_all_games.pgn)")
    parser.add_argument("--full", action="store_true", help="Re-scan all monthly archives")
    parser.add_argument("--no-analyze", action="store_true", help="Skip Stockfish analysis on new games")
    parser.add_argument("--analyze-last", type=int, default=0, help="Run Stockfish report on the latest N games now")
    parser.add_argument("--depth", type=int, default=13, help="Stockfish search depth (default: 13)")
    args = parser.parse_args()

    username = resolve_username(args.username, args.data_dir)
    master_pgn = args.master_pgn or (args.data_dir / f"{username}_all_games.pgn")
    try:
        run_sync(
            username=username,
            sync_dir=args.data_dir,
            master_pgn=master_pgn,
            full_scan=args.full,
            analyze=not args.no_analyze,
            analyze_last=args.analyze_last,
            depth=args.depth,
        )
    except Exception as exc:
        logger = setup_logging(args.data_dir)
        logger.exception("Sync failed: %s", exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
