"""Punto de entrada: levanta el servidor local en http://127.0.0.1:5000"""
import os

from app import crear_app

app = crear_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=bool(os.environ.get("DEBUG")))
