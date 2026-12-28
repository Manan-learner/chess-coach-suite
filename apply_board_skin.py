"""
Download official open-source Lichess board textures & SVG piece sets (from lichess-org/lila)
and apply a refined, tournament-grade skin + live theme switcher to ChessReviewMCP (tintins-chess-analysis).

Zero third-party dependencies (Python standard library only).
"""

from __future__ import annotations

import argparse
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

LILA_RAW = "https://raw.githubusercontent.com/lichess-org/lila/master/public"
USER_AGENT = "ChessCoachSuiteSkinInstaller/1.0"

BOARDS = {
    "wood4": ("Walnut Wood", "images/board/wood4.jpg"),
    "maple2": ("Maple Wood", "images/board/maple2.jpg"),
    "olive": ("Olive Slate", "images/board/olive.jpg"),
    "blue-marble": ("Blue Marble", "images/board/blue-marble.jpg"),
    "leather": ("Dark Leather", "images/board/leather.jpg"),
    "brown": ("Classic Brown", "images/board/brown.png"),
}

PIECE_SETS = {
    "maestro": "Maestro",
    "staunty": "Staunty 3D",
    "california": "California",
    "merida": "Merida",
}

PIECE_CODES = [
    ("white", "king", "wK"),
    ("white", "queen", "wQ"),
    ("white", "rook", "wR"),
    ("white", "bishop", "wB"),
    ("white", "knight", "wN"),
    ("white", "pawn", "wP"),
    ("black", "king", "bK"),
    ("black", "queen", "bQ"),
    ("black", "rook", "bR"),
    ("black", "bishop", "bB"),
    ("black", "knight", "bN"),
    ("black", "pawn", "bP"),
]


def download_file(url: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 200:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        dest.write_bytes(resp.read())


def build_skin_css() -> str:
    piece_rules = []
    for pset in PIECE_SETS:
        for color, role, code in PIECE_CODES:
            piece_rules.append(
                f'body[data-pieces="{pset}"] .cg-wrap piece.{role}.{color} '
                f'{{ background-image: url("/skins/pieces/{pset}/{code}.svg") !important; }}'
            )

    board_rules = []
    for key, (_, rel) in BOARDS.items():
        ext = Path(rel).suffix
        board_rules.append(
            f'body[data-board="{key}"] .cg-wrap cg-board '
            f'{{ background: url("/skins/boards/{key}{ext}") center / 100% 100% no-repeat !important; }}'
        )

    return """/* Tournament Chess Skin — warm obsidian/walnut surfaces, real Lichess textures & SVG piece sets */
:root {
  --bg: #161512 !important;
  --panel: #211f1c !important;
  --panel2: #2b2824 !important;
  --edge: #38342e !important;
  --text: #eceae4 !important;
  --muted: #9e9a90 !important;
  --accent: #81b64c !important;
  --blue: #c8a96e !important;
  --puzzle-accent: #81b64c !important;
  --header-h: 54px !important;
}

body {
  background: #161512 !important;
  color: var(--text) !important;
  font-family: "Inter", "Segoe UI Variable", "Segoe UI", system-ui, sans-serif !important;
}

/* Crisp header — no bubbly SaaS chrome */
header {
  background: #1c1a17 !important;
  border-bottom: 1px solid #2e2b26 !important;
  box-shadow: 0 1px 0 rgba(0, 0, 0, 0.35);
}
header h1 {
  font-size: 17px !important;
  font-weight: 650 !important;
  letter-spacing: -0.3px !important;
}
header .brand-mark rect {
  fill: #2e2b26 !important;
  rx: 6 !important;
}
header .brand-mark path {
  fill: #d9c598 !important;
}
header .brand-mark circle {
  fill: #1c1a17 !important;
}
.brand-suffix { color: #9e9a90 !important; font-weight: 450 !important; }

/* Architectural sharp corners like Lichess / Chess.com instead of 18px bubbles */
.side-col, #history-col, .puzzle-rail {
  border-radius: 6px !important;
  border: 1px solid #302d28 !important;
  background: #211f1c !important;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.35) !important;
}

.mode-switch, .review-tabs, .seg {
  border-radius: 6px !important;
  background: #141310 !important;
  border-color: #302d28 !important;
  padding: 3px !important;
}
.mode-seg, .review-tabs button, .seg button {
  border-radius: 4px !important;
  font-size: 13px !important;
}
.mode-seg.active {
  background: #2d2a25 !important;
  color: #f2efe9 !important;
  box-shadow: inset 0 1px 0 rgba(255,255,255,0.06) !important;
}
.review-tabs button[aria-pressed="true"], .seg button.active {
  background: #35312b !important;
  color: #f5f3ee !important;
}
body:not(.history-hidden) #history-toggle {
  background: #2e2b25 !important;
  color: #e6d3a7 !important;
}
.you {
  color: #d6edb8 !important;
  background: #2a3a1e !important;
  border-radius: 4px !important;
}
.chat-msg.user {
  background: #2d3b22 !important;
  border-color: #415630 !important;
  color: #f0f4ea !important;
}
#chat-form input, #history-col :is(input, textarea, select),
.set-field :is(input:not([type=checkbox], [type=range]), select) {
  border-radius: 5px !important;
  background: #171613 !important;
  border-color: #3a362f !important;
}

/* Tactile tournament board frame */
#board {
  border-radius: 4px !important;
  box-shadow:
    0 0 0 2px #2d2924,
    0 12px 32px rgba(0, 0, 0, 0.55) !important;
}
.cg-wrap cg-board {
  border-radius: 3px !important;
}
.cg-wrap cg-board piece {
  filter: drop-shadow(0 2px 2.2px rgba(0, 0, 0, 0.42));
}
.cg-wrap cg-board square.last-move {
  background: rgba(205, 210, 106, 0.45) !important;
}
.cg-wrap cg-board square.selected {
  background: rgba(129, 182, 76, 0.55) !important;
}
.cg-wrap coords {
  font-weight: 700 !important;
  font-size: clamp(10px, 0.9vw, 13px) !important;
  text-shadow: 0 1px 2px rgba(0, 0, 0, 0.55);
}
#board coords coord { color: rgba(255, 255, 255, 0.86) !important; }

/* Evaluation bar — refined vertical tournament bar */
#evalbar {
  border-radius: 4px !important;
  background: #2b2926 !important;
  box-shadow: inset 0 0 0 1px rgba(255,255,255,0.06);
}
#evalbar-fill {
  background: #eceae4 !important;
}

/* Header skin switcher controls */
.skin-controls {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-right: 6px;
  padding: 3px 6px;
  background: #141310;
  border: 1px solid #302d28;
  border-radius: 6px;
}
.skin-select {
  appearance: none;
  background: #24221e;
  color: #dedad0;
  border: 1px solid #38342e;
  border-radius: 4px;
  padding: 4px 8px;
  font-size: 12px;
  font-weight: 550;
  cursor: pointer;
}
.skin-select:hover {
  border-color: #5a5347;
  color: #fff;
}
@media (max-width: 900px) {
  .skin-controls { display: none; }
}

/* Real Lichess Board Textures */
""" + "\n".join(board_rules) + "\n\n/* Real Lichess Official SVG Piece Sets */\n" + "\n".join(piece_rules) + "\n"


SKIN_JS = r"""(function () {
  const BOARDS = [
    ["wood4", "Board: Walnut Wood"],
    ["maple2", "Board: Maple Wood"],
    ["olive", "Board: Olive Slate"],
    ["blue-marble", "Board: Blue Marble"],
    ["leather", "Board: Dark Leather"],
    ["brown", "Board: Classic Brown"],
  ];
  const PIECES = [
    ["maestro", "Pieces: Maestro"],
    ["staunty", "Pieces: Staunty 3D"],
    ["california", "Pieces: California"],
    ["merida", "Pieces: Merida"],
    ["cburnett", "Pieces: CBurnett"],
  ];

  const savedBoard = localStorage.getItem("ccs_board") || "wood4";
  const savedPieces = localStorage.getItem("ccs_pieces") || "maestro";

  function apply(board, pieces) {
    document.body.dataset.board = board;
    document.body.dataset.pieces = pieces;
    localStorage.setItem("ccs_board", board);
    localStorage.setItem("ccs_pieces", pieces);
  }

  apply(savedBoard, savedPieces);

  function mountControls() {
    const actions = document.querySelector(".hdr-actions");
    if (!actions || document.getElementById("ccs-skin-controls")) return;

    const wrap = document.createElement("div");
    wrap.id = "ccs-skin-controls";
    wrap.className = "skin-controls";

    const selBoard = document.createElement("select");
    selBoard.className = "skin-select";
    selBoard.title = "Choose board texture";
    BOARDS.forEach(([val, label]) => {
      const o = document.createElement("option");
      o.value = val;
      o.textContent = label;
      if (val === savedBoard) o.selected = true;
      selBoard.appendChild(o);
    });

    const selPieces = document.createElement("select");
    selPieces.className = "skin-select";
    selPieces.title = "Choose piece set";
    PIECES.forEach(([val, label]) => {
      const o = document.createElement("option");
      o.value = val;
      o.textContent = label;
      if (val === savedPieces) o.selected = true;
      selPieces.appendChild(o);
    });

    selBoard.addEventListener("change", () => apply(selBoard.value, selPieces.value));
    selPieces.addEventListener("change", () => apply(selBoard.value, selPieces.value));

    wrap.appendChild(selBoard);
    wrap.appendChild(selPieces);
    actions.insertBefore(wrap, actions.firstChild);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountControls);
  } else {
    mountControls();
  }
})();
"""


def apply_skin(target_repo: Path) -> None:
    fe = target_repo / "frontend"
    index_html = fe / "index.html"
    if not index_html.is_file():
        raise FileNotFoundError(f"Could not find frontend/index.html under {target_repo}")

    skins_dir = fe / "skins"
    boards_dir = skins_dir / "boards"
    pieces_dir = skins_dir / "pieces"

    # Build download list
    jobs: list[tuple[str, Path]] = []
    for key, (_, rel) in BOARDS.items():
        ext = Path(rel).suffix
        jobs.append((f"{LILA_RAW}/{rel}", boards_dir / f"{key}{ext}"))
    for pset in PIECE_SETS:
        for _, _, code in PIECE_CODES:
            jobs.append((f"{LILA_RAW}/piece/{pset}/{code}.svg", pieces_dir / pset / f"{code}.svg"))

    print(f"Downloading {len(jobs)} official Lichess board textures & SVG piece assets...")
    with ThreadPoolExecutor(max_workers=12) as ex:
        list(ex.map(lambda item: download_file(item[0], item[1]), jobs))

    bundled_skins = Path(__file__).resolve().parent / "upgrades" / "frontend" / "skins"
    bundled_css = bundled_skins / "skin.css"
    bundled_js = bundled_skins / "skin-switcher.js"
    css_text = bundled_css.read_text(encoding="utf-8") if bundled_css.is_file() else build_skin_css()
    js_text = bundled_js.read_text(encoding="utf-8") if bundled_js.is_file() else SKIN_JS
    (skins_dir / "skin.css").write_text(css_text, encoding="utf-8")
    (skins_dir / "skin-switcher.js").write_text(js_text, encoding="utf-8")

    # Inject links into frontend/index.html cleanly (idempotent)
    html = index_html.read_text(encoding="utf-8")
    css_tag = '    <link rel="stylesheet" href="/skins/skin.css" />'
    js_tag = '    <script defer src="/skins/skin-switcher.js"></script>'
    if "/skins/skin.css" not in html:
        html = html.replace("</head>", f"{css_tag}\n{js_tag}\n  </head>", 1)
        index_html.write_text(html, encoding="utf-8")
        print("Injected tournament skin into frontend/index.html")
    else:
        print("Tournament skin already linked in frontend/index.html (updated CSS/JS in place)")

    print("Done! Default skin: Walnut Wood + Maestro pieces (switchable live in header).")


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply tournament Lichess wood/piece skins to ChessReviewMCP")
    parser.add_argument("--target", type=Path, required=True, help="Path to ChessReviewMCP checkout")
    args = parser.parse_args()
    apply_skin(args.target)


if __name__ == "__main__":
    main()
