/* Panel lateral según la pantalla: hoja que se arrastra en el celular, panel ocultable en tableta y escritorio */
(function () {
  "use strict";

  var ns = window.galePantallas = {};
  var MOVIL = window.matchMedia("(max-width: 640px)");
  var ORDEN = ["asomo", "medio", "lleno"];
  var COMO_GUI = { originalEvent: { gale: true } };

  function app() { return document.querySelector(".app-mapa:not([hidden])"); }

  function mapaDe(gd) {
    var sub = gd && gd._fullLayout && gd._fullLayout.map && gd._fullLayout.map._subplot;
    return sub ? sub.map : null;
  }

  function escribiendo(e) {
    var t = e.target;
    return t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
  }

  function medidas(a) {
    var lado = a.querySelector(".lado");
    var cab = a.querySelector(".lateral > .lado-cab");
    var alto = a.clientHeight;
    var lleno = cab ? cab.offsetTop + cab.offsetHeight + 8 : 8;
    var marca = lado && Array.prototype.find.call(lado.querySelectorAll("[data-asomo]"), function (el) {
      return el.offsetParent !== null;
    });
    var asomo = marca ? marca.offsetTop + marca.offsetHeight + 12 : 170;
    asomo = Math.round(Math.min(Math.max(asomo, 110), alto * 0.5));
    return {
      lleno: lleno, asomo: asomo,
      y: { lleno: 0, medio: Math.round(alto * 0.5 - lleno), asomo: Math.max(0, alto - lleno - asomo) },
    };
  }

  function hoja(a, estado) {
    if (!a || !MOVIL.matches) return;
    var m = medidas(a);
    estado = ORDEN.indexOf(estado) >= 0 ? estado : a.dataset.hoja || "asomo";
    a.dataset.hoja = estado;
    a.style.setProperty("--lleno", m.lleno + "px");
    a.style.setProperty("--asomo", m.asomo + "px");
    a.style.setProperty("--hoja-y", m.y[estado] + "px");
    var lado = a.querySelector(".lado");
    if (lado && estado !== "lleno") lado.scrollTop = 0;
    relleno(a);
  }
  ns.hoja = function (estado) { hoja(app(), estado); };

  function arrastrable(lado) {
    var a = lado.closest(".app-mapa");
    var ini = null;
    lado.addEventListener("pointerdown", function (e) {
      if (!MOVIL.matches || e.button > 0) return;
      var desdeAgarre = !!e.target.closest(".agarre");
      if (!desdeAgarre && a.dataset.hoja === "lleno") return;
      ini = { y: e.clientY, t: e.timeStamp, base: medidas(a).y[a.dataset.hoja || "asomo"], moviendo: false, id: e.pointerId };
    });
    // en la ventana y no en la hoja: con mouse, el puntero sale de la hoja al primer movimiento hacia arriba
    window.addEventListener("pointermove", function (e) {
      if (!ini || e.pointerId !== ini.id) return;
      var dy = e.clientY - ini.y;
      if (!ini.moviendo) {
        if (Math.abs(dy) < 8) return;
        ini.moviendo = true;
        lado.setPointerCapture(e.pointerId);
        a.classList.add("arrastrando");
      }
      a.style.setProperty("--hoja-y", Math.max(0, ini.base + dy) + "px");
    });
    function soltar(e) {
      if (!ini || e.pointerId !== ini.id) return;
      var fue = ini.moviendo, dy = e.clientY - ini.y, v = dy / Math.max(1, e.timeStamp - ini.t);
      var base = ini.base;
      ini = null;
      a.classList.remove("arrastrando");
      if (!fue) return;
      var m = medidas(a), y = base + dy, destino;
      if (Math.abs(v) > 0.5) {
        var i = ORDEN.indexOf(a.dataset.hoja || "asomo") + (v < 0 ? 1 : -1);
        destino = ORDEN[Math.max(0, Math.min(2, i))];
      } else {
        destino = ORDEN.reduce(function (mejor, k) { return Math.abs(m.y[k] - y) < Math.abs(m.y[mejor] - y) ? k : mejor; }, "asomo");
      }
      hoja(a, destino);
      lado._galeSinClic = true;
      setTimeout(function () { lado._galeSinClic = false; }, 50);
    }
    window.addEventListener("pointerup", soltar);
    window.addEventListener("pointercancel", soltar);
    lado.addEventListener("click", function (e) {
      if (lado._galeSinClic) { e.stopPropagation(); e.preventDefault(); return; }
      if (e.target.closest(".agarre")) {
        var i = ORDEN.indexOf(a.dataset.hoja || "asomo");
        hoja(a, ORDEN[(i + 1) % ORDEN.length]);
      }
    }, true);
  }

  function alternarLado(a, ocultar) {
    if (!a || MOVIL.matches) return;
    var oculto = a.classList.toggle("sin-lado", ocultar);
    try { localStorage.setItem("gale-sin-lado", oculto ? "1" : ""); } catch (err) { /* sin almacenamiento */ }
    setTimeout(function () { window.dispatchEvent(new Event("resize")); relleno(a); }, 300);
  }
  ns.alternarLado = function () { alternarLado(app()); };

  /* el mapa centra en lo que queda a la vista: sin lo que tapa el panel o la hoja */
  function relleno(a) {
    if (!a) return;
    var p = { top: 0, bottom: 0, left: 0, right: 0 };
    if (MOVIL.matches) {
      var m = medidas(a);
      p.bottom = a.dataset.hoja === "asomo" ? m.asomo : Math.round(a.clientHeight * 0.5);
      p.top = m.lleno;
    } else {
      var lat = a.querySelector(".lateral");
      if (lat && !a.classList.contains("sin-lado") && getComputedStyle(lat).position === "absolute") {
        p.left = lat.offsetLeft + lat.offsetWidth;
      }
    }
    a.querySelectorAll(".js-plotly-plot").forEach(function (gd) {
      var mapa = mapaDe(gd);
      if (!mapa) return;
      var actual = mapa.getPadding();
      if (actual.top === p.top && actual.bottom === p.bottom && actual.left === p.left) return;
      mapa.easeTo({ padding: p, duration: 250 }, COMO_GUI);
    });
  }

  function preparar(a) {
    if (a._galePantalla) return;
    a._galePantalla = true;
    var lado = a.querySelector(".lado");
    if (lado) arrastrable(lado);
    try { if (localStorage.getItem("gale-sin-lado") === "1") a.classList.add("sin-lado"); } catch (err) { /* nada */ }
    if (window.ResizeObserver) {
      var obs = new ResizeObserver(function () { if (MOVIL.matches) hoja(a); else relleno(a); });
      obs.observe(a);
      var marca = a.querySelector("[data-asomo]");
      if (marca) obs.observe(marca);
    }
    a.querySelectorAll(".js-plotly-plot").forEach(function (gd) {
      if (gd._galePad || typeof gd.on !== "function") return;
      gd._galePad = true;
      gd.on("plotly_afterplot", function () { relleno(a); });
    });
    hoja(a, a.dataset.hoja || "asomo");
  }

  MOVIL.addEventListener("change", function () {
    var a = app();
    if (!a) return;
    if (MOVIL.matches) hoja(a, "asomo");
    else { a.style.removeProperty("--hoja-y"); relleno(a); }
  });

  document.addEventListener("click", function (e) {
    if (e.target.closest('[data-lado="alternar"]')) alternarLado(app());
  });

  document.addEventListener("keydown", function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey || escribiendo(e)) return;
    if (e.key === "p" || e.key === "P") {
      var a = app();
      if (a && !MOVIL.matches) { e.preventDefault(); alternarLado(a); }
    }
  });

  var pendiente = false;
  new MutationObserver(function () {
    if (pendiente) return;
    pendiente = true;
    requestAnimationFrame(function () {
      pendiente = false;
      document.querySelectorAll(".app-mapa").forEach(function (a) {
        preparar(a);
        a.querySelectorAll(".js-plotly-plot").forEach(function (gd) {
          if (gd._galePad || typeof gd.on !== "function") return;
          gd._galePad = true;
          gd.on("plotly_afterplot", function () { relleno(a); });
        });
      });
    });
  }).observe(document.body, { childList: true, subtree: true });
})();
