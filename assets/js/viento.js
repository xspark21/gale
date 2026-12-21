/* Viento del mapa: estelas que avanzan hacia donde va, sobre las comunas de la región */
(function () {
  "use strict";

  var ns = window.galeViento = {};
  var CELDA = 18;
  var PUNTOS = 30;
  var PASO_MS = 33;
  var MUESTRAS = 60;
  var LENTO_MS = 36;
  var CLAVE = "tc-viento";

  var lento = false;

  function elegido() {
    try { return localStorage.getItem(CLAVE); } catch (e) { return null; }
  }

  function quieto() {
    var modo = elegido();
    if (modo) return modo === "quieto";
    return lento || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  function anillos(geo) {
    var out = [];
    geo.features.forEach(function (f) {
      var g = f.geometry;
      (g.type === "Polygon" ? [g.coordinates] : g.coordinates).forEach(function (poligono) { out.push(poligono); });
    });
    return out;
  }

  /* una celda de la máscara por cada CELDA px del mapa: dice si ahí hay región */
  function mascara(m, geo, nx, ny) {
    var lienzo = document.createElement("canvas");
    lienzo.width = nx;
    lienzo.height = ny;
    var c = lienzo.getContext("2d", { willReadFrequently: true });
    c.beginPath();
    anillos(geo).forEach(function (poligono) {
      poligono.forEach(function (anillo) {
        anillo.forEach(function (p, i) {
          var q = m.project(p);
          c[i ? "lineTo" : "moveTo"](q.x / CELDA, q.y / CELDA);
        });
        c.closePath();
      });
    });
    c.fill("evenodd");
    return c.getImageData(0, 0, nx, ny).data;
  }

  /* viento en cada celda, interpolado por distancia entre los centros de las comunas */
  function campo(e) {
    var m = e.m, nx = Math.ceil(e.ancho / CELDA), ny = Math.ceil(e.alto / CELDA);
    var dentro = mascara(m, e.geo, nx, ny);
    var c = { nx: nx, ny: ny, vx: new Float32Array(nx * ny), vy: new Float32Array(nx * ny), celdas: [] };
    for (var j = 0; j < ny; j++) {
      for (var i = 0; i < nx; i++) {
        var k = j * nx + i;
        if (dentro[4 * k + 3] < 128) continue;
        var ll = m.unproject([(i + 0.5) * CELDA, (j + 0.5) * CELDA]);
        var cos = Math.cos(ll.lat * Math.PI / 180), peso = 0, este = 0, norte = 0;
        e.datos.forEach(function (d) {
          var dx = (d[0] - ll.lng) * cos, dy = d[1] - ll.lat, w = 1 / (dx * dx + dy * dy + 1e-4);
          var rumbo = d[3] * Math.PI / 180;
          peso += w;
          este += w * d[2] * Math.sin(rumbo);
          norte += w * d[2] * Math.cos(rumbo);
        });
        este /= peso;
        norte /= peso;
        var kmh = Math.hypot(este, norte);
        if (kmh < 0.5) continue;
        // el rumbo se pasa a la pantalla con dos puntos del mapa: así sirve también con el mapa girado
        var a = m.project(ll), b = m.project([ll.lng + 0.01 * este / kmh / cos, ll.lat + 0.01 * norte / kmh]);
        var largo = Math.hypot(b.x - a.x, b.y - a.y) || 1, px = 20 + 2.2 * kmh;
        c.vx[k] = (b.x - a.x) / largo * px;
        c.vy[k] = (b.y - a.y) / largo * px;
        c.celdas.push(k);
      }
    }
    return c;
  }

  function celdaDe(c, x, y) {
    var i = Math.floor(x / CELDA), j = Math.floor(y / CELDA);
    return i < 0 || j < 0 || i >= c.nx || j >= c.ny ? -1 : j * c.nx + i;
  }

  function nacer(e, p) {
    var c = e.campo, k = c.celdas[Math.floor(Math.random() * c.celdas.length)];
    p.x = (k % c.nx + Math.random()) * CELDA;
    p.y = (Math.floor(k / c.nx) + Math.random()) * CELDA;
    p.vida = 1.2 + Math.random() * 2.6;
    p.xs = [p.x];
    p.ys = [p.y];
  }

  function avanzar(e, dt) {
    var c = e.campo;
    e.particulas.forEach(function (p) {
      p.vida -= dt;
      var k = p.muere ? -1 : celdaDe(c, p.x, p.y);
      if (p.vida < 0 || k < 0 || (!c.vx[k] && !c.vy[k])) p.muere = true;
      if (p.muere) {
        // la estela se recoge antes de renacer en otro lugar, para que no desaparezca de golpe
        p.xs.shift();
        p.ys.shift();
        if (p.xs.length < 2) { p.muere = false; nacer(e, p); }
        return;
      }
      p.x += c.vx[k] * dt;
      p.y += c.vy[k] * dt;
      p.xs.push(p.x);
      p.ys.push(p.y);
      if (p.xs.length > PUNTOS) { p.xs.shift(); p.ys.shift(); }
    });
  }

  function limpiar(e) {
    e.c.setTransform(1, 0, 0, 1, 0, 0);
    e.c.clearRect(0, 0, e.lienzo.width, e.lienzo.height);
    e.c.setTransform(e.dpr, 0, 0, e.dpr, e.corrido.x * e.dpr, e.corrido.y * e.dpr);
    e.c.strokeStyle = e.c.fillStyle = e.color;
    e.c.lineCap = "round";
  }

  function pintarEstelas(e) {
    limpiar(e);
    for (var s = 1; s < PUNTOS; s++) {
      var fuerza = s / (PUNTOS - 1);
      e.c.globalAlpha = e.fuerza * fuerza * fuerza;
      e.c.lineWidth = 0.8 + 1.1 * fuerza;
      e.c.beginPath();
      e.particulas.forEach(function (p) {
        var i = p.xs.length - PUNTOS + s;
        if (i < 1) return;
        e.c.moveTo(p.xs[i - 1], p.ys[i - 1]);
        e.c.lineTo(p.xs[i], p.ys[i]);
      });
      e.c.stroke();
    }
  }

  function pintarFlechas(e) {
    var c = e.campo, cada = 4;
    limpiar(e);
    e.c.globalAlpha = e.fuerza;
    e.c.lineWidth = 1.6;
    e.c.beginPath();
    c.celdas.forEach(function (k) {
      var i = k % c.nx, j = Math.floor(k / c.nx);
      if (i % cada !== 1 || j % cada !== 1) return;
      var px = Math.hypot(c.vx[k], c.vy[k]), ux = c.vx[k] / px, uy = c.vy[k] / px, largo = Math.min(38, 8 + px * 0.35);
      var x = (i + 0.5) * CELDA + ux * largo / 2, y = (j + 0.5) * CELDA + uy * largo / 2;
      e.c.moveTo(x - ux * largo, y - uy * largo);
      e.c.lineTo(x, y);
      e.c.lineTo(x - 5.5 * ux - 3.5 * uy, y - 5.5 * uy + 3.5 * ux);
      e.c.moveTo(x, y);
      e.c.lineTo(x - 5.5 * ux + 3.5 * uy, y - 5.5 * uy - 3.5 * ux);
    });
    e.c.stroke();
  }

  function preparar(e) {
    var caja = e.m.getCanvas().getBoundingClientRect(), antes = e.ancla && e.m.project(e.ancla);
    e.dpr = Math.min(window.devicePixelRatio || 1, 2);
    e.ancho = caja.width;
    e.alto = caja.height;
    e.lienzo.width = Math.round(e.ancho * e.dpr);
    e.lienzo.height = Math.round(e.alto * e.dpr);
    var mismaEscala = antes && e.zoom === e.m.getZoom() && e.giro === e.m.getBearing();
    var dx = mismaEscala ? antes.x - e.centro.x : 0, dy = mismaEscala ? antes.y - e.centro.y : 0;
    e.ancla = e.m.getCenter();
    e.zoom = e.m.getZoom();
    e.giro = e.m.getBearing();
    e.centro = e.m.project(e.ancla);
    e.corrido = { x: 0, y: 0 };
    e.oculto = false;
    e.color = getComputedStyle(document.documentElement).getPropertyValue("--fg").trim() || "#1c1c1e";
    e.fuerza = document.documentElement.getAttribute("data-theme") === "dark" ? 0.75 : 0.55;
    e.campo = campo(e);
    var n = e.campo.celdas.length ? Math.min(460, Math.max(24, Math.round(e.campo.celdas.length * CELDA * CELDA / 1500))) : 0;
    if (!mismaEscala || !e.particulas) e.particulas = [];
    e.particulas.length = Math.min(e.particulas.length, n);
    e.particulas.forEach(function (p) {
      p.x += dx;
      p.y += dy;
      p.xs = p.xs.map(function (x) { return x + dx; });
      p.ys = p.ys.map(function (y) { return y + dy; });
    });
    while (e.particulas.length < n) {
      var p = {};
      nacer(e, p);
      e.particulas.push(p);
    }
    if (!n) limpiar(e);
    else if (e.quieto) pintarFlechas(e);
    else if (!e.cuadro) { e.t = e.previo = e.n = e.suma = 0; e.cuadro = requestAnimationFrame(function (t) { cuadro(e, t); }); }
  }

  /* sin tarjeta gráfica, animar encima del mapa frena la página: ahí el viento queda en flechas */
  function medir(e, t) {
    if (e.previo) { e.suma += Math.min(200, t - e.previo); e.n++; }
    e.previo = t;
    if (e.n < MUESTRAS) return;
    if (e.suma / e.n > LENTO_MS && !elegido()) {
      lento = e.quieto = true;
      pintarFlechas(e);
    }
    e.n = e.suma = 0;
  }

  function cuadro(e, t) {
    e.cuadro = 0;
    if (!e.lienzo.isConnected || e.quieto || !e.particulas.length) return;
    e.cuadro = requestAnimationFrame(function (s) { cuadro(e, s); });
    medir(e, t);
    if (e.quieto || e.oculto || t - e.t < PASO_MS - 2) return;
    var dt = e.t ? Math.min(0.06, (t - e.t) / 1000) : 0.033;
    e.t = t;
    avanzar(e, dt);
    pintarEstelas(e);
  }

  /* al arrastrar, las estelas viajan con el mapa; al acercar o girar se rehacen */
  function mover(e) {
    if (!e.ancla) return;
    if (e.zoom !== e.m.getZoom() || e.giro !== e.m.getBearing()) {
      if (!e.oculto) { e.oculto = true; limpiar(e); }
      return;
    }
    var p = e.m.project(e.ancla);
    e.corrido = { x: p.x - e.centro.x, y: p.y - e.centro.y };
    if (e.quieto && e.particulas.length) pintarFlechas(e);
  }

  /* cambiar de región mueve la cámara varias veces seguidas: basta con calcular una */
  function pedir(e) {
    if (e.pedido) return;
    e.pedido = requestAnimationFrame(function () {
      e.pedido = 0;
      if (e.datos && e.lienzo.isConnected) preparar(e);
    });
  }

  function crear(m) {
    var lienzo = document.createElement("canvas");
    lienzo.className = "viento";
    lienzo.setAttribute("aria-hidden", "true");
    m.getCanvasContainer().appendChild(lienzo);
    var e = { m: m, lienzo: lienzo, c: lienzo.getContext("2d"), corrido: { x: 0, y: 0 } };
    m.on("move", function () { if (e.datos) mover(e); });
    m.on("moveend", function () { pedir(e); });
    m.on("resize", function () { pedir(e); });
    return e;
  }

  ns.actualizar = function (m, datos, geo, tema) {
    var e = m._galeViento;
    if (!datos || !datos.length || !geo) {
      if (e) { e.datos = null; e.particulas = []; e.corrido = { x: 0, y: 0 }; limpiar(e); }
      return;
    }
    if (!e) e = m._galeViento = crear(m);
    var firma = tema + JSON.stringify(datos);
    if (e.datos && e.firma === firma && e.geo === geo) return;
    e.firma = firma;
    e.datos = datos;
    e.geo = geo;
    e.quieto = quieto();
    preparar(e);
  };

  ns.quieto = quieto;

  ns.alternar = function (m) {
    var parar = !quieto(), e = m && m._galeViento;
    try { localStorage.setItem(CLAVE, parar ? "quieto" : "mueve"); } catch (err) { /* sin almacenamiento */ }
    if (e && e.datos) { e.quieto = parar; preparar(e); }
    return parar;
  };
})();
