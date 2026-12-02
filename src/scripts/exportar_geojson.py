import geopandas as gpd

gdf = gpd.read_file("data/comunas/comunas.shp").to_crs("EPSG:4326")
# Simplificamos la geometría (~1 km de tolerancia) para que cargue en milisegundos en Dash
gdf["geometry"] = gdf["geometry"].simplify(tolerance=0.01, preserve_topology=True)
gdf[["Comuna", "Region", "geometry"]].to_file("data/comunas_chile.geojson", driver="GeoJSON")
print("GeoJSON guardado en data/comunas_chile.geojson")
