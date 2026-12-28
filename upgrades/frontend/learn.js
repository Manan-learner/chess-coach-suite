// Interactive Learn tab: 7-track chess curriculum (Fundamentals, Opening Classics, Tactics,
// Checkmate Patterns, Endgames, Immortal Classic Master Games, and Habit Fixes) on the shared board.
import { getJson, postJson } from "./api.js";
import { refitBoard } from "./board-size.js";
import { arrow, chess, drawArrows, drawBoard, isPromotion } from "./board.js";
import { closeGamesDrawer, hasAccount, openLatestGame } from "./games-panel.js";
import { personalizeHistory, appMode, puzzleAnimations } from "./preferences.js";
import { celebrate, clearEffects, showMiss } from "./puzzle-effects.js";
import { game, showReviewScreen } from "./review-screen.js";
import { $, addMessage, escapeHtml, renderMarkdown, sleep } from "./util.js";
import { Chess } from "./vendor/chess.min.js";

let active = false;
let curriculum = null; // { tracks, total_lessons, progress }
let flatLessons = []; // [{ track, lesson, index }]
let currentIdx = 0;
let stepIdx = 0;
let viewMode = "catalog"; // "catalog" | "lesson"

// Interactive drill state for the active step
let stepState = "idle"; // "demo" | "open" | "busy" | "done"
let currentFen = "";
let drillPly = 0;
let activeSolutions = [];
let hintsUsed = 0;
let playToken = 0; // cancels overlapping demo animations
let chatState = { messages: [], session: null, busy: false };

let _closePuzzlesHook = () => {};

export const learnOpen = () => active;

function getEntry() {
  return flatLessons[currentIdx] || null;
}

function getStep() {
  const entry = getEntry();
  return entry?.lesson?.steps?.[stepIdx] || null;
}

async function ensureCurriculum() {
  if (curriculum) return curriculum;
  const data = await getJson("/api/learn/curriculum").catch(() => null);
  if (!data || !data.tracks) return null;
  curriculum = data;
  flatLessons = [];
  for (const track of data.tracks) {
    for (const lesson of track.lessons) {
      flatLessons.push({ track, lesson, index: flatLessons.length });
    }
  }
  const lastId = data.progress?.last_lesson;
  if (lastId) {
    const found = flatLessons.findIndex((e) => e.lesson.id === lastId);
    if (found >= 0) currentIdx = found;
  }
  return curriculum;
}

function updateProgressUI() {
  if (!curriculum) return;
  const done = (curriculum.progress?.completed || []).length;
  const total = curriculum.total_lessons || flatLessons.length || 1;
  $("ln-prog-pill").textContent = `${done} / ${total} ✓`;
  $("ln-prog-fill").style.width = `${Math.round((100 * done) / total)}%`;
}

function setView(nextView) {
  viewMode = nextView;
  $("ln-view-catalog").classList.toggle("active", viewMode === "catalog");
  $("ln-view-lesson").classList.toggle("active", viewMode === "lesson");
  $("ln-catalog").hidden = viewMode !== "catalog";
  $("ln-lesson").hidden = viewMode !== "lesson";
  if (viewMode === "catalog") renderCatalog();
}

function renderCatalog() {
  const box = $("ln-catalog");
  if (!curriculum) {
    box.innerHTML = `<p class="muted">Loading curriculum…</p>`;
    return;
  }
  const completedSet = new Set(curriculum.progress?.completed || []);
  const curId = getEntry()?.lesson?.id;
  box.innerHTML = curriculum.tracks.map((tr) => {
    const trDone = tr.lessons.filter((l) => completedSet.has(l.id)).length;
    const rows = tr.lessons.map((l) => {
      const done = completedSet.has(l.id);
      const isCur = l.id === curId;
      return (
        `<button type="button" class="ln-lesson-row${done ? " done" : ""}${isCur ? " current" : ""}" data-lesson-id="${escapeHtml(l.id)}">` +
          `<span class="ln-row-mark">${done ? "✓" : isCur ? "▶" : "○"}</span>` +
          `<span class="ln-row-text">` +
            `<span class="ln-row-title">${escapeHtml(l.title)}</span>` +
            `<span class="ln-row-sub">${escapeHtml(l.summary)}</span>` +
          `</span>` +
        `</button>`
      );
    }).join("");
    return (
      `<section class="ln-track-card">` +
        `<div class="ln-track-head">` +
          `<div><div class="ln-track-title">${escapeHtml(tr.title)}</div>` +
          `<div class="ln-track-sub">${escapeHtml(tr.subtitle)}</div></div>` +
          `<span class="ln-track-count">${trDone}/${tr.lessons.length}</span>` +
        `</div>` +
        `<div class="ln-track-list">${rows}</div>` +
      `</section>`
    );
  }).join("");
}

function showFeedback(tone, markdownText) {
  const el = $("ln-feedback");
  if (!markdownText) {
    el.hidden = true;
    el.innerHTML = "";
    el.className = "ln-feedback";
    return;
  }
  el.hidden = false;
  el.className = `ln-feedback ${tone}`;
  el.innerHTML = renderMarkdown(markdownText);
}

function renderChat() {
  const box = $("ln-chat-messages");
  box.replaceChildren();
  for (const { from, text } of chatState.messages) addMessage(box, from, text);
  $("ln-chat-send").disabled = !!chatState.busy;
}

function renderLessonChrome() {
  const entry = getEntry();
  const step = getStep();
  if (!entry || !step) return;
  const totalSteps = entry.lesson.steps.length;
  $("ln-track-label").textContent = entry.track.title;
  $("ln-step-counter").textContent = `Step ${stepIdx + 1} / ${totalSteps}`;
  $("ln-title").textContent = entry.lesson.title;
  $("ln-dots").innerHTML = entry.lesson.steps.map((s, i) => {
    const cls = i === stepIdx ? "active" : i < stepIdx ? "done" : "";
    const kind = s.type === "try" ? "Drill" : "Lesson";
    return `<button type="button" class="ln-dot ${cls}" data-step-idx="${i}" title="Step ${i + 1}: ${kind}"></button>`;
  }).join("");

  $("ln-step-head").textContent = step.heading || (step.type === "try" ? "Your Turn" : "Concept");
  const bodyMd = step.type === "try" ? (step.prompt || "") : (step.text || "");
  $("ln-step-body").innerHTML = renderMarkdown(bodyMd);

  const isTry = step.type === "try";
  const hasDemoMoves = !isTry && (step.play_ucis?.length || 0) > 0;
  $("ln-replay-demo").hidden = !hasDemoMoves;
  $("ln-hint").hidden = !isTry || stepState === "done";
  $("ln-show-move").hidden = !isTry || stepState === "done";
  $("ln-drill-actions").hidden = !(hasDemoMoves || (isTry && stepState !== "done"));

  $("ln-prev").disabled = stepIdx === 0 && currentIdx === 0;
  const isLastStep = stepIdx === totalSteps - 1;
  const hasNextLesson = currentIdx < flatLessons.length - 1;
  if (isLastStep && hasNextLesson) {
    $("ln-next").textContent = "Next Lesson →";
    $("ln-next").disabled = false;
  } else if (isLastStep) {
    $("ln-next").textContent = "✓ Course Complete";
    $("ln-next").disabled = false;
  } else {
    $("ln-next").textContent = "Next Step ›";
    $("ln-next").disabled = false;
  }
}

async function runDemoAnimation(step, token, orientation) {
  const moves = step.play_ucis || [];
  if (!moves.length) return;
  const b = new Chess(step.fen);
  chess.load(step.fen);
  drawBoard({ orientation, lastMove: null, movable: false, animate: false });
  drawArrows([]);
  await sleep(420);
  for (const uci of moves) {
    if (token !== playToken || !active) return;
    let moved;
    try {
      moved = b.move(uci);
    } catch (_) {
      break;
    }
    if (!moved) break;
    currentFen = b.fen();
    chess.load(currentFen);
    drawBoard({ orientation, lastMove: [moved.from, moved.to], movable: false, animate: puzzleAnimations });
    drawArrows([arrow(uci, "green")]);
    await sleep(620);
  }
  if (token === playToken && active && step.arrows?.length) {
    drawArrows(step.arrows);
  }
}

async function loadStep(newStepIdx) {
  const entry = getEntry();
  if (!entry) return;
  playToken += 1;
  const token = playToken;
  clearEffects();

  stepIdx = Math.max(0, Math.min(entry.lesson.steps.length - 1, newStepIdx));
  const step = getStep();
  const orientation = step.orientation || entry.lesson.orientation || "white";
  currentFen = step.fen;
  drillPly = 0;
  hintsUsed = 0;
  chatState = { messages: [], session: null, busy: false };
  renderChat();
  showFeedback("", "");

  chess.load(currentFen);
  if (step.type === "try") {
    stepState = "open";
    activeSolutions = (step.solutions || []).map((seq) => [...seq]);
    drawBoard({ orientation, lastMove: null, movable: true, animate: puzzleAnimations });
    drawArrows(step.arrows || []);
    renderLessonChrome();
  } else {
    stepState = "demo";
    activeSolutions = [];
    drawBoard({ orientation, lastMove: null, movable: false, animate: puzzleAnimations });
    drawArrows(step.arrows || []);
    renderLessonChrome();
    if (step.play_ucis?.length) {
      runDemoAnimation(step, token, orientation);
    }
  }
}

function openLessonByIndex(idx, showLessonView = true) {
  if (!flatLessons.length) return;
  currentIdx = Math.max(0, Math.min(flatLessons.length - 1, idx));
  const entry = getEntry();
  if (showLessonView) setView("lesson");
  postJson("/api/learn/visit", { lesson_id: entry.lesson.id }).catch(() => {});
  loadStep(0);
}

async function markCurrentLessonDone() {
  const entry = getEntry();
  if (!entry || !curriculum) return;
  if (!curriculum.progress.completed.includes(entry.lesson.id)) {
    curriculum.progress.completed.push(entry.lesson.id);
    updateProgressUI();
  }
  const res = await postJson("/api/learn/complete", { lesson_id: entry.lesson.id }).catch(() => null);
  if (res?.progress) {
    curriculum.progress = res.progress;
    updateProgressUI();
  }
}

export async function playLearnMove(from, to) {
  const entry = getEntry();
  const step = getStep();
  if (!active || !entry || !step || step.type !== "try" || stepState !== "open") {
    chess.load(currentFen);
    drawBoard({ movable: stepState === "open", animate: false });
    return;
  }

  const orientation = step.orientation || entry.lesson.orientation || "white";
  const uci = from + to + (isPromotion(from, to) ? "q" : "");
  const testBoard = new Chess(currentFen);
  let played;
  try {
    played = testBoard.move(uci);
  } catch (_) {
    played = null;
  }
  if (!played) {
    chess.load(currentFen);
    drawBoard({ orientation, movable: true, animate: false });
    return;
  }

  // Match against any accepted solution sequence at `drillPly`
  const matching = activeSolutions.filter((seq) => seq[drillPly] === played.lan);
  if (!matching.length) {
    stepState = "busy";
    chess.load(played.after);
    drawBoard({ orientation, lastMove: [played.from, played.to], movable: false, animate: puzzleAnimations });
    showMiss(to);
    showFeedback("bad", `Not quite — **\`${played.san}\`** isn't the target move here. Try again or press **Hint**!`);
    await sleep(480);
    if (!active) return;
    chess.load(currentFen);
    drawBoard({ orientation, lastMove: null, movable: true, animate: puzzleAnimations });
    stepState = "open";
    return;
  }

  // Correct move!
  activeSolutions = matching;
  currentFen = played.after;
  chess.load(currentFen);
  drawBoard({ orientation, lastMove: [played.from, played.to], movable: false, animate: puzzleAnimations });
  drawArrows([arrow(played.lan, "green")]);
  hintsUsed = 0;

  // Check if more moves remain in the sequence (opponent reply + follow-up)
  const chosen = matching[0];
  if (drillPly + 1 >= chosen.length) {
    stepState = "done";
    celebrate(to, "ok");
    showFeedback("ok", step.success || `**✓ Great move (\`${played.san}\`)!**`);
    renderLessonChrome();
    if (stepIdx === entry.lesson.steps.length - 1) {
      markCurrentLessonDone();
    }
    return;
  }

  // Play opponent's automatic reply
  stepState = "busy";
  showFeedback("info", `**✓ Good (\`${played.san}\`)!** Keep going…`);
  await sleep(420);
  if (!active) return;
  const replyUci = chosen[drillPly + 1];
  const oppBoard = new Chess(currentFen);
  const oppMove = oppBoard.move(replyUci);
  if (oppMove) {
    currentFen = oppMove.after;
    chess.load(currentFen);
    drawBoard({ orientation, lastMove: [oppMove.from, oppMove.to], movable: true, animate: puzzleAnimations });
    drawArrows([]);
    drillPly += 2;
    if (drillPly >= chosen.length) {
      stepState = "done";
      celebrate(oppMove.to, "ok");
      showFeedback("ok", step.success || "**✓ Completed!**");
      renderLessonChrome();
      if (stepIdx === entry.lesson.steps.length - 1) markCurrentLessonDone();
    } else {
      stepState = "open";
    }
  }
}

function giveLearnHint() {
  const step = getStep();
  if (!step || step.type !== "try" || stepState !== "open" || !activeSolutions.length) return;
  const expected = activeSolutions[0][drillPly];
  if (!expected) return;
  hintsUsed += 1;
  if (hintsUsed === 1) {
    drawArrows([{ orig: expected.slice(0, 2), brush: "blue" }]);
    showFeedback("info", step.hint || `Look closely at the piece on **${expected.slice(0, 2)}** (click Hint again for the exact arrow).`);
  } else {
    drawArrows([arrow(expected, "green")]);
    showFeedback("info", `Try moving **${expected.slice(0, 2)} → ${expected.slice(2, 4)}**! ${step.hint || ""}`);
  }
}

async function showLearnMove() {
  const entry = getEntry();
  const step = getStep();
  if (!entry || !step || step.type !== "try" || stepState === "done" || !activeSolutions.length) return;
  const orientation = step.orientation || entry.lesson.orientation || "white";
  const seq = activeSolutions[0];
  stepState = "busy";
  const b = new Chess(currentFen);
  for (let i = drillPly; i < seq.length; i++) {
    const uci = seq[i];
    let moved;
    try {
      moved = b.move(uci);
    } catch (_) {
      break;
    }
    if (!moved) break;
    currentFen = b.fen();
    chess.load(currentFen);
    drawBoard({ orientation, lastMove: [moved.from, moved.to], movable: false, animate: puzzleAnimations });
    drawArrows([arrow(uci, i % 2 === 0 ? "green" : "yellow")]);
    await sleep(540);
  }
  stepState = "done";
  showFeedback("info", step.success || "Solution shown — step forward when ready!");
  renderLessonChrome();
  if (stepIdx === entry.lesson.steps.length - 1) markCurrentLessonDone();
}

function goPrev() {
  if (stepIdx > 0) return loadStep(stepIdx - 1);
  if (currentIdx > 0) {
    currentIdx -= 1;
    const prevLesson = getEntry().lesson;
    loadStep(prevLesson.steps.length - 1);
  }
}

async function goNext() {
  const entry = getEntry();
  if (!entry) return;
  if (stepIdx < entry.lesson.steps.length - 1) {
    return loadStep(stepIdx + 1);
  }
  await markCurrentLessonDone();
  if (currentIdx < flatLessons.length - 1) {
    openLessonByIndex(currentIdx + 1, true);
  } else {
    setView("catalog");
  }
}

async function askCoach(event) {
  event.preventDefault();
  if (chatState.busy || !currentFen) return;
  const input = $("ln-chat-input");
  const question = input.value.trim() || "Explain this position simply and what I should focus on.";
  input.value = "";
  chatState.busy = true;
  chatState.messages.push({ from: "user", text: question }, { from: "bot pending", text: "Thinking…" });
  renderChat();
  const res = await postJson("/api/chat", {
    question,
    fen: currentFen,
    session_id: chatState.session,
    use_profile: personalizeHistory,
  }).catch((err) => ({ error: "Request failed: " + err }));
  chatState.busy = false;
  chatState.messages.pop();
  chatState.messages.push(
    res.error ? { from: "bot err", text: res.error } : { from: "bot", text: res.answer || "(no answer)" }
  );
  chatState.session = res.session_id || chatState.session;
  renderChat();
  if (active) input.focus();
}

export async function openLearn() {
  if (active) return;
  _closePuzzlesHook({ restoreReview: false });
  closeGamesDrawer();
  showReviewScreen(false);
  active = true;
  document.body.classList.add("learn-mode");
  $("learn-rail").hidden = false;
  $("mode-analyze").classList.remove("active");
  $("mode-puzzles").classList.remove("active");
  $("mode-learn").classList.add("active");
  refitBoard();

  await ensureCurriculum();
  updateProgressUI();
  renderCatalog();
  if (flatLessons.length) {
    const entry = getEntry();
    const firstStep = entry.lesson.steps[0];
    currentFen = firstStep.fen;
    chess.load(currentFen);
    drawBoard({ orientation: entry.lesson.orientation || "white", movable: false, animate: false });
    drawArrows(firstStep.arrows || []);
  }
  setView("catalog");
}

export function closeLearn({ restoreReview = true } = {}) {
  if (!active) return;
  playToken += 1;
  active = false;
  clearEffects();
  document.body.classList.remove("learn-mode");
  $("learn-rail").hidden = true;
  $("mode-learn").classList.remove("active");
  if (restoreReview) {
    $("mode-analyze").classList.add("active");
    refitBoard();
    showReviewScreen(true);
    if (!game && appMode && hasAccount()) openLatestGame();
  }
}

export function onLearnKey(event) {
  if (!active || viewMode !== "lesson") return;
  if (event.key === "ArrowLeft") {
    event.preventDefault();
    goPrev();
  } else if (event.key === "ArrowRight") {
    event.preventDefault();
    goNext();
  }
}

export function initLearn({ closePuzzles } = {}) {
  if (closePuzzles) _closePuzzlesHook = closePuzzles;
  $("mode-learn").onclick = openLearn;
  $("ln-view-catalog").onclick = () => setView("catalog");
  $("ln-view-lesson").onclick = () => {
    setView("lesson");
    loadStep(stepIdx);
  };
  $("ln-catalog").addEventListener("click", (e) => {
    const row = e.target.closest("[data-lesson-id]");
    if (!row) return;
    const idx = flatLessons.findIndex((x) => x.lesson.id === row.dataset.lessonId);
    if (idx >= 0) openLessonByIndex(idx, true);
  });
  $("ln-dots").addEventListener("click", (e) => {
    const dot = e.target.closest("[data-step-idx]");
    if (!dot) return;
    loadStep(Number(dot.dataset.stepIdx));
  });
  $("ln-replay-demo").onclick = () => {
    const entry = getEntry();
    const step = getStep();
    if (entry && step) {
      playToken += 1;
      runDemoAnimation(step, playToken, step.orientation || entry.lesson.orientation || "white");
    }
  };
  $("ln-hint").onclick = giveLearnHint;
  $("ln-show-move").onclick = showLearnMove;
  $("ln-prev").onclick = goPrev;
  $("ln-next").onclick = goNext;
  $("ln-chat-form").onsubmit = askCoach;
}
