"""Genera el hash de tu contraseña para la variable APP_PASSWORD_HASH.

Uso:  .venv\\Scripts\\python generar_contrasena.py
Te pide la contraseña (no se muestra al escribirla) y imprime el hash. Pega ese hash en la variable de entorno
APP_PASSWORD_HASH (en Vercel: Settings → Environment Variables). La contraseña en sí no se guarda en ningún lado.
"""
import getpass
import sys

from werkzeug.security import generate_password_hash

from app.services.acceso import LARGO_MINIMO

clave = getpass.getpass(f"Contraseña nueva (mínimo {LARGO_MINIMO} caracteres): ")
if len(clave) < LARGO_MINIMO:
    sys.exit(f"Muy corta: usa al menos {LARGO_MINIMO} caracteres.")
if clave != getpass.getpass("Repítela: "):
    sys.exit("No coinciden.")
print("\nCopia esta línea completa como valor de APP_PASSWORD_HASH:\n")
print(generate_password_hash(clave))
