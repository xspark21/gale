"""Hoy: pronóstico GEC y recomendaciones para la población (vista pública)."""
import dash

from src.boletin.prototipo import build_layout

dash.register_page(__name__, path="/hoy", name="Hoy", title="Red de monitoreo · Hoy", order=1)

layout = build_layout
