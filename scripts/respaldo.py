import argparse
import logging
from datetime import datetime

from src.datos import almacen
from src.paths import RESPALDOS
from src.registro import configurar

log = logging.getLogger("tablero.respaldo")


def respaldar(conservar: int) -> None:
    destino = RESPALDOS / f"bitacora-{datetime.now():%Y%m%d-%H%M%S}.sqlite3"
    almacen.respaldar(destino)
    copias = sorted(RESPALDOS.glob("bitacora-*.sqlite3"))
    for vieja in copias[:-conservar]:
        vieja.unlink()
    log.info("Respaldo en %s (%d copias guardadas)", destino, min(len(copias), conservar))


if __name__ == "__main__":
    configurar()
    p = argparse.ArgumentParser(description="Copia la bitácora a data/respaldos y borra las copias más viejas.")
    p.add_argument("--conservar", type=int, default=14)
    respaldar(p.parse_args().conservar)
