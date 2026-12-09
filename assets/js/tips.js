/* tips.js: nivel de detalle (Shift o botón) y tarjeta flotante al pasar el mouse.
 * - Shift mantenido = detalle temporal; el botón del navbar lo deja fijo (se recuerda en localStorage).
 * - Las tarjetas se generan en el servidor (src/tips.py) y viven ocultas en #tip-bank; aquí solo se clonan.
 * - Fuentes de hover: cualquier elemento con data-tip="<clave>" y los puntos de los mapas (Plotly). */
(function () {
  var root = document.documentElement;
  var state = { persist: root.getAttribute('data-persist') === 'on', shift: false, x: 0, y: 0, src: null, mode: null };
  var card = document.createElement('div');
  card.id = 'tip-float';
  document.body.appendChild(card);

  function apply() {
    root.setAttribute('data-persist', state.persist ? 'on' : 'off');
    root.setAttribute('data-detail', (state.persist || state.shift) ? 'on' : 'off');
    if (card.style.display === 'block') place();
  }

  function place() {
    var w = card.offsetWidth, h = card.offsetHeight, m = 8;
    var left = state.x + 16, top = state.y + 16;
    if (left + w > window.innerWidth - m) left = state.x - 16 - w;
    if (top + h > window.innerHeight - m) top = window.innerHeight - m - h;
    card.style.left = Math.max(m, left) + 'px';
    card.style.top = Math.max(m, top) + 'px';
  }

  function find(key) {
    var bank = document.getElementById('tip-bank');
    if (!bank) return null;
    for (var i = 0; i < bank.children.length; i++) {
      if (bank.children[i].getAttribute('data-tip') === key) return bank.children[i];
    }
    return null;
  }

  function show(key, x, y) {
    var tip = find(key);
    if (!tip) { hide(); return; }
    card.innerHTML = tip.innerHTML;
    state.x = x; state.y = y;
    card.style.display = 'block';
    place();
  }

  function hide() { card.style.display = 'none'; state.src = null; state.mode = null; }

  /* ---- Shift y botón ---- */
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Shift' && !state.shift) { state.shift = true; apply(); }
  });
  document.addEventListener('keyup', function (e) {
    if (e.key === 'Shift') { state.shift = false; apply(); }
  });
  window.addEventListener('blur', function () { state.shift = false; apply(); });
  document.addEventListener('click', function (e) {
    if (!e.target.closest || !e.target.closest('.detail-toggle')) return;
    state.persist = !state.persist;
    try { localStorage.setItem('tc-detail', state.persist ? '1' : '0'); } catch (err) {}
    apply();
  });

  /* ---- Hover sobre elementos del DOM ---- */
  document.addEventListener('mouseover', function (e) {
    var t = e.target.closest ? e.target : e.target.parentElement;
    var el = t && t.closest('[data-tip]');
    if (el && el.closest('#tip-bank')) el = null;
    if (el) {
      if (state.src !== el) { state.src = el; state.mode = 'dom'; show(el.getAttribute('data-tip'), e.clientX, e.clientY); }
    } else if (state.mode === 'dom' || (state.mode === 'plotly' && !(t && t.closest('.js-plotly-plot')))) {
      hide();
    }
  });
  // mousemove se dispara decenas de veces por segundo; place() lee tamaños (fuerza layout), así que 1 vez por frame
  var moving = false;
  document.addEventListener('mousemove', function (e) {
    if (card.style.display !== 'block') return;
    state.x = e.clientX; state.y = e.clientY;
    if (moving) return;
    moving = true;
    requestAnimationFrame(function () { moving = false; place(); });
  }, { passive: true });
  // 'mouseleave' no burbujea hasta document: hay que escucharlo en <html>
  document.documentElement.addEventListener('mouseleave', hide);

  /* ---- Hover sobre los mapas (Plotly): customdata = nombre de la estación ---- */
  function bindPlotly() {
    document.querySelectorAll('.js-plotly-plot').forEach(function (gd) {
      var host = gd.closest('[id$="-map"]');
      if (!host || typeof gd.on !== 'function' || gd._tcEv === gd._ev) return;
      gd._tcEv = gd._ev;
      var page = host.id.split('-')[0];
      gd.on('plotly_hover', function (d) {
        var p = d.points && d.points[0];
        if (!p || p.customdata == null) return;
        state.mode = 'plotly'; state.src = null;
        var ev = d.event || {};
        show('st:' + page + ':' + p.customdata, ev.clientX, ev.clientY);
      });
      gd.on('plotly_unhover', hide);
    });
  }
  var queued = false;
  new MutationObserver(function () {
    if (queued) return;
    queued = true;
    requestAnimationFrame(function () { queued = false; bindPlotly(); });
  }).observe(document.body, { childList: true, subtree: true });
  bindPlotly();
})();
