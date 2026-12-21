(function () {
  "use strict";

  var root = document.documentElement;
  var CLAVE = "tc-detalle";
  var fijo = false;
  try { fijo = localStorage.getItem(CLAVE) === "on"; } catch (e) { /* sin almacenamiento */ }
  var shift = false;
  var tarjeta = null;
  var x = 0;
  var y = 0;

  function aplicar() {
    root.setAttribute("data-detail", fijo || shift ? "on" : "off");
    if (tarjeta && tarjeta.style.display === "block") ubicar();
  }

  function escribiendo(e) {
    var t = e.target;
    return t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
  }

  window.addEventListener("keydown", function (e) {
    if (escribiendo(e)) return;
    if (e.key === "Shift" && !shift) { shift = true; aplicar(); }
    else if (e.key !== "Shift" && e.key !== "d" && e.key !== "D") ocultar();
    if ((e.key === "d" || e.key === "D") && !e.ctrlKey && !e.metaKey && !e.altKey) {
      fijo = !fijo;
      try { localStorage.setItem(CLAVE, fijo ? "on" : "off"); } catch (err) { /* sin almacenamiento */ }
      aplicar();
      if (window.galeVisor) window.galeVisor.aviso(fijo ? "Cifras siempre visibles (D para ocultarlas)" : "Cifras ocultas");
    }
  }, true);
  window.addEventListener("keyup", function (e) {
    if (e.key === "Shift" && shift) { shift = false; aplicar(); }
  }, true);
  window.addEventListener("blur", function () {
    if (shift) { shift = false; aplicar(); }
  });

  function ubicar() {
    var w = tarjeta.offsetWidth, h = tarjeta.offsetHeight, m = 8;
    var left = x + 18, top = y + 18;
    if (left + w > window.innerWidth - m) left = x - 18 - w;
    if (top + h > window.innerHeight - m) top = window.innerHeight - m - h;
    tarjeta.style.left = Math.max(m, left) + "px";
    tarjeta.style.top = Math.max(m, top) + "px";
  }

  function buscar(claves) {
    for (var i = 0; i < claves.length; i++) {
      var el = document.querySelector('.tip-bank [data-tip="' + CSS.escape(claves[i]) + '"]');
      if (el) return el;
    }
    return null;
  }

  function mostrar(claves, cx, cy) {
    var origen = buscar(claves);
    if (!origen) { ocultar(); return; }
    if (!tarjeta) {
      tarjeta = document.createElement("div");
      tarjeta.id = "tip-float";
      tarjeta.setAttribute("role", "tooltip");
      document.body.appendChild(tarjeta);
    }
    if (tarjeta.dataset.clave !== origen.dataset.tip) {
      tarjeta.innerHTML = origen.innerHTML;
      tarjeta.dataset.clave = origen.dataset.tip;
    }
    if (cx != null) { x = cx; y = cy; }
    tarjeta.style.display = "block";
    ubicar();
  }

  function ocultar() {
    if (tarjeta) { tarjeta.style.display = "none"; tarjeta.dataset.clave = ""; }
  }

  function claves(p) {
    var out = [];
    if (p.location != null) out.push("co:" + p.location);
    if (typeof p.customdata === "string") out.push("st:" + p.customdata);
    return out;
  }

  function enlazar() {
    document.querySelectorAll(".visor .js-plotly-plot, .con-tarjetas .js-plotly-plot").forEach(function (gd) {
      if (typeof gd.on !== "function" || gd._tcEv === gd._ev) return;
      gd._tcEv = gd._ev;
      gd.on("plotly_hover", function (d) {
        var p = d.points && d.points[0];
        if (!p) return;
        var ev = d.event || {};
        mostrar(claves(p), ev.clientX, ev.clientY);
      });
      gd.on("plotly_unhover", ocultar);
      gd.on("plotly_afterplot", ocultar);
    });
  }

  var moviendo = false;
  document.addEventListener("mousemove", function (e) {
    x = e.clientX;
    y = e.clientY;
    if (!tarjeta || tarjeta.style.display !== "block") return;
    if (!(e.target.closest && e.target.closest(".js-plotly-plot"))) { ocultar(); return; }
    if (moviendo) return;
    moviendo = true;
    requestAnimationFrame(function () { moviendo = false; ubicar(); });
  }, { passive: true });
  document.addEventListener("scroll", ocultar, { passive: true, capture: true });
  document.addEventListener("mousedown", ocultar, true);
  root.addEventListener("mouseleave", ocultar);

  var pendiente = false;
  new MutationObserver(function () {
    if (pendiente) return;
    pendiente = true;
    requestAnimationFrame(function () {
      pendiente = false;
      enlazar();
    });
  }).observe(document.body, { childList: true, subtree: true });

  aplicar();

  // Plotly no mide un gráfico que se dibujó dentro de un desplegable cerrado
  document.addEventListener("toggle", function (e) {
    if (!e.target.open || !window.Plotly) return;
    e.target.querySelectorAll(".js-plotly-plot").forEach(function (p) { window.Plotly.Plots.resize(p); });
  }, true);
})();
