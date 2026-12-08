"""Hoy: pronóstico GEC y recomendaciones para la población (vista pública)."""
import dash

from prototipo_calidad_aire1 import build_layout

dash.register_page(__name__, path="/hoy", name="Hoy", title="Red de monitoreo · Hoy", order=1)

layout = build_layout
