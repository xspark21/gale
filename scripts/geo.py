"""Regenera data/geo/ desde el shapefile de BCN (`make geo`); con --pais, solo la versión liviana del país (shapely ≥ 2.2)."""
import sys

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from src.paths import COMUNAS_CSV, COMUNAS_GEOJSON, COMUNAS_SHP_DIR, PAIS_GEOJSON

UTM_19S = 32719
TOLERANCIA_M = 50
# con 50 m, los canales de estas dos regiones pesarían más que el resto del país
TOLERANCIA_AUSTRAL_M = 250
# a todo Chile el mapa se ve a unos 5 km por píxel
TOLERANCIA_PAIS_M = 1000
ISLOTE_PAIS_M2 = 20_000_000
AUSTRALES = "Aysén|Magallanes"
ISLOTE_M2 = 500_000


def _sin_islotes(geometria, minimo=ISLOTE_M2):
    partes = shapely.get_parts(geometria)
    areas = shapely.area(partes)
    return shapely.multipolygons(partes[(areas >= minimo) | (areas == areas.max())])


def simplificar(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Simplifica los bordes compartidos una sola vez: comuna por comuna quedarían rendijas entre vecinas."""
    formas = np.array([_sin_islotes(g) for g in gdf.geometry])
    austral = gdf["Region"].str.contains(AUSTRALES).to_numpy()
    for grupo, tolerancia in ((~austral, TOLERANCIA_M), (austral, TOLERANCIA_AUSTRAL_M)):
        formas[grupo] = shapely.coverage_simplify(formas[grupo], tolerancia)
    return gdf.set_geometry(gpd.GeoSeries(formas, index=gdf.index, crs=gdf.crs))


def escribir_pais() -> None:
    gdf = gpd.read_file(COMUNAS_GEOJSON).to_crs(epsg=UTM_19S)
    # el redondeo a 4 decimales descuadra un poco los bordes: hay que calzarlos antes de simplificar
    formas = shapely.coverage_clean(np.array([shapely.buffer(g, 0) for g in gdf.geometry]), gap_width=200)
    formas = np.array([_sin_islotes(g, ISLOTE_PAIS_M2) for g in formas])
    formas = shapely.coverage_simplify(formas, TOLERANCIA_PAIS_M)
    gdf.set_geometry(gpd.GeoSeries(formas, crs=gdf.crs)).to_crs(epsg=4326)[["Comuna", "geometry"]] \
        .to_file(PAIS_GEOJSON, driver="GeoJSON", COORDINATE_PRECISION=3)
    print(f"{len(gdf)} comunas → {PAIS_GEOJSON.name}, {PAIS_GEOJSON.stat().st_size / 1024:.0f} KB")


def main() -> None:
    if "--pais" in sys.argv:
        escribir_pais()
        return
    gdf = gpd.read_file(COMUNAS_SHP_DIR / "comunas.shp").to_crs(epsg=UTM_19S)

    centros = gdf.centroid.to_crs(epsg=4326)
    pd.DataFrame({"comuna": gdf["Comuna"], "region": gdf["Region"], "lat": centros.y, "lon": centros.x}) \
        .to_csv(COMUNAS_CSV, index=False)

    simplificar(gdf).to_crs(epsg=4326)[["Comuna", "Region", "geometry"]] \
        .to_file(COMUNAS_GEOJSON, driver="GeoJSON", COORDINATE_PRECISION=4)
    print(f"{len(gdf)} comunas → {COMUNAS_CSV.name}, {COMUNAS_GEOJSON.name}")
    escribir_pais()


if __name__ == "__main__":
    main()
