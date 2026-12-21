import pandas as pd

from src.datos.geo import compacto, encuadre, normalizar
from src.dominio.gec import ranking
from src.dominio.lugares import _parsear_osm, coordenadas, region_de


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
