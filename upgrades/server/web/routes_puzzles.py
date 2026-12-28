"""Puzzle-trainer API routes (all under /api/puzzle).

Sync handlers, like the board routes: selection/validation is pure-Python (engine-free) and the
optional coach runs in the threadpool. Everything is wrapped so a puzzle bug can
never break the analysis board — a failure returns `{error}` rather than raising. The request
middleware already calls `lifecycle.touch()`, so handlers don't.
"""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from server import config
from server import ai_coach
from server.core import ai
from server.core import instant_explain
from server.core import puzzle_flow
from server.core import puzzle_mistakes
from server.core import puzzle_rating
from server.core import puzzle_session
from server.core import puzzle_storm
from server.core import puzzles as puzzles_mod

router = APIRouter()


def _disabled() -> JSONResponse:
    return JSONResponse({"error": "Puzzle mode is disabled."}, status_code=404)


@router.get("/puzzle/config")
def puzzle_config() -> dict:
    """Gate the frontend: whether puzzles exist + the user's rating/streak + engine/LLM presence."""
    if not config.PUZZLES_ENABLED:
        return {"enabled": False}
    state = puzzle_rating.load_state()
    return {
        "enabled": bool(puzzles_mod._baseline()),
        "your_rating": int(round(state["rating"])),
        "rd": int(round(state["rd"])),
        "streak": state.get("streak", 0),
        "best_streak": state.get("best_streak", 0),
        "daily_streak": state.get("daily_streak", 0),
        "best_daily_streak": state.get("best_daily_streak", 0),
        "storm_high": state.get("storm_high", 0),
        "storm_best_combo": state.get("storm_best_combo", 0),
        "storm_duration": config.PUZZLE_STORM_DURATION,
        "themes_available": puzzles_mod.available_themes(),
        "has_engine": bool(config.find_stockfish()),
        "has_llm": ai.available(),
        "non_motif_themes": sorted(puzzles_mod.NON_MOTIF_THEMES),
    }


def _mistake_puzzle_response(puzzle: dict, state: dict) -> JSONResponse:
    """The board's view of a 'from your games' mistake puzzle (P3.5)."""
    # Play in the opponent's preceding move (when we could reconstruct it) so the solver sees the
    # move that created the position, exactly like a curated puzzle's setup move. `solve_fen` stays
    # the mistake position (the engine validates from `puzzle["fen"]`, which is unchanged).
    setup_uci = puzzle.get("setup_uci")
    prev_fen = puzzle.get("prev_fen")
    start_fen = prev_fen if (setup_uci and prev_fen) else puzzle["fen"]
    return JSONResponse({
        "id": puzzle["id"],
        "source": "your_games",
        "fen": start_fen,
        "solve_fen": puzzle["fen"],  # the mistake position the solver actually answers from
        "setup_move": setup_uci if (setup_uci and prev_fen) else None,
        "setup_san": puzzle.get("setup_san") if (setup_uci and prev_fen) else None,
        "side_to_move": puzzle.get("side_to_move", "white"),
        "themes": puzzle.get("motifs", []),
        "your_rating": int(round(state["rating"])),
        "game_url": puzzle.get("game_url"),
        # The move the player actually made in that game — shown as a grey "you played" arrow.
        "played_uci": puzzle.get("played_uci"),
        "played_san": puzzle.get("played_san"),
        # Replay-link + badge metadata.
        "game_id": puzzle.get("game_id"),
        "reviewed_side": puzzle.get("reviewed_side"),
        "ply": puzzle.get("ply"),
        # How much win% the original mistake cost — shown small in the badge for context.
        "win_drop": round(float(puzzle.get("win_drop", 0.0) or 0.0), 1),
        "badge": {
            "white": puzzle.get("white"),
            "black": puzzle.get("black"),
            "speed": puzzle.get("speed"),
            "date": puzzle.get("date"),
        },
    })


@router.get("/puzzle/next")
def puzzle_next(
    theme: str | None = None,
    difficulty: str | None = None,
    weakness: bool = False,
    source: str = "lichess",
) -> JSONResponse:
    """Select a puzzle near the user's rating; auto-play the setup move; never reveal the solution.

    `weakness=1` biases selection toward the player's weak themes (game history + puzzle stats),
    overriding an explicit `theme`. `source=your_games` serves an engine-validated position from one
    of the player's own past games instead (unrated). The resolved themes are echoed as
    `trained_themes`.
    """
    if not config.PUZZLES_ENABLED:
        return _disabled()
    try:
        puzzle, state, themes = puzzle_flow.next_puzzle(theme, difficulty, weakness, source)
    except puzzle_flow.NoPuzzle as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)
    # Pre-compute the Stockfish + move_coach breakdown in the background while the user thinks
    # so the full explanation is already waiting in RAM (<5ms) the moment the puzzle ends.
    instant_explain.prefetch(puzzle)
    if puzzle.get("source") == "your_games":
        return _mistake_puzzle_response(puzzle, state)
    return JSONResponse({
        "id": puzzle["id"],
        "fen": puzzle["fen"],
        "setup_move": puzzle["moves"][0] if puzzle.get("moves") else None,
        "solve_fen": puzzle.get("solve_fen"),
        "side_to_move": puzzle.get("side_to_move", "white"),
        "themes": puzzle.get("themes", []),
        "rating": int(round(float(puzzle.get("rating", 1500)))),
        "your_rating": int(round(state["rating"])),
        "game_url": puzzle.get("game_url"),
        "trained_themes": themes,
    })


class MoveBody(BaseModel):
    id: str
    uci: str


def _find_puzzle_by_id(puzzle_id: str) -> dict | None:
    found = puzzles_mod.get_puzzle(puzzle_id)
    if found:
        return found
    if ":" in puzzle_id:
        for cand in puzzle_mistakes._candidate_mistakes():
            if cand.get("key") == puzzle_id:
                out = dict(cand)
                out["source"] = "your_games"
                out["id"] = puzzle_id
                out.pop("pgn", None)
                return out
    return None


def _resolve_active_puzzle(puzzle_id: str):
    """Return active PuzzleProgress, auto-recovering from disk if the server restarted."""
    prog = puzzle_session.get_current()
    if prog is not None and prog.id == puzzle_id:
        return prog
    found = _find_puzzle_by_id(puzzle_id)
    if not found:
        return None
    return puzzle_session.set_current(found)


@router.post("/puzzle/move")
def puzzle_move(body: MoveBody) -> JSONResponse:
    """Validate the solver's move at the current step; advance, fail, or complete the puzzle."""
    if not config.PUZZLES_ENABLED:
        return _disabled()
    prog = _resolve_active_puzzle(body.id)
    if prog is None:
        return JSONResponse({"error": "No active puzzle (load one first)."}, status_code=409)

    # The solution is never sent on a miss: the user can keep trying, or press "Show solution".
    res = puzzle_flow.play(prog, [body.uci])
    if res.get("is_complete") and prog.puzzle.get("source") == "your_games":
        try:
            inst = instant_explain.build_explanation(
                prog.puzzle, res.get("outcome", "solved_first_try"), tried=prog.tried
            )
            res["instant_explanation"] = {
                **inst,
                "chat_fen": prog.puzzle.get("solve_fen") or prog.puzzle.get("fen"),
            }
        except Exception:  # noqa: BLE001 - explanation is additive, never fail a valid move
            pass
    return JSONResponse(res)


class PuzzleIdBody(BaseModel):
    id: str


@router.post("/puzzle/hint")
def puzzle_hint(body: PuzzleIdBody) -> JSONResponse:
    """Reveal the piece to move on 1st click, and the destination square on 2nd click (unrated)."""
    if not config.PUZZLES_ENABLED:
        return _disabled()
    prog = _resolve_active_puzzle(body.id)
    if prog is None:
        return JSONResponse({"error": "Puzzle session expired — click Next puzzle."}, status_code=409)
    if prog.puzzle.get("source") == "your_games":
        best = prog.puzzle.get("best_uci")
        try:
            inst = instant_explain.build_explanation(prog.puzzle, "failed", tried=prog.tried)
            if inst.get("best_line_uci"):
                best = inst["best_line_uci"][0]
        except Exception:  # noqa: BLE001
            pass
        if not best:
            return JSONResponse({"error": "No hint available for this position."}, status_code=400)
        prog.hints_used += 1
        resp = {"from_square": best[:2], "rated": False, "hints_used": prog.hints_used}
        if prog.hints_used >= 2 and len(best) >= 4:
            resp["to_square"] = best[2:4]
        return JSONResponse(resp)
    moves = prog.puzzle.get("moves", [])
    if prog.ply_index >= len(moves):
        return JSONResponse({"error": "Nothing to hint."}, status_code=400)
    prog.hints_used += 1
    expected = moves[prog.ply_index]
    resp = {"from_square": expected[:2], "rated": False, "hints_used": prog.hints_used}
    if prog.hints_used >= 2 and len(expected) >= 4:
        resp["to_square"] = expected[2:4]
    return JSONResponse(resp)


@router.post("/puzzle/giveup")
def puzzle_giveup(body: PuzzleIdBody) -> JSONResponse:
    """Reveal the full remaining solution and score the puzzle 0 (unrated)."""
    if not config.PUZZLES_ENABLED:
        return _disabled()
    prog = _resolve_active_puzzle(body.id)
    if prog is None:
        return JSONResponse({"error": "Puzzle session expired — click Next puzzle."}, status_code=409)

    if prog.puzzle.get("source") == "your_games":
        # Reveal the live Stockfish best move + instant explanation & record a spaced-rep miss.
        # Never touches Glicko.
        if not prog.scored:
            prog.failed = True
            state = puzzle_rating.load_state()
            puzzle_mistakes.record_practice_result(state, prog.puzzle["key"], solved=False)
            puzzle_rating.save_state(state)
            prog.scored = True
        prog.finished = True
        inst = None
        try:
            inst = instant_explain.build_explanation(prog.puzzle, "failed", tried=prog.tried)
        except Exception:  # noqa: BLE001
            pass
        # Always match the live Stockfish best move shown in the instant explanation (never stale)
        best_uci = (inst.get("best_line_uci") or [None])[0] if inst else None
        best_san = (inst.get("best_line_san") or [None])[0] if inst else None
        best_uci = best_uci or prog.puzzle.get("best_uci")
        best_san = best_san or prog.puzzle.get("best_san")
        payload = {
            "solve_fen": prog.puzzle.get("fen"),
            "solution_uci": [best_uci] if best_uci else [],
            "solution_san": [best_san] if best_san else [],
        }
        if inst:
            payload["instant_explanation"] = {
                **inst,
                "chat_fen": prog.puzzle.get("solve_fen") or prog.puzzle.get("fen"),
            }
        return JSONResponse(payload)

    if not prog.scored:
        prog.failed = True
        puzzle_flow.score_attempt(prog, score=0.0, hinted_or_given=True)
    prog.finished = True
    moves = prog.puzzle.get("moves", [])
    payload = {
        "solution_uci": moves[prog.ply_index:],
        "solution_san": puzzles_mod.solution_san(prog.puzzle),
    }
    try:
        inst = instant_explain.build_explanation(prog.puzzle, "failed", tried=prog.tried)
        payload["instant_explanation"] = {
            **inst,
            "chat_fen": prog.puzzle.get("solve_fen") or prog.puzzle.get("fen"),
        }
    except Exception:  # noqa: BLE001
        pass
    return JSONResponse(payload)


_POOL_COUNT_CACHE: int | None = None


def _cached_pool_count() -> int:
    global _POOL_COUNT_CACHE
    if _POOL_COUNT_CACHE is None:
        _POOL_COUNT_CACHE = len(puzzles_mod._merged_pool())
    return _POOL_COUNT_CACHE


@router.get("/puzzle/state")
def puzzle_state() -> dict:
    """Rating curve + per-theme stats + persistent done/remaining counts."""
    state = puzzle_rating.load_state()
    total_pool = _cached_pool_count()
    done_count = len(state.get("seen_ids", []))
    solved_count = len(state.get("solved_ids", []))
    return {
        "rating": int(round(state["rating"])),
        "rd": int(round(state["rd"])),
        "streak": state.get("streak", 0),
        "best_streak": state.get("best_streak", 0),
        "daily_streak": state.get("daily_streak", 0),
        "best_daily_streak": state.get("best_daily_streak", 0),
        "total_pool": total_pool,
        "done_count": done_count,
        "solved_count": solved_count,
        "remaining_count": max(0, total_pool - done_count),
        "by_theme": state.get("by_theme", {}),
        # The "Work on" list: only trainable motifs (metadata tags like master/oneMove filtered out).
        "weak_themes": puzzles_mod.weak_theme_stats(state.get("by_theme", {})),
        "history": state.get("history", [])[-50:],
    }


@router.get("/puzzle/current")
def puzzle_current() -> JSONResponse:
    """The in-progress puzzle, so a browser reload can resume the same puzzle at the same spot.

    Returns the position the solver is currently facing (the forced line replayed up to the current
    ply) plus the solving colour, never the solution. `{active: false}` if nothing is in progress
    (e.g. the server restarted) -> the frontend just loads a fresh puzzle.
    """
    if not config.PUZZLES_ENABLED:
        return JSONResponse({"active": False})
    prog = puzzle_session.get_current()
    if prog is None:
        return JSONResponse({"active": False})
    p = prog.puzzle
    instant_explain.prefetch(p)
    state = puzzle_rating.load_state()

    if p.get("source") == "your_games":
        return JSONResponse({
            "active": True,
            "finished": prog.finished,
            "source": "your_games",
            "id": p.get("id"),
            "fen": p.get("fen"),  # the mistake position is the solve position (no forced line)
            "side_to_move": p.get("side_to_move", "white"),
            "themes": p.get("motifs", []),
            "your_rating": int(round(state["rating"])),
            "failed": prog.failed,
            "played_uci": p.get("played_uci"),
            "played_san": p.get("played_san"),
            "game_url": p.get("game_url"),
            "game_id": p.get("game_id"),
            "reviewed_side": p.get("reviewed_side"),
            "ply": p.get("ply"),
            "win_drop": round(float(p.get("win_drop", 0.0) or 0.0), 1),
            "badge": {
                "white": p.get("white"), "black": p.get("black"),
                "speed": p.get("speed"), "date": p.get("date"),
            },
        })

    enriched = puzzles_mod._with_side(p)  # gives the solver's colour
    return JSONResponse({
        "active": True,
        "finished": prog.finished,
        "id": p.get("id"),
        "fen": puzzles_mod.position_fen(p, prog.ply_index),  # the spot to resume at
        "side_to_move": enriched.get("side_to_move", "white"),
        "themes": p.get("themes", []),
        "rating": int(round(float(p.get("rating", 1500)))),
        "your_rating": int(round(state["rating"])),
        "failed": prog.failed,
        "game_url": p.get("game_url"),
    })


class ExplainBody(BaseModel):
    id: str
    outcome: str  # as named by puzzle_flow.play
    your_move: str | None = None
    mode: str = "instant"  # "instant" (prefetched Stockfish + move_coach) or "ai" (optional LLM take)


@router.post("/puzzle/explain")
def puzzle_explain(body: ExplainBody) -> JSONResponse:
    """The puzzle coach: instant Stockfish + move_coach breakdown by default, or optional AI rewrite."""
    if not config.PUZZLES_ENABLED:
        return _disabled()
    prog = puzzle_session.get_current()
    in_session = bool(prog and prog.id == body.id)
    puzzle = prog.puzzle if in_session else _find_puzzle_by_id(body.id)
    if not puzzle:
        return JSONResponse({"error": "Unknown puzzle."}, status_code=404)
    # A Storm puzzle comes with the move that was played. The trainer may have the same puzzle.
    tried = prog.tried if in_session and not body.your_move else None
    chat_fen = puzzle.get("solve_fen") or puzzle.get("fen")
    if body.mode != "ai":
        try:
            result = instant_explain.build_explanation(
                puzzle, body.outcome, your_move=body.your_move, tried=tried
            )
            return JSONResponse({**result, "chat_fen": chat_fen})
        except Exception as exc:  # noqa: BLE001 - fall back to AI only if instant somehow fails
            if not ai.available():
                return JSONResponse({"error": f"Could not build explanation: {exc}"}, status_code=500)
    try:
        result = ai_coach.explain_puzzle(
            puzzle, body.outcome, your_move=body.your_move, tried=tried
        )
    except ai.ChatError as exc:
        return JSONResponse({"error": str(exc)}, status_code=503)
    return JSONResponse({**result, "mode": "ai", "chat_fen": chat_fen})


# --- Puzzle storm (timed rush, P4) --------------------------------------------------------------
# Unrated: reuses the tactic selection but never touches Glicko. All best-effort.


@router.post("/puzzle/storm/start")
def storm_start() -> JSONResponse:
    """Begin a timed storm run and serve the first puzzle."""
    if not config.PUZZLES_ENABLED:
        return _disabled()
    if not puzzles_mod._baseline():
        return JSONResponse({"error": "No puzzles available."}, status_code=404)
    state = puzzle_rating.load_state()
    return JSONResponse(puzzle_storm.start(state))


class StormMoveBody(BaseModel):
    uci: str


@router.post("/puzzle/storm/move")
def storm_move(body: StormMoveBody) -> JSONResponse:
    """Submit one move in the current storm puzzle (storm scoring; never rated)."""
    if not config.PUZZLES_ENABLED:
        return _disabled()
    state = puzzle_rating.load_state()
    return JSONResponse(puzzle_storm.submit_move(state, body.uci))


@router.get("/puzzle/storm/next")
def storm_next() -> JSONResponse:
    """Serve the next storm puzzle once the current one has resolved."""
    if not config.PUZZLES_ENABLED:
        return _disabled()
    state = puzzle_rating.load_state()
    return JSONResponse(puzzle_storm.next_puzzle(state))


@router.get("/puzzle/storm/review")
def storm_review() -> JSONResponse:
    """The finished run's per-puzzle log (id/fen/themes/result), for the post-run review list.

    Refresh-safe: the run object lingers (ended) until the user starts a new run or leaves storm, so
    the game-over review survives a page reload. Empty when there's no run to review.
    """
    if not config.PUZZLES_ENABLED:
        return _disabled()
    run = puzzle_storm.get_run()
    return JSONResponse({"log": list(run.log) if run is not None else []})


@router.get("/puzzle/solution")
def puzzle_solution(id: str) -> JSONResponse:
    """A curated puzzle's solver line, so a FINISHED puzzle can be stepped through on the board.

    Reveal-on-demand: only fetched once a puzzle is resolved (a solve/Show-solution in the Solve
    trainer, or a post-run Storm review), so a live puzzle never carries its solution.
    `solution_uci`/`solution_san` start at the solver's first move (the setup move that reaches
    `solve_fen` is omitted). Unknown id (e.g. a "from your games" mistake puzzle) -> 404.
    """
    if not config.PUZZLES_ENABLED:
        return _disabled()
    puzzle = puzzles_mod.get_puzzle(id)
    if not puzzle:
        return JSONResponse({"error": "Unknown puzzle."}, status_code=404)
    moves = puzzle.get("moves", []) or []
    return JSONResponse({
        "solve_fen": puzzle.get("solve_fen") or puzzles_mod.position_fen(puzzle, 1),
        "solution_uci": moves[1:],
        "solution_san": puzzles_mod.solution_san(puzzle)[1:],
    })


@router.post("/puzzle/storm/summary")
def storm_summary() -> JSONResponse:
    """One AI-written recap of the just-finished run: the recurring weak themes across misses."""
    if not config.PUZZLES_ENABLED:
        return _disabled()
    if not ai.available():
        return JSONResponse(
            {"error": "The AI coach is unavailable (no `claude` CLI or local model)."},
            status_code=503,
        )
    run = puzzle_storm.get_run()
    if run is None or not run.log:
        return JSONResponse({"error": "No finished run to summarize."}, status_code=404)
    try:
        answer = ai_coach.summarize_storm_run(run.log)
    except ai.ChatError as exc:
        return JSONResponse({"error": str(exc)}, status_code=503)
    return JSONResponse({"answer": answer})


@router.post("/puzzle/storm/end")
def storm_end() -> JSONResponse:
    """Abandon the current run (leaving storm mode). Persists the highscore reached so far."""
    if not config.PUZZLES_ENABLED:
        return _disabled()
    run = puzzle_storm.get_run()
    if run is not None and not run.ended:
        state = puzzle_rating.load_state()
        # Fold the reached score into the highscore before dropping the run.
        if run.score > int(state.get("storm_high", 0) or 0):
            state["storm_high"] = run.score
        state["storm_best_combo"] = max(int(state.get("storm_best_combo", 0) or 0), run.best_combo)
        puzzle_rating.save_state(state)
    puzzle_storm.clear()
    return JSONResponse({"ended": True})
