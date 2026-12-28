// The coach for a finished puzzle: instant Stockfish + move_coach breakdown, optional deeper AI take,
// interactive future-moves / refutation board playback, and follow-up chat.
import { postJson } from "./api.js";
import { personalizeHistory } from "./preferences.js";
import { isShown, puzzle, showPuzzle, startSolutionPlayback } from "./puzzle.js";
import { $ } from "./util.js";

export function applyInstantExplanation(p, res) {
  if (!p || !res || res.error) return;
  const startFen = res.refutation_from_fen || res.chat_fen || p.solve_fen || p.fen;
  p.explanation = {
    text: res.answer || "",
    mode: res.mode || "instant",
    bestSan: res.best_san || null,
    playedSan: res.played_san || p.played_san || null,
    bestLine: res.best_line_uci?.length
      ? { from: startFen, ucis: res.best_line_uci, sans: res.best_line_san || [] }
      : null,
    refutationLine: res.refutation_line_uci?.length
      ? { from: startFen, ucis: res.refutation_line_uci, sans: res.refutation_line_san || [] }
      : null,
  };
  p.chat = Object.assign(p.chat || { messages: [] }, {
    session: res.session_id || null,
    fen: res.chat_fen || startFen,
  });
}

export async function explainNow(targetPuzzle = puzzle, mode = "instant") {
  const p = targetPuzzle;
  if (!p) return;
  const prev = p.explanation;
  p.explanation = {
    text: mode === "ai" ? "Asking AI coach for a deeper take…" : "Loading breakdown…",
    muted: true,
    pending: true,
    mode,
  };
  showPuzzle(p);
  const res = await postJson("/api/puzzle/explain", {
    id: p.id,
    outcome: p.outcome || "failed",
    your_move: p.your_move,
    mode,
  }).catch(() => null);
  if (!res || res.error) {
    // If an optional deeper AI take fails, keep any instant explanation we already had.
    if (mode === "ai" && prev && !prev.muted) {
      p.explanation = prev;
      p.status = res?.error || "Deeper AI take unavailable right now.";
    } else {
      p.explanation = { text: res?.error || "Explanation failed — try again.", muted: true };
    }
    return showPuzzle(p);
  }
  // Preserve interactive playback lines if upgrading from instant -> AI prose.
  if (mode === "ai" && prev) {
    res.best_line_uci = res.best_line_uci || prev.bestLine?.ucis;
    res.best_line_san = res.best_line_san || prev.bestLine?.sans;
    res.refutation_line_uci = res.refutation_line_uci || prev.refutationLine?.ucis;
    res.refutation_line_san = res.refutation_line_san || prev.refutationLine?.sans;
    res.refutation_from_fen = res.refutation_from_fen || prev.refutationLine?.from || prev.bestLine?.from;
    res.best_san = res.best_san || prev.bestSan;
    res.played_san = res.played_san || prev.playedSan;
  }
  applyInstantExplanation(p, res);
  showPuzzle(p);
}

async function onExplainClick() {
  const p = puzzle;
  if (!p) return;
  const alreadyInstant = p.explanation && !p.explanation.muted && !p.explanation.pending && p.explanation.mode === "instant";
  await explainNow(p, alreadyInstant ? "ai" : "instant");
}

function onExplainOutClick(event) {
  const btn = event.target.closest("[data-play-line]");
  if (!btn || !puzzle?.explanation) return;
  const which = btn.dataset.playLine;
  const p = puzzle;
  if (which === "best" && p.explanation.bestLine) {
    p.activeLine = "best";
    showPuzzle(p);
    startSolutionPlayback(p, {
      line: p.explanation.bestLine,
      animate: true,
      brush: "green",
      labelPrefix: "Best line",
      activeLine: "best",
    });
  } else if (which === "refutation" && p.explanation.refutationLine) {
    p.activeLine = "refutation";
    showPuzzle(p);
    startSolutionPlayback(p, {
      line: p.explanation.refutationLine,
      animate: true,
      brush: "refutation",
      labelPrefix: "Refutation",
      activeLine: "refutation",
    });
  }
}

async function ask(event) {
  event.preventDefault();
  const p = puzzle;
  const { chat } = p;
  if (!chat || chat.busy) return;
  const question = $("pz-chat-input").value.trim() || "Can you explain that a bit more?";
  $("pz-chat-input").value = "";
  chat.busy = true;
  chat.messages.push({ from: "user", text: question }, { from: "bot pending", text: "Analyzing the position…" });
  showPuzzle(p);
  const res = await postJson("/api/chat", {
    question,
    fen: chat.fen,
    last_move: p.own ? p.played_uci : p.your_move, // the move in question, if there is one
    session_id: chat.session,
    use_profile: personalizeHistory,
  }).catch((error) => ({ error: "Request failed: " + error }));
  chat.busy = false;
  chat.messages.pop();
  chat.messages.push(res.error ? { from: "bot err", text: res.error } : { from: "bot", text: res.answer || "(no answer)" });
  chat.session = res.session_id || chat.session;
  showPuzzle(p);
  if (isShown(p)) $("pz-chat-input").focus();
}

export function initPuzzleCoach() {
  $("pz-explain").onclick = onExplainClick;
  $("pz-explain-out").addEventListener("click", onExplainOutClick);
  $("pz-chat-form").onsubmit = ask;
}
