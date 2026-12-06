"""Prueba rápida de Open-Meteo desde ESTE equipo (usa el mismo código que la app).

    python tools/probar_viento.py

Pide el viento de 3 puntos de Chile en UNA petición. Si imprime una tabla, la app podrá dibujar las flechas.
Si falla, el mensaje dice por qué (sin internet, firewall, límite de uso, etc.).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src import wind

PUNTOS = [(-33.0, -71.6), (-33.4, -70.6), (-29.9, -71.2)]   # Viña del Mar, Santiago, La Serena
print(f"URL: {wind.API_URL}")
try:
    df = wind._request(PUNTOS)
except Exception as exc:  # noqa: BLE001
    print(f"FALLÓ: {exc}")
    sys.exit(1)
print(df.to_string(index=False))
print(f"\nOK: {len(df)} de {len(PUNTOS)} puntos con viento, en 1 petición.")
