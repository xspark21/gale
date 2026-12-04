/* assets/panel-ux.js
 * FLIP animation para expandir/colapsar paneles (.expand-btn).
 * - Aplica el "from" en el mismo frame del cambio de clase (no hay flash).
 * - Oculta los Plotly durante la animación y los muestra al final
 *   (evita el flash gris del redibujado).
 * - Escape cierra el panel expandido.
 * - No toca callbacks de Dash.
 */
(function () {
  "use strict";

  const DURATION = 220;
  const EASING = "cubic-bezier(0.22, 1, 0.36, 1)";
  const PLOT_FADE = 140;
  const anims = new WeakMap();

  function getPlots(panel) {
    return panel.querySelectorAll(".js-plotly-plot");
  }

  function hidePlots(panel) {
    getPlots(panel).forEach(function (p) { p.style.visibility = "hidden"; });
  }

  function showPlots(panel) {
    getPlots(panel).forEach(function (p) {
      if (window.Plotly && window.Plotly.Plots) {
        try { window.Plotly.Plots.resize(p); } catch (e) {}
      }
      p.style.visibility = "visible";
      p.style.opacity = "0";
      p.style.transition = "opacity " + PLOT_FADE + "ms ease";
      requestAnimationFrame(function () { p.style.opacity = "1"; });
      setTimeout(function () {
        p.style.transition = "";
        p.style.opacity = "";
      }, PLOT_FADE + 60);
    });
  }

  function cancelRunning(panel) {
    const prev = anims.get(panel);
    if (prev) {
      try { prev.cancel(); } catch (e) {}
      anims.delete(panel);
    }
  }

  function flip(panel, first, last) {
    if (!last || last.width === 0 || last.height === 0) { showPlots(panel); return; }
    const dx = first.left - last.left;
    const dy = first.top - last.top;
    const sx = first.width / last.width;
    const sy = first.height / last.height;

    if (Math.abs(dx) < 1 && Math.abs(dy) < 1 &&
        Math.abs(sx - 1) < 0.01 && Math.abs(sy - 1) < 0.01) {
      showPlots(panel);
      return;
    }

    const prevOrigin = panel.style.transformOrigin;
    panel.style.transformOrigin = "top left";

    // Aplica el "from" en el MISMO frame del cambio de clase:
    // así no hay un frame con el panel ya grande antes de la animación.
    panel.style.transform =
      "translate(" + dx + "px," + dy + "px) scale(" + sx + "," + sy + ")";
    // Forzar layout antes de animar
    void panel.offsetWidth;

    let anim;
    try {
      anim = panel.animate(
        [
          { transform: "translate(" + dx + "px," + dy + "px) scale(" + sx + "," + sy + ")" },
          { transform: "translate(0,0) scale(1,1)" }
        ],
        { duration: DURATION, easing: EASING, fill: "none" }
      );
    } catch (e) {
      panel.style.transform = "";
      panel.style.transformOrigin = prevOrigin;
      showPlots(panel);
      return;
    }
    anims.set(panel, anim);

    function done() {
      panel.style.transform = "";
      panel.style.transformOrigin = prevOrigin;
      showPlots(panel);
    }
    anim.onfinish = done;
    anim.oncancel = done;
  }

  document.addEventListener("click", function (e) {
    const btn = e.target && e.target.closest ? e.target.closest(".expand-btn") : null;
    if (!btn) return;
    const panel = btn.closest(".panel");
    if (!panel) return;

    cancelRunning(panel);
    const first = panel.getBoundingClientRect();
    hidePlots(panel);

    let settled = false;
    const finish = function () {
      if (settled) return;
      settled = true;
      observer.disconnect();
      clearTimeout(fallback);
      const last = panel.getBoundingClientRect();
      flip(panel, first, last);
    };

    const observer = new MutationObserver(finish);
    observer.observe(panel, { attributes: true, attributeFilter: ["class"] });

    // Si por lo que sea Dash no cambia la clase, no dejamos los gráficos ocultos.
    const fallback = setTimeout(function () {
      if (settled) return;
      settled = true;
      observer.disconnect();
      showPlots(panel);
    }, 600);
  }, true);

  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape") return;
    const expanded = document.querySelector(".panel.is-expanded");
    if (!expanded) return;
    const btn = expanded.querySelector(".expand-btn");
    if (!btn) return;
    e.preventDefault();
    btn.click();
  });

    // Cerrar tarjeta de ayuda flotante
  document.addEventListener("click", function (e) {
    const btn = e.target && e.target.closest ? e.target.closest(".help-card-close") : null;
    if (!btn) return;
    const card = btn.closest(".panel-help-card");
    if (card) card.classList.add("dismissed");
    e.stopPropagation();
  }, true);

  // Al colapsar, resetear la tarjeta para que reaparezca la próxima vez
  document.addEventListener("click", function (e) {
    const btn = e.target && e.target.closest ? e.target.closest(".expand-btn") : null;
    if (!btn) return;
    const panel = btn.closest(".panel");
    if (!panel) return;
    const wasExpanded = panel.classList.contains("is-expanded");
    if (wasExpanded) {
      const card = panel.querySelector(".panel-help-card");
      if (card) card.classList.remove("dismissed");
    }
  }, true);
})();