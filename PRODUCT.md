# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Ronald, usuario único (uso personal), en Chile. Abre la app varias veces al día, sobre todo desde el **teléfono** (registrar un gasto al pagar, mirar cuánto le queda) y desde el computador Windows (revisar el mes, ordenar movimientos, tarjetas y presupuesto). Se instalará como app: `.exe` con instalador en Windows y `.apk` en Android (PWA como base).
Sin confirmar: si la usa otra persona (hay una tarjeta «Itaú MasterCard Andrea»).

## Product Purpose
Responder siempre: «¿cuánto puedo gastar todavía este mes (y por día) sin comprometer mis pagos ni mi ahorro?». Éxito: frenar a tiempo el gasto y llegar holgado a fin de mes, sabiendo en qué se va el dinero.

## Positioning
No replica el cálculo del banco: el usuario ingresa lo real, y la app calcula el **disponible real** descontando lo comprometido (fijos, variables estimados, cuotas, pago de tarjeta pendiente) y el ahorro planificado.

## Operating Context
Moneda CLP entera con formato $1.234.567; toda la interfaz en español; ingreso mensual recibido el día 30; banco principal Itaú, cuentas de ahorro y tarjetas Itaú/MasterCard. Datos en Supabase (Postgres) publicados en Vercel, con contraseña única de ingreso. Tema claro/oscuro con interruptor (`data-tema`).

## Capabilities and Constraints
Dashboard (disponible real, disponible por día, semáforo, ingresos/gastado/comprometido/ahorro, gráficos por categoría y del mes, top 5, vencimientos), Movimientos, Gastos programados, Tarjetas (cupo, facturación vs pago anticipado, caducados), Ahorro, Presupuesto, Configuración, Respaldos. Montos negativos en rojo y positivos en verde; presupuesto: verde <70 %, amarillo 70–90 %, rojo >90 %. Reglas de negocio y cálculos viven en `app/services/` y no se tocan en el rediseño. Stack: Flask + Jinja2 + CSS propio + JS vanilla + Chart.js.
Sin decidir: nombre/ícono de marca definitivos.

## Brand Commitments
Paleta **Pizarra** (la misma elegida para el Hub Zulueta): sus colores viven solo en un archivo de tokens (`app/static/css/tokens.css`), con variante oscura. Metodología de trabajo fijada por el usuario: antes de construir cualquier vista nueva, mínimo 3 maquetas en `hub/.impeccable/mocks/decision/` (prefijo `fin-`) para que él elija.

## Evidence on Hand
La app real y sus datos (no se inventan datos en maquetas: se usan datos de demostración rotulados). Referencia visual del Hub: `hub/.impeccable/mocks/decision/` y `hub/src/hubzulueta/ui/static/tokens.css`.

## Product Principles
1. La respuesta del mes (disponible real y por día) se ve primero y sin esfuerzo.
2. Registrar un gasto debe tomar segundos, también en el teléfono.
3. Rapidez y claridad antes que decoración: es una herramienta de uso diario.
4. El color significa estado (ok, aviso, urgente) y nunca va solo: siempre con texto o forma.
5. Los textos de ayuda son breves, sobre todo en tarjetas, donde la lógica no es obvia.

## Accessibility & Inclusion
Sin requisito específico confirmado: se aplica lo estándar (contraste WCAG AA, texto ≥ 12 px, objetivos táctiles de 44 px, estado nunca solo por color).
