"""Instancia única de SQLAlchemy, compartida por modelos y servicios."""
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()
