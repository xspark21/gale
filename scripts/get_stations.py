import csv
import http.cookiejar
import json
import urllib.request

cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
opener.addheaders = [
    ("User-Agent", "Mozilla/5.0 (X11; Linux x86_64; rv:161.0) Gecko/20100101 Firefox/161.0"),
    ("Accept-Language", "es-CL,es;q=0.9,en-US;q=0.8,en;q=0.7"),
]

# 1. Inicializar sesión en el mapa interactivo
mapa_url = "https://sinca.mma.gob.cl/mapainteractivo/index.html?q=1649088011&z=7"
opener.open(mapa_url, timeout=15).read()

# 2. Descargar el JSON maestro de las 123 estaciones
json_url = "https://sinca.mma.gob.cl/index.php/json/listadomapa2k19/"
req = urllib.request.Request(
    json_url,
    headers={
        "Accept": "*/*",
        "Referer": mapa_url,
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
    },
)

with opener.open(req, timeout=15) as resp:
    raw = resp.read().decode("utf-8", errors="replace")

if not raw.lstrip().startswith("["):
    raise RuntimeError(f"El servidor devolvió HTML en lugar de JSON: {raw[:200]}")

datos = json.loads(raw)
print(f"Estaciones descargadas: {len(datos)}")

# 3. Extraer mediciones horarias de PM10 y PM2,5 y guardar en CSV
archivo_csv = "estaciones_sinca_real.csv"
columnas = [
    "estacion",
    "key",
    "comuna",
    "region",
    "latitud",
    "longitud",
    "hora",
    "pm10",
    "pm25",
]

filas_guardadas = 0

with open(archivo_csv, mode="w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=columnas)
    writer.writeheader()

    for est in datos:
        series = {"PM10": {}, "PM25": {}}

        for item in est.get("realtime", []):
            codigo = item.get("code")
            if codigo not in series:
                continue

            for row in item.get("info", {}).get("rows", []):
                celdas = row.get("c", [])
                if len(celdas) >= 2:
                    hora = celdas[0].get("v")
                    valor = celdas[1].get("v")
                    if hora is not None and valor is not None:
                        series[codigo][str(hora)] = valor

        todas_las_horas = sorted(set(series["PM10"].keys()) | set(series["PM25"].keys()))

        # Si la estación no tiene datos recientes en realtime, guardamos al menos sus metadatos
        if not todas_las_horas:
            writer.writerow({
                "estacion": est.get("nombre"),
                "key": est.get("key"),
                "comuna": est.get("comuna"),
                "region": est.get("region"),
                "latitud": est.get("latitud"),
                "longitud": est.get("longitud"),
                "hora": "",
                "pm10": "",
                "pm25": "",
            })
            filas_guardadas += 1
            continue

        for h in todas_las_horas:
            writer.writerow({
                "estacion": est.get("nombre"),
                "key": est.get("key"),
                "comuna": est.get("comuna"),
                "region": est.get("region"),
                "latitud": est.get("latitud"),
                "longitud": est.get("longitud"),
                "hora": h,
                "pm10": series["PM10"].get(h, ""),
                "pm25": series["PM25"].get(h, ""),
            })
            filas_guardadas += 1

print(f"¡Listo! Se guardaron {filas_guardadas} filas en '{archivo_csv}'.")
