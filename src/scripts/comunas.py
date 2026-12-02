import geopandas as gpd
import pandas as pd

# 1. Leer el shapefile de comunas (ajusta la ruta y los nombres de columnas según tu archivo)
gdf = gpd.read_file("data/comunas/comunas.shp")

# 2. Asegurar sistema de coordenadas estándar GPS (lat/lon)
gdf = gdf.to_crs(epsg=4326)

# 3. Calcular el centroide de cada comuna (usando proyección métrica UTM 19S para precisión en Chile)
centroides = gdf.to_crs(epsg=32719).centroid.to_crs(epsg=4326)

# 4. Guardar SOLO los metadatos livianos (sin polígonos)
df_comunas = pd.DataFrame({
    "estacion": gdf["Comuna"],       # Reemplaza por el nombre exacto de la columna en tu .shp
    "region": gdf["Region"],         # Reemplaza por la columna de región
    "lat": centroides.y,
    "lon": centroides.x,
})

# Opcional: filtrar solo las comunas donde te interese tener monitoreo
df_comunas.to_csv("data/comunas_chile.csv", index=False)
print(f"Guardadas {len(df_comunas)} comunas sin polígonos.")
