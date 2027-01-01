import re
from datetime import date

import pytest

pytest.importorskip("dash")

import main  # noqa: E402,F401  registra las páginas
from pages import bitacora as pagina_bitacora  # noqa: E402
from pages import inicio, mapa  # noqa: E402
from src.datos.geo import normalizar  # noqa: E402
from src.dominio import bitacora, comuna  # noqa: E402
from src.dominio.lugares import PAIS  # noqa: E402
from src.ui import bitacora as ui_bitacora  # noqa: E402
from src.ui import estado, layout, mapas  # noqa: E402
from src.ui.components import opciones_comuna  # noqa: E402
from src.ui.ficha import ficha_estacion  # noqa: E402
from src.ui.mapas import mapa_lugares  # noqa: E402
from src.ui.tarjetas import banco  # noqa: E402
from tests.conftest import RM, VALPO  # noqa: E402


def _textos(nodo) -> str:
    if isinstance(nodo, (list, tuple)):
        return " ".join(_textos(n) for n in nodo)
    if isinstance(nodo, str):
        return nodo
    return _textos(getattr(nodo, "children", None) or "")


def test_layout_sin_datos_avisa(sin_datos):
    assert "Sin observaciones" in _textos(layout.create_layout())


def test_las_paginas_leen_los_datos_al_abrirse_y_no_al_importar(con_datos):
    assert callable(inicio.layout) and "Explorar la región" in _textos(mapa.layout())


def test_layout_con_datos_tiene_navegacion(con_datos):
    shell = layout.create_layout()
    assert shell.id == "app-shell"
    assert "Gale" in _textos(shell)


def test_la_region_sale_de_la_comuna(con_datos):
    tabla = layout.regiones_por_comuna()
    assert tabla["Viña del Mar"] == VALPO and tabla["Las Condes"] == RM and tabla[""] == RM


def test_inicio_con_aire_y_pronostico(con_datos, con_pronostico):
    fuente, avisos, hero, mosaico, dias, consejos = inicio.actualizar("Las Condes", "k")
    assert "Las Condes" in _textos(fuente)
    assert "Shift" in _textos(hero)
    texto = _textos(mosaico)
    assert "Entrenar afuera" in texto and "Lluvia hoy" in texto and "10 %" in texto
    assert "MP2,5" in texto and "µg/m³" in texto
    assert _textos(dias) and "Consejos de hoy" in _textos(consejos)


def test_el_aire_se_muestra_en_las_tres_escalas(con_datos, con_pronostico):
    # Parque O'Higgins: 30 µg/m³ de MP2,5, el doble de la guía OMS y aun así «Bueno» en la GEC
    for nodo in (inicio.actualizar("Santiago", "k")[2], mapa.detalle("Santiago", "k", None), banco(RM),
                 ficha_estacion("Parque O'Higgins"), mapa.tecnico(RM, "k")):
        texto = _textos(nodo)
        assert "2,0 veces la guía" in texto and "Moderado · ICA" in texto
    assert "sobre la guía de la OMS" in _textos(inicio.actualizar("Santiago", "k")[2])


def test_el_boton_mundo_cambia_nombre_color_y_mapa(con_datos, con_pronostico):
    def clases(nodo):
        return " ".join(getattr(n, "className", "") or "" for n in _nodos(nodo))

    chile, mundo = (inicio.actualizar("Santiago", "k", e)[2][1] for e in ("chile", "mundo"))
    assert "bl-hero c-bueno" in clases(chile) and "Aire bueno" in _textos(chile)
    assert "bl-hero c-regular" in clases(mundo) and "Aire aceptable, pero sobre la guía" in _textos(mundo)
    assert "Moderado (ICA" in _textos(mapa.detalle("Santiago", "k", None, "mundo"))
    assert "Moderado" in _textos(mapa.estaciones(RM, "k", "mundo")[1])

    def niveles(escala):
        fig, leyenda = mapa.dibujar(RM, "gec", "light", "k", escala)
        relleno = [t for t in fig.data if t.type == "choroplethmap"][-1]
        return dict(zip(relleno.locations, relleno.z)), relleno.zmax, _textos(leyenda)

    z, tope, _ = niveles("chile")
    assert z["santiago"] == 0 and tope == 4.5
    z, tope, texto = niveles("mundo")
    assert z["santiago"] == 1 and tope == 5.5 and "Peligroso" in texto and "IQAir" in texto
    # una región sin estaciones también se pinta con el índice de la EPA
    assert mapa.dibujar("Arica y Parinacota", "gec", "light", "k", "mundo")[0].data


def test_la_vista_de_todo_chile(con_datos, con_pronostico):
    for capa in ("temp", "gec", "o3", "est"):
        fig, _ = mapa.dibujar(PAIS, capa, "light", "k")
        coropletas = [t for t in fig.data if t.type == "choroplethmap"]
        assert all(t.geojson.startswith("/geo/chile.json?v=") for t in coropletas)
        estaciones = {e for t in fig.data if t.type == "scattermap" for e in (t.customdata if t.customdata is not None else ())}
        assert {"Las Condes", "Viña del Mar"} <= estaciones
    claves = {t.to_plotly_json()["props"]["data-tip"] for t in banco(PAIS)}
    assert {"co:arica", "co:las condes", "st:Viña del Mar"} <= claves
    assert "Viña del Mar" in _textos(mapa.estaciones(PAIS, "k")[1])
    assert "Viña del Mar" in _textos(mapa.tecnico(PAIS, "k"))

    ids = {f["id"] for f in main.server.test_client().get("/geo/chile.json").get_json()["features"]}
    con_region = {c["comuna"] for c in comuna.opciones()}
    assert {normalizar(c) for c in con_region} <= ids


def test_inicio_no_usa_una_estacion_lejana(con_datos, con_pronostico):
    e = comuna.estado("Santo Domingo")
    assert e.dia is None and e.distancia_km > comuna.KM_REPRESENTATIVA
    fuente, avisos, *_ = inicio.actualizar("Santo Domingo", "k")
    assert "Sin datos de MP2,5" in _textos(fuente) and "No hay MP2,5 medido" in _textos(avisos)


def test_inicio_sin_estaciones_ni_pronostico(con_datos):
    _, avisos, _, _, dias, _ = inicio.actualizar("Arica", "k")
    assert "No hay MP2,5 medido" in _textos(avisos)
    assert "Aún no hay pronóstico" in _textos(dias)


@pytest.mark.parametrize("capa", ["temp", "gec", "o3", "est"])
@pytest.mark.parametrize("tema", ["light", "dark"])
def test_el_visor_dibuja_cada_capa(con_datos, con_pronostico, capa, tema):
    for dibujar in (inicio.dibujar, mapa.dibujar):
        fig, leyenda = dibujar(RM, capa, tema, "k")
        assert fig.data and leyenda
        assert fig.layout.uirevision == RM and len(fig.layout.meta["encuadre"]) == 4


def test_el_visor_dibuja_una_region_sin_estaciones(con_datos, con_pronostico):
    region = comuna.region_mapa(comuna.buscar("Arica").region)
    assert region == "Arica y Parinacota"
    for capa in ("temp", "gec", "o3", "est"):
        fig, _ = mapa.dibujar(region, capa, "light", "k")
        assert fig.data


def test_mapa_detalle_estaciones_y_tecnico(con_datos, con_pronostico):
    texto = _textos(mapa.detalle("Las Condes", "k", "Santiago"))
    assert "Las Condes" in texto and "Seguir esta comuna" in texto
    assert "Es tu comuna" in _textos(mapa.detalle("Las Condes", "k", "Las Condes"))
    titulo, lista = mapa.estaciones(RM, "k")
    assert "al día" in titulo and "Parque O'Higgins" in _textos(lista)
    tabla = _textos(mapa.tecnico(RM, "k"))
    assert "Parque O'Higgins" in tabla and "Las Condes" in tabla


def test_estado_de_comuna_usa_la_estacion_mas_cercana(con_datos, con_pronostico):
    e = comuna.estado("Las Condes")
    assert e.dia.estacion == "Las Condes" and e.representativa and e.o3 == 40.0
    assert comuna.estado("comuna inventada").comuna == comuna.POR_DEFECTO


def test_tarjetas_de_comunas_y_estaciones(con_datos, con_pronostico):
    claves = {t.to_plotly_json()["props"]["data-tip"] for t in banco(RM)}
    assert {"co:las condes", "st:Las Condes", "st:Parque O'Higgins"} <= claves
    texto = _textos(banco(RM))
    assert "Shift" in texto and "µg/m³" in texto
    assert banco(None) == []


def test_clic_en_el_mapa_elige_la_comuna_del_punto(con_datos, con_pronostico):
    lc = comuna.buscar("Las Condes")
    assert comuna.en_punto(lc.lat, lc.lon) == "Las Condes"
    assert comuna.en_punto(-33.0, -75.0) is None


def test_sin_estacion_usa_el_modelo_y_lo_dice(con_datos, con_pronostico):
    fuente, avisos, hero, _, _, _ = inicio.actualizar("Arica", "k")
    assert "estimado" in _textos(fuente)
    assert "no una medición" in _textos(avisos)
    assert "estimado" in _textos(hero)


def test_proximos_dias_muestran_aire_estimado(con_datos, con_pronostico):
    _, _, _, _, dias, _ = inicio.actualizar("Viña del Mar", "k")
    assert "estimado" in _textos(dias)


def test_tarjetas_de_una_region_sin_estaciones(con_datos, con_pronostico):
    region = comuna.estado("Arica").region
    claves = {t.to_plotly_json()["props"]["data-tip"] for t in banco(region)}
    assert "co:arica" in claves


def test_la_ubicacion_elige_la_comuna_mas_cercana(con_datos):
    lc = comuna.buscar("Las Condes")
    valor, seguida, aviso = inicio.ubicar({"lat": lc.lat + 0.01, "lon": lc.lon})
    assert valor == seguida == "Las Condes" and aviso == "Estás en Las Condes."
    assert "fuera de Chile" in inicio.ubicar({"lat": 40.4, "lon": -3.7})[2]
    assert "permiso" in inicio.ubicar({"error": 1})[2]


def test_las_opciones_de_comuna_se_buscan_sin_tildes_ni_region():
    op = next(o for o in opciones_comuna(comuna.opciones()) if o["value"] == "Viña del Mar")
    assert "vina del mar" in op["search"] and "Valparaíso" not in op["search"]
    andes = next(o for o in opciones_comuna(comuna.opciones()) if o["value"] == "Los Andes")
    assert "san" not in andes["search"].lower()


def test_la_capa_de_aire_colorea_tambien_las_comunas_estimadas(con_datos, con_pronostico):
    fig, _ = mapa.dibujar(RM, "gec", "light", "k")
    pintadas = {c for t in fig.data if t.type == "choroplethmap" and t.meta == "co" and t.z is not None
                for c in t.locations}
    assert "santiago" in pintadas and "las condes" in pintadas


def test_la_ficha_de_estacion_cuenta_su_transmision(con_datos, con_pronostico):
    texto = _textos(ficha_estacion("Las Condes", "Santiago"))
    assert "Estación SINCA" in texto and "Último dato" in texto
    assert "Transmisión" in texto and "/24" in texto and "del centro de Santiago" in texto
    assert "No encontramos" in _textos(ficha_estacion("Estación inventada"))


def _salida(fecha, lugar="Cerro Manquehue", actividad="Trekking", notas=""):
    return {"id": fecha + lugar, "fecha": fecha, "comuna_lugar": lugar, "actividad": actividad, "notas": notas,
            "duracion_min": 150, "distancia_km": 6.5, "altitud_m": 1100, "pm25_aire": 12.5,
            "condicion_aire": "Bueno", "fuente_aire": "SINCA", "aire_origen": "medido", "lat": -33.35, "lon": -70.57}


def test_formato_chileno_de_la_bitacora():
    assert ui_bitacora.cifra(1100.0, 0) == "1.100"
    assert ui_bitacora.cifra(6.5) == "6,5" and ui_bitacora.cifra(10.0) == "10" and ui_bitacora.cifra(None) == "0"
    assert [ui_bitacora.duracion(m) for m in (150, 45, 60)] == ["2 h 30 min", "45 min", "1 h"]
    assert ui_bitacora.fecha_corta("2026-12-21") == "lun 21 dic"


def test_calendario_de_la_bitacora(monkeypatch):
    monkeypatch.setattr(ui_bitacora, "hoy_local", lambda: date(2026, 12, 21))
    regs = [_salida("2026-12-05")] * 3 + [_salida("2026-12-09")]
    cal = ui_bitacora.calendario(regs, 2026, 12, "2026-12-09")
    dias = {c.id["fecha"]: c for c in cal.children if isinstance(getattr(c, "id", None), dict)}
    assert dias["2026-12-05"].id["type"] == "bit-dia" and "n3" in dias["2026-12-05"].className
    assert "sel" in dias["2026-12-09"].className and "hoy" in dias["2026-12-21"].className
    assert dias["2026-12-01"].id["type"] == "bit-dia-libre"
    assert "2026-12-25" not in dias


def test_lista_de_salidas():
    filas = ui_bitacora.lista([_salida("2026-12-05"), _salida("2026-11-20", "Ñuñoa", "Caminata")], True, "")
    texto = _textos(filas)
    assert "Diciembre 2026" in texto and "Noviembre 2026" in texto and "sáb 5 dic" in texto
    assert ui_bitacora.lista([], False, "Nada por aquí").children == "Nada por aquí"


def test_filtros_de_la_bitacora():
    regs = [_salida("2026-12-05"), _salida("2026-12-06", "Ñuñoa", "Caminata", "viento en la cumbre"),
            _salida("2026-11-20")]
    mes = regs[:2]
    filtro = pagina_bitacora.FILTRO
    assert pagina_bitacora._filtradas(regs, mes, filtro) == mes
    assert pagina_bitacora._filtradas(regs, mes, {**filtro, "act": "Caminata"}) == [regs[1]]
    assert pagina_bitacora._filtradas(regs, mes, {**filtro, "dia": "2026-12-05"}) == [regs[0]]
    assert pagina_bitacora._filtradas(regs, mes, {**filtro, "texto": "CUMBRE"}) == [regs[1]]
    manquehue = {**filtro, "lugar": "cerromanquehue"}
    assert pagina_bitacora._filtradas(regs, mes, manquehue) == [regs[0], regs[2]]


def test_mapa_de_lugares():
    vacio = mapa_lugares([], None, centro_vacio=(-33.42, -70.5))
    assert len(vacio.data) == 1 and vacio.layout.map.center.lat == -33.42
    puntos = [{"clave": c, "lugar": f"{n}, Las Condes", "lat": -33.35 - i / 10, "lon": -70.57, "visitas": v,
               "ultima": "lun 1 dic", "actividades": "Trote", "cod": "{}"}
              for i, (c, n, v) in enumerate((("a", "Cerro A", 1), ("b", "Cerro B", 4)))]
    fig = mapa_lugares(puntos, "dark", sel="b")
    assert [t.meta for t in fig.data] == ["sel", "lugares", "etiquetas"]
    assert list(fig.data[2].text) == ["Cerro A", "Cerro B"]
    assert mapa_lugares(puntos, "light").data[0].meta == "lugares"


def test_la_vista_previa_muestra_el_aire_y_no_una_dosis():
    aire = {"pm25": 12.5, "condicion": "Bueno", "fuente": "Estación X", "estimado": False}
    texto = _textos(ui_bitacora.estimacion(aire, True, 120, None))
    assert "12,5" in texto and "µg/m³ de MP2,5" in texto and "Aire bueno" in texto and "Estación X" in texto
    assert "1 h según la distancia" in _textos(ui_bitacora.estimacion(aire, True, 60, "según la distancia"))
    assert "se guarda igual" in _textos(ui_bitacora.estimacion(None, True, 120, None))
    assert "elige el punto en el mapa" in _textos(ui_bitacora.estimacion(None, False, 120, None))


def test_la_bitacora_ya_no_muestra_dosis_ni_descuentos_por_altura():
    regs = [_salida("2026-12-05"), {**_salida("2026-12-06"), "aire_origen": None, "pm25_inhalado_ug": 31.5,
                                    "pureza_relativa_pct": 25, "fuente_aire": "medición 01-12 05:00"}]
    punto = bitacora.lugares_registrados(regs)[0][0]
    texto = " ".join(_textos(x) for x in (
        ui_bitacora.lista(regs, False, ""), ui_bitacora.resumen_mes(regs, regs, 12), ui_bitacora.ficha_lugar(punto, regs),
        ui_bitacora.calendario(regs, 2026, 12, None), ui_bitacora.bienvenida(), ui_bitacora.acceso(), pagina_bitacora.layout))
    assert "12,5" in texto and "31,5" not in texto and "sin dato" in texto and "podía ser de otro momento" in texto
    assert not re.search(r"µg(?!/m³)|respira(?!t)|menos por la altura|limpia la altura|descuent", texto)


def test_las_figuras_del_mapa_piden_los_poligonos_por_url(con_datos, con_pronostico):
    for capa in ("temp", "gec", "o3", "est"):
        fig, _ = mapa.dibujar(RM, capa, "light", "k")
        coropletas = [t for t in fig.data if t.type == "choroplethmap"]
        assert coropletas and all(t.geojson.startswith("/geo/metropolitana.json?v=") for t in coropletas)
        # el color va bajo las calles; los límites y los marcadores, encima
        assert coropletas[0].below == mapas.BAJO_NOMBRES
        assert all(t.below == mapas.BAJO_CALLES for t in coropletas[1:])
        assert all(t.below == "" for t in fig.data if t.type == "scattermap")
        assert ("viento" in fig.layout.meta) == (capa == "temp")
    _, _, kmh, rumbo = mapa.dibujar(RM, "temp", "light", "k")[0].layout.meta["viento"][0]
    assert (kmh, rumbo) == (8.0, 20)


def test_la_ruta_de_poligonos_sirve_una_region(con_datos):
    cliente = main.server.test_client()
    r = cliente.get("/geo/metropolitana.json")
    assert r.status_code == 200 and "immutable" in r.headers["Cache-Control"]
    ids = {f["id"] for f in r.get_json()["features"]}
    assert {"santiago", "las condes", "puente alto"} <= ids and "vina del mar" not in ids
    assert cliente.get("/geo/narnia.json").status_code == 404


def test_los_graficos_tecnicos_tienen_alto_fijo_al_cambiar_de_comuna(con_datos, con_pronostico):
    # Dash pone height:100% en línea; si el alto va solo en una clase, el gráfico reutilizado queda en 0
    for nombre in ("Santiago", "Viña del Mar", "Arica"):
        cuerpo = estado.tecnico(comuna.estado(nombre), "light")
        graficos = [n for n in _nodos(cuerpo) if type(n).__name__ == "Graph"]
        assert graficos and all(g.style == estado.ALTO_GRAFICO for g in graficos)


def _nodos(nodo):
    yield nodo
    hijos = getattr(nodo, "children", None)
    for h in hijos if isinstance(hijos, (list, tuple)) else [hijos] if hijos is not None else []:
        yield from _nodos(h)


def test_el_grafico_de_meses_tiene_escala_con_la_guia_y_avisa_si_no_hay_mediciones():
    def meses(*valores):
        return {"meses": [{"año": 2026, "mes": 7 + i, "pm25": v} for i, v in enumerate(valores)]}

    vacio = ui_bitacora._meses(meses(None, None, None, None, None, None), 2026, 12)
    assert not [n for n in _nodos(vacio) if "mes-pista" in (getattr(n, "className", "") or "")]
    assert "Ninguna salida" in vacio.children[1].children

    lleno = list(_nodos(ui_bitacora._meses(meses(None, 9, None, 37, 22, 18), 2026, 12)))
    alto = {n.title: float(n.children.style["height"][:-1]) for n in lleno
            if "mes-pista" in (getattr(n, "className", "") or "") and n.children is not None}
    guia = next(float(n.style["bottom"][:-1]) for n in lleno if getattr(n, "className", "") == "meses-guia")
    assert len(alto) == 4 and max(alto.values()) < 90
    assert alto["Diciembre 2026: 18 µg/m³"] > guia > alto["Agosto 2026: 9 µg/m³"]
