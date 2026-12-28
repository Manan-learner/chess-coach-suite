// Interactive Learn tab: 7-track chess curriculum + all 3,733 Lichess CC0 ECO book openings
// with step-by-step exploration, bracketed plain-English notation, interactive drills, and Ask Coach.
import { getJson, postJson } from "./api.js";
import { refitBoard } from "./board-size.js";
import { arrow, chess, drawArrows, drawBoard, isPromotion } from "./board.js";
import { closeGamesDrawer, hasAccount, openLatestGame } from "./games-panel.js";
import { appMode, personalizeHistory, puzzleAnimations } from "./preferences.js";
import { celebrate, clearEffects, showMiss } from "./puzzle-effects.js";
import { game, showReviewScreen } from "./review-screen.js";
import { $, addMessage, escapeHtml, renderMarkdown, sleep } from "./util.js";
import { Chess } from "./vendor/chess.min.js";

let active = false;
let curriculum = null; // { tracks, total_lessons, progress, openings_summary }
let flatLessons = []; // [{ track, lesson, index }]
let currentIdx = 0;
let stepIdx = 0;
let viewMode = "catalog"; // "catalog" | "lesson" | "openings"

// Interactive lesson drill state
let stepState = "idle"; // "demo" | "open" | "busy" | "done"
let currentFen = "";
let drillPly = 0;
let activeSolutions = [];
let hintsUsed = 0;
let playToken = 0;
let chatState = { messages: [], session: null, busy: false };

// Book Openings Explorer & Drill state (3,733 ECO lines)
let opQuery = "";
let opVol = "";
let opOffset = 0;
let opTotal = 0;
let opItems = [];
let opLoaded = false;
let opSearchTimer = null;
let opDetail = null; // response from /api/learn/opening/{id}
let opPly = 0;
let opOrientation = "white";
let opDrillSide = null; // null | "white" | "black"
let opDrillState = "idle"; // "idle" | "open" | "busy" | "done"
let opHintsUsed = 0;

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
  const opCount = data.openings_summary?.total;
  if (opCount) {
    $("ln-view-openings").textContent = `Openings (${opCount.toLocaleString()})`;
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
  playToken += 1;
  viewMode = nextView;
  $("ln-view-catalog").classList.toggle("active", viewMode === "catalog");
  $("ln-view-lesson").classList.toggle("active", viewMode === "lesson");
  $("ln-view-openings").classList.toggle("active", viewMode === "openings");
  $("ln-catalog").hidden = viewMode !== "catalog";
  $("ln-lesson").hidden = viewMode !== "lesson";
  $("ln-openings").hidden = viewMode !== "openings";
  $("ln-chat").hidden = viewMode === "catalog" || (viewMode === "openings" && !opDetail);
  if (viewMode === "catalog") renderCatalog();
  if (viewMode === "openings" && !opLoaded) fetchOpenings(true);
}

// =====================================================================================================
// Curriculum Tracks & Interactive Lessons
// =====================================================================================================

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

function showFeedback(tone, markdownText, elId = "ln-feedback") {
  const el = $(elId);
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

function resetChat() {
  chatState = { messages: [], session: null, busy: false };
  renderChat();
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
  $("ln-next").textContent = isLastStep ? (hasNextLesson ? "Next Lesson →" : "✓ Course Complete") : "Next Step ›";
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
    if (token !== playToken || !active || viewMode !== "lesson") return;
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
  if (token === playToken && active && viewMode === "lesson" && step.arrows?.length) {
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
  resetChat();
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

async function handleLessonMove(from, to) {
  const entry = getEntry();
  const step = getStep();
  if (!entry || !step || step.type !== "try" || stepState !== "open") {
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

  const matching = activeSolutions.filter((seq) => seq[drillPly] === played.lan);
  if (!matching.length) {
    stepState = "busy";
    chess.load(played.after);
    drawBoard({ orientation, lastMove: [played.from, played.to], movable: false, animate: puzzleAnimations });
    showMiss(to);
    showFeedback("bad", `Not quite — **\`${played.san}\`** isn't the target move here. Try again or press **Hint**!`);
    await sleep(480);
    if (!active || viewMode !== "lesson") return;
    chess.load(currentFen);
    drawBoard({ orientation, lastMove: null, movable: true, animate: puzzleAnimations });
    stepState = "open";
    return;
  }

  activeSolutions = matching;
  currentFen = played.after;
  chess.load(currentFen);
  drawBoard({ orientation, lastMove: [played.from, played.to], movable: false, animate: puzzleAnimations });
  drawArrows([arrow(played.lan, "green")]);
  hintsUsed = 0;

  const chosen = matching[0];
  if (drillPly + 1 >= chosen.length) {
    stepState = "done";
    celebrate(to, "ok");
    showFeedback("ok", step.success || `**✓ Great move (\`${played.san}\`)!**`);
    renderLessonChrome();
    if (stepIdx === entry.lesson.steps.length - 1) markCurrentLessonDone();
    return;
  }

  stepState = "busy";
  showFeedback("info", `**✓ Good (\`${played.san}\`)!** Keep going…`);
  await sleep(420);
  if (!active || viewMode !== "lesson") return;
  const replyUci = chosen[drillPly + 1];
  const oppMove = new Chess(currentFen).move(replyUci);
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
    loadStep(getEntry().lesson.steps.length - 1);
  }
}

async function goNext() {
  const entry = getEntry();
  if (!entry) return;
  if (stepIdx < entry.lesson.steps.length - 1) return loadStep(stepIdx + 1);
  await markCurrentLessonDone();
  if (currentIdx < flatLessons.length - 1) openLessonByIndex(currentIdx + 1, true);
  else setView("catalog");
}

// =====================================================================================================
// All 3,733 Lichess CC0 ECO Book Openings — Explorer & Interactive Drill
// =====================================================================================================

async function fetchOpenings(reset = true) {
  if (reset) {
    opOffset = 0;
    opItems = [];
  }
  const qs = new URLSearchParams({
    q: opQuery,
    vol: opVol,
    limit: "60",
    offset: String(opOffset),
  });
  const res = await getJson("/api/learn/openings?" + qs).catch(() => null);
  if (!res) {
    $("ln-op-meta").textContent = "Couldn't load book openings.";
    return;
  }
  opLoaded = true;
  opTotal = res.total || 0;
  opItems = reset ? (res.items || []) : opItems.concat(res.items || []);
  opOffset = opItems.length;
  renderOpeningsList(res.catalog_total || opTotal);
}

function renderOpeningsList(catalogTotal) {
  const practiced = new Set(curriculum?.progress?.openings_practiced || []);
  $("ln-op-meta").textContent =
    opQuery || opVol
      ? `Showing ${opItems.length} of ${opTotal.toLocaleString()} matches (${catalogTotal.toLocaleString()} total book openings)`
      : `Showing ${opItems.length} of ${catalogTotal.toLocaleString()} official ECO book openings (A00–E99)`;
  const list = $("ln-op-list");
  if (!opItems.length) {
    list.innerHTML = `<p class="muted">No openings match "${escapeHtml(opQuery)}".</p>`;
  } else {
    list.innerHTML = opItems.map((o) => {
      const done = practiced.has(o.id);
      return (
        `<button type="button" class="ln-op-row${done ? " done" : ""}" data-opening-id="${escapeHtml(o.id)}">` +
          `<span class="ln-eco-badge">${escapeHtml(o.eco)}</span>` +
          `<span class="ln-row-text">` +
            `<span class="ln-row-title">${done ? "✓ " : ""}${escapeHtml(o.name)}</span>` +
            `<span class="ln-op-pgn-mini">${escapeHtml(o.pgn)}</span>` +
          `</span>` +
        `</button>`
      );
    }).join("");
  }
  $("ln-op-more").hidden = opItems.length >= opTotal;
}

function showOpeningsBrowse() {
  playToken += 1;
  opDetail = null;
  opDrillSide = null;
  opDrillState = "idle";
  $("ln-op-browse").hidden = false;
  $("ln-op-detail").hidden = true;
  $("ln-chat").hidden = true;
}

function renderOpeningStep(ply) {
  if (!opDetail) return;
  const maxPly = opDetail.steps.length - 1;
  opPly = Math.max(0, Math.min(maxPly, ply));
  const st = opDetail.steps[opPly];
  currentFen = st.fen;
  chess.load(currentFen);
  const canMove = Boolean(opDrillSide && opDrillState === "open");
  drawBoard({ orientation: opOrientation, lastMove: st.last_move, movable: canMove, animate: puzzleAnimations });
  drawArrows(!opDrillSide && st.uci ? [arrow(st.uci, "green")] : []);

  if (st.ply === 0) {
    $("ln-op-curmove").innerHTML = `<b>Starting position</b> · ${opDetail.plies} book half-moves`;
  } else {
    $("ln-op-curmove").innerHTML =
      `Move <b>${st.ply} / ${maxPly}</b>: <code>${escapeHtml(st.label)}</code> <span>(${escapeHtml(st.plain)})</span>`;
  }
  $("ln-op-prev").disabled = opPly === 0 || Boolean(opDrillSide);
  $("ln-op-next").disabled = opPly === maxPly || Boolean(opDrillSide);
  $("ln-op-next").textContent = "Next ›";

  const drilling = Boolean(opDrillSide);
  $("ln-op-play").hidden = drilling;
  $("ln-op-drill-w").hidden = drilling;
  $("ln-op-drill-b").hidden = drilling;
  $("ln-op-hint").hidden = !drilling || opDrillState === "done";
  $("ln-op-show").hidden = !drilling || opDrillState === "done";
  $("ln-op-stop-drill").hidden = !drilling;
}

async function openOpeningDetail(openingId, autoPlay = true) {
  playToken += 1;
  const token = playToken;
  const data = await getJson(`/api/learn/opening/${encodeURIComponent(openingId)}`).catch(() => null);
  if (!data || !data.steps) return;
  opDetail = data;
  opDrillSide = null;
  opDrillState = "idle";
  opOrientation = "white";
  resetChat();
  showFeedback("", "", "ln-op-feedback");

  $("ln-op-browse").hidden = true;
  $("ln-op-detail").hidden = false;
  $("ln-chat").hidden = false;

  $("ln-op-eco").textContent = data.eco;
  $("ln-op-name").textContent = data.name;
  $("ln-op-pgn").textContent = data.pgn;

  const parentBtn = $("ln-op-parent");
  if (data.parent) {
    parentBtn.hidden = false;
    parentBtn.textContent = `↑ ${data.parent.eco} ${data.parent.name}`;
    parentBtn.dataset.openingId = data.parent.id;
  } else {
    parentBtn.hidden = true;
  }

  const conts = data.continuations || [];
  $("ln-op-conts-wrap").hidden = !conts.length;
  $("ln-op-conts").innerHTML = conts.map((c) => (
    `<button type="button" class="ln-cont-btn" data-opening-id="${escapeHtml(c.id)}">` +
      `<span class="ln-eco-badge">${escapeHtml(c.eco)}</span> ${escapeHtml(c.name)}` +
    `</button>`
  )).join("");

  if (autoPlay) {
    await animateOpeningLine(token);
  } else {
    renderOpeningStep(data.steps.length - 1);
  }
}

async function animateOpeningLine(token) {
  if (!opDetail) return;
  renderOpeningStep(0);
  await sleep(320);
  for (let i = 1; i < opDetail.steps.length; i++) {
    if (token !== playToken || !active || viewMode !== "openings" || opDrillSide) return;
    renderOpeningStep(i);
    await sleep(520);
  }
}

async function startOpeningDrill(side) {
  if (!opDetail || !opDetail.ucis?.length) return;
  playToken += 1;
  opDrillSide = side;
  opOrientation = side;
  opHintsUsed = 0;
  opDrillState = "busy";
  showFeedback("info", `**Practice as ${side === "white" ? "White" : "Black"}:** Play the book moves for **${opDetail.name}** from Move 1!`);
  renderOpeningStep(0);

  if (side === "black") {
    // Auto-play White's Move 1 so Black moves immediately
    await sleep(380);
    if (!opDetail || opDrillSide !== "black") return;
    opDrillState = "open";
    renderOpeningStep(1);
    if (opDetail.steps.length <= 2) {
      // Only 1 ply opening (e.g. 1. e4)
      opDrillState = "done";
      renderOpeningStep(1);
      showFeedback("ok", "This book line ends after White's first move — pick a deeper variation below to drill as Black!", "ln-op-feedback");
    }
  } else {
    opDrillState = "open";
    renderOpeningStep(0);
  }
}

function stopOpeningDrill() {
  opDrillSide = null;
  opDrillState = "idle";
  showFeedback("", "", "ln-op-feedback");
  if (opDetail) renderOpeningStep(opPly);
}

async function markOpeningPracticed(openingId) {
  if (!curriculum) return;
  const arr = curriculum.progress.openings_practiced || (curriculum.progress.openings_practiced = []);
  if (!arr.includes(openingId)) arr.push(openingId);
  const res = await postJson("/api/learn/opening/complete", { opening_id: openingId }).catch(() => null);
  if (res?.progress) curriculum.progress = res.progress;
}

async function handleOpeningDrillMove(from, to) {
  if (!opDetail || !opDrillSide || opDrillState !== "open") {
    chess.load(currentFen);
    drawBoard({ orientation: opOrientation, movable: opDrillState === "open", animate: false });
    return;
  }
  const expectedStep = opDetail.steps[opPly + 1];
  if (!expectedStep) return;

  const uci = from + to + (isPromotion(from, to) ? "q" : "");
  const test = new Chess(currentFen);
  let played;
  try {
    played = test.move(uci);
  } catch (_) {
    played = null;
  }
  if (!played) {
    chess.load(currentFen);
    drawBoard({ orientation: opOrientation, movable: true, animate: false });
    return;
  }

  if (played.lan !== expectedStep.uci) {
    opDrillState = "busy";
    chess.load(played.after);
    drawBoard({ orientation: opOrientation, lastMove: [played.from, played.to], movable: false, animate: puzzleAnimations });
    showMiss(to);
    showFeedback(
      "bad",
      `Not the book move — **\`${played.san}\`** leaves **${opDetail.name}**. Try again or click **Hint**!`,
      "ln-op-feedback"
    );
    await sleep(480);
    if (!active || !opDrillSide) return;
    opDrillState = "open";
    renderOpeningStep(opPly);
    return;
  }

  // Matched the book move!
  opHintsUsed = 0;
  opDrillState = "busy";
  opPly += 1;
  renderOpeningStep(opPly);
  drawArrows([arrow(played.lan, "green")]);

  const maxPly = opDetail.steps.length - 1;
  if (opPly >= maxPly) {
    opDrillState = "done";
    celebrate(to, "ok");
    showFeedback("ok", `**✓ Book line mastered!** You played **${opDetail.eco} ${opDetail.name}** cleanly.`, "ln-op-feedback");
    renderOpeningStep(opPly);
    markOpeningPracticed(opDetail.id);
    return;
  }

  // Auto-play opponent's next book reply
  showFeedback("info", `**✓ \`${expectedStep.label}\`** (${expectedStep.plain})!`, "ln-op-feedback");
  await sleep(400);
  if (!active || !opDrillSide) return;
  opPly += 1;
  if (opPly >= maxPly) {
    opDrillState = "done";
    renderOpeningStep(opPly);
    celebrate(opDetail.steps[opPly].uci.slice(2, 4), "ok");
    showFeedback("ok", `**✓ Book line mastered!** You completed **${opDetail.eco} ${opDetail.name}**.`, "ln-op-feedback");
    markOpeningPracticed(opDetail.id);
  } else {
    opDrillState = "open";
    renderOpeningStep(opPly);
  }
}

function giveOpeningHint() {
  if (!opDetail || !opDrillSide || opDrillState !== "open") return;
  const nextStep = opDetail.steps[opPly + 1];
  if (!nextStep?.uci) return;
  opHintsUsed += 1;
  if (opHintsUsed === 1) {
    drawArrows([{ orig: nextStep.uci.slice(0, 2), brush: "blue" }]);
    showFeedback("info", `Move the piece on **${nextStep.uci.slice(0, 2)}** (click Hint again for the exact arrow).`, "ln-op-feedback");
  } else {
    drawArrows([arrow(nextStep.uci, "green")]);
    showFeedback("info", `Book move: **\`${nextStep.label}\`** (${nextStep.plain}).`, "ln-op-feedback");
  }
}

async function showOpeningNextMove() {
  if (!opDetail || !opDrillSide || opDrillState !== "open") return;
  const nextStep = opDetail.steps[opPly + 1];
  if (!nextStep?.uci) return;
  await handleOpeningDrillMove(nextStep.uci.slice(0, 2), nextStep.uci.slice(2, 4));
}

// =====================================================================================================
// Shared Ask Coach + Public Lifecycle Hooks
// =====================================================================================================

async function askCoach(event) {
  event.preventDefault();
  if (chatState.busy || !currentFen) return;
  const input = $("ln-chat-input");
  const defaultQ = viewMode === "openings" && opDetail
    ? `Explain the main plan and ideas of ${opDetail.eco} ${opDetail.name} in this position.`
    : "Explain this position simply and what I should focus on.";
  const question = input.value.trim() || defaultQ;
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

export function playLearnMove(from, to) {
  if (!active) return;
  if (viewMode === "openings") return handleOpeningDrillMove(from, to);
  if (viewMode === "lesson") return handleLessonMove(from, to);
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
  if (flatLessons.length && viewMode === "catalog") {
    const entry = getEntry();
    const firstStep = entry.lesson.steps[0];
    currentFen = firstStep.fen;
    chess.load(currentFen);
    drawBoard({ orientation: entry.lesson.orientation || "white", movable: false, animate: false });
    drawArrows(firstStep.arrows || []);
  }
  setView(viewMode);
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
  if (!active) return;
  if (viewMode === "lesson") {
    if (event.key === "ArrowLeft") { event.preventDefault(); goPrev(); }
    else if (event.key === "ArrowRight") { event.preventDefault(); goNext(); }
  } else if (viewMode === "openings" && opDetail && !opDrillSide) {
    if (event.key === "ArrowLeft") { event.preventDefault(); renderOpeningStep(opPly - 1); }
    else if (event.key === "ArrowRight") { event.preventDefault(); renderOpeningStep(opPly + 1); }
  }
}

export function initLearn({ closePuzzles } = {}) {
  if (closePuzzles) _closePuzzlesHook = closePuzzles;
  $("mode-learn").onclick = openLearn;
  $("ln-view-catalog").onclick = () => setView("catalog");
  $("ln-view-lesson").onclick = () => { setView("lesson"); loadStep(stepIdx); };
  $("ln-view-openings").onclick = () => {
    setView("openings");
    if (opDetail) renderOpeningStep(opPly);
  };

  // Curriculum listeners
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

  // Book Openings listeners
  $("ln-op-search").addEventListener("input", (e) => {
    opQuery = e.target.value.trim();
    clearTimeout(opSearchTimer);
    opSearchTimer = setTimeout(() => fetchOpenings(true), 160);
  });
  $("ln-op-vols").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-vol]");
    if (!btn) return;
    opVol = btn.dataset.vol;
    $("ln-op-vols").querySelectorAll(".ln-vol").forEach((b) => b.classList.toggle("active", b === btn));
    fetchOpenings(true);
  });
  $("ln-op-chips").addEventListener("click", (e) => {
    const chip = e.target.closest("[data-q]");
    if (!chip) return;
    opQuery = chip.dataset.q;
    $("ln-op-search").value = opQuery;
    fetchOpenings(true);
  });
  $("ln-op-list").addEventListener("click", (e) => {
    const row = e.target.closest("[data-opening-id]");
    if (row) openOpeningDetail(row.dataset.openingId, true);
  });
  $("ln-op-more").onclick = () => fetchOpenings(false);
  $("ln-op-back").onclick = showOpeningsBrowse;
  $("ln-op-parent").onclick = () => {
    const pid = $("ln-op-parent").dataset.openingId;
    if (pid) openOpeningDetail(pid, false);
  };
  $("ln-op-conts").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-opening-id]");
    if (btn) openOpeningDetail(btn.dataset.openingId, true);
  });
  $("ln-op-play").onclick = () => { playToken += 1; animateOpeningLine(playToken); };
  $("ln-op-flip").onclick = () => {
    opOrientation = opOrientation === "white" ? "black" : "white";
    renderOpeningStep(opPly);
  };
  $("ln-op-prev").onclick = () => renderOpeningStep(opPly - 1);
  $("ln-op-next").onclick = () => renderOpeningStep(opPly + 1);
  $("ln-op-drill-w").onclick = () => startOpeningDrill("white");
  $("ln-op-drill-b").onclick = () => startOpeningDrill("black");
  $("ln-op-hint").onclick = giveOpeningHint;
  $("ln-op-show").onclick = showOpeningNextMove;
  $("ln-op-stop-drill").onclick = stopOpeningDrill;

  $("ln-chat-form").onsubmit = askCoach;
}
