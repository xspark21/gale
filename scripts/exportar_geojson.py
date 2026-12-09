import geopandas as gpd

from src.paths import COMUNAS_GEOJSON, COMUNAS_SHP_DIR

gdf = gpd.read_file(str(COMUNAS_SHP_DIR / "comunas.shp")).to_crs("EPSG:4326")
# Simplificamos la geometría (~1 km de tolerancia) para que cargue en milisegundos en Dash
gdf["geometry"] = gdf["geometry"].simplify(tolerance=0.01, preserve_topology=True)
gdf[["Comuna", "Region", "geometry"]].to_file(COMUNAS_GEOJSON, driver="GeoJSON")
print(f"GeoJSON guardado en {COMUNAS_GEOJSON}")
