# NBA: escaleras de jugador («N o más») — diseño

Fecha: 2026-12-23. Rama `nba-escaleras`, sobre lo publicado ese día (`480b2b1`). Los números medidos están en
`docs/superpowers/reports/2026-12-23-nba-escaleras-medicion.md`.

Alcance de esta rama: **leer** las escaleras al historial de cuotas y **medir** cuánto cobra la casa en ellas. No se
cablea nada al dossier, no se toca ningún modelo ni ningún filtro y nada se publica: eso lo decide el usuario con los
números delante.

## 1. De qué se trata

Kambi (Rushbet y BetPlay) vende, para cada jugador de un partido de NBA, una «escalera» por estadística: «10+ puntos»,
«4+ rebotes», «2+ triples»… Cada peldaño (un «escalón») es una apuesta de un solo lado («Sí») a que el jugador llega a N o
más, es decir «más de N − 0,5». Son entre 384 y 448 ofertas por partido que la app no leía, y son justo donde viven las
cuotas de 1,30 a 1,60 que busca el usuario: la línea normal de un jugador se cotiza cerca de 1,90 por lado y casi nunca cae
ahí (4 de los 156 «más de» de partido completo de las respuestas guardadas).

## 2. Qué había (inventario, archivo:línea)

**Cómo se leen las cuotas (`sports/odds.py`).**
- `parse_event` (62-85): una fila por resultado de cada oferta cuyo texto (`criterion.englishLabel` sin el sufijo) es
  igual a una clave de `[kambi_markets]` del TOML (`_family`, 54-59; no distingue mayúsculas). Lado: `SIDES` (27-28).
  Línea: `line / 1000`. Jugador: `participant`, solo en familias que empiezan por `player`. Período: `scope_of` (35-51)
  lo saca del sufijo («Including Overtime», «Quarter 1»…); sufijo desconocido = oferta descartada.
- `devig` (88-100): quita el margen en proporción y **solo** si la oferta trae todos sus lados (`COMPLETE`, 29). Una
  oferta de un lado queda con `fair` y `overround` vacíos. No hay ninguna marca de «un solo lado»: la marca es ese vacío.
- `combine` (103-115): junta las casas por (familia, período, lado, línea, jugador): probabilidad sin margen media, mejor
  cuota. `main_lines` (118-134): marca la línea más pareja de cada mercado con línea.
- `get_sport_odds` (175-…): arma `SportOdds(markets, by_house)`.

**Ofertas de un solo lado que ya existían.**
- NHL: `"To score" = "player_goal"` y `"Player to score at least 1 points" = "player_points_1plus"`
  (`config/sports/nhl.toml` 55-56), lado `yes`, línea entera N. `sports/dossier.py::_threshold` (404-408) la lee como
  «más de N − 0,5». NBA: Rushbet vende las líneas normales de puntos + rebotes, puntos + asistencias y rebotes +
  asistencias solo con «más de» (BetPlay da los dos lados).
- En NBA y NHL **no se supone ningún margen**: una fila de jugador sin `fair` no llega a ser selección
  (`sports/dossier.py` 515). Hoy esas ofertas se guardan y salen en «Líneas de jugador de hoy» sin comparación con el
  mercado («anotará» de NHL está además oculta: `hidden_props`, `config/sports/nhl.toml` 86).
- Fútbol es el único sitio con margen supuesto: `analysis/value.py` 59-60 (`DEFAULT_MARGIN_PLAYER = 0.10`), 319-330
  (`estimated_margin`) y 415-421 (probabilidad ≈ implícita / (1 + margen), marca `fair_estimated`). Con 10 % el costo es
  1 − 1/1,10 = 9,09 %: por encima del filtro del 8 % siempre. Además la marca cierra el paso por sí sola:
  `core/selection.py` 102-103, «margen de la casa supuesto (un solo lado)».

**Cómo se guarda una consulta (`sports/odds_store.py`).** `save_snapshot` (47-67) añade todas las filas de
`odds.by_house` a `odds_snapshot`, con la hora. `tools/capture_odds.py::capture_sport` (92-111) es quien llama cerca del
inicio. La respuesta completa de la casa se guarda aparte 30 días (`analysis/odds_raw.py`).

**De línea guardada a selección.** `sports/dossier.py::player_props` (307-375) toma `odds.markets`; si un jugador tiene
varias líneas de un mercado se queda con **una**: las marcadas como principales o, si no hay, la más cercana a su
proyección (336-343). `selections` (495-527) arma la fila «Jugador (Equipo) · mercado más de X» (520) y la pasa a
`core/selection.py::classify` (44-…): costo = 1 − mercado × cuota (59); CANDIDATA exige costo ≤ 8 %, diferencia con el
mercado ≤ 20 puntos, cuota en 1,30-1,60 o 1,65-2,35, titular y 28 minutos. `limit_candidates` (150-…): una fila por
mercado, por opinión y por jugador; dos por tipo; tres por tramo de cuota. El registro de predicciones de NBA guarda solo
mercados de equipo (`sports/service.py` 354): hoy ninguna fila de jugador se liquida.

**Lo que funciona y no se rehace:** el reconocimiento por texto y período, quitar el margen de dos lados, juntar casas,
guardar la consulta, los filtros y los límites. Nada de eso cambia.

## 3. Lector (hecho)

Módulo nuevo `sports/ladders.py`; en `sports/odds.py` solo cambia `get_sport_odds`.

- **Qué es un escalón** (`rung_of`): una oferta con un solo resultado, de tipo «Sí», línea entera N ≥ 1 y ese N escrito en
  el texto. No depende del deporte.
- **Cuáles se guardan** lo dice la tabla nueva `[kambi_ladders]` del TOML: texto con `{n}` en el lugar del número →
  familia de la línea normal. NBA trae las ocho estadísticas con modelo; NHL no tiene tabla (nadie ha visto sus escaleras
  todavía) y el día que aparezcan basta añadirla.
- **Cómo se guarda:** lado `over`, línea N − 0,5, familia `<familia>_ladder`, sin `fair` ni `overround`, igual que
  cualquier otra oferta de un lado. Va en `by_house` (así `save_snapshot` la guarda sin tocar el almacén) y en el campo
  nuevo `SportOdds.ladders`; **nunca** en `markets`, que es lo que lee el dossier.
- **Por qué familia propia:** tres sitios tratan (familia, período, lado, línea, jugador) como un solo precio: `combine`,
  el cierre (`core/settle.py` 118-126 y 203-204) y `MARKET_KEY` de la rama `deportes-seccion1-datos`. Un escalón que cae
  en la línea normal («9+ rebotes» y «más de 8,5») es la misma apuesta en dos ofertas; con la misma familia una pisaría a
  la otra. `base_family()` devuelve la familia normal.
- **Lo que no tiene modelo** (robos, tapones, robos + tapones) se cuenta, se nombra en la línea del registro de la
  captura y no se guarda.
- **Clave para unir con el motor de jugadores** (`tools/nba_player_check.py`, rama `nba-jugadores`): `stat` (pts, reb,
  ast, fg3m, pra, pr, pa, ra), `family` (la normal), `line` = N − 0,5, `kind` = "ladder", `rung` = N. Las tablas de esta
  rama llevan esas mismas columnas (`sports.ladders.stat_key` saca `stat` de `[dossier] prop_stats`).
- **De paso:** `get_sport_odds` se rompía si una casa respondía con ofertas pero ninguna reconocible (todo suspendido);
  ya no.

**Ronda 2 (tras la revisión independiente).**
- **Un escalón nunca deja al partido sin cuotas.** `get_sport_odds` calcula primero las filas de dos lados y `markets`,
  sin los escalones, igual que el lector publicado; `ladders.attach` añade los escalones al final de `by_house` y los
  deja fuera (contados como «fallo al leer») si añadirlos cambiara un valor o el tipo de una columna de las filas de dos
  lados. `ladders.read_safe` deja a la casa sin escalones, y lo dice, si el lector se rompe; dentro de `read`, la
  oferta que rompe se cuenta y las demás se leen.
- **Motivos para no guardar**, uno por oferta: sin modelo, no leído, alcance desconocido, cerrada o sin cuota, cuota
  ilegible, fallo al leer e iguales en las dos casas. Vistas = guardadas + la suma de los motivos; «vista» es toda
  oferta con un único resultado «Sí» que no sea ya un mercado normal, y la que lleva el texto de una escalera de la
  tabla con otra forma.
- **Iguales en las dos casas, una vez:** solo entre escalones, la fila que una casa anterior (orden de `[odds] houses`)
  ya trae al mismo precio, para el mismo jugador, estadística, N y alcance, no se guarda. Con precio distinto, las dos.
- **Suspendido y sin precio:** lo mismo que `parse_event`: no mira `suspended` de la oferta, salta el resultado que no
  está «OPEN» o no trae cuota, guarda la cuota 1,00.
- **Pantalla:** `ladders.saved_text` en las dos leyendas de `ui/page_sport.py` («Consultar cuotas» y «Exportar
  dossier»). `sports/service.py` no cambió.

Prueba con las tres respuestas guardadas: en el informe, sección 1.

## 4. Margen medido (hecho): método

Módulo `sports/ladder_margin.py` y herramienta `tools/ladder_check.py`.

**El problema.** Un escalón tiene un solo precio. Para saber cuánto margen lleva hay que saber qué probabilidad le da la
casa. La línea normal del mismo jugador tiene dos lados: de sus dos precios sale cuánto margen lleva y qué probabilidad
le da la casa al «más de». Esa línea es el **ancla** de la escalera.

**El margen, con dos números.** Precio de la casa como probabilidad (1 / cuota) = probabilidad + margen:
`q = p + c · [(1 − t) · p + t / 2]`.
- **Nivel `c`**: lo que suman de más los dos lados de una línea (7,3 % en las líneas de jugador).
- **Reparto `t`**: con 0, el margen va en proporción a la probabilidad y el costo es el mismo en todas las cuotas (lo
  que hace hoy la app al quitar el margen de dos lados). Con 1, es el mismo corte en cada precio y el costo sube con la
  cuota. Con cualquier reparto los dos lados de una línea suman 1 + c: **las líneas de dos lados dan el nivel pero no el
  reparto**. El reparto solo se puede sacar de las escaleras.
- Se descartaron dos formas habituales (potencia y razón de momios): predicen que el margen de una línea de dos lados
  baja cuando está descompensada, y sube un poco (7,28 % → 7,48 %); además ajustan peor las escaleras (error 1,45 y 1,69
  pasos contra 0,49).

**La distribución, por estadística.**
- Rebotes, asistencias y triples: **binomial negativa** con la media fijada por el ancla y la dispersión libre en cada
  escalera. Son cosas que llegan de a una, así que la forma está fijada de antemano. Se reconocen sin nombrar el deporte:
  su escalera trae todos los números seguidos (3+, 4+, 5+…). Normal, gamma y raíz-normal ajustan peor (error 1,0 a 2,0
  pasos o más).
- Puntos y sumas: binomial negativa sobre X / escala (los puntos llegan de a 1, 2 y 3). La escala la elige el error del
  ajuste (puntos 2,5; sumas 2,0; rebotes + asistencias 1,0). Con la escala cambia el reparto que sale, así que **el
  reparto se mide solo en rebotes, asistencias y triples** y se aplica a todas; en puntos y sumas el ajuste solo describe.

**El error del ajuste** se mide en pasos de la rejilla de precios de la casa (0,01 hasta 2,00; 0,025 hasta 2,50; 0,05
hasta 4; 0,10 hasta 6; 0,25 hasta 7; 0,5 hasta 12). Un ajuste perfecto deja 0,29 pasos: lo que mueve el redondeo.

**Intervalos:** remuestreo de jugadores enteros (cada uno con todas sus escaleras), 2000 o más.

**Tres lecturas del costo de cada escalón** (costo = 1 − probabilidad de mercado × cuota, como en la app):
- *parejo*: reparto 0 con el nivel de la línea normal de ese jugador;
- *corte fijo*: reparto 1 con ese mismo nivel;
- *medido*: nivel y reparto ajustados, una sola fórmula del precio:
  `mercado = (1 / cuota − c · t / 2) / (1 + c · (1 − t))`.

**Sin suponer nada:** el escalón que cae justo en la línea normal es la misma apuesta con dos precios. Compararlos no
necesita distribución.

**Segunda medida, que no ajusta el margen:** la anchura de la distribución se toma de los partidos reales (cada partido
de un jugador habitual contra la media de sus partidos anteriores, toda la muestra junta, nunca por jugador) y la media
la fija el ancla. Si las dos medidas coinciden, el resultado no depende de haber dejado libre la dispersión.

**La herramienta** añade consultas a una tabla acumulada (una fila por escalón y consulta, sin repetir), mide con la
última consulta de cada partido y vuelve a escribir las columnas medidas. Entradas: respuestas de Kambi guardadas
(`--raw casa=archivo`) o el historial local (`--store odds.db`). No llama a ninguna API.

## 5. Decisiones tomadas (y qué cuesta si están mal)

1. Familia propia `<familia>_ladder` al guardar — tres sitios tratan (familia, período, lado, línea, jugador) como un
   precio — si está mal: una función (`base_family`) al cablear.
2. Los escalones no entran en `markets` ni en `datos_completos.json` — nada cableado, el archivo del usuario no cambia
   sin su sí — si está mal: una línea que quitar.
3. El escalón se reconoce por su forma, no por el deporte — NHL puede vender escaleras — si está mal: una oferta de un
   resultado con un número igual a su línea se nombraría como «escalera sin modelo» (nunca se guardaría).
4. Doble-doble y triple-doble no son escaleras (no llevan N en el texto) — son especiales de un resultado como muchos
   otros — si está mal: no salen nombrados en el registro de la captura.
5. Rushbet y BetPlay cuentan como una sola medida — 326 de 326 escalones con el mismo precio — si está mal: nada, la
   tabla guarda la casa.
6. Binomial negativa; el reparto se mide solo donde se cuenta de a uno — única familia que ajusta a medio paso y única
   forma fijada de antemano — si está mal: el reparto de puntos y sumas es otro; su nivel sigue fijado por su línea normal.
7. Lectura «medida» con una sola fórmula (nivel 7,45 %, reparto 1,3) — coherente con el ajuste y vale para escalones sin
   ancla — si está mal: el costo se mueve 0,1 puntos.
8. Solo la última consulta de cada partido entra en el ajuste — varias consultas del mismo partido no son
   observaciones nuevas — si está mal: nada, la tabla las guarda todas.
9. La segunda medida usa la anchura «contra partidos anteriores» — respeta el orden del tiempo y es la más ancha — si
   está mal: con la más estrecha los escalones cortos cuestan 0,4 puntos menos y los largos 1-2 más.
10. Misma clave de estadística y escalón que el motor de jugadores, derivada de `prop_stats` — sin tabla de traducción —
    si está mal: una línea de configuración para la familia que no siga la regla.

## 6. Receta de cableado (NO hecho; requiere el sí del usuario)

Hoy un escalón no puede llegar al dossier por dos razones: la fila de un lado no tiene probabilidad de mercado (y sin
ella no hay selección) y, si se le pusiera una supuesta, la marca «margen supuesto» la cierra. Cablear es decidir qué
probabilidad de mercado lleva y cómo se llama.

1. **Configuración** (`config/sports/nba.toml`, tabla nueva `[ladders]`): `margin_level = 0.0745`, `margin_split = 1.3`,
   `measured_on = "2026-12-23"`, `show = false`. Los dos números salen de `tools/ladder_check.py`; con más consultas se
   vuelven a medir.
2. **`sports/dossier.py::player_props`** (307): sacar a una función el cálculo de una fila (jugador, familia, línea →
   probabilidad, intervalo, aciertos; hoy líneas 344-374) y llamarla también por cada fila de `odds.ladders` del jugador,
   con `base_family(family)`, la línea N − 0,5, `fair = sports.ladder_margin.fair(1 / cuota, nivel, reparto)` y dos claves
   nuevas: `rung = N` y `kind = "ladder"`. Cuando entre el motor de `nba-jugadores`, la probabilidad sale de
   `StatProjection.at_least(N)` en vez de la fórmula de hoy. **El escalón que cae en la línea normal del jugador no se
   añade**: es la misma apuesta, con el mismo precio en 70 de 76 casos, y la fila de dos lados ya está (en los dos
   partidos guardados son 25 y 27 de los escalones con modelo).
3. **`sports/dossier.py::selections`** (520): mantener el texto «… más de 9.5» en la etiqueta. `core/selection.py` saca
   «la opinión» cortando la etiqueta en « más de » (`_opinion`, 123-130) y el jugador cortando en « · » (`_player`,
   142-147): con ese texto, escalón y línea normal del mismo jugador y mercado compiten como la misma opinión, sin tocar
   `core/selection.py`. El «N o más» va en una columna aparte («9 o más»).
4. **La marca.** Decisión del usuario (informe, sección 6): si el escalón lleva `fair_estimated = True`, ninguno pasa
   nunca. Si el margen medido cuenta como probabilidad de mercado, pasan los de cuota corta. Texto propuesto para la
   fila, que informa y no bloquea: «mercado con margen medido en escaleras (un solo lado)».
5. **Resumen** (`_markdown`, «### Líneas de jugador de hoy», 972-984): una frase nueva, «Escalones «N o más»: la casa
   solo vende el «Sí». Su probabilidad de mercado sale del margen medido en sus escaleras (más barato en cuotas cortas,
   más caro en las largas), no de dos lados.»
6. **JSON** (595): quitar `without_ladders` de `odds_by_house` solo si se quiere que la IA reciba los ~650 precios.
7. **Corrección por número de mercados** (rama `validacion`, `core/validation.py::adjusted_value`): `n_markets` = filas
   que `selections` clasifica en el partido, sin contar dos veces el escalón que cae en la línea normal. Con escalones
   pasa de 60 a 269 y de 48 a 309 en los dos partidos guardados (386 y 420 si un modelo diera probabilidad a todos los
   escalones guardados).
8. **Liquidar.** El registro de predicciones de NBA no guarda filas de jugador (`sports/service.py` 354,
   `sports/prediction_log.py`): mostrar escalones sin poder liquidarlos repite el problema de hoy. Antes de mostrar nada
   conviene liquidar lo guardado: `odds_snapshot` (familia `_ladder`, línea, jugador, cuota) contra `player_game` de Gold.

**Choques con otras ramas** (comparadas con `480b2b1`):
- `deportes-seccion1-datos`: toca `config/sports/nba.toml` (añade `[data]` y `[quality]` arriba; `[kambi_ladders]` va
  tras `[kambi_markets]`: se juntan solas) y `sports/odds_store.py` (`MARKET_KEY`, `last_before_start`), que esta rama no
  toca. Su «última previa» separa bien escalón y línea normal gracias a la familia propia.
- `nba-jugadores`: no comparte ningún archivo. Su motor dará precio a los escalones con `at_least(N)`; la clave es la
  misma (punto 3 de la sección 3). Sus escalones de `[ladder]` en `config/sports/nba_players.toml` son una lista fija para
  medir; los de la casa cambian con el partido.
- `validacion`, `cuotas` y lo que entró hoy a `main` (`sports/reference_odds.py`, `sports/simple_model.py`,
  `sports/service.py`, `config/w_evidence.csv`): ningún archivo en común.

**Tamaño de las capturas.** De 820 a 1 146 filas con dos casas (Atlanta - Detroit; serían 1 472 sin guardar una sola vez
los escalones de igual precio) y de 415 a 787 con una (Washington - Cleveland). La tabla de capturas solo crece (no se
poda) y no tiene índice por `game_id`: queda anotado, no se tocó. El cierre (`core/settle.py::closing_us`, 207-…) guarda un precio por casa y
mercado de lo que haya en el historial: unas 330 a 370 filas más por partido con predicciones. El caption de la app («N
cuotas guardadas», `ui/page_sport.py`) dice ahora cuántas de ellas son escalones. Si la cuota de la base externa aprieta, la opción
barata es guardar solo los escalones entre 1,20 y 2,50 (la mitad: 345 de 698). A cambio el margen se mide peor: con solo
las cuotas de 1,25 a 3,50 el reparto queda entre +0,8 y +1,4 en vez de entre +1,2 y +1,4.

## 7. Qué queda fuera

- Escaleras de NHL (no vistas aún; la tabla del TOML las admite).
- Escaleras sin modelo en la app (robos, tapones): contadas y nombradas, no guardadas.
- Liquidar escalones y medir lo que pagan de verdad: hace falta historial (ver el informe, «Qué no está probado»).
- Cualquier cambio de filtros, de modelo o del dossier.
