# Chess Coach Suite

A local, privacy-first Windows chess training and AI coaching setup that connects **Stockfish**, **Chess.com's public API**, **interactive visual chessboards**, and **Model Context Protocol (MCP)** so you can review games visually, talk through mistakes with an AI coach, and receive automatic daily blunder reports.

## What It Sets Up

| Component | Role |
| :--- | :--- |
| **Stockfish** | Local UCI chess engine (installed via `winget`). |
| **Interactive Visual Chess MCP** ([tintins-chess-analysis](https://github.com/Chess-analysis-mcp/tintins-chess-analysis)) | Shared MCP server + offline `chessground` web board with live move arrows, evaluation graphs, and blunder puzzles so your AI assistant can jump directly to mistakes on screen while coaching you. |
| **`apply_board_skin.py`** | Replaces the default flat board with real Lichess open-source textures (**Walnut Wood**, **Maple Wood**, **Olive Slate**, **Blue Marble**, **Dark Leather**, **Classic Brown**), 5 SVG piece sets (**Maestro**, **Staunty 3D**, **California**, **Merida**, **CBurnett**), equal-height 3-column resizable workspace, **`⛶ Full Screen`** focus mode with compact right puzzle rail, live **Sync Confirmation Code** bar, offline puzzle progress tracker, and live theme switcher. |
| **`apply_coach_upgrades.py`** | Adds a dedicated **Learn** tab (**7 Tracks · 24 interactive visual lessons**: Chess Fundamentals, Opening Classics, Classic Tactics, Checkmate Patterns, Basic Endgames, 4 Immortal Classic Master Games including Morphy's Opera Game & Anderssen's Immortal Game, and Game-Winning Habit Fixes with persistent progress & Ask Coach chat), plus **instant pre-computed Stockfish + deterministic move explanations (`< 1 ms` cached)** with **bracketed plain-English move notation** (e.g., `` `46...Rb6+` (Black Rook to b6, check) ``), interactive **`▶ Future moves`** / **`▶ Watch why [move] fails`** playback, 2-stage hints + auto-retry, lazy PGN history loading, direct **Google Gemini API** routing (`/v1beta/openai`), and a persistent warm Antigravity CLI backend (`Gemini Neon (Low)`). |
| **En Croissant** | Modern local desktop chess workspace for PGN databases, eval graphs, and spaced-repetition opening drills. |
| **Lucas Chess R6** | Desktop training GUI with **Tutor Mode** that intercepts blunders mid-game and makes you retry. |
| **`sync_chess_games.py` + Daily Task** | Pulls new Chess.com games via the official public API, deduplicates by game URL, appends to your master PGN, and generates a Stockfish Markdown blunder report (`reports/latest_report.md`). |
| **`analyze_patterns.py`** | Multi-year habit & opening trend analyzer (castling rate, early Queen habits, 1-move piece drop cliff, session fatigue/tilt, stalemate leaks). |

```mermaid
flowchart LR
    API["Chess.com Public API"] --> Sync["sync_chess_games.py (Daily Task)"]
    Sync --> PGN["Master PGN Archive"]
    Sync --> SF["Local Stockfish"]
    SF --> Rep["reports/latest_report.md"]
    PGN --> Trends["analyze_patterns.py"]
    PGN --> Apps["En Croissant / Lucas Chess"]
    AI["AI Assistant (MCP Client)"] <--> MCP["chess-review MCP Server"]
    MCP <--> SF
    MCP <--> Board["Live Interactive chessground Board"]
```

---

## Quick Start (Windows)

### Prerequisites
- Windows 10/11 with **Python 3.11+**, **Git**, **winget**, and optionally **[uv](https://docs.astral.sh/uv/)**.

### One-Command Setup
```powershell
git clone https://github.com/Manan-learner/chess-coach-suite.git
cd chess-coach-suite
.\setup.ps1 -ChessUsername "YOUR_CHESS_COM_USERNAME"
```

Optional flags:
- `-SyncTime "21:00"` — Change the daily scheduled sync time (24h format).
- `-InstallDir "C:\Path\To\Folder"` — Choose where archives, logs, and reports live (default: `~\Documents\ChessCoachSuite`).
- `-SkipApps` — Skip installing En Croissant & Lucas Chess.
- `-SkipMcp` — Skip cloning/setting up the interactive visual Chess MCP server.
- `-SkipDailySync` — Skip creating the daily scheduled sync task.

---

## Connecting Your AI Client (MCP)

`setup.ps1` generates a local `mcp_config.snippet.json` (gitignored) with your exact local paths. Merge it into your MCP client config (Antigravity, Claude Code, Cursor, etc.)—see [`mcp_config.example.json`](./mcp_config.example.json):

```json
{
  "mcpServers": {
    "chess-review": {
      "command": "<PATH_TO_CHESS_REVIEW_MCP>\\.venv\\Scripts\\python.exe",
      "args": ["-m", "server.mcp_server"],
      "env": {
        "PYTHONPATH": "<PATH_TO_CHESS_REVIEW_MCP>",
        "CHESS_USERNAME": "<YOUR_CHESS_COM_USERNAME>",
        "STOCKFISH_PATH": "<PATH_TO_STOCKFISH_EXE>",
        "CHESS_PROFILE_RECENT": "100",
        "CHESS_PROFILE_LIFETIME": "all"
      }
    }
  }
}
```

> **Windows Smart App Control note:** `setup.ps1` intentionally passes `--python-preference only-system` to `uv` and launches the MCP server using your signed system Python inside `.venv` to avoid Windows Application Control blocks (`os error 4551`).

Once connected, your AI assistant gets live tools (`analyze_game`, `goto_mistake`, `get_engine_line`, `get_player_profile`, `next_puzzle`, `solve_puzzle`) synced directly with the `chessground` board in your browser.

---

## CLI Usage

### Daily Sync & Stockfish Blunder Reports
```powershell
# Incremental sync (appends only newly played games + runs Stockfish report if any found)
.\.venv\Scripts\python.exe sync_chess_games.py --username YOUR_HANDLE

# Re-run a Stockfish blunder report on your latest 5 games immediately
.\.venv\Scripts\python.exe sync_chess_games.py --username YOUR_HANDLE --analyze-last 5

# Full archive pull without engine analysis
.\.venv\Scripts\python.exe sync_chess_games.py --username YOUR_HANDLE --full --no-analyze
```

### Multi-Year Opening & Habit Trend Report
```powershell
.\.venv\Scripts\python.exe analyze_patterns.py --pgn path\to\all_games.pgn --username YOUR_HANDLE
```

---

## Instant In-Hand Puzzle Explanations & Multi-Tier AI Coach

- **Zero-Wait Instant Breakdowns (`< 1 ms` cached):** Whenever a puzzle is served, Stockfish + deterministic board analysis (`upgrades/server/core/instant_explain.py`) pre-computes the breakdown in the background while you think. On **"From your games"** puzzles it auto-displays the instant you finish with:
  1. **Why your game move cost `−X%` win chance** (tactical/positional reason + exact opponent refutation line),
  2. **The best move & why it's best** (eval, motif, criticality / alternatives),
  3. **Future moves around the best move** with **bracketed plain-English notation** (e.g. `` `28. Qxf7+` (White Queen takes on f7, check) ``) and clickable **`▶ Future moves`** / **`▶ Watch why [move] fails`** visual board playback buttons.
- **Optional Deeper AI Coach & Follow-Up Chat:** Click **`🤖 Deeper AI take`** or type a custom question in chat to route to:
  1. **Direct Google Gemini / OpenAI-compatible API** (`https://generativelanguage.googleapis.com/v1beta/openai` + `gemini-2.5-flash`, auto-detected for Google keys),
  2. **Antigravity CLI Warm Worker** (`Gemini Neon (Low)`, skipped at startup when a direct API key is active),
  3. **Claude Code CLI** (headless subscription fallback).
- **Canonical Verification Suite:** Run `upgrades/tests/test_instant_explain_canonical.py` against a patched checkout to verify mate, stalemate, hanging-piece, fork, promotion, en passant, capture-with-check, legal move replay, and plain-English bracketed notation assertions.

---

## Privacy & Security

- **No credentials or browser automation:** Game syncing uses Chess.com's public read-only Published Data API.
- **Keep API keys out of config files:** Prefer storing any optional AI key in a Windows User Environment Variable instead of `settings.json`:
  ```powershell
  [Environment]::SetEnvironmentVariable("CHESS_LOCAL_LLM_API_KEY", "<your-key>", "User")
  ```
  (`upgrades/server/core/settings.py` ensures blank fields in `settings.json` never overwrite environment-supplied secrets.)
- **No personal data in version control:** `.gitignore` blocks all `.pgn` files, `state.json`, `config.json`, `mcp_config.snippet.json`, logs, and generated reports.
- **100% local engine analysis:** Stockfish and instant puzzle breakdowns run 100% locally on your machine.

---

## Credits & License

Licensed under the [MIT License](./LICENSE).

Built on top of outstanding open-source chess software:
- [Stockfish](https://stockfishchess.org/)
- [python-chess](https://github.com/niklasf/python-chess)
- [Chess Review MCP (`tintins-chess-analysis`)](https://github.com/Chess-analysis-mcp/tintins-chess-analysis) (MIT)
- [En Croissant](https://github.com/franciscoBSalgueiro/en-croissant)
- [Lucas Chess R6](https://github.com/lukasmonk/lucaschessR6)
