(function () {
  "use strict";

  // eventData con originalEvent: Plotly guarda la cámara como si la hubiera movido el usuario
  var COMO_GUI = { originalEvent: { gale: true } };

  function $(id) { return document.getElementById(id); }
  function activa() { var a = $("bit-app"); return !!a && !a.hidden; }
  function formAbierto() { var f = $("bit-form"); return !!f && !f.hidden; }
  function ahora() { return Date.now(); }

  function setProps(id, props) {
    var dc = window.dash_clientside;
    if (dc && dc.set_props) dc.set_props(id, props);
  }

  function escribiendo(e) {
    var t = e.target;
    return t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
  }

  function grafico() { return document.querySelector("#bit-mapa .js-plotly-plot"); }

  function mapaDe(gd) {
    var sub = gd && gd._fullLayout && gd._fullLayout.map && gd._fullLayout.map._subplot;
    return sub ? sub.map : null;
  }

  function vista() {
    var l = $("bit-lado");
    return l ? (l.className.match(/vista-(\w+)/) || [])[1] || "salidas" : "salidas";
  }

  function puntosLugares(gd) {
    var t = (gd && gd._fullData || []).find(function (d) { return d.meta === "lugares" || d.meta === "rutas-inicio"; });
    return t && t.lat ? { lat: Array.from(t.lat), lon: Array.from(t.lon) } : { lat: [], lon: [] };
  }

  function alMapa() {
    if (window.galePantallas) window.galePantallas.hoja("asomo");
  }

  function volar(lat, lon, zoom) {
    var m = mapaDe(grafico());
    if (!m || isNaN(lat) || isNaN(lon)) return;
    m.flyTo({ center: [lon, lat], zoom: Math.max(m.getZoom(), zoom || 0), duration: 600 }, COMO_GUI);
    alMapa();
  }

  function asomar(lat, lon) {
    var m = mapaDe(grafico());
    if (!m || isNaN(lat) || isNaN(lon) || m.getBounds().contains([lon, lat])) return;
    m.easeTo({ center: [lon, lat], duration: 450 }, COMO_GUI);
  }

  function encuadrar() {
    var gd = grafico(), m = mapaDe(gd), p = puntosLugares(gd);
    if (!m || !p.lat.length) return;
    if (p.lat.length === 1) {
      m.flyTo({ center: [p.lon[0], p.lat[0]], zoom: 13, duration: 500 }, COMO_GUI);
      return;
    }
    m.fitBounds([[Math.min.apply(null, p.lon), Math.min.apply(null, p.lat)],
                 [Math.max.apply(null, p.lon), Math.max.apply(null, p.lat)]],
                { padding: 80, maxZoom: 13, duration: 500 }, COMO_GUI);
  }

  function pantalla(forzar) {
    var v = $("bit-visor");
    if (!v) return;
    var lleno = forzar === undefined ? !v.classList.contains("is-full") : forzar;
    v.classList.toggle("is-full", lleno);
    document.body.classList.toggle("con-visor-lleno", lleno);
    var ico = v.querySelector(".visor-full .ico");
    if (ico) ico.className = "ico ico-" + (lleno ? "minimizar" : "maximizar");
    var b = v.querySelector(".visor-full");
    if (b) b.title = lleno ? "Salir de pantalla completa (F o Esc)" : "Pantalla completa (F)";
    requestAnimationFrame(function () {
      var gd = grafico();
      if (gd && window.Plotly) window.Plotly.Plots.resize(gd);
    });
  }

  // encuadra la ruta en lo que queda libre del mapa: espera a la ficha y descuenta lo que tapa
  function verCaja(bbox, intentos) {
    var m = mapaDe(grafico());
    if (!m || !bbox) return;
    var f = $("bit-ficha"), visible = f && !f.hidden;
    if (!visible && (intentos === undefined ? 8 : intentos) > 0) {
      setTimeout(function () { verCaja(bbox, (intentos === undefined ? 8 : intentos) - 1); }, 120);
      return;
    }
    var b = bbox.split(",").map(Number);
    var lienzo = m.getCanvas().getBoundingClientRect(), base = m.getPadding();
    var borde = { top: 40, left: 40, right: 40, bottom: 40 };
    var ancho = lienzo.width - base.left - base.right - 80, alto = lienzo.height - base.top - base.bottom - 80;
    if (visible) {
      var r = f.getBoundingClientRect();
      var abajo = Math.max(40, lienzo.bottom - r.top + 16 - base.bottom);
      var derecha = Math.max(40, lienzo.right - r.left + 16 - base.right);
      if (ancho * (alto - abajo + 40) >= (ancho - derecha + 40) * alto) borde.bottom = abajo;
      else borde.right = derecha;
    }
    // maplibre no encuadra si los márgenes no caben: se achica el de la ficha hasta dejar 120 px
    var libreX = lienzo.width - base.left - base.right - borde.left - borde.right;
    var libreY = lienzo.height - base.top - base.bottom - borde.top - borde.bottom;
    if (libreX < 120) borde.right = Math.max(10, borde.right - (120 - libreX));
    if (libreY < 120) borde.bottom = Math.max(10, borde.bottom - (120 - libreY));
    m.fitBounds([[b[0], b[1]], [b[2], b[3]]], { padding: borde, maxZoom: 15, duration: 600 }, COMO_GUI);
  }

  // el encuadre espera a que el mapa dibuje la ruta elegida: si corre antes, Plotly repone la cámara anterior
  var rutaPendiente = null;

  function elegirRuta(id, bbox) {
    setProps("bit-ruta-sel", { data: id || null });
    if (!bbox) return;
    alMapa();
    var pedido = rutaPendiente = { id: id, bbox: bbox };
    setTimeout(function () { if (rutaPendiente === pedido) encuadrarPendiente(); }, 1500);
  }

  function encuadrarPendiente() {
    var p = rutaPendiente;
    rutaPendiente = null;
    if (p) verCaja(p.bbox);
  }

  function dibujaRuta(gd, id) {
    var t = (gd._fullData || []).find(function (d) { return d.meta === "ruta-sel"; });
    return !!t && Array.prototype.some.call(t.customdata || [], function (c) { return c && c[0] === id; });
  }

  // la foto se recorta al centro y se comprime aquí: al servidor llega un JPEG de 256 px, no la foto original
  function elegirFoto() {
    var inp = document.createElement("input");
    inp.type = "file";
    inp.accept = "image/*";
    inp.addEventListener("change", function () {
      var f = inp.files && inp.files[0];
      if (!f) return;
      var url = URL.createObjectURL(f), img = new Image();
      img.onload = function () {
        var w = img.naturalWidth, h = img.naturalHeight, lado = Math.min(w, h);
        var c = document.createElement("canvas");
        c.width = c.height = 256;
        c.getContext("2d").drawImage(img, (w - lado) / 2, (h - lado) / 2, lado, lado, 0, 0, 256, 256);
        URL.revokeObjectURL(url);
        setProps("bit-foto", { data: { foto: c.toDataURL("image/jpeg", 0.85), t: ahora() } });
      };
      img.onerror = function () {
        URL.revokeObjectURL(url);
        setProps("bit-aviso", { data: "No se pudo leer esa imagen. Prueba con una foto JPEG o PNG." });
      };
      img.src = url;
    });
    inp.click();
  }

  function camposDe(el) {
    var d = el.dataset, c = { lugar: d.lugar };
    if (d.actividad) c.actividad = d.actividad;
    ["duracion", "distancia", "altitud"].forEach(function (k) { if (d[k]) c[k] = +d[k]; });
    return c;
  }

  function pedirForm(campos) { setProps("bit-abrir", { data: { campos: campos, t: ahora() } }); }
  function accion(nombre, id) { setProps("bit-accion", { data: { accion: nombre, id: id, t: ahora() } }); }
  function elegirLugar(clave) { setProps("bit-elegir", { data: { lugar: clave, t: ahora() } }); }
  function marcarPunto(lat, lon) { setProps("bit-punto", { data: { lat: lat, lon: lon, t: ahora() } }); }

  function hacer(tipo, el) {
    var s = el.closest(".salida");
    var menuAbierto = el.closest("details.menu");
    if (menuAbierto) menuAbierto.open = false;
    switch (tipo) {
      case "ver": if (s) volar(+s.dataset.lat, +s.dataset.lon, 13); break;
      case "repetir": if (s) accion("repetir", s.dataset.id); break;
      case "borrar": if (s) accion("borrar", s.dataset.id); break;
      case "nueva": $("bit-nueva").click(); break;
      case "registrar": pedirForm(camposDe(el)); break;
      case "ruta": elegirRuta(el.dataset.ruta, el.dataset.bbox); break;
      case "sin-ruta": elegirRuta(null); break;
      case "encuadrar-ruta": verCaja(el.dataset.bbox, 0); break;
      case "foto": elegirFoto(); break;
      case "sin-foto": setProps("bit-foto", { data: { foto: null, t: ahora() } }); break;
      case "volar": volar(+el.dataset.lat, +el.dataset.lon, 13); break;
      case "quitar": setProps("bit-quitar", { data: { k: el.dataset.filtro, t: ahora() } }); break;
      case "full": pantalla(); break;
      case "encuadrar": encuadrar(); break;
    }
  }

  function item(texto, icono, fn, tecla, extra) {
    return Object.assign({ texto: texto, icono: icono, accion: fn, tecla: tecla }, extra || {});
  }

  function menu(x, y, items) {
    if (window.galeVisor && window.galeVisor.menu) window.galeVisor.menu(x, y, items);
  }

  function menuSalida(x, y, s) {
    var lugar = s.querySelector(".salida-lugar").textContent;
    var datos = s.querySelector(".salida-datos").textContent;
    var aire = s.querySelector(".salida-aire").textContent.replace("µg/m³", " µg/m³ de MP2,5").replace("sin dato", "aire sin dato");
    var items = [{ titulo: lugar }];
    if (s.dataset.lat) items.push(item("Ver en el mapa", "mapa", function () { hacer("ver", s); }));
    items.push(item(s.open ? "Ocultar el detalle" : "Ver el detalle", "lista", function () { s.open = !s.open; }, "clic"));
    items.push(item("Repetir esta salida", "repetir", function () { hacer("repetir", s); }));
    items.push(item("Otra salida en este lugar", "mas", function () { pedirForm({ lugar: s.dataset.lugar }); }));
    items.push(item("Copiar resumen", "copiar", function () {
      if (window.galeVisor) window.galeVisor.copiar(lugar + " · " + datos + " · " + aire);
    }));
    items.push({ sep: true });
    items.push(item("Eliminar", "basura", function () { hacer("borrar", s); }, null, { peligro: true }));
    menu(x, y, items);
  }

  function menuMapa(x, y, gd, ll) {
    var lat = +ll.lat.toFixed(5), lon = +ll.lng.toFixed(5), h = gd._bitHover, items = [];
    if (h && h.data && h.data.meta === "lugares" && h.customdata) {
      var cd = h.customdata;
      items.push({ titulo: cd[1] });
      items.push(item("Ver sus salidas", "lista", function () { elegirLugar(cd[0]); }, "clic"));
      items.push(item("Otra salida aquí", "mas", function () { pedirForm({ lugar: cd[5] }); }));
      items.push({ sep: true });
    }
    items.push(item("Registrar una salida en este punto", "pin", function () { marcarPunto(lat, lon); }));
    items.push(item("Centrar aquí", "centrar", function () { volar(lat, lon, 0); }));
    items.push(item("Ver todos mis lugares", "mapa", encuadrar, "C"));
    items.push(item("Copiar coordenadas", "copiar", function () {
      if (window.galeVisor) window.galeVisor.copiar(lat + ", " + lon);
    }));
    items.push(item("Abrir en OpenStreetMap", "externo", function () {
      window.open("https://www.openstreetmap.org/?mlat=" + lat + "&mlon=" + lon + "#map=14/" + lat + "/" + lon, "_blank", "noopener");
    }));
    items.push({ sep: true });
    var lleno = $("bit-visor").classList.contains("is-full");
    items.push(item(lleno ? "Salir de pantalla completa" : "Pantalla completa", lleno ? "minimizar" : "maximizar",
                    function () { pantalla(); }, "F"));
    menu(x, y, items);
  }

  function enlazarMapa(gd) {
    var m = mapaDe(gd);
    if (!m || m._bit) return;
    m._bit = true;
    m.on("click", function (e) {
      setTimeout(function () {
        if (ahora() - (gd._bitClic || 0) < 400 || !formAbierto()) return;
        marcarPunto(+e.lngLat.lat.toFixed(5), +e.lngLat.lng.toFixed(5));
      }, 0);
    });
    m.getCanvasContainer().addEventListener("contextmenu", function (ev) {
      ev.preventDefault();
      var r = m.getCanvas().getBoundingClientRect();
      menuMapa(ev.clientX, ev.clientY, gd, m.unproject([ev.clientX - r.left, ev.clientY - r.top]));
    });
  }

  function enlazar() {
    var gd = grafico();
    if (!gd || typeof gd.on !== "function") return;
    if (gd._bitEv !== gd._ev) {
      gd._bitEv = gd._ev;
      gd.on("plotly_hover", function (d) { gd._bitHover = d.points && d.points[0]; });
      gd.on("plotly_unhover", function () { gd._bitHover = null; });
      gd.on("plotly_click", function (d) {
        var p = d.points && d.points[0];
        if (p && p.data && /^ruta/.test(p.data.meta || "") && p.customdata && p.customdata[0]) {
          gd._bitClic = ahora();
          elegirRuta(p.customdata[0]);
          return;
        }
        if (!p || !p.data || p.data.meta !== "lugares" || !p.customdata) return;
        gd._bitClic = ahora();
        if (formAbierto()) pedirForm({ lugar: p.customdata[5] });
        else elegirLugar(p.customdata[0]);
      });
      gd.on("plotly_afterplot", function () {
        enlazarMapa(gd);
        if (rutaPendiente && dibujaRuta(gd, rutaPendiente.id)) setTimeout(encuadrarPendiente, 30);
      });
    }
    enlazarMapa(gd);
  }

  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-bit]");
    if (!b || !activa()) return;
    e.preventDefault();
    hacer(b.getAttribute("data-bit"), b);
  });

  document.addEventListener("contextmenu", function (e) {
    var s = e.target.closest && e.target.closest(".salida");
    if (!s || !activa()) return;
    e.preventDefault();
    menuSalida(e.clientX, e.clientY, s);
  });

  document.addEventListener("toggle", function (e) {
    var s = e.target;
    if (s.classList && s.classList.contains("salida") && s.open && s.dataset.lat) {
      asomar(+s.dataset.lat, +s.dataset.lon);
    }
  }, true);

  // va antes que visor.js (los assets cargan en orden alfabético): solo atiende lo propio de la bitácora
  document.addEventListener("keydown", function (e) {
    if (!activa()) return;
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && formAbierto()) {
      e.preventDefault();
      $("bit-save-btn").click();
      return;
    }
    if (e.key === "Escape") {
      if (window.galeVisor && window.galeVisor.emergenteAlEsc()) return;
      if (document.querySelector(".menu-ctx, .atajos.abierto, details.menu[open], details.tile[open], .hoja:not([hidden])")) return;
      var ficha = $("bit-ficha");
      if (ficha && !ficha.hidden) {
        if (vista() === "rutas") elegirRuta(null);
        else setProps("bit-quitar", { data: { k: "lugar", t: ahora() } });
        e.stopImmediatePropagation();
        return;
      }
      var v = $("bit-visor");
      if (v && v.classList.contains("is-full")) {
        pantalla(false);
        e.stopImmediatePropagation();
      }
      return;
    }
    if (e.ctrlKey || e.metaKey || e.altKey || escribiendo(e)) return;
    var k = e.key.toLowerCase();
    if (k === "n" && !formAbierto()) {
      e.preventDefault();
      $("bit-nueva").click();
    } else if (e.key === "ArrowLeft" && !formAbierto() && vista() !== "rutas") {
      $("bit-mes-prev").click();
    } else if (e.key === "ArrowRight" && !formAbierto() && vista() !== "rutas") {
      $("bit-mes-next").click();
    } else if ("123".indexOf(k) >= 0 && k.length === 1 && !formAbierto()) {
      var b = document.querySelectorAll(".bit-vistas .seg")[+k - 1];
      if (b) b.click();
    } else if (k === "/") {
      e.preventDefault();
      $("bit-buscar").focus();
    } else if (k === "f") {
      e.preventDefault();
      pantalla();
    } else if (k === "c") {
      encuadrar();
    }
  });

  var pendiente = false;
  new MutationObserver(function () {
    if (pendiente) return;
    pendiente = true;
    requestAnimationFrame(function () {
      pendiente = false;
      if (grafico()) enlazar();
    });
  }).observe(document.body, { childList: true, subtree: true });
})();
