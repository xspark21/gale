from dash import Dash

from src.layout import INDEX_STRING, create_layout

FONTS = (
    "https://fonts.googleapis.com/css2?"
    "family=Source+Sans+3:wght@400;500;600;700&family=Source+Serif+4:wght@500;600&display=swap"
)

app = Dash(
    __name__,
    use_pages=True,
    pages_folder="pages",
    assets_folder="assets",
    external_stylesheets=[FONTS],
    title="Red de monitoreo",
    suppress_callback_exceptions=True,
)
app.index_string = INDEX_STRING
app.layout = create_layout()
server = app.server

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=8050)
