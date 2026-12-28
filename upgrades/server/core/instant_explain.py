"""Instant, engine-grounded puzzle explanations with background prefetch and disk caching.

Built on top of Stockfish (`lines.engine_line`), deterministic board analysis (`move_coach`),
and motif tags (`motifs`) so "From your games" and curated tactics puzzles have a clear,
zero-hallucination, <10ms explanation already in hand the moment the puzzle finishes:
  1. Why your choice was bad & cost X% win chance (including the opponent's refutation).
  2. What the best move was & why it is the best.
  3. Future moves around the best move (continuation + key replies).
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
from typing import Optional

import chess

from server import config
from server.core import lines
from server.core import motifs as motifs_mod
from server.core import move_coach
from server.core import puzzles as puzzles_mod

_log = logging.getLogger(__name__)

CACHE_VERSION = 3
_CACHE_MAX = 2000
_ALT_WIN_GAP = 5.0
_ONLY_MOVE_GAP = 15.0

_LOCK = threading.RLock()
_MEM_CACHE: dict[str, dict] = {}
_CACHE_LOADED = False
_IN_FLIGHT: set[str] = set()

# Friendly labels for Lichess tactical themes (camelCase -> plain chess English).
_TACTIC_LABELS = {
    "advancedPawn": "advanced pawn",
    "advantage": "decisive advantage",
    "anastasiaMate": "Anastasia's mate",
    "arabianMate": "Arabian mate",
    "attackingF2F7": "attacking f2/f7",
    "attraction": "attraction sacrifice",
    "backRankMate": "back-rank mate",
    "bodenMate": "Boden's mate",
    "capturingDefender": "removing the defender",
    "castling": "castling tactic",
    "clearance": "clearance sacrifice",
    "crushing": "crushing tactic",
    "defensiveMove": "defensive resource",
    "deflection": "deflection",
    "discoveredAttack": "discovered attack",
    "doubleBishopMate": "double-bishop mate",
    "doubleCheck": "double check",
    "dovetailMate": "dovetail mate",
    "enPassant": "en passant tactic",
    "endgame": "endgame technique",
    "equality": "saving resource",
    "exposedKing": "exposed king attack",
    "fork": "fork",
    "hangingPiece": "hanging piece",
    "hookMate": "hook mate",
    "interference": "interference",
    "intermezzo": "zwischenzug (in-between move)",
    "kingsideAttack": "kingside attack",
    "mate": "forced checkmate",
    "mateIn1": "mate in 1",
    "mateIn2": "mate in 2",
    "mateIn3": "mate in 3",
    "mateIn4": "mate in 4",
    "mateIn5": "mate in 5",
    "pin": "pin",
    "promotion": "pawn promotion",
    "queenEndgame": "queen endgame",
    "queensideAttack": "queenside attack",
    "quietMove": "quiet winning move",
    "rookEndgame": "rook endgame",
    "sacrifice": "tactical sacrifice",
    "skewer": "skewer",
    "smotheredMate": "smothered mate",
    "trappedPiece": "trapped piece",
    "underPromotion": "underpromotion",
    "xRayAttack": "X-ray attack",
    "zugzwang": "zugzwang",
}


def _cache_path() -> str:
    return os.path.join(config.DATA_DIR, "puzzles", "instant_explain_cache.json")


def _load_disk_cache() -> None:
    global _CACHE_LOADED
    with _LOCK:
        if _CACHE_LOADED:
            return
        _CACHE_LOADED = True
        path = _cache_path()
        if not os.path.exists(path):
            return
        try:
            with open(path, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            if isinstance(raw, dict) and raw.get("version") == CACHE_VERSION:
                entries = raw.get("entries")
                if isinstance(entries, dict):
                    _MEM_CACHE.update(entries)
        except Exception:  # noqa: BLE001 - corrupt cache is harmless; rebuild lazily
            _log.debug("Ignoring unreadable instant explanation cache", exc_info=True)


def _save_disk_cache() -> None:
    with _LOCK:
        if len(_MEM_CACHE) > _CACHE_MAX:
            for k in list(_MEM_CACHE)[: len(_MEM_CACHE) - _CACHE_MAX]:
                _MEM_CACHE.pop(k, None)
        payload = {"version": CACHE_VERSION, "entries": dict(_MEM_CACHE)}
    path = _cache_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, separators=(",", ":"))
        os.replace(tmp, path)
    except Exception:  # noqa: BLE001
        _log.debug("Could not persist instant explanation cache", exc_info=True)


def _cache_key(puzzle: dict) -> str:
    pid = puzzle.get("id") or puzzle.get("key") or puzzle.get("fen", "")
    src = puzzle.get("source") or "lichess"
    return f"v{CACHE_VERSION}:{src}:{config.DEFAULT_DEPTH}:{pid}"


def _human_theme(theme: str) -> str:
    if theme in _TACTIC_LABELS:
        return _TACTIC_LABELS[theme]
    # Split camelCase fallback
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", theme).replace("_", " ")
    return words.lower()


def _format_san_line(board: chess.Board, san_moves: list[str], max_plies: int = 8) -> str:
    """Format SAN moves with standard move numbers (`22...Nd4 23. Qxd4 exd4`)."""
    pos = board.copy(stack=False)
    parts: list[str] = []
    for idx, san in enumerate(san_moves[:max_plies]):
        try:
            mv = pos.parse_san(san)
        except (ValueError, TypeError):
            break
        num = pos.fullmove_number
        if pos.turn == chess.WHITE:
            parts.append(f"{num}. {san}")
        elif idx == 0:
            parts.append(f"{num}...{san}")
        else:
            parts.append(san)
        pos.push(mv)
    return " ".join(parts)


def _format_single_move(board: chess.Board, san: str) -> str:
    num = board.fullmove_number
    return f"{num}. {san}" if board.turn == chess.WHITE else f"{num}...{san}"


def _plain_move_text(board: chess.Board, mv: chess.Move) -> str:
    """Plain-English reading of a legal move (e.g. 'Black Rook to b6, check')."""
    side = "White" if board.turn == chess.WHITE else "Black"
    after = board.copy(stack=False)
    after.push(mv)
    suffix = ""
    if after.is_checkmate():
        suffix = ", checkmate"
    elif after.is_check():
        suffix = ", check"

    if board.is_kingside_castling(mv):
        return f"{side} castles kingside{suffix}"
    if board.is_queenside_castling(mv):
        return f"{side} castles queenside{suffix}"

    piece_type = board.piece_type_at(mv.from_square)
    piece_name = chess.piece_name(piece_type).capitalize() if piece_type else "Piece"
    dest = chess.square_name(mv.to_square)

    if mv.promotion:
        promo_name = chess.piece_name(mv.promotion).capitalize()
        action = f"takes on {dest} and promotes to {promo_name}" if board.is_capture(mv) else f"promotes to {promo_name} on {dest}"
        return f"{side} {piece_name} {action}{suffix}"
    if board.is_en_passant(mv):
        return f"{side} Pawn takes on {dest} en passant{suffix}"
    if board.is_capture(mv):
        return f"{side} {piece_name} takes on {dest}{suffix}"
    return f"{side} {piece_name} to {dest}{suffix}"


def _annotated_move(board: chess.Board, san: str, mv: chess.Move | None = None, *, numbered: bool = True) -> str:
    """Render move notation alongside a bracketed plain-English explanation."""
    label = _format_single_move(board, san) if numbered else san
    try:
        resolved = mv if mv is not None else board.parse_san(san)
        if resolved in board.legal_moves:
            return f"`{label}` ({_plain_move_text(board, resolved)})"
    except (ValueError, TypeError):
        pass
    return f"`{label}`"


def _parse_mate_for_white(
    eval_str: str | None, side_to_move_is_white: bool, pv_san: list[str] | None = None
) -> int | None:
    """Convert side-to-move eval string ('#3', '#-2', '#', '#-', '+1.40') to white-POV mate distance."""
    if not eval_str or not eval_str.startswith("#"):
        return None
    raw = eval_str[1:].strip()
    inferred = None
    if pv_san and pv_san[-1].endswith("#"):
        inferred = max(1, (len(pv_san) + 1) // 2)
    if raw == "":
        n = inferred or 1
    elif raw == "-":
        n = -(inferred or 1)
    else:
        try:
            n = int(raw)
        except ValueError:
            return None
    return n if side_to_move_is_white else -n


def _sentence_case(phrase: str) -> str:
    phrase = (phrase or "").strip()
    if not phrase:
        return ""
    return phrase[0].upper() + phrase[1:]


def _clean_coach_sentence(text: str) -> str:
    """Polish move_coach prose so it reads smoothly as a coach (no 'Stockfish' jargon)."""
    text = (text or "").strip()
    text = text.replace("Stockfish no longer finds that mate here.", "The forced mate is gone here.")
    return text


def _material_note(delta: int | None, already_mentions_material: bool, has_mate: bool = False) -> str:
    if delta is None or has_mate:
        return ""
    if -1 < delta < 1:
        if already_mentions_material:
            return ""
        return "Material stays level — the loss is positional (king safety, tempo, or piece activity)."
    if already_mentions_material:
        return ""
    n = abs(delta)
    if n == 1:
        worth = "about a pawn"
    elif n == 2:
        worth = "about 2 pawns"
    elif n <= 4:
        worth = "a minor piece / the exchange"
    elif n <= 6:
        worth = "a rook"
    else:
        worth = f"~{n} points of material"
    return f"Once the forcing sequence settles, this loses {worth}." if delta < 0 else ""


def _move_purpose(before: chess.Board, move: chess.Move, after: chess.Board) -> str:
    """Wrapper over move_coach._purpose that preserves captures on checking moves and fork escapes."""
    if after.is_check() and not after.is_checkmate() and before.is_capture(move) and not move.promotion:
        color = before.turn
        dst = move.to_square
        checkers = list(after.checkers())
        if len(checkers) < 2 and (not checkers or checkers[0] == dst):
            take = (
                f"captures the pawn on {chess.square_name(chess.square(chess.square_file(dst), chess.square_rank(move.from_square)))} en passant"
                if before.is_en_passant(move)
                else f"takes the {move_coach._piece(before, dst)}"
            )
            attacks = move_coach._targets(after, dst, color)
            valuable = [s for s in attacks if move_coach.VALUES[after.piece_type_at(s)] >= 3]
            if valuable:
                return f"{take} with check while attacking the {move_coach._piece(after, valuable[0])}"
            return f"{take} with check"
    return move_coach._purpose(before, move, after)


def _tablebase_note(tb: dict | None, prefix: str = "") -> str:
    if not tb:
        return ""
    cat = tb.get("category")
    dtm = tb.get("dtm")
    if cat == "win":
        phrase = f"a theoretical win (mate in {abs(dtm)})" if dtm else "a theoretical win"
    elif cat == "loss":
        phrase = f"a theoretical loss (mated in {abs(dtm)})" if dtm else "a theoretical loss"
    elif cat == "draw":
        phrase = "a theoretical draw with best play"
    elif cat == "cursed-win":
        phrase = "a draw under the 50-move rule"
    elif cat == "blessed-loss":
        phrase = "saved as a draw under the 50-move rule"
    else:
        return ""
    return f"{prefix}Endgame tablebase ({tb.get('men', '?')}-piece): {phrase}."


def _describe_future_moves(
    board_before: chess.Board,
    line_san: list[str],
    mover_color: chess.Color,
    max_followups: int = 4,
) -> list[str]:
    """Walk plies 1..N after the best move and narrate each key response in plain English."""
    pos = board_before.copy(stack=False)
    if not line_san:
        return []
    try:
        first_mv = pos.parse_san(line_san[0])
        pos.push(first_mv)
    except (ValueError, TypeError):
        return []

    bullets: list[str] = []
    for san in line_san[1 : 1 + max_followups]:
        try:
            mv = pos.parse_san(san)
        except (ValueError, TypeError):
            break
        after = pos.copy(stack=False)
        after.push(mv)
        who = "You follow with" if pos.turn == mover_color else "Opponent's best reply"
        annotated = _annotated_move(pos, san, mv, numbered=True)
        purpose = _move_purpose(pos, mv, after)
        bullets.append(f"- {who} **{annotated}** — {purpose}.")
        pos = after
        if after.is_game_over():
            break
    return bullets


def _compute_own_game_base(puzzle: dict) -> dict:
    """Compute the reusable Stockfish + move_coach breakdown for a 'From your games' puzzle."""
    fen = puzzle.get("fen", "")
    played_uci = puzzle.get("played_uci") or ""
    board = chess.Board(fen)
    mover = board.turn
    opp_name = "Black" if mover == chess.WHITE else "White"

    info = lines.engine_line(
        fen,
        move=played_uci or None,
        depth=config.DEFAULT_DEPTH,
        multipv=3,
        settle_material=True,
        probe_tablebase=False,  # keep instant path 100% offline & zero-network
    )

    best_line_san = list(info.get("line_san") or [])
    best_line_uci = list(info.get("line_uci") or [])
    best_san = info.get("best_san") or puzzle.get("best_san") or ""
    best_uci = best_line_uci[0] if best_line_uci else (puzzle.get("best_uci") or "")
    best_eval = info.get("eval", "0.00")
    best_win = round(float(info.get("win_percent", 50.0)), 1)

    mv_info = info.get("move") or {}
    played_san = mv_info.get("move_san") or puzzle.get("played_san") or played_uci
    win_before = round(float(mv_info.get("win_before", best_win)), 1)
    win_after = round(float(mv_info.get("win_after", max(0.0, best_win - float(puzzle.get("win_drop", 0.0))))), 1)
    win_drop = round(float(puzzle.get("win_drop") or mv_info.get("win_swing") or max(0.0, win_before - win_after)), 1)
    eval_after = mv_info.get("eval_after", "")
    ref_san = list(mv_info.get("refutation_line_san") or [])
    ref_uci = list(mv_info.get("refutation_line_uci") or [])
    mat_delta = mv_info.get("material_delta")
    classification = puzzle.get("classification") or mv_info.get("classification") or "mistake"

    # --- SECTION 1: Why your played move was bad & cost win% ---
    why_bad_parts: list[str] = []
    played_mv_obj = None
    if played_uci:
        try:
            cand = chess.Move.from_uci(played_uci)
            if cand in board.legal_moves:
                played_mv_obj = cand
        except ValueError:
            pass
    played_annotated = _annotated_move(board, played_san, played_mv_obj, numbered=True) if played_san else played_san
    drop_label = f"−{round(win_drop)}%" if win_drop >= 1 else f"−{win_drop}%"
    eval_shift = f", eval `{best_eval}` → `{eval_after}`" if eval_after else ""
    why_bad_header = (
        f"**Why your game move {played_annotated} cost {drop_label} win chance** "
        f"({round(win_before)}% → {round(win_after)}%{eval_shift}):"
    )

    coach_reason = ""
    mate_before_w = _parse_mate_for_white(best_eval, mover == chess.WHITE, best_line_san)
    mate_after_w = _parse_mate_for_white(eval_after, mover == chess.WHITE, ref_san)
    if played_uci:
        try:
            played_mv = chess.Move.from_uci(played_uci)
            if played_mv in board.legal_moves:
                after_played = board.copy(stack=False)
                after_played.push(played_mv)
                node_dict = {
                    "classification": classification if classification in {"inaccuracy", "mistake", "blunder"} else "mistake",
                    "mate_white": mate_before_w,
                    "line": best_line_san,
                    "best_san": best_san,
                }
                following_dict = {
                    "mate_white": mate_after_w,
                    "line": ref_san,
                }
                coach_reason = _clean_coach_sentence(
                    move_coach.explain(board, played_mv, after_played, node_dict, following_dict)
                )
        except Exception:  # noqa: BLE001
            _log.debug("move_coach.explain failed for played move", exc_info=True)

    if coach_reason:
        why_bad_parts.append(coach_reason)

    # Motif tags from stored game analysis (e.g., hanging pieces, allowed fork, missed capture)
    raw_motifs = [m for m in (puzzle.get("motifs") or []) if m != "time_trouble"]
    if raw_motifs:
        labels = ", ".join(motifs_mod.label(m) for m in raw_motifs[:2])
        why_bad_parts.append(f"Pattern: **{labels}**.")

    mentions_mat = any(
        tok in coach_reason.lower()
        for tok in ("material", "take the", "takes the", "picks up", "wins ", "mate", "stalemate")
    )
    mat_sentence = _material_note(
        mat_delta,
        mentions_mat,
        has_mate=(mate_before_w is not None or mate_after_w is not None),
    )
    if mat_sentence:
        why_bad_parts.append(mat_sentence)

    # Full opponent refutation line starting from the played move
    ref_display = ""
    ref_full_uci: list[str] = []
    ref_full_san: list[str] = []
    if played_uci and played_san:
        ref_full_uci = [played_uci] + ref_uci[:5]
        ref_full_san = [played_san] + ref_san[:5]
        ref_display = _format_san_line(board, ref_full_san, max_plies=6)
        if ref_san:
            why_bad_parts.append(f"How {opp_name} punishes it: `{ref_display}`.")

    # --- SECTION 2: What's the best move & why it's best ---
    best_mv_obj = None
    if best_uci:
        try:
            cand = chess.Move.from_uci(best_uci)
            if cand in board.legal_moves:
                best_mv_obj = cand
        except ValueError:
            pass
    best_annotated = _annotated_move(board, best_san, best_mv_obj, numbered=True) if best_san else best_san
    why_best_header = (
        f"**Best move: {best_annotated}** (eval `{best_eval}`, **{round(best_win)}%** win chance):"
    )
    why_best_parts: list[str] = []

    if best_uci:
        try:
            best_mv = chess.Move.from_uci(best_uci)
            if best_mv in board.legal_moves:
                after_best = board.copy(stack=False)
                after_best.push(best_mv)
                purpose = _move_purpose(board, best_mv, after_best)
                why_best_parts.append(f"`{best_san}` {purpose}.")

                # Check if best line wins concrete material beyond the immediate capture
                best_safe = move_coach._safe_line(board, best_line_san)
                mat_evt = move_coach._material_event(best_safe, mover) if len(best_safe) >= 2 else None
                if mat_evt:
                    idx, _cap, target, gain = mat_evt
                    if idx >= 1:
                        seq = _format_san_line(board, best_line_san, max_plies=idx + 1)
                        if target:
                            why_best_parts.append(f"It sets up `{seq}`, winning the {target}.")
                        else:
                            why_best_parts.append(f"It sets up `{seq}`, gaining {move_coach._pawns(gain)} of material.")
        except Exception:  # noqa: BLE001
            _log.debug("Could not inspect best move purpose", exc_info=True)

    # Criticality / equally strong alternatives from multipv=3
    multi = info.get("lines") or []
    if len(multi) >= 2:
        alts = []
        for ln in multi[1:]:
            s = (ln.get("line_san") or [None])[0]
            if s and (best_win - float(ln.get("win_percent", 0))) <= _ALT_WIN_GAP:
                alts.append(f"`{s}` ({round(ln['win_percent'])}%)")
        if alts:
            why_best_parts.append(f"Other solid options: {', '.join(alts)}.")
        else:
            second = multi[1]
            second_san = (second.get("line_san") or [None])[0]
            second_win = float(second.get("win_percent", 0))
            gap = best_win - second_win
            if second_san and gap >= _ONLY_MOVE_GAP:
                why_best_parts.append(
                    f"**Critical move:** the next-best choice `{second_san}` drops to {round(second_win)}% win chance."
                )
            elif second_san and gap >= _ALT_WIN_GAP:
                why_best_parts.append(
                    f"Clearly strongest — next-best `{second_san}` is noticeably weaker ({round(second_win)}%)."
                )

    # --- SECTION 3: Future moves around the best move ---
    future_line = _format_san_line(board, best_line_san, max_plies=8)
    future_bullets = _describe_future_moves(board, best_line_san, mover, max_followups=4)

    return {
        "source": "your_games",
        "fen": fen,
        "played_uci": played_uci,
        "played_san": played_san,
        "best_uci": best_uci,
        "best_san": best_san,
        "best_eval": best_eval,
        "best_win": best_win,
        "win_drop": win_drop,
        "why_bad_header": why_bad_header,
        "why_bad_body": " ".join(why_bad_parts) or f"This gives {opp_name} the initiative and drops your winning chances.",
        "why_best_header": why_best_header,
        "why_best_body": " ".join(why_best_parts) or f"`{best_san}` keeps the strongest control of the position.",
        "future_line": future_line,
        "future_bullets": future_bullets,
        "best_line_uci": best_line_uci[:8],
        "best_line_san": best_line_san[:8],
        "refutation_from_fen": fen,
        "refutation_line_uci": ref_full_uci,
        "refutation_line_san": ref_full_san,
    }


def _compute_tactic_base(puzzle: dict) -> dict:
    """Compute the reusable instant breakdown for a curated Lichess tactic puzzle."""
    solve_fen = puzzle.get("solve_fen") or puzzle.get("fen", "")
    # Reconstruct solve_fen if needed from fen + moves[0]
    moves_uci = list(puzzle.get("moves") or [])
    if not puzzle.get("solve_fen") and moves_uci:
        try:
            b0 = chess.Board(puzzle["fen"])
            b0.push_uci(moves_uci[0])
            solve_fen = b0.fen()
        except Exception:  # noqa: BLE001
            pass

    board = chess.Board(solve_fen)
    mover = board.turn
    sol_uci = moves_uci[1:] if len(moves_uci) >= 2 else moves_uci
    sol_san: list[str] = []
    pos = board.copy(stack=False)
    for u in sol_uci:
        try:
            mv = chess.Move.from_uci(u)
            sol_san.append(pos.san(mv))
            pos.push(mv)
        except Exception:  # noqa: BLE001
            break

    key_uci = sol_uci[0] if sol_uci else ""
    key_san = sol_san[0] if sol_san else ""

    # Best-effort Stockfish grounding on solve_fen (fast, cached)
    best_eval = ""
    best_win = None
    cap = max(8, len(sol_uci))
    best_line_uci = sol_uci[:cap]
    best_line_san = sol_san[:cap]
    try:
        info = lines.engine_line(solve_fen, depth=config.DEFAULT_DEPTH, multipv=1)
        if info and not info.get("error"):
            best_eval = info.get("eval", "")
            best_win = round(float(info.get("win_percent", 50.0)), 1)
            # Extend continuation beyond the puzzle's final move if engine has a deeper PV matching key_uci
            eng_uci = list(info.get("line_uci") or [])
            eng_san = list(info.get("line_san") or [])
            if len(eng_uci) > len(sol_uci) and eng_uci[: len(sol_uci)] == sol_uci:
                best_line_uci = eng_uci[:cap]
                best_line_san = eng_san[:cap]
    except Exception:  # noqa: BLE001
        pass

    themes_raw = [
        t for t in (puzzle.get("themes") or [])
        if t not in puzzles_mod.NON_MOTIF_THEMES
    ]
    if not themes_raw:
        themes_raw = list(puzzle.get("themes") or [])
    theme_names = [_human_theme(t) for t in themes_raw[:3]]

    key_mv_obj = None
    if key_uci:
        try:
            cand = chess.Move.from_uci(key_uci)
            if cand in board.legal_moves:
                key_mv_obj = cand
        except ValueError:
            pass
    key_annotated = _annotated_move(board, key_san, key_mv_obj, numbered=True) if key_san else key_san
    eval_tag = f" (eval `{best_eval}`)" if best_eval else ""
    why_best_header = f"**Best move: {key_annotated}**{eval_tag}:"

    why_parts: list[str] = []
    if theme_names:
        why_parts.append(f"Pattern: **{', '.join(theme_names)}**.")
    if key_uci:
        try:
            kmv = chess.Move.from_uci(key_uci)
            if kmv in board.legal_moves:
                after_k = board.copy(stack=False)
                after_k.push(kmv)
                why_parts.append(f"`{key_san}` {_move_purpose(board, kmv, after_k)}.")
        except Exception:  # noqa: BLE001
            pass

    future_line = _format_san_line(board, best_line_san, max_plies=cap)
    future_bullets = _describe_future_moves(board, best_line_san, mover, max_followups=4)

    return {
        "source": "lichess",
        "fen": solve_fen,
        "best_uci": key_uci,
        "best_san": key_san,
        "best_eval": best_eval,
        "best_win": best_win,
        "why_best_header": why_best_header,
        "why_best_body": " ".join(why_parts) or f"`{key_san}` starts the winning forcing sequence.",
        "future_line": future_line,
        "future_bullets": future_bullets,
        "best_line_uci": best_line_uci,
        "best_line_san": best_line_san,
    }


def _get_or_compute_base(puzzle: dict) -> tuple[dict, bool]:
    """Return `(base_data, was_cached)`."""
    _load_disk_cache()
    key = _cache_key(puzzle)
    with _LOCK:
        cached = _MEM_CACHE.get(key)
    if cached is not None:
        return cached, True

    if puzzle.get("source") == "your_games":
        base = _compute_own_game_base(puzzle)
    else:
        base = _compute_tactic_base(puzzle)

    with _LOCK:
        _MEM_CACHE[key] = base
    _save_disk_cache()
    return base, False


def prefetch(puzzle: dict | None) -> None:
    """Pre-compute the instant explanation in a background thread while the user studies the board."""
    if not puzzle or not config.find_stockfish():
        return
    _load_disk_cache()
    key = _cache_key(puzzle)
    with _LOCK:
        if key in _MEM_CACHE or key in _IN_FLIGHT:
            return
        _IN_FLIGHT.add(key)

    snapshot = dict(puzzle)

    def _worker() -> None:
        try:
            _get_or_compute_base(snapshot)
        except Exception:  # noqa: BLE001
            _log.debug("Background prefetch failed for %s", key, exc_info=True)
        finally:
            with _LOCK:
                _IN_FLIGHT.discard(key)

    threading.Thread(target=_worker, name=f"pz-prefetch-{key[:18]}", daemon=True).start()


def _describe_wrong_attempt(fen: str, uci: str) -> str:
    """Fast engine-grounded 1-liner explaining why a wrong move tried during solving fails."""
    try:
        board = chess.Board(fen)
        mv = chess.Move.from_uci(uci)
        if mv not in board.legal_moves:
            return ""
        san = board.san(mv)
        info = lines.engine_line(fen, move=uci, depth=config.DEFAULT_DEPTH)
        mi = info.get("move") or {}
        wb, wa = round(float(mi.get("win_before", 50))), round(float(mi.get("win_after", 50)))
        ref = list(mi.get("refutation_line_san") or [])
        after = board.copy(stack=False)
        after.push(mv)
        node_dict = {
            "classification": "blunder",
            "mate_white": _parse_mate_for_white(info.get("eval"), board.turn == chess.WHITE, info.get("line_san")),
            "line": info.get("line_san") or [],
            "best_san": info.get("best_san") or "",
        }
        following_dict = {
            "mate_white": _parse_mate_for_white(mi.get("eval_after"), board.turn == chess.WHITE, ref),
            "line": ref,
        }
        reason = _clean_coach_sentence(move_coach.explain(board, mv, after, node_dict, following_dict))
        ref_txt = f" Refutation: `{_format_san_line(after, ref, max_plies=4)}`." if ref else ""
        try_annotated = _annotated_move(board, san, mv, numbered=False)
        return f"**Why your try {try_annotated} fails** ({wb}% → {wa}%): {reason}{ref_txt}"
    except Exception:  # noqa: BLE001
        return ""


def build_explanation(
    puzzle: dict,
    outcome: str = "failed",
    your_move: Optional[str] = None,
    tried: Optional[list[dict]] = None,
) -> dict:
    """Return the complete instant explanation payload (<5ms when prefetched)."""
    base, was_cached = _get_or_compute_base(puzzle)
    sections: list[str] = []

    if base.get("source") == "your_games":
        # Acknowledge what they tried in this puzzle right at the top if they solved it
        solved_move_uci = None
        wrong_tries: list[dict] = []
        for t in tried or []:
            if t.get("correct"):
                solved_move_uci = t.get("uci")
            elif t.get("uci") and t.get("uci") != base.get("played_uci"):
                wrong_tries.append(t)

        if outcome != "failed" and solved_move_uci:
            try:
                b = chess.Board(base["fen"])
                solved_san = b.san(chess.Move.from_uci(solved_move_uci))
                if solved_move_uci == base.get("best_uci"):
                    sections.append(f"**Spot on!** You found the engine's #1 choice (`{solved_san}`).")
                else:
                    sections.append(
                        f"**Nice upgrade!** Your `{solved_san}` avoids the blunder "
                        f"(engine's #1 choice was `{base.get('best_san')}`)."
                    )
            except Exception:  # noqa: BLE001
                pass

        # 1. Why your original game move was bad & cost win%
        sections.append(f"{base['why_bad_header']} {base['why_bad_body']}")

        # If they also tried a different wrong move during the puzzle attempt, explain that too
        if wrong_tries:
            last_wrong = wrong_tries[-1]
            wt = _describe_wrong_attempt(last_wrong.get("fen_before") or base["fen"], last_wrong["uci"])
            if wt:
                sections.append(wt)

        # 2. Best move & why it's best
        sections.append(f"{base['why_best_header']} {base['why_best_body']}")

        # 3. Future moves around the best move
        if base.get("future_line"):
            future_block = f"**Future moves around `{base.get('best_san')}`:** `{base['future_line']}`"
            if base.get("future_bullets"):
                future_block += "\n" + "\n".join(base["future_bullets"])
            sections.append(future_block)

        return {
            "answer": "\n\n".join(sections),
            "mode": "instant",
            "cached": was_cached,
            "session_id": None,
            "played_san": base.get("played_san"),
            "best_san": base.get("best_san"),
            "best_line_uci": base.get("best_line_uci") or [],
            "best_line_san": base.get("best_line_san") or [],
            "refutation_from_fen": base.get("refutation_from_fen"),
            "refutation_line_uci": base.get("refutation_line_uci") or [],
            "refutation_line_san": base.get("refutation_line_san") or [],
        }

    # --- Curated Lichess tactic puzzle ---
    wrong_tries = [t for t in (tried or []) if not t.get("correct") and t.get("uci")]
    if wrong_tries:
        last_wrong = wrong_tries[-1]
        wt = _describe_wrong_attempt(last_wrong.get("fen_before") or base["fen"], last_wrong["uci"])
        if wt:
            sections.append(wt)
    elif outcome == "failed" and your_move:
        wt = _describe_wrong_attempt(base["fen"], your_move)
        if wt:
            sections.append(wt)

    sections.append(f"{base['why_best_header']} {base['why_best_body']}")

    if base.get("future_line"):
        future_block = f"**Winning sequence:** `{base['future_line']}`"
        if base.get("future_bullets"):
            future_block += "\n" + "\n".join(base["future_bullets"])
        sections.append(future_block)

    return {
        "answer": "\n\n".join(sections),
        "mode": "instant",
        "cached": was_cached,
        "session_id": None,
        "best_san": base.get("best_san"),
        "best_line_uci": base.get("best_line_uci") or [],
        "best_line_san": base.get("best_line_san") or [],
    }
