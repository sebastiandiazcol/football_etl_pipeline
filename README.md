# Football Analytics ⚽ — ETL Medallion + probabilidades honestas

Motor de datos de fútbol (API pública de 365scores) con arquitectura **Bronze → Silver → Gold** en SQLite y una
**app Streamlit** que convierte los últimos N partidos de dos equipos en probabilidades **con intervalo de confianza**,
atípicos marcados, contexto del partido y un **dossier listo para una IA**.

La app no consulta cuotas de casas de apuestas. Muestra probabilidad y certeza estadística; la comparación con una
cuota real queda como utilidad manual en la pestaña **Exportar**.

---

## Vista rápida

| Resumen (claro) | Resumen (oscuro) |
|---|---|
| ![Resumen claro](docs/screenshots/resumen_claro.png) | ![Resumen oscuro](docs/screenshots/resumen_oscuro.png) |

| Rendimiento (claro) | Goles y resultado (oscuro) |
|---|---|
| ![Rendimiento](docs/screenshots/rendimiento_claro.png) | ![Goles](docs/screenshots/goles_oscuro.png) |

Enlace directo a un análisis: `?home=<id local>&away=<id visitante>&game=<id partido>&n=10`. La app lo escribe en la URL
al confirmar un partido, así que basta con copiar la dirección del navegador para compartirlo. Los ids de equipo se
validan contra el partido; si no coinciden, mandan los del partido.

Modo claro y oscuro: tiles y tarjetas siguen el tema activo al instante; los gráficos toman el modo al ejecutar el
análisis, así que tras cambiar el tema en el menú de Streamlit conviene tocar cualquier control para que se
redibujen con los colores correctos.

## Cómo se usa

1. **Cartelera**: elige fecha, filtra por estado o torneo y haz clic en un partido.
2. **Validación**: define cuántos partidos históricos por equipo (3 a 25) y confirma.
3. **Análisis**: la app descarga solo los partidos que faltan, calcula todo y muestra ocho pestañas.

### Barra lateral (ajustes del análisis)

| Ajuste | Qué hace |
|---|---|
| Últimos N partidos | Tamaño de la muestra por equipo (las N filas más recientes por fecha) |
| Vida media de recencia | Cada N partidos hacia atrás, el peso se reduce a la mitad (por defecto 6) |
| Partidos atípicos | `Marcar` (peso 1.0), `Atenuar` (peso 0.3, recomendado) o `Excluir` (peso 0) |
| Ajustar por fuerza del rival | Escala goles y xG según la fuerza reciente del rival (si hay datos para ≥ 70% de la muestra) |
| Forzar re-descarga | Vuelve a bajar los N partidos de la API |
| Reprocesar desde Bronze | Reconstruye Silver y Gold desde el JSON crudo guardado (sin llamadas a la API) |

### Pestañas

| Pestaña | Contenido |
|---|---|
| **Resumen** | Tiles honestos ("Sin datos suficientes" cuando falta), ranking de **señales** (mercados entre 55% y 92%) con barra de intervalo 90% y nivel Alta/Media/Baja, advertencias de la muestra |
| **Rendimiento** | Timeline de goles y xG por partido con atípicos en rojo y media móvil ponderada, distribuciones, radar comparado, lista de atípicos con motivo |
| **Contexto** | Bajas, dudas y alineación probable (nombres), árbitro con historial, rivales y su fuerza, descanso entre partidos |
| **Goles y resultado** | 1X2, doble oportunidad, empate anula, ambos marcan, más/menos, goles por equipo, mitades, matriz de marcadores, **Descanso/Final correcto**, acuerdo entre modelos |
| **Tiros, córners, faltas y tarjetas** | Binomial Negativa o Poisson por equipo y total (convolución), cuantiles, 1T cuando hay datos, probabilidad de expulsión |
| **Jugadores** | Tasas por 90 minutos ponderadas, props con minutos esperados, disponibilidad según bajas, mapa de tiros con xG, goles vs xG |
| **Combinadas** | Presets con **probabilidad conjunta exacta** (misma matriz de marcadores) y constructor manual |
| **Exportar** | **Paquete IA**: un Markdown con resumen ejecutivo, índice y 17 secciones (partido y ajustes, bajas, señales, últimos partidos con tiros/córners/faltas/tarjetas/posesión/descanso, minuto de goles, rivales, atípicos, metodología, lambdas por variante, todos los mercados con intervalo y acuerdo entre modelos, marcadores, conteos con cuantiles, jugadores, tiros por jugador, advertencias, glosario); ~55 KB (~15 mil tokens), sin identificadores, con prompt sugerido y apéndice JSON opcional. Además JSON, ZIP de CSV, vista para copiar y utilidad para comparar con una cuota |

---

## Qué hay detrás (metodología corta)

- **Pesos por partido**: recencia × sede (1.0 misma sede, 0.6 la otra) × tier de competición (liga 1.0, copa 0.85, internacional 0.9, amistoso/juvenil 0.5) × atípico.
- **Atípicos**: roja antes del minuto 60, goleada (≥ 4 de diferencia), tiempo extra, competición menor; además z robusto (MAD) por métrica. Los partidos sin estadísticas de la API pesan 0 en tiros, córners, faltas y tarjetas.
- **Goles**: lambda = media de ataque propio y defensa rival ponderada, con shrinkage hacia el promedio de liga (k = 3). Variantes: solo goles, solo xG oficial, mezcla (titular). 1T + 2T reescaladas a FT.
- **Marcadores**: Dixon-Coles (rho = −0.10). HT/FT desde la distribución conjunta 1T × 2T.
- **Conteos**: Binomial Negativa cuando varianza > 1.1 × media, si no Poisson; total = convolución.
- **Intervalos**: bootstrap de 400 remuestreos con las líneas de conteo fijadas por el estimador puntual; el valor mostrado es siempre el puntual y la banda P05–P95 lo rodea. Nivel **Alta** (n efectivo de Kish ≥ 8, ancho ≤ 12 puntos, acuerdo entre variantes ≤ 10), **Media** (n ≥ 5, ancho ≤ 20), **Baja**.
- **Partido ya jugado**: se excluye de la muestra y solo se usan partidos anteriores a su fecha (análisis "como se veía antes").
- **Fuerza del rival**: últimos 15 resultados de cada rival (solo marcadores), caché 7 días, ajuste acotado a [0.6, 1.6].

Todo esto vive en `analysis/` sin Streamlit y tiene pruebas en `tests/`.

---

## Arquitectura

```text
app.py                      # orquestador delgado: login, cartelera, validación, barra lateral, pestañas
ui/                         # Plotly + Streamlit: theme, components, charts, page_*.py
analysis/
  loaders.py                # lectura de Gold con nombres (equipo, rival, jugador, competición, árbitro)
  context.py                # tier, recencia, sede, descanso, w_ctx
  robust.py                 # flags de atípicos, z robusto, pesos por modo
  strength.py               # fuerza de rivales (API results, caché en Gold, ajuste)
  models.py                 # lambdas, Dixon-Coles, mercados, HT/FT conjunto, conteos NB
  confidence.py             # tabla larga de mercados, bootstrap, niveles, ranking de señales
  parlays.py                # probabilidad conjunta de combinadas
  players.py                # tasas por 90, minutos esperados, props
  match_info.py             # árbitro, bajas, dudas, alineación probable
  pipeline.py               # run_analysis(...) -> AnalysisResult
  summaries.py              # tablas puras: minuto de goles, tiros por jugador, marcadores, conteos, lambdas
  dossier.py                # paquete IA (Markdown), JSON, ZIP
db/
  database.py               # engines SQLite (FOOTBALL_DATA_DIR permite otro directorio)
  migrations.py             # ensure_schema() aditivo + schema_version
  models/                   # Bronze (JSON crudo), Silver (relacional), Gold (estrella)
transform/
  bronze_to_silver.py       # parseo defensivo del JSON (stats de jugador, posición, rating)
  silver_to_gold.py         # fact_team_match, fact_player_match, fact_shot, fact_event, post-proceso
  reprocess.py              # reprocesar todo desde Bronze cuando cambia el esquema
  sqlite_to_sqlserver.py    # volcado a SQL Server para Power BI (sin cambios)
main.py                     # descarga de partidos (incremental) y pipeline por partido
tools/prepare_match.py      # asistente CLI
tests/                      # pytest + fixtures reales de la API + humo de Streamlit
```

Capas de datos: **Bronze** guarda el JSON crudo de cada partido (permite reprocesar sin red); **Silver** lo normaliza;
**Gold** es el esquema estrella que consume la app y Power BI. Ver `DATA_DICTIONARY.md`.

Al abrir la app con una base anterior, `schema_version` detecta el esquema viejo y reprocesa todo desde Bronze una
sola vez (con barra de progreso).

---

## Ejecutar en local

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv -r requirements.txt -r requirements-dev.txt
.venv\Scripts\streamlit run app.py
```

O doble clic en `iniciar_app.bat`.

Credenciales: `AUTH_USER` y `AUTH_PASSWORD` en `.streamlit/secrets.toml` (ver `secrets.toml.example`) o variables de
entorno. Sin ellas la app usa un usuario por defecto y lo advierte en pantalla.

### Pruebas

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python tests\smoke_streamlit.py
```

Las fixtures en `tests/fixtures/` son respuestas reales de la API (un partido de LaLiga con stats, tiros y
alineaciones; un amistoso sin cobertura; un partido programado con bajas y árbitro; resultados de un equipo).

---

## Despliegue en Streamlit Community Cloud

1. Sube el repo a GitHub.
2. En [share.streamlit.io](https://share.streamlit.io) crea la app apuntando a `app.py`.
3. En *Settings → Secrets* define `AUTH_USER` y `AUTH_PASSWORD`.

El disco de Streamlit Cloud es efímero: la primera vez que analices un partido se descargan sus datos.

---

## Power BI / SQL Server

`transform/sqlite_to_sqlserver.py` migra todas las tablas de Gold (incluidas `fact_shot`, `fact_event`,
`dim_team_strength` y `meta_info`) a una instancia local de SQL Server. Ver el script para la cadena de conexión.
