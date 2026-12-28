(function () {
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

    const fsBtn = document.createElement("button");
    fsBtn.id = "ccs-fs-btn";
    fsBtn.type = "button";
    fsBtn.className = "ccs-fs-btn";
    fsBtn.title = "Toggle Full Screen with compact right dashboard";
    fsBtn.textContent = "⛶ Full Screen";
    fsBtn.addEventListener("click", () => toggleFullScreen());

    wrap.appendChild(selBoard);
    wrap.appendChild(selPieces);
    wrap.appendChild(fsBtn);
    actions.insertBefore(wrap, actions.firstChild);

    mountPuzzleTracker();
  }

  function updateFsButton() {
    const btn = document.getElementById("ccs-fs-btn");
    const on = document.body.classList.contains("ccs-fullscreen");
    if (btn) {
      btn.classList.toggle("active", on);
      btn.textContent = on ? "✕ Exit Full" : "⛶ Full Screen";
    }
    requestAnimationFrame(fitBoardToLockedHeight);
  }

  async function toggleFullScreen(force) {
    const want = typeof force === "boolean" ? force : !document.body.classList.contains("ccs-fullscreen");
    document.body.classList.toggle("ccs-fullscreen", want);
    localStorage.setItem("ccs_fullscreen", want ? "1" : "0");
    try {
      if (want && !document.fullscreenElement) {
        await document.documentElement.requestFullscreen();
      } else if (!want && document.fullscreenElement) {
        await document.exitFullscreen();
      }
    } catch (_) {}
    updateFsButton();
  }

  document.addEventListener("fullscreenchange", () => {
    if (!document.fullscreenElement && document.body.classList.contains("ccs-fullscreen")) {
      document.body.classList.remove("ccs-fullscreen");
      localStorage.setItem("ccs_fullscreen", "0");
      updateFsButton();
    } else {
      requestAnimationFrame(fitBoardToLockedHeight);
    }
  });

  async function updatePuzzleTracker() {
    const el = document.getElementById("ccs-pz-tracker");
    if (!el) return;
    try {
      const r = await fetch("/api/puzzle/state");
      if (!r.ok) return;
      const d = await r.json();
      if (typeof d.total_pool !== "number") return;
      el.innerHTML =
        `<span>Done <b class="done">${d.done_count.toLocaleString()}</b> ` +
        `(Solved <b>${d.solved_count.toLocaleString()}</b>)</span>` +
        `<span>Remaining <b class="rem">${d.remaining_count.toLocaleString()}</b></span>`;
    } catch (_) {}
  }

  function mountPuzzleTracker() {
    const rail = document.getElementById("puzzle-rail");
    if (!rail || document.getElementById("ccs-pz-tracker")) return;
    const stats = rail.querySelector(".pz-stats");
    const box = document.createElement("div");
    box.id = "ccs-pz-tracker";
    box.className = "ccs-pz-tracker";
    box.textContent = "Loading offline puzzle progress...";
    if (stats && stats.nextSibling) {
      rail.insertBefore(box, stats.nextSibling);
    } else {
      rail.prepend(box);
    }
    updatePuzzleTracker();
    setInterval(() => {
      if (document.body.classList.contains("puzzle-mode")) updatePuzzleTracker();
    }, 4000);
    const modePuzzles = document.getElementById("mode-puzzles");
    const modeAnalyze = document.getElementById("mode-analyze");
    const modeLearn = document.getElementById("mode-learn");
    if (modePuzzles) modePuzzles.addEventListener("click", () => {
      setTimeout(updatePuzzleTracker, 300);
      setTimeout(fitBoardToLockedHeight, 80);
      setTimeout(fitBoardToLockedHeight, 250);
    });
    if (modeAnalyze) modeAnalyze.addEventListener("click", () => {
      setTimeout(fitBoardToLockedHeight, 80);
      setTimeout(fitBoardToLockedHeight, 250);
    });
    if (modeLearn) modeLearn.addEventListener("click", () => {
      setTimeout(fitBoardToLockedHeight, 80);
      setTimeout(fitBoardToLockedHeight, 250);
    });
    initEqualHeightFit();
    startLiveCoachSync();
  }

  // Dynamically size --board-user so the ENTIRE chessboard + player bars + sync bar + coach banner
  // fits cleanly inside BOTH the locked height AND the dragged width of the left panel!
  function fitBoardToLockedHeight() {
    if (window.innerWidth <= 900) return;
    const col = document.querySelector(".board-col");
    if (!col) return;
    const colH = col.clientHeight;
    const colW = col.clientWidth;
    if (!colH || !colW) return;
    let chromeH = 24;
    for (const child of col.children) {
      if (child.classList.contains("board-wrap") || child.classList.contains("board-actions")) continue;
      if (child.hidden) continue;
      const r = child.getBoundingClientRect();
      if (r.height > 0) chromeH += r.height + 6;
    }
    const barW = (document.body.classList.contains("puzzle-mode") || document.body.classList.contains("learn-mode")) ? 0 : 32;
    const maxByH = Math.max(260, Math.floor((colH - chromeH) / 8) * 8);
    const maxByW = Math.max(260, Math.floor((colW - 26 - barW) / 8) * 8);
    const target = Math.min(maxByH, maxByW);
    document.body.style.setProperty("--board-user", `${target}px`);
    document.body.style.setProperty("--limit-board", `${target}px`);
    if (window.__ccsBoard && window.__ccsBoard.getGround) {
      try { window.__ccsBoard.getGround().redrawAll(); } catch (_) {}
    }
  }

  function mountResizableSplitters() {
    const main = document.querySelector("main");
    const boardCol = document.querySelector(".board-col");
    const historyCol = document.getElementById("history-col");
    const puzzleRail = document.getElementById("puzzle-rail");
    const learnRail = document.getElementById("learn-rail");
    const sideCol = document.querySelector(".side-col");
    if (!main || !boardCol || document.getElementById("ccs-split-left")) return;

    // Restore saved widths
    const savedL = localStorage.getItem("ccs_left_w");
    const savedR = localStorage.getItem("ccs_right_w");
    const savedPz = localStorage.getItem("ccs_pz_w");
    const defaultL = Math.round(Math.min(640, Math.max(420, window.innerWidth * 0.40)));
    document.documentElement.style.setProperty("--ccs-left-w", savedL ? `${savedL}px` : `${defaultL}px`);
    if (savedR) document.documentElement.style.setProperty("--ccs-right-w", `${savedR}px`);
    if (savedPz) document.documentElement.style.setProperty("--ccs-pz-w", `${savedPz}px`);

    const makeSplitter = (id, side) => {
      const el = document.createElement("div");
      el.id = id;
      el.className = "ccs-splitter";
      el.title = "Drag to resize panels (double-click to reset)";
      el.addEventListener("dblclick", () => {
        if (side === "left") {
          if (document.body.classList.contains("puzzle-mode") || document.body.classList.contains("learn-mode")) {
            localStorage.removeItem("ccs_pz_w");
            document.documentElement.style.removeProperty("--ccs-pz-w");
          } else if (document.body.classList.contains("ccs-fullscreen")) {
            document.documentElement.style.removeProperty("--ccs-fs-side-w");
          } else {
            localStorage.removeItem("ccs_left_w");
            const def = Math.round(Math.min(640, Math.max(420, window.innerWidth * 0.40)));
            document.documentElement.style.setProperty("--ccs-left-w", `${def}px`);
          }
        } else {
          localStorage.removeItem("ccs_right_w");
          document.documentElement.style.setProperty("--ccs-right-w", "330px");
        }
        requestAnimationFrame(fitBoardToLockedHeight);
      });
      el.addEventListener("pointerdown", (e) => {
        if (window.innerWidth <= 900) return;
        e.preventDefault();
        el.setPointerCapture(e.pointerId);
        el.classList.add("dragging");
        document.body.classList.add("ccs-resizing");
        const startX = e.clientX;
        const inPuzzle = document.body.classList.contains("puzzle-mode");
        const inLearn = document.body.classList.contains("learn-mode");
        const inFs = document.body.classList.contains("ccs-fullscreen");
        const startW = side === "left"
          ? (inPuzzle && puzzleRail
              ? puzzleRail.getBoundingClientRect().width
              : inLearn && learnRail
                ? learnRail.getBoundingClientRect().width
                : inFs && sideCol
                  ? sideCol.getBoundingClientRect().width
                  : boardCol.getBoundingClientRect().width)
          : (historyCol ? historyCol.getBoundingClientRect().width : 330);

        const onMove = (ev) => {
          const dx = ev.clientX - startX;
          if (side === "left") {
            if (inPuzzle || inLearn) {
              const nextPz = Math.round(Math.min(560, Math.max(260, startW - dx)));
              document.documentElement.style.setProperty("--ccs-pz-w", `${nextPz}px`);
              localStorage.setItem("ccs_pz_w", String(nextPz));
            } else if (inFs) {
              const nextSide = Math.round(Math.min(560, Math.max(260, startW - dx)));
              document.documentElement.style.setProperty("--ccs-fs-side-w", `${nextSide}px`);
            } else {
              const maxW = Math.max(360, window.innerWidth - 520);
              const nextW = Math.round(Math.min(maxW, Math.max(340, startW + dx)));
              document.documentElement.style.setProperty("--ccs-left-w", `${nextW}px`);
              localStorage.setItem("ccs_left_w", String(nextW));
            }
            requestAnimationFrame(fitBoardToLockedHeight);
          } else {
            const nextW = Math.round(Math.min(560, Math.max(220, startW - dx)));
            document.documentElement.style.setProperty("--ccs-right-w", `${nextW}px`);
            localStorage.setItem("ccs_right_w", String(nextW));
          }
        };
        const onUp = () => {
          el.classList.remove("dragging");
          document.body.classList.remove("ccs-resizing");
          el.removeEventListener("pointermove", onMove);
          el.removeEventListener("pointerup", onUp);
          el.removeEventListener("pointercancel", onUp);
        };
        el.addEventListener("pointermove", onMove);
        el.addEventListener("pointerup", onUp);
        el.addEventListener("pointercancel", onUp);
      });
      return el;
    };

    const splitLeft = makeSplitter("ccs-split-left", "left");
    boardCol.insertAdjacentElement("afterend", splitLeft);
    if (historyCol) {
      const splitRight = makeSplitter("ccs-split-right", "right");
      historyCol.insertAdjacentElement("beforebegin", splitRight);
    }
  }

  function initEqualHeightFit() {
    mountResizableSplitters();
    window.addEventListener("resize", () => requestAnimationFrame(fitBoardToLockedHeight));
    const col = document.querySelector(".board-col");
    if (col && window.ResizeObserver) {
      const ro = new ResizeObserver(() => requestAnimationFrame(fitBoardToLockedHeight));
      ro.observe(col);
    }
    setTimeout(fitBoardToLockedHeight, 120);
    setTimeout(fitBoardToLockedHeight, 500);
  }

  let lastCoachSeq = Number(sessionStorage.getItem("ccs_reloaded_seq") || "0");
  // Keep a separate appliedSeq so after a server-triggered reload we still apply arrows/banner/ply once!
  let appliedCoachSeq = 0;
  let currentGameLabel = "";
  let currentGameTag = "G";
  let lastMoveEcho = "";

  function computeFenCode() {
    if (!window.__ccsBoard) return "";
    const fen = window.__ccsBoard.chess.fen();
    const parts = fen.split(" ");
    const turn = (parts[1] || "w").toUpperCase();
    const fullmove = parts[5] || "1";
    // Short 2-char hash of piece placement so even custom explorations get a unique move code
    let h = 0;
    for (let i = 0; i < parts[0].length; i++) h = ((h * 31) + parts[0].charCodeAt(i)) & 0xfff;
    const tag = h.toString(36).toUpperCase().padStart(2, "0").slice(-2);
    return `${currentGameTag}-M${fullmove}${turn}-${tag}`;
  }

  function updateSyncBar() {
    const col = document.querySelector(".board-col");
    if (!col) return;
    let bar = document.getElementById("ccs-sync-bar");
    if (!bar) {
      bar = document.createElement("div");
      bar.id = "ccs-sync-bar";
      bar.className = "ccs-sync-bar";
      bar.innerHTML =
        `<span class="ccs-sync-code" id="ccs-sync-code">SYNC —</span>` +
        `<span class="ccs-sync-meta" id="ccs-sync-meta">Loading game...</span>` +
        `<span class="ccs-sync-last" id="ccs-sync-last"></span>`;
      col.prepend(bar);
    }
    const code = computeFenCode();
    if (code) document.getElementById("ccs-sync-code").textContent = `SYNC #${code}`;
    if (currentGameLabel) {
      document.getElementById("ccs-sync-meta").textContent = currentGameLabel;
    }
    document.getElementById("ccs-sync-last").textContent = lastMoveEcho ? `Your move: ${lastMoveEcho}` : "";
  }

  function renderCoachBanner(title, body) {
    const col = document.querySelector(".board-col");
    if (!col) return;
    updateSyncBar();
    let banner = document.getElementById("ccs-coach-banner");
    if (!title && !body) {
      if (banner) banner.remove();
      return;
    }
    if (!banner) {
      banner = document.createElement("div");
      banner.id = "ccs-coach-banner";
      banner.className = "ccs-coach-banner";
      const bar = document.getElementById("ccs-sync-bar");
      if (bar && bar.nextSibling) col.insertBefore(banner, bar.nextSibling);
      else col.prepend(banner);
    }
    banner.innerHTML =
      `<div class="ccs-cb-head"><span class="ccs-cb-title"></span>` +
      `<button type="button" class="ccs-cb-x" title="Dismiss">&times;</button></div>` +
      `<div class="ccs-cb-body"></div>`;
    banner.querySelector(".ccs-cb-title").textContent = title || "Live Chess Coach";
    banner.querySelector(".ccs-cb-body").textContent = body || "";
    banner.querySelector(".ccs-cb-x").onclick = () => { banner.remove(); requestAnimationFrame(fitBoardToLockedHeight); };
    requestAnimationFrame(fitBoardToLockedHeight);
  }

  async function refreshSessionHeader() {
    try {
      const s = await fetch("/api/session").then((r) => r.json());
      if (s && !s.empty) {
        const w = s.white || "White";
        const b = s.black || "Black";
        const res = s.result ? ` (${s.result})` : "";
        currentGameLabel = `${w} vs ${b}${res}`;
        if (!currentGameTag || currentGameTag === "G") {
          currentGameTag = (w.slice(0, 2) + b.slice(0, 2)).toUpperCase();
        }
        updateSyncBar();
      }
    } catch (_) {}
  }

  async function applyCoachDirective(d) {
    if (!d || !d.seq || d.seq === appliedCoachSeq) return;

    // If server explicitly requested a full browser refresh for this seq (and we haven't reloaded for it yet), do it once!
    if (d.action === "refresh" && d.seq > lastCoachSeq) {
      sessionStorage.setItem("ccs_reloaded_seq", String(d.seq));
      window.location.reload();
      return;
    }

    appliedCoachSeq = d.seq;
    lastCoachSeq = Math.max(lastCoachSeq, d.seq);

    // Extract optional Game #N tag from title if present
    const m = (d.title || "").match(/Game #(\d+)/i);
    if (m) currentGameTag = `G${m[1]}`;

    if (d.action === "clear") {
      renderCoachBanner("", "");
      if (window.__ccsBoard) window.__ccsBoard.drawArrows([]);
      updateSyncBar();
      return;
    }

    // Only switch out of Puzzle/Learn mode when a coaching game/position is actually pushed (not on pure UI refresh!)
    const modeAnalyze = document.getElementById("mode-analyze");
    if (d.action !== "refresh" && (document.body.classList.contains("puzzle-mode") || document.body.classList.contains("learn-mode")) && modeAnalyze) {
      modeAnalyze.click();
      await new Promise((r) => setTimeout(r, 150));
    }

    if (d.title || d.body) renderCoachBanner(d.title, d.body);
    if (d.action === "refresh" && !d.title && !d.body) return;

    if (d.action === "reload_game" || d.action === "refresh") {
      if (!window.__ccsReview) {
        if (d.seq > Number(sessionStorage.getItem("ccs_reloaded_seq") || "0")) {
          sessionStorage.setItem("ccs_reloaded_seq", String(d.seq));
          window.location.reload();
        }
        return;
      }
      const [sess, tl] = await Promise.all([
        fetch("/api/session").then((r) => r.json()),
        fetch("/api/timeline").then((r) => r.json()),
      ]);
      if (sess && !sess.empty && tl && tl.nodes) {
        currentGameLabel = `${sess.white || "White"} vs ${sess.black || "Black"} (${sess.result || ""})`;
        const targetPly = typeof d.ply === "number" ? d.ply : 0;
        window.__ccsReview.showReview(sess, tl.nodes, targetPly);
        if (d.arrows && d.arrows.length && window.__ccsBoard) {
          setTimeout(() => window.__ccsBoard.drawArrows(d.arrows), 140);
        }
        setTimeout(updateSyncBar, 160);
      }
      return;
    }

    if (d.action === "goto" && window.__ccsReview && typeof d.ply === "number") {
      window.__ccsReview.gotoNode(d.ply);
      if (d.arrows && d.arrows.length && window.__ccsBoard) {
        setTimeout(() => window.__ccsBoard.drawArrows(d.arrows), 120);
      }
      setTimeout(updateSyncBar, 140);
      return;
    }

    if (d.action === "position" && d.fen && window.__ccsBoard) {
      window.__ccsBoard.chess.load(d.fen);
      window.__ccsBoard.drawBoard({
        orientation: d.orientation || undefined,
        lastMove: d.last_move || undefined,
        movable: true,
      });
      if (d.arrows && d.arrows.length) {
        setTimeout(() => window.__ccsBoard.drawArrows(d.arrows), 80);
      }
      setTimeout(updateSyncBar, 100);
    }
  }

  function startLiveCoachSync() {
    refreshSessionHeader();
    const poll = async () => {
      try {
        const [r, um] = await Promise.all([
          fetch("/api/coach/state"),
          fetch("/api/coach/user_move"),
        ]);
        if (um.ok) {
          const u = await um.json();
          if (u && u.from_sq && u.to_sq) lastMoveEcho = `${u.from_sq}→${u.to_sq}`;
        }
        if (r.ok) {
          const d = await r.json();
          if (d && d.seq && d.seq !== appliedCoachSeq) {
            await applyCoachDirective(d);
          }
        }
        updateSyncBar();
      } catch (_) {}
    };
    setTimeout(poll, 250);
    setInterval(poll, 350);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountControls);
  } else {
    mountControls();
  }
})();
