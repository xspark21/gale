"""Regenera data/geo/ desde el shapefile de BCN. Requiere `make geo`."""
import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from src.paths import COMUNAS_CSV, COMUNAS_GEOJSON, COMUNAS_SHP_DIR

UTM_19S = 32719
TOLERANCIA_M = 50
# con 50 m, los canales de estas dos regiones pesarían más que el resto del país
TOLERANCIA_AUSTRAL_M = 250
AUSTRALES = "Aysén|Magallanes"
ISLOTE_M2 = 500_000


def _sin_islotes(geometria):
    partes = shapely.get_parts(geometria)
    areas = shapely.area(partes)
    return shapely.multipolygons(partes[(areas >= ISLOTE_M2) | (areas == areas.max())])


def simplificar(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Simplifica los bordes compartidos una sola vez: comuna por comuna quedarían rendijas entre vecinas."""
    formas = np.array([_sin_islotes(g) for g in gdf.geometry])
    austral = gdf["Region"].str.contains(AUSTRALES).to_numpy()
    for grupo, tolerancia in ((~austral, TOLERANCIA_M), (austral, TOLERANCIA_AUSTRAL_M)):
        formas[grupo] = shapely.coverage_simplify(formas[grupo], tolerancia)
    return gdf.set_geometry(gpd.GeoSeries(formas, index=gdf.index, crs=gdf.crs))


def main() -> None:
    gdf = gpd.read_file(COMUNAS_SHP_DIR / "comunas.shp").to_crs(epsg=UTM_19S)

    centros = gdf.centroid.to_crs(epsg=4326)
    pd.DataFrame({"comuna": gdf["Comuna"], "region": gdf["Region"], "lat": centros.y, "lon": centros.x}) \
        .to_csv(COMUNAS_CSV, index=False)

    simplificar(gdf).to_crs(epsg=4326)[["Comuna", "Region", "geometry"]] \
        .to_file(COMUNAS_GEOJSON, driver="GeoJSON", COORDINATE_PRECISION=4)
    print(f"{len(gdf)} comunas → {COMUNAS_CSV.name}, {COMUNAS_GEOJSON.name}")


if __name__ == "__main__":
    main()
