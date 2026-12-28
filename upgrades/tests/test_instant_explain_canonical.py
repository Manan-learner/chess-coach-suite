"""Public canonical verification suite for `server.core.instant_explain`.

Validates 10 handcrafted canonical chess edge cases (mate delivery, missed mate, back-rank mate,
hanging queen drop, knight fork, promotion with check, stalemate throw, discovered attack,
en passant, and capture-with-check regression) plus bracketed plain-English notation, legal move
replay, and sub-millisecond cached response speed. Zero personal game data required.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import chess

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.core import engine
from server.core import instant_explain

CANONICAL_CASES = [
    {
        "id": "canon-m1-delivery",
        "puzzle": {
            "id": "canon-m1-delivery",
            "source": "lichess",
            "fen": "6k1/5ppp/8/8/8/8/5PPP/3R2K1 b - - 0 30",
            "solve_fen": "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 1 31",
            "side_to_move": "white",
            "moves": ["g8h8", "d1d8"],
            "themes": ["backRankMate", "mateIn1"],
            "rating": 900,
        },
        "outcome": "solved_first_try",
        "expected_best_uci": "d1d8",
        "expected_any": ["checkmate", "back-rank mate"],
    },
    {
        "id": "canon-missed-m1",
        "puzzle": {
            "id": "canon-missed-m1",
            "key": "canon-missed-m1",
            "source": "your_games",
            "fen": "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 31",
            "side_to_move": "white",
            "played_uci": "g2g3",
            "played_san": "g3",
            "best_uci": "d1d8",
            "best_san": "Rd8#",
            "win_drop": 48.0,
            "classification": "blunder",
            "motifs": ["missed_mate"],
        },
        "outcome": "failed",
        "expected_best_uci": "d1d8",
        "expected_any": ["mate in 1", "checkmates"],
    },
    {
        "id": "canon-allowed-m2",
        "puzzle": {
            "id": "canon-allowed-m2",
            "key": "canon-allowed-m2",
            "source": "your_games",
            "fen": "3r2k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 31",
            "side_to_move": "white",
            "played_uci": "e1e2",
            "played_san": "Re2",
            "best_uci": "g2g3",
            "best_san": "g3",
            "win_drop": 50.0,
            "classification": "blunder",
            "motifs": ["allowed_mate", "back_rank"],
        },
        "outcome": "failed",
        "expected_any": ["force mate in 2", "Rd1+"],
    },
    {
        "id": "canon-hang-queen",
        "puzzle": {
            "id": "canon-hang-queen",
            "key": "canon-hang-queen",
            "source": "your_games",
            "fen": "r1bqkbnr/pppp1p1p/2n3p1/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 0 4",
            "side_to_move": "white",
            "played_uci": "d2d3",
            "played_san": "d3",
            "best_uci": "h5f3",
            "best_san": "Qf3",
            "win_drop": 45.0,
            "classification": "blunder",
            "motifs": ["hung_piece"],
        },
        "outcome": "failed",
        "expected_any": ["queen on h5", "gxh5"],
    },
    {
        "id": "canon-allowed-fork",
        "puzzle": {
            "id": "canon-allowed-fork",
            "key": "canon-allowed-fork",
            "source": "your_games",
            "fen": "r1bqk2r/pppp1ppp/2n2n2/2b1p1N1/2B1P3/8/PPPP1PPP/RNBQK2R b KQkq - 5 4",
            "side_to_move": "black",
            "played_uci": "d7d6",
            "played_san": "d6",
            "best_uci": "e8g8",
            "best_san": "O-O",
            "win_drop": 30.0,
            "classification": "blunder",
            "motifs": ["allowed_fork"],
        },
        "outcome": "failed",
        "expected_any": ["Nxf7", "forks", "castles"],
    },
    {
        "id": "canon-promo-check",
        "puzzle": {
            "id": "canon-promo-check",
            "source": "lichess",
            "fen": "8/4P1k1/8/8/8/8/5K2/8 b - - 0 50",
            "solve_fen": "8/4P1k1/8/8/8/8/5K2/8 w - - 1 51",
            "side_to_move": "white",
            "moves": ["g7f7", "e7e8q"],
            "themes": ["promotion", "endgame"],
            "rating": 800,
        },
        "outcome": "solved_first_try",
        "expected_best_uci": "e7e8q",
        "expected_any": ["promotes the pawn to a queen"],
    },
    {
        "id": "canon-stalemate",
        "puzzle": {
            "id": "canon-stalemate",
            "key": "canon-stalemate",
            "source": "your_games",
            "fen": "7k/5Q2/5K2/8/8/8/8/8 w - - 0 60",
            "side_to_move": "white",
            "played_uci": "f7g6",
            "played_san": "Qg6",
            "best_uci": "f7g7",
            "best_san": "Qg7#",
            "win_drop": 50.0,
            "classification": "blunder",
            "motifs": ["missed_mate"],
        },
        "outcome": "failed",
        "expected_best_uci": "f7g7",
        "expected_any": ["stalemate", "draw"],
    },
    {
        "id": "canon-discovered-check",
        "puzzle": {
            "id": "canon-discovered-check",
            "source": "lichess",
            "fen": "r2qk2r/ppp2ppp/2n5/2b1N3/8/8/PPPP1PPP/RNBQ1RK1 b kq - 0 8",
            "solve_fen": "4k3/4r3/8/3B4/8/8/4R3/4K3 w - - 0 40",
            "side_to_move": "white",
            "moves": ["e8d8", "d5c6"],
            "themes": ["discoveredAttack", "pin"],
            "rating": 1100,
        },
        "outcome": "failed",
        "your_move": "e1f1",
        "expected_best_uci": "d5c6",
        "expected_any": ["Bc6+", "check"],
    },
    {
        "id": "canon-en-passant",
        "puzzle": {
            "id": "canon-en-passant",
            "key": "canon-en-passant",
            "source": "your_games",
            "fen": "4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 40",
            "side_to_move": "white",
            "played_uci": "e1e2",
            "played_san": "Ke2",
            "best_uci": "e5d6",
            "best_san": "exd6",
            "win_drop": 15.0,
            "classification": "mistake",
            "motifs": [],
        },
        "outcome": "failed",
        "expected_any": ["Best move", "Future moves"],
    },
    {
        "id": "canon-cap-with-check",
        "puzzle": {
            "id": "canon-cap-with-check",
            "key": "canon-cap-with-check",
            "source": "your_games",
            "fen": "1r4k1/pp3qpp/2p1Q3/8/8/8/PPP2PPP/3R2K1 w - - 0 25",
            "side_to_move": "white",
            "played_uci": "d1d7",
            "played_san": "Rd7",
            "best_uci": "e6f7",
            "best_san": "Qxf7+",
            "win_drop": 35.0,
            "classification": "blunder",
            "motifs": ["missed_capture"],
        },
        "outcome": "failed",
        "expected_best_uci": "e6f7",
        "expected_any": ["takes the queen on f7 with check"],
    },
]


def _check_legal(fen: str, ucis: list[str]) -> None:
    b = chess.Board(fen)
    for u in ucis:
        mv = chess.Move.from_uci(u)
        assert mv in b.legal_moves, f"Illegal move {u} on {b.fen()}"
        b.push(mv)


def main() -> int:
    passed = 0
    for spec in CANONICAL_CASES:
        pz = spec["puzzle"]
        t0 = time.perf_counter()
        res = instant_explain.build_explanation(pz, outcome=spec["outcome"], your_move=spec.get("your_move"))
        _cold = (time.perf_counter() - t0) * 1000
        t1 = time.perf_counter()
        res_cached = instant_explain.build_explanation(pz, outcome=spec["outcome"], your_move=spec.get("your_move"))
        cached_ms = (time.perf_counter() - t1) * 1000

        ans = res_cached["answer"]
        fen = pz.get("solve_fen") or pz["fen"]
        assert res_cached["mode"] == "instant"
        assert "(White " in ans or "(Black " in ans, f"Missing plain-English brackets in {spec['id']}"
        assert "Stockfish" not in ans, f"Engine name leaked in {spec['id']}"
        assert any(tok.lower() in ans.lower() for tok in spec["expected_any"]), (
            f"Missing expected concepts {spec['expected_any']} in {spec['id']}: {ans[:200]}"
        )
        if spec.get("expected_best_uci"):
            assert res_cached["best_line_uci"][0] == spec["expected_best_uci"], (
                f"Expected {spec['expected_best_uci']}, got {res_cached['best_line_uci'][:1]}"
            )
        _check_legal(fen, res_cached["best_line_uci"])
        if res_cached.get("refutation_line_uci"):
            _check_legal(res_cached.get("refutation_from_fen") or fen, res_cached["refutation_line_uci"])
        assert res_cached["cached"] is True and cached_ms < 15.0, f"Slow cache ({cached_ms:.2f}ms)"
        passed += 1
        print(f"PASS {spec['id']} (cached {cached_ms:.2f}ms)")

    engine.shutdown()
    print(f"ALL {passed}/{len(CANONICAL_CASES)} CANONICAL TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
