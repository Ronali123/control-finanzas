"""Migraciones livianas para bases creadas con versiones anteriores.

`db.create_all()` crea las tablas que faltan pero no agrega columnas a las que ya existen; aquí se agregan.
Solo agrega columnas nuevas (nunca borra ni cambia datos), así que es seguro repetirla.
"""
from sqlalchemy import inspect, text

# tabla -> {columna: definición SQL}
COLUMNAS_NUEVAS = {
    "tarjeta_credito": {
        "tasa_cuotas": "INTEGER",
        "tasa_avance": "INTEGER",
        "cae_rotativo": "INTEGER",
        "cae_cuotas": "INTEGER",
        "cae_avance": "INTEGER",
        "cupo_utilizado_inicial": "INTEGER NOT NULL DEFAULT 0",
    },
    "categoria": {
        "padre_id": "INTEGER REFERENCES categoria (id)",
    },
    "gasto_programado": {
        "tarjeta_id": "INTEGER REFERENCES tarjeta_credito (id)",
    },
    "ingreso_programado": {
        "ultimo_dia_habil": "BOOLEAN NOT NULL DEFAULT FALSE",
    },
    "movimiento": {
        "compra_tarjeta_id": "INTEGER REFERENCES compra_tarjeta (id)",
        "estado_cuenta_id": "INTEGER REFERENCES estado_cuenta_tarjeta (id)",
        "mes": "VARCHAR(7)",
        "tipo_pago": "VARCHAR(12)",
    },
}


def migrar(engine) -> list[str]:
    """Agrega las columnas que falten. Devuelve la lista de lo que agregó (vacía si ya estaba al día)."""
    agregadas = []
    existentes = set(inspect(engine).get_table_names())
    with engine.begin() as conexion:
        for tabla, columnas in COLUMNAS_NUEVAS.items():
            if tabla not in existentes:
                continue  # la tabla se acaba de crear con todas sus columnas
            presentes = {c["name"] for c in inspect(conexion).get_columns(tabla)}
            for columna, definicion in columnas.items():
                if columna not in presentes:
                    conexion.execute(text(f"ALTER TABLE {tabla} ADD COLUMN {columna} {definicion}"))
                    agregadas.append(f"{tabla}.{columna}")
        if "movimiento" in existentes:  # los movimientos antiguos pertenecen al mes de su fecha
            mes_de_fecha = "to_char(fecha, 'YYYY-MM')" if engine.dialect.name == "postgresql" else "substr(fecha, 1, 7)"
            conexion.execute(text(f"UPDATE movimiento SET mes = {mes_de_fecha} WHERE mes IS NULL"))
    return agregadas
