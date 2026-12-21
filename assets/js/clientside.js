(function () {
  "use strict";

  var GEO = "tc-geo";
  var SEPARADOR = "__otras";

  function guardar(modo) {
    try { localStorage.setItem(GEO, modo); } catch (e) { /* sin almacenamiento */ }
  }

  function clave(texto) {
    return String(texto || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().split(/\s+/).join(" ").trim();
  }

  // Dash mide el menú al montarlo con la búsqueda anterior aún aplicada y queda de una fila: se reabre una vez
  var reabierto = 0;
  document.addEventListener("click", function (e) {
    var boton = e.target.closest && e.target.closest("button.dash-dropdown");
    if (!boton) return;
    setTimeout(function () {
      var lista = document.querySelector(".dash-options-list-virtualized");
      var total = lista && lista.firstElementChild ? parseFloat(lista.firstElementChild.style.height) : 0;
      if (Date.now() - reabierto > 2000 && lista && lista.getBoundingClientRect().height < 120 && total > 600) {
        reabierto = Date.now();
        boton.click();
        setTimeout(function () { boton.click(); }, 40);
        return;
      }
      var buscar = document.querySelector(".dash-dropdown-search");
      if (buscar) buscar.focus();
    }, 180);
  });

  window.dash_clientside = Object.assign({}, window.dash_clientside, {
    gale: {
      resaltar: function (nombre, id) {
        var visor = document.getElementById(id);
        visor = visor && visor.closest(".visor");
        if (visor && window.galeVisor) window.galeVisor.marcar(visor, clave(nombre));
        return clave(nombre);
      },

      ordenarComunas: function (region, opciones, tabla) {
        var nu = window.dash_clientside.no_update;
        if (!region || !opciones || !tabla) return nu;
        var propias = [], otras = [];
        opciones.forEach(function (o) {
          if (o.value === SEPARADOR) return;
          (tabla[o.value] === region ? propias : otras).push(o);
        });
        if (!propias.length) return nu;
        return propias.concat([{ label: "Otras regiones", value: SEPARADOR, disabled: true, search: "" }], otras);
      },

      ubicar: function (n) {
        var nu = window.dash_clientside.no_update;
        var modo = null;
        try { modo = localStorage.getItem(GEO); } catch (e) { /* sin almacenamiento */ }
        var pedido = n > 0;
        if (!pedido && modo !== "sigue") return nu;
        if (!navigator.geolocation) return pedido ? { error: 0 } : nu;
        var boton = document.getElementById("inicio-ubicar");
        if (pedido && boton) boton.classList.add("buscando");
        return new Promise(function (resolver) {
          navigator.geolocation.getCurrentPosition(function (pos) {
            guardar("sigue");
            resolver({ lat: pos.coords.latitude, lon: pos.coords.longitude, t: Date.now() });
          }, function (err) {
            if (err.code === 1) guardar("no");
            resolver(pedido || err.code === 1 ? { error: err.code, t: Date.now() } : nu);
          }, { timeout: 10000, maximumAge: 300000 });
        });
      },

      marcarUbicacion: function (valor, ubicada) {
        if (ubicada && valor && valor !== ubicada) guardar("manual");
        var aqui = ubicada && valor === ubicada;
        return "btn-ico ubicar" + (aqui ? " aqui" : "");
      },

      avisar: function (texto) {
        if (texto && window.galeVisor) window.galeVisor.aviso(texto);
        return window.dash_clientside.no_update;
      }
    }
  });
})();
