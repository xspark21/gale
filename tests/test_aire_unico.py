"""Qué aire muestra cada comuna, punto y ruta, con el resultado esperado escrito a mano."""
import re

import flask
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("dash")

import main  # noqa: E402,F401  registra las páginas
from pages import bitacora, inicio, mapa  # noqa: E402
from src.datos import observaciones, pronostico  # noqa: E402
from src.datos.geo import normalizar  # noqa: E402
from src.dominio import bitacora as bitacora_datos  # noqa: E402
from src.dominio import comuna, lugares, rutas  # noqa: E402
from src.dominio.aire_lugar import aire_en  # noqa: E402
from src.dominio.aire_salidas import promedio_pm25  # noqa: E402
from src.dominio.lugares import PAIS  # noqa: E402
from src.ui import bitacora as ui_bitacora  # noqa: E402
from src.ui import estado, tarjetas, tema  # noqa: E402
from src.ui.tarjetas import banco  # noqa: E402
from tests.conftest import FIN, RM, VALPO, _filas  # noqa: E402

ANTOFAGASTA = "Región de Antofagasta"
CIUDAD_ANTOFAGASTA = (-23.65, -70.40)  # a unos 120 km del centro de la comuna


@pytest.fixture(autouse=True)
def sin_tarjetas_de_otra_prueba():
    tarjetas._banco.cache_clear()


def _elegida(nombre: str) -> dict:
    """Como si se eligiera la comuna en el buscador de la bitácora."""
    c = comuna.buscar(nombre)
    return lugares.decodificar(lugares.codificar({"nombre": c.nombre, "lat": c.lat, "lon": c.lon, "fuente": "comuna"}))


def _estacion(key: int, nombre: str, de: str, region: str, lat: float, lon: float, pm25: float = 15.0):
    observaciones.guardar(_filas(key, nombre, de, region, lat, lon, pm25, FIN))


def _al_norte(nombre: str, km: float) -> tuple[float, float]:
    c = comuna.buscar(nombre)
    return c.lat + km / 111.195, c.lon


def _vistas(nombre: str) -> dict[str, str | None]:
    """La estación que usa cada pantalla; None si usa el modelo o no hay datos."""
    e = comuna.estado(nombre)
    aire = bitacora._aire_para(_elegida(nombre))
    out = {"inicio": e.dia.estacion if e.dia else None,
           "bitácora": aire["fuente"].split("Estación ")[1].split(" · ")[0] if aire and not aire["estimado"] else None}
    for vista, region in (("región", e.region), ("país", PAIS)):
        valor = comuna.aire_comunas(region).set_index("comuna").loc[nombre, "estacion"]
        out[vista] = valor if isinstance(valor, str) else None
    return out


def _poligono(region: str, nombre: str, escala: str) -> tuple[int, float]:
    trazas = [t for t in mapa.dibujar(region, "gec", "light", "k", escala)[0].data
              if t.type == "choroplethmap" and t.marker.opacity in (tema.paleta("light")["medido"], tema.paleta("light")["estimado"])]
    hallados = [(int(z), t.marker.opacity) for t in trazas for k, z in zip(t.locations, t.z) if k == normalizar(nombre)]
    assert len(hallados) == 1
    return hallados[0]


@pytest.mark.parametrize(("km", "vale"), [(24.99, True), (25.0, True), (25.01, False)])
def test_el_limite_es_de_25_km(monkeypatch, km, vale):
    monkeypatch.setattr(comuna, "haversine_km", lambda *_: np.array([km]))
    est = pd.DataFrame({"lat": [0.0], "lon": [0.0], "clave": ["otra"]})
    assert comuna.estacion_de(est, 0, 0, "Santiago") == ((0, km) if vale else None)


@pytest.mark.parametrize(("nombre", "estacion"), [("Santiago", "Parque O'Higgins"), ("Las Condes", "Las Condes"),
                                                  ("Viña del Mar", "Viña del Mar"), ("Arica", None)])
def test_todas_las_pantallas_usan_la_estacion_esperada(con_datos, con_pronostico, nombre, estacion):
    assert set(_vistas(nombre).values()) == {estacion}


def test_gana_la_cercana_de_otra_region_sobre_la_propia_lejana(con_datos):
    _estacion(9, "Propia", "Arica", "Región de Arica y Parinacota", *_al_norte("Arica", 100))
    assert set(_vistas("Arica").values()) == {"Propia"}
    _estacion(10, "Vecina", "Iquique", "Región de Tarapacá", *_al_norte("Arica", 10))
    assert set(_vistas("Arica").values()) == {"Vecina"}


@pytest.mark.parametrize("claves", [(5, 6), (6, 5)])
def test_entre_dos_estaciones_propias_gana_la_mas_cercana_al_centro(con_datos, claves):
    _estacion(claves[0], "Lejana", "Antofagasta", ANTOFAGASTA, *_al_norte("Antofagasta", 120))
    _estacion(claves[1], "Menos lejana", "Antofagasta", ANTOFAGASTA, *_al_norte("Antofagasta", 60))
    assert set(_vistas("Antofagasta").values()) == {"Menos lejana"}


def test_un_punto_no_hereda_la_estacion_lejana_de_su_comuna(con_datos):
    _estacion(9, "Antofagasta", "Antofagasta", ANTOFAGASTA, *CIUDAD_ANTOFAGASTA)
    c = comuna.buscar("Antofagasta")
    assert set(_vistas("Antofagasta").values()) == {"Antofagasta"}
    assert "extensa" in str(estado.avisos(comuna.estado("Antofagasta")))
    assert "km del centro de la comuna" in bitacora._aire_para(_elegida("Antofagasta"))["fuente"]
    for lat in (c.lat, c.lat + 0.0027):  # el centro mismo y a 300 m
        pedido = bitacora._punto({"lat": lat, "lon": c.lon})["campos"]["lugar"]
        assert lugares.decodificar(pedido)["nombre"] == "Antofagasta"
        assert bitacora._aire_para(lugares.decodificar(pedido)) is None
    assert "Estación Antofagasta" in aire_en(CIUDAD_ANTOFAGASTA)["fuente"]


def _repetida(sel: dict) -> list[dict]:
    """Guarda una salida y devuelve el lugar que propondrían repetirla, su tarjeta, la ficha y el marcador del mapa."""
    bitacora_datos.registrar_usuario("ana", "Ana", "secreto")
    with main.server.test_request_context():
        flask.session["usuario"] = "ana"
        sesion = {"usuario": "ana"}
        codigo = lugares.codificar({**sel, "fuente": "comuna" if sel["entera"] else None})  # lo que envía el formulario
        assert bitacora._guardar(1, sesion, FIN.date().isoformat(), codigo, "Trote", 30, None, None, "", 0, None)[0] == ""
        r = bitacora_datos.listar_registros("ana")[0]
        id_ = r["id"]
        pedido = bitacora._accion({"accion": "repetir", "id": id_}, sesion, 0)[-1]["campos"]["lugar"]
        mapa_lugares = bitacora._mapa(sesion, 0, "light", None, "salidas", None, "Santiago")[0]
    marcador = next(t for t in mapa_lugares.data if t.meta == "lugares").customdata[0][5]
    punto = bitacora_datos.lugares_registrados([r])[0][0]
    textos = [str(ui_bitacora.lista([r], False, "")), str(ui_bitacora.ficha_lugar(punto, [r]))]
    de_la_ui = [re.search(r"data-lugar='(\{.*?\})'", t).group(1) for t in textos]
    return [lugares.decodificar(x) for x in (pedido, marcador, *de_la_ui)]


@pytest.mark.parametrize("entrada", ["buscador", "texto libre", "clic"])
def test_repetir_una_salida_conserva_si_era_un_punto_o_la_comuna(con_datos, con_pronostico, monkeypatch, entrada):
    _estacion(9, "Antofagasta", "Antofagasta", ANTOFAGASTA, *CIUDAD_ANTOFAGASTA)
    modelo = {"pm25": 8.0, "pm10": 12.0}
    monkeypatch.setattr("src.dominio.clima_comunal.aire_24h", lambda _: modelo)
    c = comuna.buscar("Antofagasta")
    punto = lugares.decodificar(bitacora._punto({"lat": c.lat, "lon": c.lon})["campos"]["lugar"])
    elegida = _elegida("Antofagasta")
    assert (punto["nombre"], punto["lat"], punto["lon"]) == (elegida["nombre"], elegida["lat"], elegida["lon"])
    texto = lugares.decodificar(lugares.codificar({"nombre": "Antofagasta"}))
    assert texto["lat"] is None
    entera = entrada != "clic"
    sel = {"buscador": elegida, "texto libre": texto, "clic": punto}[entrada]
    for s in (sel, *_repetida(sel)):
        assert bitacora._aire_para(s)["estimado"] != entera
    assert all((s["entera"], s["lat"], s["lon"]) == (entera, elegida["lat"], elegida["lon"]) for s in _repetida(sel))


def test_un_clic_cerca_de_un_lugar_conocido_conserva_sus_coordenadas(con_datos):
    sel = lugares.decodificar(bitacora._punto({"lat": -33.39627, "lon": -70.68253})["campos"]["lugar"])
    assert sel == {"nombre": "Cerro Renca, Renca", "lat": -33.39627, "lon": -70.68253, "entera": False}
    _estacion(9, "Junto al clic", "Renca", RM, -33.3970, -70.6820)
    _estacion(10, "Junto al cerro", "Renca", RM, -33.3850, -70.6900)
    assert "Junto al clic" in bitacora._aire_para(sel)["fuente"]
    del_buscador = next(l for l in lugares.buscar_locales("Cerro Renca") if l["fuente"] == "catalogo")
    assert "Junto al cerro" in bitacora._aire_para(lugares.decodificar(lugares.codificar(del_buscador)))["fuente"]


@pytest.mark.parametrize("texto", ["Parque Bicentenario, Arica", "Parque Bicentenario, Concepción"])
def test_un_lugar_de_otra_comuna_no_usa_una_estacion_de_santiago(con_datos, con_pronostico, texto):
    aire = bitacora._aire_para({"nombre": texto})
    assert aire is None or aire["estimado"]
    assert "Las Condes" in bitacora._aire_para({"nombre": "Parque Bicentenario, Vitacura"})["fuente"]


def test_una_salida_en_arica_usa_el_modelo(con_datos, con_pronostico):
    for sel in ({"nombre": "Arica"}, _elegida("Arica")):
        aire = bitacora._aire_para(sel)
        assert aire["estimado"] and aire["pm25"] == pytest.approx(8.0) and "modelo CAMS" in aire["fuente"]


@pytest.mark.parametrize("texto", ["Playa Chinchorro", "Parque Nacional Huerquehue", "Mi cerro secreto"])
def test_un_lugar_sin_ubicacion_no_recibe_aire(con_datos, con_pronostico, texto):
    assert bitacora._aire_para({"nombre": texto}) is None
    opciones, _ = bitacora._buscar_lugar(texto, RM, None) if texto == "Mi cerro secreto" else ([], None)
    assert all("sin ubicación" in o["label"] for o in opciones if o["label"].startswith("Usar"))


@pytest.fixture(autouse=True)
def sin_red(monkeypatch):
    monkeypatch.setattr(lugares, "_consultar_osm", lambda _: None)


def test_sin_estacion_cercana_ni_modelo_no_hay_aire(con_datos):
    assert set(_vistas("Isla de Pascua").values()) == {None}
    assert bitacora._aire_para(_elegida("Isla de Pascua")) is None and aire_en(None) is None
    assert aire_en((-33.5, -71.85)) is None  # mar adentro


def test_la_tolerancia_al_borde_es_solo_para_la_orilla(con_datos, con_pronostico):
    orilla = next(x for x in (-70.30 - i * 0.001 for i in range(300)) if comuna.en_punto(-18.48, x) is None)
    assert aire_en((-18.48, orilla))["estimado"]
    assert aire_en((-18.48, orilla - 0.1)) is None  # a unos 10 km de la costa


def test_una_salida_con_aire_estimado_no_cuenta_como_medicion(con_datos, con_pronostico):
    bitacora_datos.registrar_usuario("ana", "Ana", "secreto")
    for lugar in ("Arica", "Santiago"):
        assert bitacora_datos.agregar_registro("ana", FIN.date().isoformat(), lugar, "Trote", duracion_min=30,
                                               aire=bitacora._aire_para({"nombre": lugar}))[0]
    guardadas = {r["comuna_lugar"]: r for r in bitacora_datos.listar_registros("ana")}
    assert guardadas["Arica"]["pm25_aire"] == pytest.approx(8.0) and guardadas["Arica"]["aire_origen"] == "estimado"
    assert promedio_pm25([guardadas["Arica"]]) is None
    assert promedio_pm25(list(guardadas.values())) == guardadas["Santiago"]["pm25_aire"] == 30.0


def test_el_aire_de_las_rutas(con_datos, con_pronostico, monkeypatch):
    base = {"largo_km": 4, "circuito": False, "sube_m": 300, "baja_m": 0, "cota_max": 900, "cota_min": 600,
            "operador": None, "comuna": None, "lineas": [[(0, 0), (1, 1)]]}
    monkeypatch.setattr(rutas, "catalogo", lambda: tuple(
        {**base, "id": n, "nombre": n, "inicio": inicio_} for n, inicio_ in
        (("sin aire", (-53.16, -70.91)), ("modelo", (-18.48, -70.30)), ("medida", (-33.38, -70.52)))))
    por_id = {s["id"]: s for s in rutas.sugeridas()}
    assert por_id["medida"]["aire"]["pm25"] == 12.0 and not por_id["medida"]["aire"]["estimado"]
    assert por_id["modelo"]["aire"]["pm25"] == pytest.approx(8.0) and por_id["modelo"]["aire"]["estimado"]
    assert por_id["sin aire"]["aire"] is None and rutas.sugeridas()[-1]["id"] == "sin aire"
    for n, marcada in (("medida", False), ("modelo", True), ("sin aire", False)):
        assert ("modelo CAMS" in str(ui_bitacora.rutas_lista([por_id[n]], None, "todas"))) == marcada
        assert ("modelo CAMS" in ui_bitacora.aire_ruta(por_id[n])) == marcada


@pytest.mark.parametrize(("nombre", "escala", "nivel", "opacidad"), [
    ("Santiago", "chile", 0, "medido"), ("Santiago", "mundo", 1, "medido"),
    ("Las Condes", "mundo", 1, "medido"), ("Viña del Mar", "chile", 0, "medido"), ("Viña del Mar", "mundo", 0, "medido"),
    ("Arica", "chile", 0, "estimado"), ("Arica", "mundo", 0, "estimado")])
def test_color_del_poligono(con_datos, con_pronostico, nombre, escala, nivel, opacidad):
    esperado = (nivel, tema.paleta("light")[opacidad])
    assert _poligono(comuna.estado(nombre).region, nombre, escala) == _poligono(PAIS, nombre, escala) == esperado


def test_avisa_si_otra_estacion_de_la_comuna_esta_en_episodio(con_datos, con_pronostico):
    c = comuna.buscar("Santiago")
    _estacion(9, "Lejos del centro", "Santiago", RM, c.lat - 0.08, c.lon, 60.0)  # Regular: no es episodio
    assert comuna.estado("Santiago").episodio is None
    _estacion(9, "Lejos del centro", "Santiago", RM, c.lat - 0.08, c.lon, 180.0)
    e = comuna.estado("Santiago")
    assert e.dia.estacion == "Parque O'Higgins" and e.episodio == ("Lejos del centro", "Emergencia", False)
    assert _poligono(RM, "Santiago", "chile")[0] == 0
    aviso = "Lejos del centro, está en Emergencia"
    assert aviso in str(inicio.actualizar("Santiago", "k")[2][0]) and aviso in str(mapa.detalle("Santiago", "k", None))
    for region in (RM, PAIS):
        tarjetas = {t.to_plotly_json()["props"]["data-tip"]: str(t) for t in banco(region)}
        assert aviso in tarjetas["co:santiago"] and "Emergencia" not in tarjetas["co:las condes"]
    assert comuna.estado("Viña del Mar").region == VALPO and comuna.estado("Viña del Mar").episodio is None


def _solo_mp10(de: str, pm10: float, nombre: str = "Solo MP10", atraso_h: int = 0):
    c = comuna.buscar(de)
    f = _filas(30, nombre, c.nombre, "Región", c.lat, c.lon, 10.0, FIN - pd.Timedelta(hours=atraso_h))
    observaciones.guardar(f.assign(pm25=None, pm10=[20.0] * (len(f) - 1) + [pm10]))


@pytest.mark.parametrize("nombre", ["Arica", "Viña del Mar"])  # una con el aire estimado y otra con estación
def test_avisa_si_una_estacion_que_solo_mide_mp10_esta_en_alerta(con_datos, con_pronostico, nombre):
    antes = comuna.estado(nombre)
    _solo_mp10(nombre, 179.0)
    assert comuna.estado(nombre).episodio is None
    _solo_mp10(nombre, 180.0)
    e = comuna.estado(nombre)
    assert e.episodio == ("Solo MP10", "Alerta", True)
    assert (e.dia, e.estimado, e.distancia_km) == (antes.dia, antes.estimado, antes.distancia_km)
    assert aire_en((e.lat, e.lon))["estimado"] == (nombre == "Arica")
    aviso = "Solo MP10, está en Alerta por MP10"
    assert aviso in str(inicio.actualizar(nombre, "k")[2][0]) and aviso in str(mapa.detalle(nombre, "k", None))
    con_aviso = [t.to_plotly_json()["props"]["data-tip"] for t in banco(PAIS) if aviso in str(t)]
    assert con_aviso == [f"co:{normalizar(nombre)}"]


@pytest.mark.parametrize("pm10", [60.0, 200.0])
def test_sin_mp25_ni_modelo_no_se_niega_que_hay_mp10(con_datos, con_pronostico, pm10):
    with pronostico._conectar() as con:
        con.execute("UPDATE pronostico SET pm25 = NULL, pm10 = NULL")
        con.commit()
    _solo_mp10("Arica", pm10)
    e = comuna.estado("Arica")
    assert e.dia is None and e.estimado is None and e.ahora and (e.episodio is not None) == (pm10 == 200)
    tarjeta = next(t for t in banco(PAIS) if t.to_plotly_json()["props"]["data-tip"] == "co:arica")
    for texto in (str(inicio.actualizar("Arica", "k")), str(estado.tecnico(e, "light")), str(mapa.detalle("Arica", "k", None)), str(tarjeta)):
        assert "MP2,5" in texto
        assert not re.search(r"(?i)(sin|no hay) (datos|medici[oó]n|estaci[oó]n|estaciones)( de)?( con datos de)? (aire|monitoreo)", texto)
    assert ("está en Alerta por MP10" in str(tarjeta)) == (pm10 == 200)


@pytest.mark.parametrize(("atraso_h", "avisa"), [(6, True), (7, False)])
def test_un_mp10_de_hace_mas_de_6_horas_ya_no_avisa(con_datos, con_pronostico, atraso_h, avisa):
    _solo_mp10("Arica", 400.0, atraso_h=atraso_h)
    assert (comuna.estado("Arica").episodio is not None) is avisa


def test_dos_estaciones_con_el_mismo_nombre_no_se_confunden(con_datos, con_pronostico):
    _solo_mp10("Viña del Mar", 400.0, nombre="Viña del Mar")
    e = comuna.estado("Viña del Mar")
    assert e.dia.estacion == "Viña del Mar" and e.episodio == ("Viña del Mar (30)", "Emergencia", True)
    _estacion(3, "Viña del Mar", "Viña del Mar", VALPO, -33.02, -71.55, 90.0)  # con su MP2,5 en Alerta
    assert comuna.estado("Viña del Mar").episodio == ("Viña del Mar (30)", "Emergencia", True)
    _solo_mp10("Viña del Mar", 200.0, nombre="Viña del Mar")  # las dos en Alerta: no agrega nada
    assert comuna.estado("Viña del Mar").episodio is None


def test_datos_nuevos_refrescan_estacion_distancia_y_contaminantes(con_datos):
    antes = comuna.estado("Santiago")
    c = comuna.buscar("Santiago")
    _estacion(9, "Nueva", "Santiago", RM, c.lat, c.lon, 21.0)
    ahora = comuna.estado("Santiago")
    assert (antes.dia.estacion, antes.dia.pm25) == ("Parque O'Higgins", 30.0) and antes.distancia_km > 0.5
    assert (ahora.dia.estacion, ahora.dia.pm25, round(ahora.distancia_km, 3)) == ("Nueva", 21.0, 0.0)


def test_el_estado_no_mezcla_dos_versiones_de_los_datos(con_datos, monkeypatch):
    est = comuna.estaciones_region(PAIS)
    monkeypatch.setattr(comuna, "estaciones_region", lambda _: est)
    monkeypatch.setattr("src.datos.series.observaciones", lambda: pytest.fail("volvió a leer"))
    assert comuna.estado("Las Condes").dia.pm25 == 12.0
