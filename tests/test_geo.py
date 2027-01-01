import pandas as pd
import pytest

from src.datos.geo import compacto, comuna_en, comuna_junto_a, comunas, encuadre, normalizar
from src.dominio.gec import ranking
from src.dominio.lugares import (
    NOMBRE_REGION,
    REGIONES_ORDEN,
    _menciones,
    _palabras,
    _parsear_osm,
    codificar,
    comuna_llamada,
    coordenadas,
    decodificar,
    guardado,
    populares,
    region_de,
)


def test_normalizar_y_compacto():
    assert normalizar("  Ñuñoa   Centro ") == "nunoa centro"
    assert compacto("Lo Barnechea") == "lobarnechea"


def test_encuadre_ignora_islas():
    lat = [-33.0, -33.1, -32.9, -33.05, -33.6]
    lon = [-71.6, -71.5, -71.4, -71.55, -78.8]   # la última es Juan Fernández
    centro, zoom = encuadre(lat, lon)
    assert -71.7 < centro["lon"] < -71.3
    assert zoom > 7


def test_coordenadas_por_comuna_contenida():
    assert coordenadas("Mi casa, Lo Barnechea") == coordenadas("Lo Barnechea")
    assert coordenadas("") is None


def test_coordenadas_prefieren_el_lugar_del_catalogo():
    lat, lon = coordenadas("Parque O'Higgins")
    assert -33.5 < lat < -33.4 and -70.7 < lon < -70.6   # no la comuna O'Higgins, en Aysén
    assert coordenadas("Cerro San Cristóbal") == coordenadas("Cerro San Cristóbal (Parque Metropolitano), Providencia")
    assert coordenadas("Subida al Cerro Manquehue") != coordenadas("Las Condes")
    assert coordenadas("Parque") is None
    assert region_de("Región de Ñuble") == "nuble"


def test_coordenadas_solo_comparan_palabras_completas():
    assert coordenadas("Parque Nacional Huerquehue") is None   # «nacionALHUErquehue» no es Alhué
    assert coordenadas("Playa Chinchorro") is None
    assert coordenadas("Con Con") == coordenadas("Concón") is not None
    assert coordenadas("Camino a Isla de Maipo") == coordenadas("Isla de Maipo")


def test_coordenadas_ambiguas():
    assert coordenadas("De Santiago a Valparaíso") is None
    assert coordenadas("Avenida Santiago, Maipú") == coordenadas("Maipú")


@pytest.mark.parametrize(("texto", "esperado"), [
    ("Parque Bicentenario", "Parque Bicentenario"), ("Parque Bicentenario, Vitacura", "Parque Bicentenario"),
    ("Parque Bicentenario, Vitacura, Santiago", "Parque Bicentenario"), ("Cerro Pochoco, Santiago", "Cerro Pochoco"),
    ("Parque Bicentenario, Arica", "Arica"), ("Parque Bicentenario, Concepción", "Concepción"),
    ("Parque Bicentenario de Cerrillos", "Cerrillos"), ("Parque O'Higgins, Rancagua", "Rancagua"),
    ("Parque Bicentenario, Región de Los Ríos", None), ("Parque Nacional La Campana, Santiago", "Santiago")])
def test_el_catalogo_cede_ante_otra_comuna_o_region(texto, esperado):
    catalogo = {l["nombre"].split(",")[0]: (l["lat"], l["lon"]) for l in populares()}
    c = comuna_llamada(esperado)
    assert coordenadas(texto) == (catalogo.get(esperado) or ((c.lat, c.lon) if c else None))


@pytest.mark.parametrize(("texto", "comuna"), [
    ("Parque Bicentenario, Región de Los Lagos", None), ("Parque O'Higgins, Región de Atacama", None),
    ("Parque O'Higgins, Atacama", None), ("Parque O'Higgins, Los Lagos", None), ("Mi casa, O'Higgins", None),
    ("Playa larga, Región del Libertador General Bernardo O'Higgins", None),
    ("Un cerro, Región Metropolitana de Santiago", None), ("Valparaíso, Región de Atacama", None),
    ("Parque O'Higgins de Rancagua", "Rancagua"), ("Plaza de Rancagua, Región de O'Higgins", "Rancagua"),
    ("Muelle, Puerto Varas, Región de Los Lagos", "Puerto Varas"), ("Puente, Los Lagos, Región de Los Ríos", "Los Lagos"),
    ("Mirador, San Pedro de Atacama", "San Pedro de Atacama"), ("Costanera, Región de Antofagasta, Antofagasta", "Antofagasta"),
    ("Avenida Santiago, Maipú, Región Metropolitana", "Maipú"), ("Los Lagos", "Los Lagos"), ("O'Higgins", "O'Higgins")])
def test_una_region_no_se_lee_como_comuna(texto, comuna):
    c = comuna_llamada(comuna)
    assert coordenadas(texto) == ((c.lat, c.lon) if c else None)


def test_cada_region_escrita_se_reconoce():
    nombres = {k: n for k, n in REGIONES_ORDEN}
    nombres |= {"ohiggins": "del Libertador General Bernardo O'Higgins", "aysen": "de Aysén del General Carlos Ibáñez del Campo",
                "magallanes": "de Magallanes y de la Antártica Chilena", "biobio": "del Bío Bío"}
    for clave, nombre in nombres.items():
        for texto in (f"Cerro, Región {nombre}", f"Cerro, Región de {nombre}", f"Cerro, Región {NOMBRE_REGION[clave]}"):
            assert _menciones(_palabras(texto)) == ([], {clave}), texto
    for c in comunas():
        if region_de(c.region):
            assert _menciones(_palabras(c.region))[1] == {region_de(c.region)}, c.region


def test_el_lugar_recuerda_si_se_eligio_la_comuna_entera():
    c = comuna_llamada("antofagasta")
    assert comuna_llamada("Mi casa, Antofagasta") is None
    elegida = decodificar(codificar({"nombre": c.nombre, "lat": c.lat, "lon": c.lon, "fuente": "comuna"}))
    assert elegida["entera"] and not decodificar(codificar({"nombre": c.nombre, "lat": c.lat, "lon": c.lon}))["entera"]
    assert decodificar(codificar(guardado(c.nombre, round(c.lat, 5), round(c.lon, 5))))["entera"]
    assert not decodificar(codificar(guardado(c.nombre, c.lat + 0.003, c.lon)))["entera"]
    assert not decodificar("Antofagasta")["entera"]
    for entero in (0, 1):  # las salidas nuevas lo guardan y no dependen de las coordenadas
        assert decodificar(codificar(guardado(c.nombre, c.lat, c.lon, entero)))["entera"] == bool(entero)


def test_tolerancia_al_borde_de_los_poligonos():
    assert comuna_junto_a(-33.45, -70.65, 1.0) == "santiago"
    assert comuna_en(-33.5, -71.85) is None and comuna_junto_a(-33.5, -71.85, 1.0) is None   # mar adentro
    # hacia el oeste desde Viña del Mar: el primer punto fuera de la costa vale; 2 km más allá, ya no
    lon = next(x for x in (-71.50 - i * 0.001 for i in range(200)) if comuna_en(-33.0, x) is None)
    assert comuna_junto_a(-33.0, lon, 1.0) is not None and comuna_junto_a(-33.0, lon - 0.022, 1.0) is None


def test_osm_traduce_tipos_y_limpia_nombres():
    base = "Manque, Padre Hurtado, 9710000, Provincia de Talagante, Región Metropolitana de Santiago, Chile"
    datos = [{"lat": "-33.58", "lon": "-70.81", "type": "residential", "display_name": base},
             {"lat": "-33.58", "lon": "-70.81", "type": "living_street", "display_name": base},
             {"lat": "-33.53", "lon": "-70.56", "type": "artwork", "display_name": "Manque, La Florida, Chile"}]
    lugares = _parsear_osm(datos)
    assert [(l["nombre"], l["tipo"]) for l in lugares] == [("Manque, Padre Hurtado", "Calle"), ("Manque, La Florida", "Lugar")]


def test_ranking_ordena_de_peor_a_mejor():
    latest = pd.DataFrame({"estacion": ["A", "B", "C"], "aqi": [10, 20, 30]})
    cond24 = pd.DataFrame({"pm10": [20, 200, 20], "pm25": [10, 60, 30], "nivel": [0, 2, 0],
                           "cond": ["Bueno", "Alerta", "Bueno"]}, index=["A", "B", "C"])
    assert ranking(latest, cond24)["estacion"].tolist() == ["B", "C", "A"]
