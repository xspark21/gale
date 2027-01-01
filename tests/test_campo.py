import re
import struct
import zlib

import dash
import numpy as np
import pandas as pd
import pytest
from conftest import RM, VALPO

import main
from pages import mapa
from src.datos import pronostico, relieve
from src.datos.geo import comuna_en, haversine_km, normalizar
from src.dominio import campo, clima_comunal, comuna
from src.dominio.lugares import PAIS
from src.ui import imagen, layout, mapas, tarjetas, tema
from src.ui.estado import _color_t
from src.ui.layout import INDEX_STRING, menu_apariencia


def _pixel(c, lat, lon):
    (f0, f1), (c0, c1) = relieve.a_pixel(np.array([c.caja[3], c.caja[1]]), np.array([c.caja[0], c.caja[2]]))
    f, k = relieve.a_pixel(lat, lon)
    alto, ancho = c.valores.shape
    return int((f - f0) / (f1 - f0) * alto), int((k - c0) / (c1 - c0) * ancho)


def _textos(nodo) -> str:
    return str(nodo)


def test_la_mascara_coincide_con_los_poligonos():
    claves = frozenset(clima_comunal.comunas_de("valparaiso")["comuna"].map(normalizar))
    v = relieve.ventana(-71.9, -33.9, -70.0, -32.0)
    filas, cols = (np.arange(a + 0.5, b, 3) for a, b in ((v.fila0, v.fila1), (v.col0, v.col1)))
    m = relieve.mascara(claves, filas, cols)
    lat, _ = relieve.a_grados(filas, cols[0])
    _, lon = relieve.a_grados(filas[0], cols)
    esperada = np.array([[comuna_en(a, o) in claves for o in lon] for a in lat])
    # un punto sobre el borde mismo puede caer a cualquier lado
    assert 0.2 < m.mean() < 0.8 and (m != esperada).mean() < 0.002


def test_ida_y_vuelta_entre_grados_y_pixeles():
    lat, lon = np.array([-18.0, -33.45, -55.0]), np.array([-70.3, -70.66, -67.0])
    otra = relieve.a_grados(*relieve.a_pixel(lat, lon))
    assert np.allclose(otra[0], lat) and np.allclose(otra[1], lon)


@pytest.mark.parametrize("lat, lon, minima, maxima", [(-33.45, -70.66, 480, 640), (-39.42, -71.94, 2200, 2900), (-33.02, -71.60, 0, 250)])
def test_el_relieve_esta_en_su_lugar(lat, lon, minima, maxima):
    # Santiago, el volcán Villarrica y Viña del Mar: un relieve corrido o dado vuelta no cumple los tres
    f, c = (int(x) for x in relieve.a_pixel(lat, lon))
    cerca = relieve._archivo()["altura"][f - 2:f + 3, c - 2:c + 3]
    assert minima <= cerca.max() <= maxima


@pytest.mark.parametrize("region", ["metropolitana", "magallanes", PAIS])
def test_la_temperatura_sigue_el_relieve(con_datos, con_rejilla, region):
    c = campo.temperatura(region)
    lz = campo._lienzo(region)
    z = campo._muestrear(relieve.altura(lz.ventana), lz.filas - lz.ventana.fila0 - 0.5, lz.cols - lz.ventana.col0 - 0.5)
    error = np.abs(c.valores - (20 - 6 * z / 1000))[c.alfa > 0]
    assert error.mean() < 0.4 and np.percentile(error, 99) < 3


def test_de_noche_el_valle_puede_estar_mas_frio_que_el_cerro():
    p = relieve.puntos()
    inversion = p.assign(T=5 + 4 * p["z"] / 1000)
    _, gradiente = campo.interpolar(inversion, np.array([-33.45]), np.array([-70.66]))
    assert 2 < gradiente[0] <= campo.GRADIENTE_MAX[1]


def test_el_mapa_usa_la_imagen_y_solo_pinta_enteras_las_islas(con_datos, con_rejilla):
    fig, leyenda = mapa.dibujar(VALPO, "temp", "dark", "k", None, "daltonismo")
    (capa,) = fig.layout.map.layers
    assert capa.sourcetype == "image" and capa.below == mapas.BAJO_CALLES
    assert capa.source.startswith("/campo/temp/valparaiso.png?tema=dark&estilo=daltonismo&v=")
    limites, *relleno = [t for t in fig.data if t.type == "choroplethmap"]
    assert {"valparaiso", "isla de pascua"} <= set(limites.locations)
    assert {c for t in relleno for c in t.locations} == {"isla de pascua", "juan fernandez"}
    assert "altura del terreno" in _textos(leyenda)


def test_sin_la_rejilla_se_pintan_las_comunas(con_datos, con_pronostico):
    fig, leyenda = mapa.dibujar(RM, "temp", "light", "k")
    assert not fig.layout.map.layers
    relleno = [t for t in fig.data if t.type == "choroplethmap"][-1]
    assert "santiago" in relleno.locations and relleno.zmax == tema.RANGO_T[1]
    assert "centro de cada comuna" in _textos(leyenda) and "ahí no se mide" in _textos(leyenda)


def test_los_puntos_muestran_la_temperatura_de_ahora_y_dicen_de_donde_sale(con_datos, con_rejilla):
    fig, leyenda = mapa.dibujar(RM, "temp", "light", "k")
    st = next(t for t in fig.data if t.meta == "est")
    # las observaciones de prueba terminan en 20°; el modelo da 20 + número de estación
    assert dict(zip(st.customdata, st.text)) == {"Parque O'Higgins": "21°", "Las Condes": "22°"}
    assert "ahí no se mide" in _textos(leyenda) and "última medición" not in _textos(leyenda)


def test_la_tarjeta_de_estacion_no_mezcla_la_humedad_de_otra_hora(con_datos, con_pronostico):
    def linea() -> str:
        (t,) = [t for t in tarjetas.banco(RM) if getattr(t, "data-tip") == "st:Parque O'Higgins"]
        return re.search(r"Temperatura [^']*Open-Meteo", _textos(t)).group()

    # las observaciones de prueba tienen 60 % de humedad; el modelo da 40 + número de estación
    assert linea().startswith("Temperatura 21.0 °C · HR 41 %")
    pronostico.guardar_estaciones(pd.DataFrame({"key": ["1"], "hora": clima_comunal.hora_actual(), "T": 21.0}))
    assert "21.0 °C" in linea() and "60" not in linea() and "41" not in linea()


def test_una_pestana_abierta_se_actualiza_con_la_hora_y_con_el_pronostico(con_datos, con_pronostico, monkeypatch):
    def capas():
        return mapa.dibujar(RM, "temp", "light", "k")[0].layout.map.layers

    clave = layout.tick(0, None)
    assert layout.tick(1, clave) is dash.no_update and not capas()

    p = relieve.puntos()
    ahora = clima_comunal.hora_actual()
    pronostico.guardar_rejilla(pd.concat([pd.DataFrame({"punto": p["punto"], "hora": h, "T": t})
                                          for h, t in ((ahora, 20.0), (ahora + pd.Timedelta(hours=1), 25.0))]))
    con_grilla = layout.tick(2, clave)
    assert con_grilla is not dash.no_update and layout.tick(3, con_grilla) is dash.no_update
    antes = capas()[0].source

    monkeypatch.setattr(clima_comunal, "hora_actual", lambda: ahora + pd.Timedelta(hours=1))
    despues = layout.tick(4, con_grilla)
    assert despues is not dash.no_update and layout.tick(5, despues) is dash.no_update
    assert capas()[0].source != antes


def test_el_mp25_llega_hasta_donde_representa_una_estacion(con_datos, con_pronostico):
    c = campo.mp25("metropolitana")
    est = comuna.estaciones_region(PAIS)
    for e in est[est["region"] == RM].itertuples():
        f, k = _pixel(c, e.lat, e.lon)
        assert c.alfa[f, k] == 1 and abs(c.valores[f, k] - e.pm25_24) < 1
    lz = campo._lienzo("metropolitana")
    lat, lon = relieve.a_grados(lz.filas[:, None], lz.cols[None])
    d = np.min([haversine_km(lat, lon, e.lat, e.lon) for e in est.itertuples()], axis=0)
    assert not c.alfa[d > comuna.KM_REPRESENTATIVA * 1.01].any()
    assert (c.alfa[(d < comuna.KM_REPRESENTATIVA - campo.BORDE_KM * 1.1) & lz.dentro] == 1).all()
    v = c.valores[c.alfa > 0]
    assert est["pm25_24"].min() - 1e-9 <= v.min() and v.max() <= est["pm25_24"].max() + 1e-9


def test_el_mp25_no_reemplaza_la_condicion_oficial(con_datos, con_pronostico):
    assert list(mapas.CAPAS)[:3] == ["temp", "gec", "pm25"]
    fig, leyenda = mapa.dibujar(RM, "pm25", "light", "k")
    assert fig.layout.map.layers[0].source.startswith("/campo/pm25/metropolitana.png")
    assert len([t for t in fig.data if t.type == "choroplethmap"]) == 1
    assert "No es la condición del aire" in _textos(leyenda) and "left': '33%'" in _textos(leyenda)
    assert not mapa.dibujar(RM, "gec", "light", "k")[0].layout.map.layers


def test_la_imagen_es_un_png_con_los_colores_del_estilo():
    c = campo.Campo(np.array([[0.0, 18.0], [40.0, -5.0]]), np.array([[1.0, 1.0], [1.0, 0.0]]), (0, 0, 1, 1))
    png = imagen.pintar(c, tema.campo("temp", "light", "azul"))
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", png[16:24]) == (2, 2)
    largo = struct.unpack(">I", png[33:37])[0]
    px = np.frombuffer(zlib.decompress(png[41:41 + largo]), np.uint8).reshape(2, 9)[:, 1:].reshape(2, 2, 4)
    colores = [v for _, v in tema.campo("temp", "light", "azul")]
    assert "#" + bytes(px[0, 0, :3]).hex() == colores[0] and "#" + bytes(px[1, 0, :3]).hex() == colores[-1]
    assert px[0, 0, 3] == round(255 * imagen.OPACIDAD) and px[1, 1, 3] == 0


def test_la_ruta_de_las_imagenes(con_datos, con_rejilla):
    cliente = main.server.test_client()
    r = cliente.get(f"/campo/temp/metropolitana.png?tema=dark&estilo=azul&v={campo.version('temp')}")
    assert r.status_code == 200 and r.mimetype == "image/png" and "immutable" in r.headers["Cache-Control"]
    assert cliente.get("/campo/temp/metropolitana.png?v=vieja").headers["Cache-Control"] == "no-store"
    assert cliente.get("/campo/temp/metropolitana.png?tema=x&estilo=y").data == cliente.get(
        "/campo/temp/metropolitana.png?tema=light&estilo=verde").data
    assert r.data != cliente.get("/campo/temp/metropolitana.png?tema=dark&estilo=verde").data
    assert [cliente.get(u).status_code for u in (
        "/campo/temp/narnia.png", "/campo/gec/chile.png", "/campo/temp/Metropolitana de Santiago.png")] == [404] * 3


def test_sin_rejilla_la_ruta_no_inventa_una_imagen(con_datos, con_pronostico):
    assert main.server.test_client().get("/campo/temp/metropolitana.png").status_code == 404


def test_la_rejilla_guarda_una_hora_por_punto(con_rejilla):
    ahora = pronostico.rejilla_en(clima_comunal.hora_actual())
    assert len(ahora) == len(relieve.puntos()) and ahora["punto"].is_unique
    r = relieve.rejilla()
    assert 300 < len(r) < 400 and not set(r["punto"]) & {normalizar(c) for c in clima_comunal.comunas_de(PAIS)["comuna"]}


# matrices de Machado et al. (2009) para la deficiencia completa, en RGB lineal
VISION = {
    "normal": np.eye(3),
    "deuteranopia": np.array([[.367322, .860646, -.227968], [.280085, .672501, .047413], [-.01182, .04294, .968881]]),
    "protanopia": np.array([[.152286, 1.052583, -.204868], [.114503, .786281, .099216], [-.003882, -.048116, 1.051998]]),
    "tritanopia": np.array([[1.255528, -.076749, -.178779], [-.078411, .930809, .147602], [.004733, .691367, .3039]]),
}


def _oklab(color: str, vision: str) -> np.ndarray:
    c = np.array([int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)])
    lineal = np.clip(VISION[vision] @ np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4), 0, 1)
    lms = np.cbrt(np.array([[.4122214708, .5363325363, .0514459929], [.2119034982, .6806995451, .1073969566],
                            [.0883024619, .2817188376, .6299787005]]) @ lineal)
    return np.array([[.2104542553, .7936177850, -.0040720468], [1.9779984951, -2.4285922050, .4505937099],
                     [.0259040371, .7827717662, -.8086757660]]) @ lms


@pytest.mark.parametrize("nombre_tema", ["light", "dark"])
@pytest.mark.parametrize("vision", list(VISION))
def test_el_estilo_para_daltonismo_se_distingue(nombre_tema, vision):
    condiciones = [_oklab(tema.color_condicion(c, nombre_tema, "daltonismo"), vision) for c in tema.CLAVES_EPA]
    assert min(np.linalg.norm(a - b) for i, a in enumerate(condiciones) for b in condiciones[:i]) > 0.12
    for cual, valores in (("temp", range(0, 41, 10)), ("pm25", (0, 8, 15, 25, 35, 50, 110, 170))):
        c = tema.campo(cual, nombre_tema, "daltonismo")
        tonos = [_oklab(tema._color_en(c, v), vision) for v in valores]
        assert min(np.linalg.norm(a - b) for i, a in enumerate(tonos) for b in tonos[:i]) > 0.10


def test_cada_tema_y_estilo_trae_sus_variables():
    css = tema.css_colores()
    for t in tema.PALETAS:
        for e in tema.ESTILOS:
            bloque = re.search(rf'\[data-theme="{t}"\]\[data-estilo="{e}"\],[^{{]*\{{([^}}]*)\}}', css).group(1)
            assert f"--c-bueno:{tema.color_condicion('Bueno', t, e)};" in bloque
            assert all(f"--t-{v}:#" in bloque for v in range(0, 41))
    assert tema.color_condicion("Bueno", "light", "azul") == tema.color_condicion("Bueno", "light")
    assert [_color_t(v) for v in (-8, 17.6, 52)] == ["var(--t-0)", "var(--t-18)", "var(--t-40)"]


def test_las_escalas_cubren_el_mismo_rango_y_cambian_en_la_guia():
    for cual, hasta, medio in (("temp", 40, 18), ("pm25", 170, 15)):
        for t in tema.PALETAS:
            for e in tema.ESTILOS:
                valores = [v for v, _ in tema.campo(cual, t, e)]
                assert valores[0] == 0 and valores[-1] == hasta and medio in valores and valores == sorted(valores)


def test_el_menu_de_apariencia_ofrece_temas_y_estilos():
    texto = str(menu_apariencia())
    assert all(x in texto for x in ("Claro", "Oscuro", *tema.ESTILOS.values()))
    assert "['verde', 'azul', 'daltonismo'].indexOf(s)" in INDEX_STRING and 'data-estilo="verde"' in INDEX_STRING


@pytest.mark.parametrize("nombre_tema", ["light", "dark"])
def test_en_un_episodio_el_mp25_todavia_se_distingue(nombre_tema):
    for e in tema.ESTILOS:
        alerta, pre, emergencia = (_oklab(tema._color_en(tema.campo("pm25", nombre_tema, e), v), "normal") for v in (80, 110, 170))
        assert np.linalg.norm(alerta - pre) > 0.03 and np.linalg.norm(pre - emergencia) > 0.06
