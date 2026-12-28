// The puzzles: switching to them and back, and the trainer, which serves one puzzle after another.
import { getJson, postJson } from "./api.js";
import { refitBoard } from "./board-size.js";
import { arrow } from "./board.js";
import { closeGamesDrawer, hasAccount, openLatestGame } from "./games-panel.js";
import { closeLearn, learnOpen } from "./learn.js";
import { openGame, openings } from "./open-game.js";
import { appMode, puzzleAnimations, puzzleAutoAdvance } from "./preferences.js";
import { applyInstantExplanation, explainNow, initPuzzleCoach } from "./puzzle-coach.js";
import { celebrate, showMiss } from "./puzzle-effects.js";
import { addResult, initPuzzleStats, refreshStats, showRating } from "./puzzle-stats.js";
import { isShown, loadPuzzleConfig, mode, movePiece, newPuzzle, openPuzzle, puzzle, puzzleConfig, say, setMode,
  showPuzzle, startSolutionPlayback, stepSolution, takeBack, tryMove } from "./puzzle.js";
import { game, showReviewScreen } from "./review-screen.js";
import { closeStormReview, endStorm, initStorm, openStorm, playStormMove } from "./storm.js";
import { $, recall, remember, sleep } from "./util.js";

let source = recall("pzSource") || "lichess"; // or "your_games", the user's own mistakes
let difficulty = null; // "easier" or "harder"
let previous = null; // the puzzle finished before this one, to go back to
let visited = false; // since the page was loaded
let advance; // the timer that starts the next puzzle

const RESUME = "/api/puzzle/current"; // the puzzle the server still has, from before a reload
let wanted = null; // { path }: the request for the puzzle the user is waiting for
let asking = false;

// --- switching ---------------------------------------------------------------------------------------
export const puzzlesOpen = () => mode !== "off";
export const puzzlesWereOpen = () => recall("pzLastMode") === "1"; // when the page or app was last closed

export function openPuzzles() {
  if (puzzlesOpen()) return;
  if (learnOpen()) closeLearn({ restoreReview: false });
  remember("pzLastMode", "1");
  closeGamesDrawer();
  showReviewScreen(false);
  setMode("solve");
  refitBoard();
  refreshStats();
  showPuzzle();
  if (!puzzle && !wanted) load(visited ? nextPath() : RESUME);
  visited = true;
}

// A puzzle stays as it is until the user comes back; a Storm run ends.
export function closePuzzles({ restoreReview = true } = {}) {
  if (learnOpen()) {
    closeLearn({ restoreReview });
    return;
  }
  if (!puzzlesOpen()) return;
  remember("pzLastMode", "0");
  clearTimeout(advance);
  if (mode !== "solve") endStorm();
  setMode("off");
  if (restoreReview) {
    refitBoard();
    showReviewScreen(true);
    if (!game && appMode && hasAccount()) openLatestGame();
  }
}

function switchToStorm() {
  if (mode !== "solve") return;
  clearTimeout(advance);
  wanted = null;
  openStorm();
}

function switchToTrainer() {
  if (mode === "solve") return;
  endStorm();
  setMode("solve");
  load(nextPath());
}

// --- which puzzle ------------------------------------------------------------------------------------
function nextPath() {
  const query = new URLSearchParams();
  if (source !== "lichess") query.set("source", source);
  if (difficulty) query.set("difficulty", difficulty);
  if ($("pz-weakness").checked && source === "lichess") query.set("weakness", "1");
  return "/api/puzzle/next?" + query;
}

const next = () => load(nextPath());

// Get another puzzle. The one on the screen stays until it is there. The server is asked for one
// puzzle at a time, so that the one it checks moves against is the one shown.
async function fetchWithRetry(path, tries = 4) {
  for (let i = 0; i < tries; i++) {
    try {
      return await getJson(path);
    } catch (err) {
      if (i === tries - 1) return { error: "Couldn't load a puzzle. Click Next to retry." };
      await sleep(450 * (i + 1));
    }
  }
  return { error: "Couldn't load a puzzle." };
}

async function load(path) {
  if (wanted?.path === path) return; // already on its way
  clearTimeout(advance);
  wanted = { path };
  say("Loading…");
  if (asking) return;
  asking = true;
  let asked, reply;
  while (wanted && wanted !== asked) { // again when the user has chosen something else meanwhile
    asked = wanted;
    reply = await fetchWithRetry(asked.path);
    if (asked.path === RESUME && asked === wanted && (!reply.active || reply.finished)) wanted = { path: nextPath() };
    else if (!reply.fen && source === "your_games" && asked === wanted && asked.path !== RESUME) {
      // Fallback gracefully to offline Lichess tactics if no personal mistakes remain
      source = "lichess";
      remember("pzSource", source);
      showSource();
      wanted = { path: nextPath() };
    }
  }
  asking = false;
  if (!wanted) return; // gone to Storm, or back to the previous puzzle
  wanted = null;
  if (reply.fen) start(reply);
  else say(reply.error || "No puzzles available.");
}

async function start(facts) {
  previous = puzzle?.state === "done" ? puzzle : null;
  $("pz-prev").hidden = !previous;
  const p = newPuzzle(facts);
  showRating(p.your_rating);
  if (p.active) { // resumed
    p.state = "open";
    p.status = p.failed ? "Resumed — keep trying, or press Show solution." : "Resumed your puzzle.";
    return openPuzzle(p);
  }
  openPuzzle(p); // the position before the opponent's move
  await sleep(430);
  p.state = "open";
  if (p.setup_move) movePiece(p, p.setup_move);
  else showPuzzle(p);
}

function goBack() {
  clearTimeout(advance);
  wanted = null;
  previous.status = "Reviewing your previous puzzle — press Explain or ask below, then Next to continue.";
  openPuzzle(previous);
  previous = null;
  $("pz-prev").hidden = true;
}

// --- solving it --------------------------------------------------------------------------------------
export function playPuzzleMove(from, to) {
  if (mode === "storm") playStormMove(from, to);
  else if (wanted) showPuzzle(); // another puzzle is coming: put the piece back
  else check(from, to);
}

async function check(from, to) {
  const p = puzzle;
  const move = tryMove(from, to);
  if (!move) return;
  p.hint = null;
  const res = await postJson("/api/puzzle/move", { id: p.id, uci: move.lan })
    .catch(() => ({ error: "Move check failed — try again." }));
  if (res.error) return takeBack(p, res.error);
  if (res.rating) { // only once: the first miss or a clean solve decides
    p.result = res.rating;
    if (p === puzzle) showRating(p.result.rating_after, p.result.streak);
  }

  if (!res.correct) {
    if (isShown(p)) showMiss(to);
    await sleep(440);
    // What the move they tried runs into.
    if (res.refutation_uci?.length) p.arrows = res.refutation_uci.slice(0, 3).map((move) => arrow(move, "red"));
    return takeBack(p, p.own ? "Still drops too much — try another move, or press Show solution."
      : res.rating?.rated ? "Not quite — that cost some rating. Try again, or press Show solution."
      : "Not quite — try again, or press Show solution.");
  }
  if (res.is_complete) {
    if (isShown(p)) celebrate(to, res.outcome === "solved_after_miss" ? "part" : "ok");
    // Their own move, which need not be the engine's best.
    return finish(p, res.outcome, { from: move.before, ucis: [move.lan], sans: [move.san] }, res.instant_explanation);
  }
  await sleep(280);
  p.state = "open";
  movePiece(p, res.steps[0].opponent_reply_uci);
}

// `line` is the solution of a puzzle from the user's own games.
function finish(p, outcome, line, instant = null) {
  p.state = "done";
  p.status = "";
  p.hint = null;
  p.outcome = outcome;
  p.verdict = verdict(p);
  if (!p.own) addResult(p.verdict.tone === "ok");
  if (instant && !instant.error) {
    applyInstantExplanation(p, instant);
  } else if (p.own || outcome === "failed") {
    // Already prefetched in RAM on the server -> returns in <10ms if not bundled directly.
    explainNow(p, "instant");
  }
  showPuzzle(p);
  refreshStats();
  // For "From your games" puzzles, load the full Stockfish continuation so ‹ › steps through future moves!
  let playbackLine = p.own ? line : null;
  let startStep = null;
  let activeLine = null;
  if (p.own && instant?.best_line_uci?.length) {
    const startFen = instant.refutation_from_fen || p.solve_fen || line?.from;
    const matchedBest = outcome === "failed" || (line?.ucis?.[0] === instant.best_line_uci[0]);
    if (matchedBest && startFen) {
      playbackLine = { from: startFen, ucis: instant.best_line_uci, sans: instant.best_line_san || [] };
      startStep = 1; // land right on the best move so › steps through future moves!
      activeLine = "best";
    }
  }
  startSolutionPlayback(p, {
    line: playbackLine,
    startStep,
    labelPrefix: activeLine === "best" ? "Best line" : "Move",
    activeLine,
  });
  if (outcome !== "failed" && !p.own && puzzleAutoAdvance && isShown(p)) {
    clearTimeout(advance);
    advance = setTimeout(() => {
      if (isShown(p) && !p.explanation) next(); // not while they are studying it
    }, puzzleAnimations ? 1900 : 1000); // after the celebration, or time to read the verdict
  }
}

function verdict({ outcome, own, result }) {
  const tone = { failed: "bad", solved_after_miss: "part" }[outcome] || "ok";
  let text = { bad: "Solution shown", part: "✓ Solved after a miss", ok: own ? "✓ Better than your game move!" : "✓ Solved!" }[tone];
  if (result?.rated) {
    const { rating_before, rating_after, delta } = result;
    text += `  ${rating_before} → ${rating_after} (${delta >= 0 ? "+" : ""}${delta})`;
  } else if (result) text += "  (unrated)";
  return { tone, text };
}

async function giveHint() {
  const p = puzzle;
  if (!p || p.outcome || wanted) return;
  const asked = p.hint = {};
  const res = await postJson("/api/puzzle/hint", { id: p.id }).catch((e) => ({ error: e.message || "Hint failed." }));
  if (p.hint !== asked) return; // they have moved or given up since
  if (!res.from_square) {
    p.status = res.error || "Hint unavailable — press Next puzzle.";
    return showPuzzle(p);
  }
  if (res.to_square) {
    p.arrows = [{ orig: res.from_square, dest: res.to_square, brush: "green" }];
    p.status = `Hint: move ${res.from_square} → ${res.to_square} (unrated).`;
  } else {
    p.arrows = [{ orig: res.from_square, brush: "blue" }];
    p.status = `Hint: move the piece on ${res.from_square} (click Hint again for target square).`;
  }
  showPuzzle(p);
}

async function giveUp() {
  const p = puzzle;
  if (!p || p.state === "done" || wanted) return;
  p.hint = null;
  p.outcome = "failed";
  p.state = "busy";
  p.status = "Loading best move…";
  showPuzzle(p);
  const res = await postJson("/api/puzzle/giveup", { id: p.id })
    .catch((err) => ({ error: err?.message || "Couldn't load solution — try again." }));
  if (!res || res.error) {
    p.outcome = null;
    p.state = "open";
    p.status = res?.error || "Couldn't load solution — click Next puzzle.";
    return showPuzzle(p);
  }
  const startFen = res.solve_fen || res.instant_explanation?.refutation_from_fen || p.solve_fen || p.position;
  if (p.own && startFen && p.position !== startFen) {
    p.position = startFen;
  }
  const line = { from: p.position, ucis: (res.solution_uci || []).filter(Boolean), sans: res.solution_san || [] };
  for (const uci of line.ucis) {
    try {
      p.arrows = [arrow(uci, "green")];
      movePiece(p, uci);
    } catch (_) {
      break;
    }
    await sleep(480);
  }
  finish(p, "failed", line, res.instant_explanation);
}

// --- the controls ------------------------------------------------------------------------------------
function showSource() {
  const own = source === "your_games";
  $("pz-src-tactics").classList.toggle("active", !own);
  $("pz-src-mine").classList.toggle("active", own);
  $("pz-controls").style.display = own ? "none" : "";
}

function chooseSource(chosen) {
  if (chosen === source) return;
  source = chosen;
  remember("pzSource", source);
  showSource();
  next();
}

function chooseDifficulty(chosen) {
  difficulty = difficulty === chosen ? null : chosen; // a second click clears it
  $("pz-easier").classList.toggle("active", difficulty === "easier");
  $("pz-harder").classList.toggle("active", difficulty === "harder");
  next();
}

// Open the game one of the user's own mistakes comes from, at that mistake.
async function replayInGame(event) {
  event.preventDefault();
  const p = puzzle;
  const before = openings;
  const { games = [] } = await getJson("/api/history").catch(() => ({}));
  if (!isShown(p) || before !== openings) return;
  const saved = games.find((g) => g.game_id === p.game_id && g.reviewed_side === p.reviewed_side && (g.pgn || g.has_pgn));
  if (saved) {
    let pgnText = saved.pgn;
    if (!pgnText && saved.has_pgn) {
      const fetched = await getJson(`/api/history/pgn/${encodeURIComponent(saved.game_id)}`).catch(() => null);
      pgnText = fetched?.pgn;
    }
    if (pgnText) {
      saved.pgn = pgnText;
    }
  }
  if (saved && saved.pgn) {
    openGame(saved.pgn, saved.reviewed_side, { source: saved.source, ply: p.ply - 1 });
    closePuzzles();
  } else if (p.game_url) {
    window.open(p.game_url, "_blank", "noopener");
  }
}

export function onPuzzleKey(event) {
  if (!puzzle?.steps || (event.key !== "ArrowLeft" && event.key !== "ArrowRight")) return;
  event.preventDefault();
  stepSolution(event.key === "ArrowLeft" ? -1 : 1);
}

// Offer the puzzles, if there are any.
export async function initPuzzles() {
  $("mode-analyze").onclick = closePuzzles;
  $("mode-puzzles").onclick = openPuzzles;
  $("pz-mode-solve").onclick = switchToTrainer;
  $("pz-mode-storm").onclick = switchToStorm;
  $("pz-next").onclick = () => (mode === "storm-review" ? closeStormReview() : next());
  $("pz-skip").onclick = next;
  $("pz-prev").onclick = goBack;
  $("pz-hint").onclick = giveHint;
  $("pz-solution").onclick = giveUp;
  $("pz-replay").onclick = replayInGame;
  $("pz-src-tactics").onclick = () => chooseSource("lichess");
  $("pz-src-mine").onclick = () => chooseSource("your_games");
  $("pz-weakness").onchange = next;
  $("pz-easier").onclick = () => chooseDifficulty("easier");
  $("pz-harder").onclick = () => chooseDifficulty("harder");
  $("pz-review-prev").onclick = () => stepSolution(-1);
  $("pz-review-next").onclick = () => stepSolution(1);
  initPuzzleCoach();
  initStorm();

  await loadPuzzleConfig();
  $("mode-switch").hidden = false;
  if (!puzzleConfig.enabled) {
    $("mode-puzzles").hidden = true;
    return false;
  }
  $("pz-src-mine").disabled = !puzzleConfig.has_engine; // it checks the moves
  $("pz-src-mine").title = puzzleConfig.has_engine
    ? "Practice positions from your own analysed games"
    : "Needs the chess engine (Stockfish) — unavailable";
  if (!puzzleConfig.has_engine) source = "lichess";
  showSource();
  initPuzzleStats(puzzleConfig);
  return true;
}
