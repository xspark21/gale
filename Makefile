.DEFAULT_GOAL := ayuda
.PHONY: ayuda instalar test lint formato datos salud respaldo geo relieve app simular limpiar todo

ayuda: ## lista los objetivos
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  %-10s %s\n", $$1, $$2}'

instalar: ## crea el entorno con las dependencias de la app y de desarrollo
	uv sync --group dev

test: ## corre las pruebas (segundos)
	uv run --group dev pytest -q

lint: ## revisa el código con ruff
	uv run --group dev ruff check .

formato: ## aplica las correcciones automáticas de ruff y su formato
	uv run --group dev ruff check --fix .
	uv run --group dev ruff format .

datos: ## descarga SINCA y Open-Meteo a data/real/
	uv run python -m scripts.datos

salud: ## revisa que los datos estén al día (sale con error si no)
	uv run python -m scripts.salud

respaldo: ## copia la bitácora a data/respaldos y conserva las 14 más recientes
	uv run python -m scripts.respaldo

geo: ## regenera data/geo/ desde el shapefile de BCN (necesita data/geo/comunas/comunas.shp)
	uv run --extra geo python -m scripts.geo

relieve: ## regenera data/geo/relieve.npz: la altura del terreno y los puntos de la temperatura (necesita internet)
	uv run --extra geo python -m scripts.relieve

app: ## levanta el tablero en http://127.0.0.1:8050
	uv run main.py

simular: ## episodio inventado (ESCENARIO=alerta|preemergencia|emergencia) en http://127.0.0.1:8061, sin guardar salidas
	TC_SIMULAR=$(or $(ESCENARIO),alerta) TC_PORT=8061 uv run main.py

todo: lint test ## lint y pruebas

limpiar: ## borra cachés de Python, pytest y ruff
	find . -path ./.venv -prune -o -name __pycache__ -type d -exec rm -rf {} +
	rm -rf .pytest_cache .ruff_cache
