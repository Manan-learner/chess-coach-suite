"""Apply Chess Coach Suite upgrades onto a tintins-chess-analysis (ChessReviewMCP) checkout.

Installs:
  - Instant pre-computed Stockfish + move_coach puzzle explanations (<1ms cached) with
    bracketed plain-English move notation, opponent refutations, best-move reasoning,
    future continuation moves, and clickable board playback.
  - Direct Google Gemini OpenAI-compatible routing (/v1beta/openai) + env-var secret safety.
  - Persistent warm Antigravity CLI backend (defaults to Gemini Neon Low).
  - Lazy PGN history loading, cached puzzle pool counts, 2-stage puzzle hints + auto-retry,
    and live coach board-sync endpoints.

Zero third-party dependencies (Python standard library only).
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path


def apply_upgrades(target_dir: Path, source_root: Path) -> int:
    upgrades_dir = source_root / "upgrades"
    if not upgrades_dir.is_dir():
        print(f"ERROR: upgrades folder not found at {upgrades_dir}", file=sys.stderr)
        return 1
    if not (target_dir / "server").is_dir() or not (target_dir / "frontend").is_dir():
        print(f"ERROR: {target_dir} does not look like a tintins-chess-analysis checkout.", file=sys.stderr)
        return 1

    copied = 0
    for src in sorted(upgrades_dir.rglob("*")):
        if src.is_dir() or "__pycache__" in src.parts or src.suffix == ".pyc":
            continue
        rel = src.relative_to(upgrades_dir)
        dest = target_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        copied += 1
        print(f"  + {rel.as_posix()}")

    print(f"Applied {copied} Chess Coach Suite upgrade files to {target_dir}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply Chess Coach Suite upgrades to ChessReviewMCP.")
    parser.add_argument("--target", required=True, help="Path to the ChessReviewMCP checkout directory.")
    args = parser.parse_args()
    return apply_upgrades(Path(args.target).resolve(), Path(__file__).resolve().parent)


if __name__ == "__main__":
    raise SystemExit(main())
