import json
import logging
import os


class _Json(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        datos = {"t": self.formatTime(r, "%Y-%m-%dT%H:%M:%S%z"), "nivel": r.levelname, "origen": r.name, "msg": r.getMessage()}
        if r.exc_info:
            datos["error"] = self.formatException(r.exc_info)
        return json.dumps(datos, ensure_ascii=False)


def configurar() -> None:
    manejador = logging.StreamHandler()
    if os.environ.get("TC_LOG_FORMATO", "").lower() == "json":
        manejador.setFormatter(_Json())
    else:
        manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=os.environ.get("TC_LOG_NIVEL", "INFO").upper(), handlers=[manejador], force=True)
