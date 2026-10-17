# Proyecto: Control de Finanzas Personales

## Objetivo
Aplicación web local para controlar mi economía personal. La pregunta que debe responder siempre es:
"¿Cuánto puedo gastar todavía este mes (y por día) sin comprometer mis pagos ni mi ahorro?"
Prioridad: saber en qué gasto mi dinero y cuánto me queda, para frenar a tiempo y llegar holgado a fin de mes.

## Contexto personal
- País: Chile. Moneda CLP, sin decimales, formato $1.234.567. Toda la interfaz en español.
- Banco principal (recibo ingresos y pago casi todo): [Banco Itaú Ronald P]
- Cuentas de ahorro: [Banco Itaú Ronald S, Mercado Pago, Tenpo, Copec Pay]
- Tarjetas de crédito: [Banco Itaú/Master Card]
- Ingreso mensual aprox.: [1800000], recibido el día [30] de cada mes.

## Stack técnico
- Python 3.11+, Flask, SQLAlchemy, SQLite (archivo local `data/finanzas.db`).
- Frontend: Jinja2 + HTML5 + CSS3 propio (variables CSS, responsive, modo claro/oscuro) + JavaScript vanilla.
- Gráficos: Chart.js.
- Pruebas: pytest.
- Sin servicios externos, sin login, todo en localhost.

## Estructura de carpetas esperada
finanzas/
├── app/
│   ├── __init__.py          # factory de Flask
│   ├── models.py            # modelos SQLAlchemy
│   ├── routes/              # blueprints por módulo
│   ├── services/            # lógica y cálculos financieros (sin dependencias de Flask)
│   ├── templates/
│   └── static/ (css/, js/)
├── tests/
├── data/                    # base de datos (en .gitignore)
├── seed.py                  # datos de ejemplo
├── requirements.txt
├── run.py
└── README.md

## Convenciones de código
- Comentarios y nombres de variables en español.
- Los cálculos financieros viven SOLO en `app/services/`, como funciones puras y con pruebas unitarias.
- Montos almacenados como enteros (CLP no usa decimales). Nunca usar float para dinero.
- Validar formularios: montos positivos, fechas válidas, campos obligatorios.
- Usar un entorno virtual `.venv`.

## Modelo de datos
1. Cuenta: nombre, banco, tipo (principal | ahorro | efectivo), saldo_inicial, activa.
2. Categoria: nombre, tipo (ingreso | gasto), color, icono, presupuesto_sugerido.
3. Movimiento: fecha, monto, descripcion, categoria, cuenta_id o tarjeta_id, tipo (ingreso | gasto | transferencia | pago_tarjeta), notas, etiquetas.
4. GastoProgramado: nombre, categoria, tipo (fijo | variable_recurrente), monto_fijo o monto_estimado_manual, dia_vencimiento, medio de pago, activo.
5. InstanciaGastoProgramado: gasto_programado_id, mes, monto_estimado, monto_real, estado (pendiente | pagado), movimiento_id.
6. TarjetaCredito: nombre, banco, cupo_total, dia_cierre, dia_vencimiento, tasa_interes_mensual (opcional, informativa).
7. CompraTarjeta: tarjeta_id, fecha, descripcion, categoria, monto_total, num_cuotas, valor_cuota, con_interes.
8. EstadoCuentaTarjeta: tarjeta_id, periodo, fecha_cierre, fecha_vencimiento, monto_facturado, pago_minimo, pago_total, intereses, comisiones, monto_pagado, fecha_pago.
9. MetaAhorro: nombre, monto_objetivo, fecha_objetivo, cuenta_destino, aporte_mensual.
10. PresupuestoMensual: mes, categoria_id, monto.

## Reglas de negocio (NO cambiarlas sin preguntarme)
- Tipos de gasto:
  - Fijo: mismo monto cada mes. Se genera como "pendiente" al iniciar el mes.
  - Variable recurrente (agua, luz, gas): se genera como "pendiente" con monto ESTIMADO = promedio de los últimos 3 meses pagados (configurable a 6 o 12); si no hay historial, monto manual. Al pagar, ingreso el monto real y se muestra la diferencia.
  - Variable/discrecional: se registra cuando ocurre.
- Transferencias entre cuentas NO son gasto ni ingreso.
- Tarjetas de crédito (evitar doble conteo):
  - Una compra con tarjeta es GASTO en su categoría en el mes en que se factura. En cuotas, cada cuota se imputa al mes en que se factura.
  - El pago de la tarjeta (tipo `pago_tarjeta`) reduce el saldo de la cuenta pero NO es gasto.
  - Intereses y comisiones SÍ son gasto, en la categoría "Costos financieros".
- NO replicar el cálculo del banco. El usuario ingresa manualmente facturado, pago mínimo, pago total, intereses y comisiones desde su estado de cuenta.
  - Comparar el facturado del banco con la suma de compras/cuotas registradas del período y mostrar la diferencia.
  - Si se paga menos que el total, mostrar el saldo arrastrado y una estimación de interés (saldo × tasa mensual), rotulada claramente como "aproximada".
- Disponible real del mes =
  ingresos del mes (recibidos + esperados)
  − gastado hasta hoy
  − comprometido pendiente (fijos sin pagar + variables estimados sin pagar + cuotas por facturar del mes + pago de tarjeta pendiente que no corresponda a gastos ya contados)
  − ahorro planificado del mes.
- Disponible por día = disponible real ÷ días que faltan para el próximo ingreso.
- Semáforo del mes: comparar % del presupuesto gastado vs. % de días transcurridos (verde si va por debajo, amarillo hasta +10 puntos, rojo sobre eso).
- Si alguna regla resulta ambigua al implementarla, pregúntame antes de decidir.

## Módulos (visión completa)
1. Cuentas y transferencias (saldos, ahorro total acumulado).
2. Ingresos (incluye recurrentes proyectados).
3. Gastos fijos.
4. Gastos variables recurrentes con estimación e historial por servicio.
5. Registro rápido de gastos (menos de 10 segundos, cómodo en celular, botón flotante "+ Gasto").
6. Tarjetas: cupo usado/disponible, no facturado, proyección de cuotas 12 meses, estados de cuenta, histórico de intereses y comisiones.
7. Presupuesto mensual por categoría con barras (verde <70 %, amarillo 70–90 %, rojo >90 %) y opción de copiar el mes anterior.
8. Dashboard: ingresos, gastado, comprometido, ahorro planificado, DISPONIBLE REAL, DISPONIBLE POR DÍA, semáforo, torta por categoría, línea de gasto acumulado vs. mes anterior y ritmo ideal, top 5 categorías y gastos, próximos vencimientos (10 días).
9. Metas de ahorro.
10. Reportes: 12 meses de ingresos/gastos/ahorro, tasa de ahorro, evolución por categoría, gastos hormiga (umbral configurable).
11. Alertas: categoría >90 %, disponible por día bajo umbral, vencimientos próximos, boleta variable +25 % sobre su promedio, tarjeta pagada solo con el mínimo.
12. Importar CSV de cartola (mapeo de columnas, detección de duplicados), exportar CSV/Excel, respaldo de la base de datos.

## Interfaz
- Navegación: Dashboard | Movimientos | Gastos programados | Tarjetas | Ahorro | Presupuesto | Reportes | Configuración.
- Montos negativos en rojo y positivos en verde.
- Textos de ayuda breves donde la lógica no sea obvia (especialmente tarjetas).

## Forma de trabajo
- Desarrollo por fases. No avanzar a la siguiente sin mi confirmación.
- Antes de cada fase, presentar un plan breve y esperar aprobación.
- Al terminar cada fase:
  1. Ejecutar `pytest` y corregir hasta que todo pase.
  2. Levantar el servidor y verificar que las rutas nuevas respondan sin errores.
  3. Actualizar el README.
  4. Hacer commit en git con un mensaje descriptivo.
  5. Resumirme qué se hizo, cómo probarlo y qué queda pendiente.

## Fases
1. MVP: estructura, modelos, cuentas, categorías, ingresos, gastos, gastos fijos, registro rápido y dashboard básico con disponible real y por día.
2. Gastos variables recurrentes con estimación + presupuesto por categoría.
3. Tarjetas de crédito completo.
4. Metas de ahorro, reportes y gráficos.
5. Importación/exportación, respaldos, alertas y pulido visual.