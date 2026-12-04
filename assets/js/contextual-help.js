/* assets/contextual-help.js
 * Ayuda contextual:
 *  - Shift + cursor: tooltip flotante junto al cursor con el atributo data-help
 *    del elemento bajo el cursor. El resto de la interfaz no cambia.
 *  - Clic en .info-icon: ancla el tooltip (queda visible hasta Escape o clic fuera).
 *  - Escape: cierra el tooltip anclado.
 * No interfiere con callbacks de Dash; no provoca re-render.
 */
(function () {
  "use strict";

  let tip = null;
  let shiftHeld = false;
  let pinned = null;
  let rafPending = false;
  let lastX = 0;
  let lastY = 0;
  let currentText = "";

  function ensureTip() {
    if (tip && tip.isConnected) return tip;
    tip = document.createElement("div");
    tip.className = "ctx-tooltip";
    tip.setAttribute("role", "tooltip");
    document.body.appendChild(tip);
    return tip;
  }

  function place(x, y) {
    if (!tip) return;
    const pad = 14;
    const r = tip.getBoundingClientRect();
    let left = x + pad;
    let top = y + pad;
    if (left + r.width > window.innerWidth - pad) left = x - r.width - pad;
    if (top + r.height > window.innerHeight - pad) top = y - r.height - pad;
    if (left < pad) left = pad;
    if (top < pad) top = pad;
    tip.style.left = left + "px";
    tip.style.top = top + "px";
  }

  function show(text, x, y) {
    ensureTip();
    if (currentText !== text) {
      tip.textContent = text;
      currentText = text;
    }
    tip.classList.add("on");
    place(x, y);
  }

  function hide() {
    if (tip) tip.classList.remove("on");
    currentText = "";
  }

  function helpTarget(el) {
    return el && el.closest ? el.closest("[data-help]") : null;
  }

  function refresh(e) {
    if (pinned) return;
    if (!shiftHeld) { hide(); return; }
    const t = helpTarget(e.target);
    if (!t) { hide(); return; }
    show(t.getAttribute("data-help"), lastX, lastY);
  }

  function onMove(e) {
    lastX = e.clientX;
    lastY = e.clientY;
    if (pinned) return;
    if (rafPending) return;
    rafPending = true;
    requestAnimationFrame(() => {
      rafPending = false;
      refresh(e);
    });
  }

  function pin(icon) {
    pinned = icon;
    icon.classList.add("pinned");
    const r = icon.getBoundingClientRect();
    show(icon.getAttribute("data-help"), r.right - 4, r.bottom + 2);
  }

  function unpin() {
    if (pinned) pinned.classList.remove("pinned");
    pinned = null;
    hide();
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Shift") {
      shiftHeld = true;
      document.documentElement.setAttribute("data-shift", "on");
    } else if (e.key === "Escape" && pinned) {
      unpin();
      e.stopPropagation();
    }
  }, true);

  document.addEventListener("keyup", (e) => {
    if (e.key === "Shift") {
      shiftHeld = false;
      document.documentElement.setAttribute("data-shift", "off");
      if (!pinned) hide();
    }
  }, true);

  document.addEventListener("mousemove", onMove, { passive: true });

  document.addEventListener("click", (e) => {
    const icon = e.target.closest && e.target.closest(".info-icon[data-help]");
    if (icon) {
      if (pinned === icon) unpin();
      else { if (pinned) pinned.classList.remove("pinned"); pin(icon); }
      e.preventDefault();
      e.stopPropagation();
      return;
    }
    if (pinned) unpin();
  }, true);

  window.addEventListener("blur", () => {
    shiftHeld = false;
    document.documentElement.setAttribute("data-shift", "off");
    if (!pinned) hide();
  });
})();