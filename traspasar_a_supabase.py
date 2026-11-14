"""Traspasa los datos de data/finanzas.db (SQLite local) a la base de Supabase (Postgres).

Uso:  .venv\\Scripts\\python traspasar_a_supabase.py
- Pide la cadena de conexión (Transaction pooler, puerto 6543) en un campo oculto; no se guarda en ningún archivo.
- Muestra qué va a copiar y pide escribir SI antes de escribir nada. No modifica la base local.
- Se niega a correr si la base de Supabase ya tiene datos (para no duplicar ni pisar nada).
- Todo ocurre en una sola transacción: si algo falla, Supabase queda como estaba.
- Al final activa RLS en todas las tablas (sin políticas) para que la API pública de Supabase no pueda leerlas.
"""
import getpass
import sys
from pathlib import Path

from sqlalchemy import create_engine, func, inspect, insert, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from app import url_de_base
from app.db import db
from app import models  # noqa: F401  (registra las tablas en db.metadata)

ORIGEN = Path(__file__).resolve().parent / "data" / "finanzas.db"


def conectar_destino():
    cadena = getpass.getpass("Cadena de conexión de Supabase (no se muestra): ").strip()
    try:
        url = make_url(url_de_base(cadena))
    except Exception:
        sys.exit("La cadena no se pudo leer. Si la contraseña tiene símbolos (% @ # / :), usa una solo con letras y números.")
    if url.port != 6543 or "pooler.supabase.com" not in (url.host or ""):
        sys.exit("Usa la cadena del «Transaction pooler» (host …pooler.supabase.com, puerto 6543).")
    return create_engine(url, poolclass=NullPool, connect_args={"prepare_threshold": None})


def filas_de_origen(origen, tabla):
    """Lee la tabla local con las columnas que existen en ambos lados."""
    existentes = {c["name"] for c in inspect(origen).get_columns(tabla.name)}
    columnas = [c for c in tabla.columns if c.name in existentes]
    with origen.connect() as con:
        return [dict(f._mapping) for f in con.execute(select(*columnas))]


def sin_huerfanas(tabla, filas, ids_por_tabla):
    """Descarta filas cuya clave foránea apunta a algo que no existe (SQLite no lo impedía; Postgres sí)."""
    buenas, omitidas = [], 0
    for fila in filas:
        ok = True
        for fk in tabla.foreign_keys:
            valor = fila.get(fk.parent.name)
            if valor is not None and valor not in ids_por_tabla.get(fk.column.table.name, set()):
                ok = False
        if ok:
            buenas.append(fila)
        else:
            omitidas += 1
    return buenas, omitidas


def main():
    if not ORIGEN.exists():
        sys.exit(f"No encuentro la base local: {ORIGEN}")
    origen = create_engine(f"sqlite:///file:{ORIGEN.as_posix()}?mode=ro&uri=true")
    destino = conectar_destino()
    tablas = list(db.metadata.sorted_tables)

    # ---- leer todo lo local y revisar integridad
    datos, resumen, ids = {}, [], {}
    for t in tablas:
        filas = filas_de_origen(origen, t)
        if "id" in t.columns:
            ids[t.name] = {f["id"] for f in filas}
        datos[t.name] = filas
    for t in tablas:
        if t.name == "categoria":  # se resuelve en dos pasadas, el padre puede venir después
            buenas, omitidas = datos[t.name], 0
        else:
            buenas, omitidas = sin_huerfanas(t, datos[t.name], ids)
        datos[t.name] = buenas
        resumen.append((t.name, len(buenas), omitidas))

    print("\nSe copiará:")
    for nombre, n, omitidas in resumen:
        extra = f"   (se omiten {omitidas} filas huérfanas)" if omitidas else ""
        print(f"  {nombre:32s}{n:6d}{extra}")

    # ---- revisar destino
    with destino.connect() as con:
        con.execute(text("SELECT 1"))
        existentes = set(inspect(con).get_table_names())
        ocupadas = [t.name for t in tablas if t.name in existentes and con.execute(select(func.count()).select_from(t)).scalar()]
    if ocupadas:
        sys.exit(f"\nLa base de Supabase ya tiene datos en: {', '.join(ocupadas)}. No escribo nada para no duplicar.")

    if input("\nEscribe SI para crear las tablas y copiar estos datos en Supabase: ").strip() != "SI":
        sys.exit("Cancelado. No se escribió nada.")

    # ---- escribir todo en una transacción
    with destino.begin() as con:
        db.metadata.create_all(con)
        for t in tablas:
            filas = datos[t.name]
            if not filas:
                continue
            if t.name == "categoria":
                con.execute(insert(t), [{**f, "padre_id": None} for f in filas])
                for f in filas:
                    if f.get("padre_id") is not None:
                        con.execute(t.update().where(t.c.id == f["id"]).values(padre_id=f["padre_id"]))
            else:
                con.execute(insert(t), filas)
        for t in tablas:
            if "id" in t.columns and datos[t.name]:
                con.execute(text(f"SELECT setval(pg_get_serial_sequence('{t.name}', 'id'), "
                                 f"(SELECT MAX(id) FROM \"{t.name}\"))"))
            con.execute(text(f'ALTER TABLE "{t.name}" ENABLE ROW LEVEL SECURITY'))

    # ---- verificar
    print("\nVerificación (local -> Supabase):")
    todo_ok = True
    with destino.connect() as con:
        for nombre, n, _ in resumen:
            t = db.metadata.tables[nombre]
            en_nube = con.execute(select(func.count()).select_from(t)).scalar()
            marca = "OK" if en_nube == n else "DIFERENTE"
            todo_ok &= en_nube == n
            print(f"  {nombre:32s}{n:6d} -> {en_nube:6d}  {marca}")
        sin_rls = con.execute(text("SELECT count(*) FROM pg_tables WHERE schemaname='public' AND NOT rowsecurity")).scalar()
        print(f"\nTablas públicas sin RLS: {sin_rls}")
    print("\nListo: los datos coinciden." if todo_ok else "\nOJO: hay diferencias, revísalas antes de seguir.")


if __name__ == "__main__":
    main()
