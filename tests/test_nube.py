"""Compatibilidad con la base en la nube (Postgres/Supabase), la hora de Chile y los respaldos sin archivo."""
from datetime import datetime
from zoneinfo import ZoneInfo

from app import url_de_base
from app.migraciones import COLUMNAS_NUEVAS
from app.reloj import ahora


def test_la_url_de_supabase_usa_el_driver_psycopg():
    assert url_de_base("postgres://u:p@h:6543/postgres") == "postgresql+psycopg://u:p@h:6543/postgres"
    assert url_de_base("postgresql://u:p@h:5432/postgres") == "postgresql+psycopg://u:p@h:5432/postgres"
    assert url_de_base("postgresql+psycopg://u:p@h/postgres") == "postgresql+psycopg://u:p@h/postgres"
    assert url_de_base("") is None and url_de_base(None) is None


def test_ahora_es_hora_de_chile_y_no_la_del_servidor():
    chile = datetime.now(ZoneInfo("America/Santiago")).replace(tzinfo=None)
    assert abs((ahora() - chile).total_seconds()) < 5


def test_las_migraciones_no_usan_valores_booleanos_de_sqlite():
    # Postgres no acepta «BOOLEAN ... DEFAULT 0»
    definiciones = [d for cols in COLUMNAS_NUEVAS.values() for d in cols.values()]
    assert not any("BOOLEAN" in d and "DEFAULT 0" in d for d in definiciones)


def test_los_respaldos_en_archivo_no_existen_con_la_base_en_la_nube(app, client):
    app.config["DB_ARCHIVO"] = None
    r = client.get("/respaldos/")
    assert r.status_code == 200 and "Supabase" in r.get_data(as_text=True)
    r = client.post("/respaldos/crear", follow_redirects=True)
    assert "Supabase" in r.get_data(as_text=True)
