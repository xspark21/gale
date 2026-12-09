"""Mascota reactiva Gale (nube canchera) para la aplicación."""
from __future__ import annotations

from urllib.parse import quote

from dash import html

NOMBRE_MASCOTA = "Gale"

_PALETA_NUBE = {
    "Bueno": {
        "top": "#ffffff",
        "bottom": "#e4ede7",
        "stroke": "#2d4c3e",
        "accent": "#2e9e5b",
        "etiqueta": "Aire limpio",
    },
    "Regular": {
        "top": "#fcfbf6",
        "bottom": "#eae6d7",
        "stroke": "#4a4637",
        "accent": "#d9a726",
        "etiqueta": "Aire regular",
    },
    "Alerta": {
        "top": "#faf6f0",
        "bottom": "#e8ddd0",
        "stroke": "#5c3d28",
        "accent": "#e07b24",
        "etiqueta": "Alerta · N95",
    },
    "Preemergencia": {
        "top": "#f4f1f0",
        "bottom": "#dcd5d3",
        "stroke": "#4a2828",
        "accent": "#c93b3b",
        "etiqueta": "Preemergencia · N95",
    },
    "Emergencia": {
        "top": "#eeeaf0",
        "bottom": "#cfc6d4",
        "stroke": "#3a1c2e",
        "accent": "#7b1f4b",
        "etiqueta": "Emergencia · N95",
    },
}


def _svg_data_uri(svg_markup: str) -> str:
    return "data:image/svg+xml;utf8," + quote(svg_markup.strip())


def _svg_nube_canchera(
    condicion: str,
    prob_lluvia: float = 0.0,
    humedad: float = 50.0,
    viento_ms: float = 2.0,
    size: int = 66,
) -> html.Img:
    cond = condicion if condicion in _PALETA_NUBE else "Bueno"
    pal = _PALETA_NUBE[cond]
    grad_id = f"gale-cloud-grad-{cond.lower()}"
    height = int(round(size * 0.83))

    extras_svg = ""
    if prob_lluvia >= 45:
        extras_svg = (
            '<line x1="34" y1="68" x2="31" y2="75" stroke="#3b82f6" stroke-width="2.4" stroke-linecap="round"/>'
            '<line x1="48" y1="69" x2="45" y2="76" stroke="#3b82f6" stroke-width="2.4" stroke-linecap="round"/>'
            '<line x1="62" y1="68" x2="59" y2="75" stroke="#3b82f6" stroke-width="2.4" stroke-linecap="round"/>'
        )
    elif viento_ms >= 3.8:
        extras_svg = (
            f'<path d="M72 34 Q82 32 88 36" fill="none" stroke="{pal["accent"]}" stroke-width="2.2" stroke-linecap="round"/>'
            f'<path d="M74 42 Q85 40 91 44" fill="none" stroke="{pal["stroke"]}" stroke-width="2" stroke-linecap="round" opacity="0.72"/>'
        )
    elif cond == "Bueno":
        extras_svg = f'<path d="M76 15 L78.3 20.7 L84 23 L78.3 25.3 L76 31 L73.7 25.3 L68 23 L73.7 20.7 Z" fill="{pal["accent"]}"/>'

    if cond == "Bueno":
        cara_svg = (
            f'<path d="M31.5 34 Q37 28.5 42.5 33" fill="none" stroke="{pal["stroke"]}" stroke-width="2.6" stroke-linecap="round"/>'
            f'<path d="M52.5 35 Q58 34 63.5 36" fill="none" stroke="{pal["stroke"]}" stroke-width="2.6" stroke-linecap="round"/>'
            f'<circle cx="38" cy="41.2" r="3.5" fill="{pal["stroke"]}"/>'
            '<circle cx="39.2" cy="39.9" r="1.2" fill="#ffffff"/>'
            f'<circle cx="57" cy="41.2" r="3.5" fill="{pal["stroke"]}"/>'
            '<circle cx="58.2" cy="39.9" r="1.2" fill="#ffffff"/>'
            f'<path d="M40.5 51.2 Q49 55.5 57.5 48" fill="none" stroke="{pal["stroke"]}" stroke-width="2.7" stroke-linecap="round"/>'
            f'<path d="M55.5 46.6 Q58.3 48 57.8 50.4" fill="none" stroke="{pal["stroke"]}" stroke-width="2" stroke-linecap="round"/>'
        )
    elif cond == "Regular":
        cara_svg = (
            f'<path d="M31.5 35 L42.5 33" fill="none" stroke="{pal["stroke"]}" stroke-width="2.6" stroke-linecap="round"/>'
            f'<path d="M52.5 35 L63.5 35" fill="none" stroke="{pal["stroke"]}" stroke-width="2.6" stroke-linecap="round"/>'
            f'<circle cx="38" cy="41.2" r="3.3" fill="{pal["stroke"]}"/>'
            '<circle cx="39.1" cy="40" r="1.1" fill="#ffffff"/>'
            f'<circle cx="57" cy="41.2" r="3.3" fill="{pal["stroke"]}"/>'
            '<circle cx="58.1" cy="40" r="1.1" fill="#ffffff"/>'
            f'<path d="M41.5 51.2 Q49 52.3 55.5 49.5" fill="none" stroke="{pal["stroke"]}" stroke-width="2.6" stroke-linecap="round"/>'
        )
    else:
        cara_svg = (
            f'<path d="M31.5 34 L42.5 37.2" fill="none" stroke="{pal["stroke"]}" stroke-width="2.7" stroke-linecap="round"/>'
            f'<path d="M63.5 34 L52.5 37.2" fill="none" stroke="{pal["stroke"]}" stroke-width="2.7" stroke-linecap="round"/>'
            f'<circle cx="38" cy="41.6" r="3.1" fill="{pal["stroke"]}"/>'
            f'<circle cx="57" cy="41.6" r="3.1" fill="{pal["stroke"]}"/>'
            f'<line x1="24.5" y1="47" x2="35.5" y2="49" stroke="{pal["stroke"]}" stroke-width="1.8"/>'
            f'<line x1="70.5" y1="47" x2="59.5" y2="49" stroke="{pal["stroke"]}" stroke-width="1.8"/>'
            f'<path d="M34.5 45.8 Q47.5 42.6 60.5 45.8 L58.2 57.5 Q47.5 61.5 36.8 57.5 Z" fill="#ffffff" stroke="{pal["accent"]}" stroke-width="2.3" stroke-linejoin="round"/>'
            f'<line x1="47.5" y1="45.2" x2="47.5" y2="59" stroke="{pal["accent"]}" stroke-width="1.5" opacity="0.7"/>'
        )

    path_nube = (
        "M 26 63 "
        "C 16 63, 11 55, 14 46 "
        "C 16 39, 23 36, 29 37 "
        "C 31 24, 44 19, 55 24 "
        "C 61 27, 65 32, 66 37 "
        "C 74 36, 82 42, 82 50 "
        "C 82 58, 76 63, 67 63 Z"
    )

    svg = f"""
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 80" width="{size}" height="{height}">
      <defs>
        <linearGradient id="{grad_id}" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stop-color="{pal['top']}"/>
          <stop offset="100%" stop-color="{pal['bottom']}"/>
        </linearGradient>
      </defs>
      <ellipse cx="48" cy="68.5" rx="27" ry="3.5" fill="{pal['stroke']}" opacity="0.14"/>
      <path d="{path_nube}" fill="url(#{grad_id})" stroke="{pal['stroke']}" stroke-width="3.1" stroke-linejoin="round"/>
      <path d="M 35 28 C 39 23, 47 22, 53 25" fill="none" stroke="#ffffff" stroke-width="2.6" stroke-linecap="round" opacity="0.88"/>
      {cara_svg}
      {extras_svg}
    </svg>
    """

    return html.Img(
        src=_svg_data_uri(svg),
        alt=f"{NOMBRE_MASCOTA} · {pal['etiqueta']}",
        className="us-gale-avatar",
        style={
            "width": f"{size}px",
            "height": f"{height}px",
            "display": "block",
            "flexShrink": "0",
        },
    )


def comp_mascota_reactiva(
    condicion: str = "Bueno",
    prob_lluvia: float = 0.0,
    humedad: float = 50.0,
    viento_ms: float = 2.0,
    frase_personalizada: str | None = None,
) -> html.Div:
    """Emblema nítido y con carácter de Gale (nube canchera) sin aplastar el encabezado."""
    cond = condicion if condicion in _PALETA_NUBE else "Bueno"
    pal = _PALETA_NUBE[cond]
    tooltip = frase_personalizada or f"{NOMBRE_MASCOTA} · {pal['etiqueta']}"

    return html.Div(
        className="us-gale-badge",
        title=tooltip,
        style={
            "display": "inline-flex",
            "alignItems": "center",
            "gap": "11px",
            "padding": "5px 15px 5px 8px",
            "borderRadius": "999px",
            "border": "1px solid var(--border-strong, rgba(28, 34, 26, 0.22))",
            "backgroundColor": "var(--surface, #ffffff)",
        },
        children=[
            _svg_nube_canchera(cond, prob_lluvia=prob_lluvia, humedad=humedad, viento_ms=viento_ms, size=66),
            html.Div(
                style={"display": "flex", "flexDirection": "column", "gap": "2px", "lineHeight": "1.18"},
                children=[
                    html.Span(
                        NOMBRE_MASCOTA,
                        style={
                            "fontSize": "12px",
                            "fontWeight": "800",
                            "letterSpacing": "0.04em",
                            "textTransform": "uppercase",
                        },
                    ),
                    html.Span(
                        pal["etiqueta"],
                        style={"fontSize": "13px", "fontWeight": "600", "color": pal["accent"]},
                    ),
                ],
            ),
        ],
    )