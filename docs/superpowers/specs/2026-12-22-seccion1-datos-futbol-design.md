# Sección 1 (fútbol): fuentes y calidad de datos — diseño

Fecha: 2026-12-22. Plan de 8 pasos aprobado por el usuario el 2026-12-22 («si»). Rama `seccion1-datos-futbol`; nada
llega a `main` sin su aprobación explícita. Es la primera fase de su pedido de 10 secciones (dossier por partido con
probabilidades, cuotas justas y comparación con la casa; orden: fútbol completo, después NBA, después NHL; parar al
final de cada fase).

## 1. Pedido (sección 1, textual en lo esencial)

- Revisar términos de uso y robots.txt. No usar sitios que prohíban scraping ni evadir bloqueos. Pausa entre
  peticiones; ante error 429, detenerse.
- Descargar cada partido terminado una sola vez y guardarlo en base local.
- Últimos 40 partidos oficiales de cada equipo (configurable), tabla de posiciones y promedios de la liga vigentes
  antes del partido.
- Guardar cada cuota con casa, mercado, línea y hora, y la última previa.
- Comprobar: 1T + 2T = total, jugadores suman el equipo, minutos válidos, sin duplicados. Lo que no cuadre se marca y
  se excluye.
- Dato faltante = nulo, nunca 0. No inventar ni rellenar en silencio.
- Reglas generales: no rehacer lo que funciona; pruebas; no declarar que algo funciona sin mostrar la prueba.

## 2. Estado de partida (medido el 2026-12-22, base local, solo lectura)

- Pruebas: `936 passed`.
- Base: 555 partidos, 187 equipos, 25/07–19/12/2026. Máximo 24 partidos oficiales por equipo; ninguno con 40.
  `games/results/?competitors=` devuelve una página (~26 partidos con amistosos) y fútbol no pagina.
- Duplicados: 0 (partido, equipo) y 0 (partido, jugador); 33 tiros repetidos.
- 1T + 2T ≠ total (sin prórroga): córners 13/1.004, amarillas 10/1.035, a puerta 5/1.000, fuera 5/1.000. Total con
  una mitad faltante: córners 72, amarillas 37. Ningún control lo revisa.
- Jugadores vs equipo: tiros 2/1.002, a puerta 0, faltas 0, goles 48/1.002 (siempre jugadores < equipo; 50 autogoles).
- Minutos: válidos; sumas > 1.100 solo en 12 partidos con prórroga.
- Ceros o datos inventados: 1.335 de 14.499 tiros en minuto 0 (descuento «90 + 2» sin leer,
  `transform/bronze_to_silver.py:303`); marcador ausente → 0 (`bronze_to_silver.py:146`, `silver_to_gold.py:221`);
  fecha ilegible → hora actual (`bronze_to_silver.py:113`); goles 1T desde estadísticas `or 0`
  (`silver_to_gold.py:392`); estadísticas de jugador `or 0` (`silver_to_gold.py:509-541`); medias móviles `fillna(0)`.
- Fallo A (reproducido sin red): un 429 no detiene la descarga de partidos; el `StopRun` de `tools/backfill.py` muere
  en el `except Exception` de `main.py:68`. La app pide 4 respuestas por partido sin pausa.
- Fallo B (reproducido sin red): la prueba retrospectiva lee el caché de fuerza de rivales de hoy
  (`analysis/strength.py:155`) y escribe valores del pasado con fecha de hoy (`:187`).
- La fuerza de rivales se pide en 4 hilos paralelos sin pausa (`analysis/strength.py:163`).

## 3. Términos (paso 1, cerrado)

- El usuario revisó los términos (2026-12-22): 365Scores, Rushbet y BetPlay no prohíben la consulta. Opta y SoccerStats
  solo prohíben la extracción masiva (consulta puntual permitida).
- Leído en el PDF oficial de BetPlay (v1.3, septiembre 2022): fraude = «medios automatizados no autorizados por el
  Operador para participar en los juegos» (apostar); su contenido no se puede «utilizar con fines comerciales sin
  autorización expresa». Importa si algún día se venden pronósticos.
- `webws.365scores.com/robots.txt` no existe (404); `www.365scores.com/robots.txt` no menciona `/web/`.
- Kambi responde 410 a centros de datos; las cuotas desde el navegador del usuario siguen (decisión del 21/12: acceso
  normal del usuario, no evasión). Sin proxies ni rotación de direcciones.

## 4. Decisiones

| Paso | Qué | Decisión |
|---|---|---|
| 2 | Pausa y 429 | Toda petición de fútbol a 365Scores pasa por un cliente único (`sports/http.py`: pausa con azar, tope por corrida, parada total ante 403/429, sin hilos paralelos). Una parada no se traga: llega al llamador y al usuario. Kambi (Rushbet, BetPlay) igual: pausa y parada ante 429, también desde el navegador (decisión de quien construye: el pedido dice «pausa entre peticiones» sin distinguir fuente). |
| 3 | Una sola descarga | Bronze es la fuente: un partido terminado guardado no se vuelve a pedir. «Forzar re-descarga» reprocesa desde Bronze. Si Bronze quedó incompleto (falta un periodo de estadísticas), un único reintento, anotado. |
| 4 | 40 oficiales | Paginar el historial (`paging.previousPage`, como `sports/extract.py`); contar oficiales (liga, copa, internacional); los amistosos del tramo se guardan marcados y no cuentan. Valor en `config/sports/football.toml`. |
| 5 | Antes del partido | Listados de resultados por competición y temporada (solo marcador) guardados; tabla y promedio de goles calculados con fecha < inicio. Promedios de córners, tarjetas, faltas y tiros con los partidos completos guardados de la liga, con n; poca muestra = nulo. Fallo B corregido. |
| 6 | Controles | Tabla de controles por partido: 1T + 2T = total, jugadores = equipo (goles con autogoles), minutos, repetidos. Lo que no cuadra se marca y se excluye esa estadística de ese partido (no el partido entero). |
| 7 | Nulos | Minuto de descuento leído («90 + 2» → 90 y 2 de adición); marcador, fecha, goles 1T y estadísticas de jugador ausentes → nulo. Reproceso desde Bronze (sin API). |
| 8 | Cuotas | Ya existen casa, mercado, línea (en la clave), hora y última previa. Se agregan periodo y línea en columnas propias y una prueba de que la última previa existe para todo mercado guardado. |

### Alternativas consideradas

- Exclusión: (a) sacar el partido entero si algo no cuadra — simple, pero pierde goles buenos por un córner; (b) sacar
  solo la estadística que no cuadra — elegida; (c) corregir con Opta o SoccerStats — no: el pedido dice marcar y
  excluir, y esas fuentes no admiten consulta masiva.
- Cliente: reutilizar `sports/http.py` (probado en NBA/NHL) — elegido — frente a uno nuevo.
- Tabla antes del partido: calcularla con resultados guardados — elegida —; la tabla de 365Scores solo da la de hoy.

## 5. Fuera de alcance

Modelo, filtros y umbrales (secciones 2 a 9), NBA y NHL. Las probabilidades cambiarán por los datos corregidos: al
publicar, la versión pasa a `futbol-v6` y el conteo de 200 partidos empieza de nuevo.

## 6. Plataforma (decidido por el usuario el 2026-12-22: opción A)

- Mismo stack. El PC es la fábrica (descarga, base completa, cálculos pesados, cuotas de Kambi directas); la nube de
  Streamlit es la vitrina y lee de un proyecto Neon aparte (gratis), separado del registro de predicciones.
- Decisión de quien construye: se comparte Bronze comprimido y los resultados de liga, no Gold. Razones: Bronze es la
  fuente de verdad del paso 3, no cambia con las versiones del esquema y cada máquina aplica los mismos controles.
  Tamaño esperado: decenas de MB (Bronze local: 113 MB sin comprimir para 555 partidos).
- Si la base compartida falla, se avisa y no se descarga todo de nuevo (una falla remota no es «no hay datos»).
- Pendiente del usuario cuando llegue esa tarea: crear el proyecto Neon y poner `FOOTBALL_STORE_URL` en el PC y en los
  secretos de Streamlit Cloud.

## 7. Lo que decide quien construye

Nombres de tablas y columnas, tolerancias (conteos: igualdad exacta), mensajes al usuario, orden interno de las pruebas.
