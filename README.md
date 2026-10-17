# Control de Finanzas Personales

Aplicación web **local** (Flask + SQLite) para responder una sola pregunta:

> ¿Cuánto puedo gastar todavía este mes (y por día) sin comprometer mis pagos ni mi ahorro?

Sin login, sin servicios externos: todo corre en `http://127.0.0.1:5000` y los datos viven en `data/finanzas.db`.

## Estado: Fase 1 (MVP) terminada

Incluye: cuentas (principal, ahorro, efectivo), categorías, ingresos, gastos, transferencias, gastos fijos
programados, **créditos hipotecario y de consumo** (cuota en pesos o en UF), ficha de tarjetas de crédito,
registro rápido (botón flotante «+ Gasto»), y el dashboard con **disponible real** y **disponible por día**.

Pendiente: variables recurrentes con estimación y presupuesto (Fase 2), tarjetas completas (Fase 3), metas, reportes y
gráficos (Fase 4), importación/exportación, respaldos y alertas (Fase 5).

## Cómo usarla

```bash
python -m venv .venv                      # una sola vez
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python seed.py              # datos de ejemplo (solo si la base está vacía)
.venv\Scripts\python run.py               # http://127.0.0.1:5000
.venv\Scripts\python -m pytest            # pruebas
```

- `python seed.py --reset` **borra la base** y recarga los datos de ejemplo.
- Para empezar con tus datos reales: no ejecutes el seed (o hazlo con `--reset` y luego edita/elimina lo que sobre en
  Configuración). Si la base está vacía, parte creando tu cuenta principal en *Configuración → Cuentas*.
- Variables opcionales: `PORT` (puerto, por defecto 5000) y `DEBUG=1`.
- Si cambias plantillas o código con el servidor corriendo, reinícialo (sin `DEBUG` no recarga solo).

## Pantallas

| Pantalla | Para qué sirve |
|---|---|
| **Dashboard** | Disponible real y por día, cómo se calcula, ingresos esperados (con «Marcar recibido»), torta por categoría, próximos vencimientos (10 días), cuentas, deuda en créditos y últimos movimientos. |
| **Movimientos** | Lista filtrable por mes, tipo, categoría y cuenta; crear, editar y eliminar gastos, ingresos y transferencias. |
| **Gastos programados** | Pendientes y pagados del mes (con «Pagar»: monto real, fecha y cuenta; «Deshacer»), y la lista de gastos fijos. |
| **Configuración** | Cuentas y bancos, categorías, tarjetas, créditos, ingresos recurrentes y parámetros (ahorro mensual y valor de la UF). |
| **+ Gasto** (botón flotante) | Registro rápido: monto, categoría, cuenta; la fecha es hoy. |

## Reglas de negocio implementadas

- **Disponible real del mes** = ingresos (recibidos + esperados) − gastado hasta hoy − comprometido pendiente − ahorro planificado.
  En la Fase 1 el comprometido son los gastos programados sin pagar (fijos y cuotas de créditos); cuotas de tarjeta y pago
  de tarjeta pendiente valen 0 hasta la Fase 3.
- **Disponible por día** = disponible real ÷ días desde hoy (inclusive) hasta el día anterior al próximo ingreso (mínimo 1).
  Si hoy es el día de ingreso, el próximo es el del mes siguiente; si el mes es más corto que el día configurado (30 en
  febrero) se usa su último día. Un disponible negativo se divide truncando hacia cero.
- **Ingresos esperados:** un ingreso recurrente cuenta como esperado hasta que lo marcas como recibido (entonces cuenta
  como recibido, no dos veces).
- **Gasto fijo:** se genera «pendiente» al iniciar el mes. Al pagarlo se crea el gasto real; si el monto difiere del
  estimado se muestra la diferencia. «Deshacer» o borrar ese movimiento lo deja pendiente otra vez.
- **Transferencias** entre cuentas no son gasto ni ingreso.
- **Créditos:** la cuota se genera cada mes como gasto pendiente (categorías «Crédito hipotecario» / «Crédito de consumo»);
  la cuota completa es gasto (no se separa capital de interés). Cada pago suma una cuota pagada; al llegar al total deja de
  generar cuotas. El saldo lo actualizas tú desde tu cartola. Las cuotas en UF se estiman con el valor de la UF que escribas
  en *Parámetros* (no se consulta por internet).
- **Eliminar:** si el registro (cuenta, categoría, tarjeta, crédito, ingreso recurrente) ya tiene historial, se **archiva**
  (conserva el historial, desaparece de listas y totales, se puede reactivar); si no, se borra. Una cuenta con saldo no se
  elimina, y siempre existe exactamente una cuenta principal.

## Decisiones de la Fase 1 (revisables)

- Mes **calendario** para ingresos, gastos y comprometido; el saldo que sobra de un mes **no** se arrastra al disponible.
- Un **gasto no puede tener fecha futura** (para pagos futuros se usan los gastos programados): así el «gastado hasta hoy» y
  el «comprometido» nunca se solapan ni dejan gastos fuera de la fórmula.
- Se agregó `Movimiento.cuenta_destino_id` (destino de una transferencia) y el modelo `IngresoProgramado` (ingresos
  recurrentes), además de `Credito` y la tabla `Configuracion` (ahorro mensual, valor de la UF).
- `TarjetaCredito` solo tiene la ficha en esta fase; `Movimiento.tarjeta_id` y el tipo `pago_tarjeta` están reservados.
- Montos siempre como enteros (CLP). La UF se guarda en diezmilésimas de UF y su valor en centésimas de peso; la tasa de
  interés en centésimas de %.
- Sin protección CSRF ni login: la app está pensada para uso personal en `localhost`.

## Estructura

```
app/
  __init__.py          factory de Flask, filtros y contexto común
  models.py            modelos SQLAlchemy
  reloj.py             fecha de «hoy» (configurable para pruebas)
  routes/              dashboard, movimientos, programados, configuracion
  services/            cálculos y lógica (sin Flask): disponible, fechas, uf, saldos, programados, consultas, ...
  templates/  static/  Jinja2, CSS propio, JavaScript vanilla y Chart.js 4.4.4 (copia local)
tests/                 pytest (cálculo del disponible, programados, cuentas, validaciones, rutas)
seed.py  run.py  requirements.txt
```

Los cálculos financieros viven solo en `app/services/` (`disponible.py` y `fechas.py` son funciones puras).
