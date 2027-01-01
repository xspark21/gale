from __future__ import annotations

import struct
import zlib
from functools import lru_cache

import numpy as np

from src.dominio import campo
from src.ui import tema

OPACIDAD = 0.72


def _png(rgba: np.ndarray) -> bytes:
    alto, ancho, _ = rgba.shape
    filas = np.zeros((alto, 1 + ancho * 4), np.uint8)
    filas[:, 1:] = rgba.reshape(alto, -1)

    def trozo(tipo: bytes, datos: bytes) -> bytes:
        return struct.pack(">I", len(datos)) + tipo + datos + struct.pack(">I", zlib.crc32(tipo + datos))

    return (b"\x89PNG\r\n\x1a\n" + trozo(b"IHDR", struct.pack(">IIBBBBB", ancho, alto, 8, 6, 0, 0, 0))
            + trozo(b"IDAT", zlib.compress(filas.tobytes(), 6)) + trozo(b"IEND", b""))


def pintar(c: campo.Campo, colores: tuple[tuple[float, str], ...]) -> bytes:
    valores = [v for v, _ in colores]
    canales = np.array([[int(h[i:i + 2], 16) for i in (1, 3, 5)] for _, h in colores])
    rgba = np.zeros((*c.valores.shape, 4), np.uint8)
    visible = c.alfa > 0
    for k in range(3):
        rgba[visible, k] = np.interp(c.valores[visible], valores, canales[:, k]).round()
    rgba[..., 3] = (c.alfa * OPACIDAD * 255).round()
    return _png(rgba)


@lru_cache(maxsize=48)
def _de(cual: str, region: str, nombre_tema: str, estilo: str, _version: str) -> bytes | None:
    c = campo.CAMPOS[cual](region)
    return pintar(c, tema.campo(cual, nombre_tema, estilo)) if c else None


def de(cual: str, region: str, nombre_tema: str | None, estilo: str | None) -> bytes | None:
    return _de(cual, region, tema.nombre(nombre_tema), tema.nombre_estilo(estilo), campo.version(cual))
