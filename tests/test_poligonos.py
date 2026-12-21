import pytest

gpd = pytest.importorskip("geopandas")
shapely = pytest.importorskip("shapely")

from scripts.geo import simplificar  # noqa: E402


def _tres_vecinas():
    # el borde en zigzag de 10 m es común a las tres; donde se juntan, el punto es esquina solo para las del este
    zigzag = [(1000 + (10 if i % 2 else 0), 100 * i) for i in range(21)]
    oeste = shapely.Polygon([(0, 0), *zigzag, (0, 2000)])
    sur = shapely.Polygon([(2000, 0), (2000, 1100), *zigzag[11::-1]])
    norte = shapely.Polygon([(2000, 1100), (2000, 2000), *zigzag[:10:-1]])
    return gpd.GeoDataFrame({"Region": ["Región de prueba"] * 3}, geometry=[oeste, sur, norte], crs=32719)


def _descalce(geometrias) -> float:
    union = shapely.union_all(geometrias)
    return abs(sum(g.area for g in geometrias) - union.area) + (shapely.box(*union.bounds).area - union.area)


def test_simplificar_no_deja_rendijas_entre_vecinas():
    gdf = _tres_vecinas()
    assert _descalce(gdf.geometry.simplify(50).values) > 100   # así quedaban: rendijas donde se juntan tres comunas
    s = simplificar(gdf)
    assert shapely.get_num_coordinates(s.geometry.values).sum() < shapely.get_num_coordinates(gdf.geometry.values).sum()
    assert _descalce(s.geometry.values) == pytest.approx(0, abs=1e-6)


def test_simplificar_quita_islotes_pero_no_la_comuna():
    grande = shapely.box(0, 0, 5000, 5000)
    islote = shapely.box(6000, 0, 6100, 100)
    sola = shapely.box(10000, 0, 12000, 2000)
    gdf = gpd.GeoDataFrame({"Region": ["Región de Magallanes"] * 2},
                           geometry=[shapely.MultiPolygon([grande, islote]), sola], crs=32719)
    s = simplificar(gdf)
    assert s.geometry.iloc[0].area == pytest.approx(grande.area)
    assert s.geometry.iloc[1].area == pytest.approx(sola.area)
