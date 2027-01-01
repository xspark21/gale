(function () {
  "use strict";

  var ns = window.galeVisor = {};
  var menu = null;
  var temporizador = null;

  function setProps(id, props) {
    var dc = window.dash_clientside;
    if (dc && dc.set_props) dc.set_props(id, props);
  }

  function escribiendo(e) {
    var t = e.target;
    return t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
  }

  function visorActual() { return document.querySelector(".visor"); }
  function prefijo(v) { return v ? v.getAttribute("data-visor") : null; }
  function grafico(v) { return v ? v.querySelector(".js-plotly-plot") : null; }

  function mapaDe(gd) {
    var sub = gd && gd._fullLayout && gd._fullLayout.map && gd._fullLayout.map._subplot;
    return sub ? sub.map : null;
  }

  function listo(gd, fn, intento) {
    var m = mapaDe(gd);
    if (m && m.isStyleLoaded()) { fn(m); return; }
    if ((intento || 0) < 40) setTimeout(function () { listo(gd, fn, (intento || 0) + 1); }, 150);
  }

  ns.aviso = function (texto) {
    var el = document.getElementById("toast");
    if (!el) return;
    el.textContent = texto;
    el.classList.add("visible");
    clearTimeout(temporizador);
    temporizador = setTimeout(function () { el.classList.remove("visible"); }, 2800);
  };

  // el borde de la comuna elegida es una capa propia de maplibre: cambiarlo no redibuja las trazas de Plotly

  var SEL = "gale-sel";

  /* las figuras traen la URL de los polígonos; Plotly los descarga una vez y los deja en PlotlyGeoAssets
     (mientras tanto hay ahí una cadena) */
  function geometriaDe(gd) {
    var t = (gd.data || []).find(function (x) { return x.type === "choroplethmap"; });
    var geo = t && (window.PlotlyGeoAssets || {})[t.geojson];
    return geo && geo.features ? geo : null;
  }

  /* Plotly puede avisar que dibujó antes de tener los polígonos */
  function conGeometria(gd, fn, intento) {
    var geo = geometriaDe(gd);
    if (geo || !(gd.data || []).some(function (t) { return t.type === "choroplethmap"; })) { fn(geo); return; }
    if ((intento || 0) < 60) setTimeout(function () { conGeometria(gd, fn, (intento || 0) + 1); }, 100);
  }

  function featureDe(gd, clave) {
    var geo = geometriaDe(gd);
    return (geo && geo.features.find(function (f) { return f.id === clave; })) || null;
  }

  // en un archipiélago, 3 px de lejos tapan las islas
  var GROSOR = ["interpolate", ["linear"], ["zoom"], 5, 1, 9, 3];

  function colorTexto() {
    return getComputedStyle(document.documentElement).getPropertyValue("--fg").trim() || "#1c1c1e";
  }

  function bajoMarcadores(m) {
    var capas = (m.getStyle() || {}).layers || [];
    for (var i = 0; i < capas.length; i++) {
      var c = capas[i];
      if (c.id.indexOf("plotly-trace-layer-") === 0 && (c.type === "circle" || c.type === "symbol")) return c.id;
    }
    return undefined;
  }

  /* los valores van sobre el color del mapa: sin halo no se leen en los tonos parecidos al texto */
  function halo(gd) {
    var m = mapaDe(gd);
    if (!m || !m.isStyleLoaded()) return;
    var fondo = getComputedStyle(document.documentElement).getPropertyValue("--surface").trim() || "#ffffff";
    m.getStyle().layers.forEach(function (c) {
      if (c.type !== "symbol" || c.id.indexOf("plotly-trace-layer-") !== 0) return;
      if (m.getPaintProperty(c.id, "text-halo-color") === fondo) return;
      m.setPaintProperty(c.id, "text-halo-color", fondo);
      m.setPaintProperty(c.id, "text-halo-width", 1.4);
    });
  }

  function contorno(v) {
    var gd = grafico(v), m = mapaDe(gd);
    if (!m) return;
    if (v._galeClave && !geometriaDe(gd)) { conGeometria(gd, function (geo) { if (geo) contorno(v); }); return; }
    var feat = v._galeClave ? featureDe(gd, v._galeClave) : null;
    v._galeSel = feat;
    if (!m.isStyleLoaded()) { m.once("idle", function () { contorno(v); }); return; }
    var datos = { type: "FeatureCollection", features: feat ? [feat] : [] };
    var fuente = m.getSource(SEL);
    if (fuente) fuente.setData(datos);
    else m.addSource(SEL, { type: "geojson", data: datos });
    if (!m.getLayer(SEL)) {
      m.addLayer({ id: SEL, type: "line", source: SEL, paint: { "line-color": colorTexto(), "line-width": GROSOR } }, bajoMarcadores(m));
    } else {
      m.setPaintProperty(SEL, "line-color", colorTexto());
      m.moveLayer(SEL, bajoMarcadores(m));
    }
  }

  ns.marcar = function (v, clave) {
    // la ficha de la estación mide la distancia a la comuna anterior
    if (v._galeClave && v._galeClave !== clave) cerrarFicha(v);
    v._galeClave = clave;
    contorno(v);
  };

  /* con originalEvent, Plotly guarda la vista en el layout y la respeta al redibujar (uirevision) */
  var COMO_GUI = { originalEvent: { gale: true } };

  function encuadrar(v, gd) {
    var rev = gd.layout && gd.layout.uirevision;
    var caja = gd.layout && gd.layout.meta && gd.layout.meta.encuadre;
    if (!caja || v._galeRev === rev || v._galePendiente === rev) return;
    v._galePendiente = rev;
    listo(gd, function (m) {
      v._galeRev = rev;
      v._galePendiente = null;
      m.fitBounds([[caja[0], caja[1]], [caja[2], caja[3]]],
                  { padding: { top: 70, bottom: 50, left: 40, right: 70 }, duration: 0, maxZoom: 11.5 }, COMO_GUI);
    });
  }

  function recordarCamara(v, gd, m) {
    var c = m.getCenter();
    v._galeCam = { rev: gd.layout && gd.layout.uirevision, lon: c.lng, lat: c.lat,
                   zoom: m.getZoom(), bearing: m.getBearing(), pitch: m.getPitch() };
  }

  /* la figura nueva del servidor trae la vista inicial: si la región es la misma, se vuelve a la última vista */
  function mantenerCamara(v, gd) {
    var c = v._galeCam, m = mapaDe(gd);
    if (!c || !m || c.rev !== (gd.layout && gd.layout.uirevision)) return;
    var a = m.getCenter();
    if (Math.abs(m.getZoom() - c.zoom) < 1e-3 && Math.abs(a.lng - c.lon) < 1e-5 && Math.abs(a.lat - c.lat) < 1e-5) return;
    m.jumpTo({ center: [c.lon, c.lat], zoom: c.zoom, bearing: c.bearing, pitch: c.pitch }, COMO_GUI);
  }

  /* dcc.Graph responde a cada plotly_relayout del mapa redibujando la figura entera; la cámara no lo necesita */
  function silenciarCamara(gd) {
    if (typeof gd.emit !== "function" || gd.emit === gd._galeEmit) return;
    var original = gd.emit;
    gd._galeEmit = gd.emit = function (nombre, datos) {
      if (nombre === "plotly_relayout" && datos &&
          Object.keys(datos).every(function (k) { return k.indexOf("map.") === 0; })) return;
      return original.apply(this, arguments);
    };
  }

  function cajaDe(feat) {
    var lo = [], la = [];
    var g = feat.geometry, poligonos = g.type === "Polygon" ? [g.coordinates] : g.type === "MultiPolygon" ? g.coordinates : [];
    poligonos.forEach(function (pol) { pol.forEach(function (anillo) { anillo.forEach(function (p) { lo.push(p[0]); la.push(p[1]); }); }); });
    return lo.length ? [[Math.min.apply(null, lo), Math.min.apply(null, la)], [Math.max.apply(null, lo), Math.max.apply(null, la)]] : null;
  }

  function encuadrarSeleccion(v) {
    var gd = grafico(v), caja = v._galeSel ? cajaDe(v._galeSel) : null;
    if (!gd || !caja) return;
    listo(gd, function (m) { m.fitBounds(caja, { padding: 80, duration: 450, maxZoom: 12.5 }, COMO_GUI); });
  }

  function volar(v, lat, lon, zoom) {
    listo(grafico(v), function (m) { m.flyTo({ center: [lon, lat], zoom: Math.max(m.getZoom(), zoom || 11), duration: 450 }, COMO_GUI); });
  }

  function coordsEstacion(v, nombre) {
    var gd = grafico(v), out = null;
    (gd && gd._fullData || []).some(function (t) {
      if (t.meta !== "est" || !t.customdata) return false;
      var i = t.customdata.indexOf(nombre);
      if (i >= 0) out = { lat: t.lat[i], lon: t.lon[i] };
      return i >= 0;
    });
    return out;
  }

  function verEstacion(v, nombre, mover) {
    setProps(prefijo(v) + "-estacion", { data: { nombre: nombre, t: Date.now() } });
    var c = mover ? coordsEstacion(v, nombre) : null;
    if (c) volar(v, c.lat, c.lon, 11);
  }

  function elegirPunto(v, lat, lon) {
    setProps(prefijo(v) + "-punto", { data: { lat: lat, lon: lon, t: Date.now() } });
  }

  function seguir(nombre) {
    if (document.getElementById("inicio-comuna")) setProps("inicio-comuna", { value: nombre });
    else setProps("comuna", { data: nombre });
    ns.aviso("Ahora sigues " + nombre + ".");
  }

  function enlazar(v) {
    var gd = grafico(v);
    if (!gd || typeof gd.on !== "function") return;
    if (gd._galeEv !== gd._ev) {
      gd._galeEv = gd._ev;
      gd.on("plotly_click", function (d) {
        // a escala país todo clic cae cerca de una estación: ahí siempre entra a la comuna
        if (gd.layout.uirevision === "chile") return;
        var p = d.points && d.points[0];
        if (p && p.data && p.data.meta === "est" && typeof p.customdata === "string") {
          gd._galeEstacion = Date.now();
          verEstacion(v, p.customdata, false);
        }
      });
      gd.on("plotly_hover", function (d) { gd._galeHover = d.points && d.points[0]; });
      gd.on("plotly_unhover", function () { gd._galeHover = null; });
      gd.on("plotly_afterplot", function () { fundir(gd); enlazarMapa(v, gd); mantenerCamara(v, gd); encuadrar(v, gd); contorno(v); listo(gd, function () { halo(gd); }); viento(gd); });
    }
    silenciarCamara(gd);
    enlazarMapa(v, gd);
  }

  /* Plotly cambia todos los colores de golpe: una foto del mapa anterior queda encima y se desvanece */
  var FUNDIDO_MS = 320, ESPERA_MS = 2500;

  function quitarFoto(gd, ms) {
    var f = gd._galeFoto;
    if (!f) return;
    var estelas = gd.querySelector("canvas.viento");
    if (estelas) estelas.style.visibility = "";
    gd._galeFoto = null;
    clearTimeout(f.plazo);
    if (!ms) { f.el.remove(); return; }
    f.el.style.opacity = "0";
    setTimeout(function () { f.el.remove(); }, ms + 60);
  }

  function fotografiar(v) {
    var gd = grafico(v), m = mapaDe(gd);
    if (!m || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    // el lienzo de WebGL solo se puede copiar en el mismo cuadro en que se dibuja
    m.once("render", function () {
      quitarFoto(gd, 0);
      var origen = m.getCanvas(), el = document.createElement("canvas");
      el.width = origen.width;
      el.height = origen.height;
      el.className = "fundido";
      el.style.transitionDuration = FUNDIDO_MS + "ms";
      var c = el.getContext("2d"), estelas = v.querySelector("canvas.viento");
      c.drawImage(origen, 0, 0);
      if (estelas && estelas.width) c.drawImage(estelas, 0, 0, el.width, el.height);
      m.getCanvasContainer().appendChild(el);
      // Plotly avisa tarde que terminó: sin esto, el viento de la capa anterior queda sobre la nueva
      if (estelas) estelas.style.visibility = "hidden";
      gd._galeFoto = { el: el, plazo: setTimeout(function () { quitarFoto(gd, FUNDIDO_MS); }, ESPERA_MS) };
      m.once("movestart", function (e) { if (e.originalEvent && !e.originalEvent.gale) quitarFoto(gd, 0); });
    });
    m.triggerRepaint();
  }

  function fundir(gd) {
    var foto = gd._galeFoto, m = mapaDe(gd);
    if (!foto || !m) return;
    // «idle» espera además a que aparezcan los nombres; basta con que estén los colores
    (function revisar() {
      m.once("render", function () {
        if (gd._galeFoto !== foto) return;
        if (m.areTilesLoaded()) quitarFoto(gd, FUNDIDO_MS);
        else { revisar(); m.triggerRepaint(); }
      });
    })();
    m.triggerRepaint();
  }

  /* en captura: la foto se pide antes de que Dash reciba el clic */
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest(".visor .seg[data-capa]:not(.on), .escala-sel .seg:not(.on), .menu-apariencia .seg:not(.on), .estilo-btn:not(.is-on), [data-accion='region']");
    var v = b && visorActual();
    if (b && e.detail) b.blur();  // con el mouse, la próxima tecla dibujaría el anillo de foco
    if (!v || prefijo(v) === null) return;
    var capa = v.querySelector(".seg[data-capa].on");
    if (b.closest(".escala-sel") && (!capa || capa.getAttribute("data-capa") !== "gec")) return;
    fotografiar(v);
  }, true);

  /* la región pedida y no la dibujada: el mapa puede ir atrasado */
  function regionPedida(v) {
    var nombre = v.querySelector(".menu-region summary > span:not(.ico)"), out = null;
    v.querySelectorAll(".menu-region [data-region]").forEach(function (b) {
      if (nombre && b.textContent === nombre.textContent) out = b.getAttribute("data-region");
    });
    return out;
  }

  function verPais(v) {
    var destino = regionPedida(v) === "chile" ? v._galeRegion : "chile";
    var b = destino && v.querySelector('[data-region="' + CSS.escape(destino) + '"]');
    if (b) b.click();
  }

  var LEYENDA = "tc-leyenda";

  function leyenda(oculta) {
    document.documentElement.toggleAttribute("data-sin-leyenda", oculta);
    try { localStorage.setItem(LEYENDA, oculta ? "no" : "si"); } catch (e) { /* sin almacenamiento */ }
  }

  function alternarLeyenda() { leyenda(!document.documentElement.hasAttribute("data-sin-leyenda")); }

  try { if (localStorage.getItem(LEYENDA) === "no") leyenda(true); } catch (e) { /* sin almacenamiento */ }

  function viento(gd) {
    conGeometria(gd, function (geo) {
      var m = mapaDe(gd);
      if (m) window.galeViento.actualizar(m, (gd.layout.meta || {}).viento, geo,
                                          document.documentElement.getAttribute("data-theme"));
    });
  }

  function alternarViento(v) {
    var gd = grafico(v);
    if (!gd || !(gd.layout.meta || {}).viento) return;
    ns.aviso(window.galeViento.alternar(mapaDe(gd)) ? "Viento detenido, en flechas." : "Viento en movimiento.");
  }

  function enlazarMapa(v, gd) {
    var m = mapaDe(gd);
    if (!m || m._gale) return;
    m._gale = true;
    var rueda = false;
    m.on("wheel", function () { rueda = true; });
    m.on("moveend", function (e) {
      if (e.originalEvent || rueda) recordarCamara(v, gd, m);
      rueda = false;
    });
    m.on("click", function (e) {
      setTimeout(function () {
        if (Date.now() - (gd._galeEstacion || 0) < 400) return;
        elegirPunto(v, e.lngLat.lat, e.lngLat.lng);
      }, 0);
    });
    m.getCanvasContainer().addEventListener("contextmenu", function (ev) {
      ev.preventDefault();
      var r = m.getCanvas().getBoundingClientRect();
      var ll = m.unproject([ev.clientX - r.left, ev.clientY - r.top]);
      abrirMenu(ev.clientX, ev.clientY, v, gd, ll);
    });
  }

  function nombreTarjeta(clave) {
    var el = document.querySelector('.tip-bank [data-tip="' + CSS.escape(clave) + '"] .tip-name');
    return el ? el.textContent : null;
  }

  function cerrarMenu() {
    if (menu) { menu.remove(); menu = null; }
  }

  function item(texto, icono, accion, tecla, marcado) {
    return { texto: texto, icono: icono, accion: accion, tecla: tecla, marcado: marcado };
  }

  function abrirMenu(x, y, v, gd, ll) {
    var h = gd._galeHover, items = [];
    var lat = +ll.lat.toFixed(5), lon = +ll.lng.toFixed(5);
    if (h && h.data && h.data.meta === "est" && typeof h.customdata === "string") {
      var est = h.customdata;
      items.push({ titulo: "Estación " + est });
      items.push(item("Ver su ficha", "estacion", function () { verEstacion(v, est, false); }, "clic"));
    }
    var co = h && h.location != null ? nombreTarjeta("co:" + h.location) : null;
    if (co) {
      items.push({ titulo: co });
      if (prefijo(v) === "inicio") {
        items.push(item("Seguir " + co, "pin", function () { elegirPunto(v, lat, lon); }, "clic"));
      } else {
        items.push(item("Ver " + co, "pin", function () { elegirPunto(v, lat, lon); }, "clic"));
        items.push(item("Seguir como mi comuna", "ubicacion", function () { seguir(co); }));
      }
    } else {
      items.push(item("Elegir la comuna de este punto", "pin", function () { elegirPunto(v, lat, lon); }, "clic"));
    }
    items.push({ sep: true });
    items.push(item("Centrar aquí", "centrar", function () { volar(v, lat, lon, 0); }));
    items.push(item("Copiar coordenadas", "copiar", function () { copiar(lat + ", " + lon); }));
    items.push(item("Abrir en OpenStreetMap", "externo", function () {
      window.open("https://www.openstreetmap.org/?mlat=" + lat + "&mlon=" + lon + "#map=14/" + lat + "/" + lon, "_blank", "noopener");
    }));
    items.push({ sep: true, titulo: "Capa" });
    v.querySelectorAll(".seg[data-capa]").forEach(function (b, i) {
      items.push(item(b.textContent, null, function () { b.click(); }, String(i + 1), b.classList.contains("on")));
    });
    items.push({ sep: true });
    if ((gd.layout.meta || {}).viento) {
      items.push(item(window.galeViento.quieto() ? "Mover el viento" : "Detener el viento", "viento",
                      function () { alternarViento(v); }, "V"));
    }
    var lleno = v.classList.contains("is-full");
    items.push(item(lleno ? "Salir de pantalla completa" : "Pantalla completa", lleno ? "minimizar" : "maximizar",
                    function () { pantallaCompleta(v); }, "F"));
    items.push(item("Atajos de teclado", "teclado", alternarAtajos, "?"));
    pintarMenu(x, y, items);
  }

  function pintarMenu(x, y, items) {
    cerrarMenu();
    menu = document.createElement("div");
    menu.className = "menu-ctx";
    menu.setAttribute("role", "menu");
    items.forEach(function (it) {
      if (it.sep) menu.appendChild(Object.assign(document.createElement("hr"), {}));
      if (it.titulo) {
        var t = document.createElement("div");
        t.className = "menu-ctx-titulo";
        t.textContent = it.titulo;
        menu.appendChild(t);
      }
      if (!it.texto) return;
      var b = document.createElement("button");
      b.type = "button";
      b.className = "menu-item" + (it.marcado ? " is-on" : "") + (it.peligro ? " is-peligro" : "");
      b.setAttribute("role", "menuitem");
      var ico = document.createElement("span");
      ico.className = it.icono ? "ico ico-" + it.icono : (it.marcado ? "ico ico-check" : "ico");
      b.appendChild(ico);
      b.appendChild(document.createTextNode(it.texto));
      if (it.tecla) {
        var k = document.createElement("kbd");
        k.textContent = it.tecla;
        b.appendChild(k);
      }
      b.addEventListener("click", function () { cerrarMenu(); it.accion(); });
      menu.appendChild(b);
    });
    document.body.appendChild(menu);
    var w = menu.offsetWidth, hh = menu.offsetHeight, m = 8;
    menu.style.left = Math.max(m, Math.min(x, window.innerWidth - w - m)) + "px";
    menu.style.top = Math.max(m, Math.min(y, window.innerHeight - hh - m)) + "px";
    var primero = menu.querySelector(".menu-item");
    if (primero) primero.focus({ preventScroll: true });
  }

  ns.menu = pintarMenu;
  ns.copiar = function (texto) { copiar(texto); };

  function copiar(texto) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(texto).then(function () { ns.aviso("Copiado: " + texto); },
                                               function () { ns.aviso(texto); });
    } else {
      ns.aviso(texto);
    }
  }

  function pantallaCompleta(v, forzar) {
    if (!v) return;
    var lleno = forzar === undefined ? !v.classList.contains("is-full") : forzar;
    v.classList.toggle("is-full", lleno);
    document.body.classList.toggle("con-visor-lleno", lleno);
    var ico = v.querySelector(".visor-full .ico");
    if (ico) ico.className = "ico ico-" + (lleno ? "minimizar" : "maximizar");
    var b = v.querySelector(".visor-full");
    if (b) b.title = lleno ? "Salir de pantalla completa (F o Esc)" : "Pantalla completa (F)";
    requestAnimationFrame(function () {
      var gd = grafico(v);
      if (gd && window.Plotly) window.Plotly.Plots.resize(gd);
    });
  }

  function alternarAtajos(forzar) {
    var a = document.getElementById("atajos");
    if (!a) return;
    var abrir = typeof forzar === "boolean" ? forzar : !a.classList.contains("abierto");
    a.classList.toggle("abierto", abrir);
  }

  function cerrarDetalles(selector, salvo) {
    document.querySelectorAll(selector).forEach(function (d) { if (d !== salvo) d.open = false; });
  }

  function cerrarFicha(v) {
    var f = v && v.querySelector(".visor-ficha");
    if (!f || f.hidden) return false;
    setProps(prefijo(v) + "-ficha", { hidden: true });
    return true;
  }

  document.addEventListener("toggle", function (e) {
    var d = e.target;
    if (!d.open) return;
    if (d.classList.contains("tile")) cerrarDetalles("details.tile[open]", d);
    if (d.classList.contains("menu")) {
      var primero = d.querySelector(".menu-item");
      if (primero) primero.focus({ preventScroll: true });
    }
  }, true);

  document.addEventListener("click", function (e) {
    if (menu && !menu.contains(e.target)) cerrarMenu();
    if (!e.target.closest("details.tile")) cerrarDetalles("details.tile[open]");
    if (!e.target.closest("details.menu")) cerrarDetalles("details.menu[open]");
    var a = e.target.closest("[data-accion]");
    if (!a) {
      if (e.target.id === "atajos") alternarAtajos(false);
      return;
    }
    var v = a.closest(".visor") || visorActual();
    switch (a.getAttribute("data-accion")) {
      case "estacion": verEstacion(v, a.getAttribute("data-estacion"), true); break;
      case "cerrar-ficha": cerrarFicha(v); break;
      case "centrar": volar(v, +a.getAttribute("data-lat"), +a.getAttribute("data-lon"), 12); break;
      case "centrar-sel": encuadrarSeleccion(v); break;
      case "copiar": copiar(a.getAttribute("data-valor")); break;
      case "seguir": seguir(a.getAttribute("data-comuna")); break;
      case "full": pantallaCompleta(v); break;
      case "atajos": alternarAtajos(); break;
      case "leyenda": alternarLeyenda(); break;
      case "pais": verPais(v); break;
      case "region":
        var antes = regionPedida(v);
        if (antes && antes !== "chile") v._galeRegion = antes;
        setProps(prefijo(v) + "-region", { data: a.getAttribute("data-region") });
        cerrarDetalles("details.menu[open]");
        break;
    }
  });

  // Dash cierra con Esc sus listas y calendarios: si había uno abierto, ese Esc no cierra nada más
  var emergenteAlEsc = false;
  window.addEventListener("keydown", function (e) {
    if (e.key === "Escape") emergenteAlEsc = !!document.querySelector(".dash-dropdown-content, .dash-datepicker-content");
  }, true);
  ns.emergenteAlEsc = function () { return emergenteAlEsc; };

  document.addEventListener("keydown", function (e) {
    if (menu && e.key === "Escape") { cerrarMenu(); e.preventDefault(); return; }
    if (e.key === "Escape" && emergenteAlEsc) return;
    if (menu && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
      var botones = Array.prototype.slice.call(menu.querySelectorAll(".menu-item"));
      var i = botones.indexOf(document.activeElement);
      var j = (i + (e.key === "ArrowDown" ? 1 : -1) + botones.length) % botones.length;
      botones[j].focus();
      e.preventDefault();
      return;
    }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    var v = visorActual();
    if (e.key === "Escape") {
      var atajos = document.getElementById("atajos");
      if (atajos && atajos.classList.contains("abierto")) { alternarAtajos(false); return; }
      if (document.querySelector("details.tile[open], details.menu[open]")) {
        cerrarDetalles("details.tile[open], details.menu[open]");
        return;
      }
      if (cerrarFicha(v)) return;
      var hoja = document.querySelector(".hoja:not([hidden])");
      var cerrar = hoja && hoja.querySelector(".hoja-cab button");
      if (cerrar) { cerrar.click(); return; }
      if (v && v.classList.contains("is-full")) pantallaCompleta(v, false);
      return;
    }
    if (escribiendo(e)) return;
    var k = e.key.toLowerCase();
    if (k === "f" && v) { pantallaCompleta(v); e.preventDefault(); }
    else if (/^[1-9]$/.test(k) && v) {
      var seg = v.querySelectorAll(".seg[data-capa]")[+k - 1];
      if (seg) seg.click();
    } else if (k === "/") {
      var buscador = document.querySelector("button.dash-dropdown.buscador");
      if (buscador) { e.preventDefault(); buscador.click(); }
    } else if (k === "l") {
      var ubicar = document.getElementById("inicio-ubicar");
      if (ubicar) ubicar.click();
    } else if (k === "r" && v) {
      var reg = v.querySelector("details.menu-region");
      if (reg) reg.open = !reg.open;
    } else if (k === "v" && v) {
      alternarViento(v);
    } else if (k === "c" && v) {
      encuadrarSeleccion(v);
    } else if (k === "t") {
      var tec = document.querySelector('[data-atajo="t"]');
      if (tec) tec.click();
    } else if (k === "e" && v) {
      alternarLeyenda();
    } else if (k === "n" && v) {
      verPais(v);
    } else if (k === "m") {
      var otra = document.querySelector(".escala-sel .seg:not(.on)");
      if (otra) otra.click();
    } else if (e.key === "?") {
      alternarAtajos();
    }
  });

  window.addEventListener("resize", cerrarMenu);
  document.addEventListener("scroll", cerrarMenu, { passive: true, capture: true });

  var pendiente = false;
  new MutationObserver(function () {
    if (pendiente) return;
    pendiente = true;
    requestAnimationFrame(function () {
      pendiente = false;
      document.querySelectorAll(".visor").forEach(enlazar);
    });
  }).observe(document.body, { childList: true, subtree: true });
})();
