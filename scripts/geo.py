"""Regenera data/geo/ desde el shapefile de comunas de BCN (data/geo/comunas/comunas.shp, no versionado).

Escribe:
  comunas_chile.csv      comuna, región y centroide (lo usa la bitácora para ubicar lugares)
  comunas_chile.geojson  polígonos simplificados (~1 km) para los mapas

Necesita geopandas: `uv sync --extra geo`, o `make geo`.
"""
import geopandas as gpd
import pandas as pd

from src.paths import COMUNAS_CSV, COMUNAS_GEOJSON, COMUNAS_SHP_DIR


def main() -> None:
    gdf = gpd.read_file(COMUNAS_SHP_DIR / "comunas.shp").to_crs(epsg=4326)

    # centroide en UTM 19S (métrico) para que no se deforme por la latitud
    centros = gdf.to_crs(epsg=32719).centroid.to_crs(epsg=4326)
    pd.DataFrame({"estacion": gdf["Comuna"], "region": gdf["Region"], "lat": centros.y, "lon": centros.x}) \
        .to_csv(COMUNAS_CSV, index=False)

    gdf["geometry"] = gdf["geometry"].simplify(tolerance=0.01, preserve_topology=True)
    gdf[["Comuna", "Region", "geometry"]].to_file(COMUNAS_GEOJSON, driver="GeoJSON")
    print(f"{len(gdf)} comunas → {COMUNAS_CSV.name}, {COMUNAS_GEOJSON.name}")


if __name__ == "__main__":
    main()
