# Sección 9: cuándo una familia de mercados se gana la etiqueta de valor — diseño

Fecha: 2026-12-23. Rama `validacion-conexion`, sobre `main` ffba6a1 (futbol-v8 y la fase 1 del dossier; las mediciones
se hicieron sobre ce890dd, que da las mismas probabilidades). La regla está construida y conectada en esa rama. El usuario decidió hoy que se publica cuando esté construida, revisada por un tercero y con las pruebas en
verde, y que la misma regla gobierna «CON VALOR», las banderas «Valor firme» / «Valor posible» de fútbol y el monto
sugerido de la pestaña «Cuotas y valor». Las mediciones están en
`docs/superpowers/reports/2026-12-23-validacion-medicion.md`.

## 1. Pedido

Sección 9 de la especificación del usuario:

- «Cronológica, sin datos posteriores al inicio de cada partido.»
- «Por familia: partidos, Brier, log loss, calibración, retorno y diferencia contra el cierre, con intervalos por
  bootstrap de partidos completos.»
- «CON VALOR solo en familias que superen al mercado con 200+ selecciones y 30+ partidos. No cambies filtros para
  obtener más apuestas.»
- «Corrige por la cantidad de mercados revisados.»

## 2. Lo que había (publicado hasta ffba6a1)

- La puerta de «CON VALOR» era `core/mixing.py` (`Weight.beats_market`): 200+ selecciones, 30+ partidos y Brier del
  modelo **igual o menor** que el del mercado. Sin prueba ni intervalo: un empate pasaba y una diferencia de 0.0001
  también. Con datos inventados sin ninguna ventaja, cada familia lucía la etiqueta la mitad de los días.
- Fútbol tenía una segunda etiqueta fuera de toda regla de familia: «Valor firme» / «Valor posible», con un monto
  sugerido (un cuarto de Kelly), en `analysis/value.py` y en el dossier.
- Un partido que estuviera en el archivo de la prueba histórica y en el registro de la app contaba dos veces.
- Nada corregía por la cantidad de familias examinadas ni por mirar el veredicto todos los días.
- La cronología sí se cumplía: cada partido de la prueba histórica se calcula con lo anterior a su inicio
  (`tools/market_backtest.py`) y el peso de un partido solo usa evidencia de días anteriores.

## 3. La regla

**Qué se juzga.** La etiqueta de valor dice que «mezcla × cuota − 1» es real, y la mezcla es
`w × modelo + (1 − w) × mercado sin margen`. Así que lo que se pone a prueba es la mezcla, tal como la app la usó cada
día: con el peso `w` que tenía ese día, ajustado solo con partidos de días anteriores (0.15 hasta que la familia llega
a 200 selecciones y 30 partidos; después, el que sale de su evidencia). Por cada partido se suma, entre sus
selecciones, error de la mezcla − error del mercado (Brier). Negativo = la mezcla se equivocó menos.

**Cuándo pasa una familia.** Las cinco condiciones a la vez:

1. 200 o más selecciones ya liquidadas con cuota, de 30 o más partidos distintos. Son los suelos del usuario y no se
   tocan.
2. La mezcla se equivocó menos que el mercado (un empate no pasa).
3. Esa diferencia no se explica por suerte: prueba de un solo lado; el error típico sale de sortear partidos enteros
   10 000 veces (semilla fija) y el p es el de la t de Student con (partidos − 1) grados de libertad.
4. El p, corregido por las familias examinadas en ese deporte (Holm), no supera 0.139 % = 5 % / 12 revisiones / 3
   deportes.
5. El veredicto se fija el día 1 de cada mes (UTC) con lo jugado hasta el día anterior y vale todo el mes.

**Por qué 0.139 %.** El 5 % es el riesgo de todo un año: la probabilidad de que alguna familia sin ventaja, de
cualquiera de los tres deportes, llegue a lucir la etiqueta en alguna de las 12 revisiones. Cada revisión gasta una
doceava parte y cada deporte un tercio de ella; dentro del deporte el reparto entre familias es el de Holm. La suma de
las partes no puede pasar del 5 % (cota de la unión), y la simulación lo confirma (informe §5).

**Varias líneas de un partido cuentan como un resultado.** Las filas se suman por partido antes de juzgar nada
(`core.mixing.daily_sums`) y lo que se sortea son partidos. Tres líneas vecinas del total de un partido (229.5, 230.5,
231.5) ayudan a llegar a las 200 selecciones, pero para la prueba son un solo resultado.

**Las dos etiquetas obedecen.** Sin familia aprobada no hay «CON VALOR» en ningún deporte (`core/selection.py`), y en
fútbol la fila que habría sido «Valor firme» o «Valor posible» pasa a la bandera nueva **«Sin prueba»**, sin monto
(`analysis/value.py`, `_apply_gate`). El monto sugerido queda en cero en toda fila de una familia sin aprobar. La
bandera «Sin prueba» se guarda en el registro igual que antes se guardaba el valor: así se podrá medir más adelante qué
devolvieron esas filas. La calculadora de «comparar con una cuota» de la página de exportar, que sugería un cuarto de
Kelly con el modelo solo y sin saber la familia, ya no sugiere monto (`ui/page_export.py`).

**Evidencia: cada partido una vez.** La evidencia de un deporte = archivo de la prueba histórica
(`config/w_evidence.csv`) + registro de la app de ese deporte. Si un partido está en los dos, vale la fila del
registro, que es lo que la app dijo de verdad antes del partido (`core.mixing.evidence`). El archivo guarda ahora una
fila por familia, día y partido; las filas antiguas sin partido (las de fútbol, que regenera el líder) se siguen
leyendo: se juzgan por días y ahí el registro sustituye al día entero de esa familia.

**La frase del dossier** es una sola función, `core.validation.rule_text` (la leen los dos dossiers por
`core.mixing.rule_text`), para que el texto no se repita ni se contradiga. Lo demás que el archivo le dice al lector usa
las mismas palabras: la columna «Familia: w (muestra)» dice «prueba superada» o «sin prueba», la celda «Cuota mínima» de
una fila de familia sin prueba dice «sin prueba» (ninguna cuota le da etiqueta de valor) y el prompt (`plantilla-8`)
explica que CON VALOR solo sale en familias que han pasado la prueba.

**El mejor de N mercados** (`core.validation.adjusted_value`) no decide nada: en NBA quita de más (revisión
independiente: entre un 30 y un 36 % de más). La función y sus pruebas se conservan y el informe la enseña como
información (informe §12).

## 4. Alternativas y por qué no

| Decisión | Alternativas | Medido | Elegida |
|---|---|---|---|
| Cómo saber si la diferencia es suerte | Percentil del remuestreo; remuestreo «studentizado»; t de Student con el error del remuestreo | Veces que dan por bueno un modelo que no es mejor, a un nivel del 0.5 % y con 30 partidos: 1.10 %, 0.94 % y 0.50 % (informe §14) | t de Student |
| Corrección entre familias | Sin corregir; Holm; Benjamini-Hochberg; contracción de las ventajas hacia cero | Alguna etiqueta falsa con 8 familias sin ventaja: 32.6 %, 4.7 %, 5.0 %, 5.1 %; BH deja pasar hasta 9.4 % cuando hay ventajas reales | Holm |
| Qué se compara con el mercado | El modelo solo; la mezcla que usa la app | El modelo solo casi nunca gana a la cuota aunque le añada algo; la mezcla gana si el modelo añade lo suficiente (mejor peso > la mitad del peso usado). Misma tasa de etiquetas falsas, mucha más potencia (informe §6) | La mezcla (fallo del líder) |
| Cuántas veces se mira el veredicto | Cada vez que llega un partido, al 5 %; el día 1 de cada mes gastando el 5 % entero cada vez; el día 1 de cada mes repartiendo el 5 % entre 12; cada trimestre entre 4 | Alguna etiqueta falsa: 29.6 % mirando a diario (seis familias, medido por la revisión independiente); en un año con 11 familias en el límite, 44.15 % sin repartir, 2.05 % mensual repartido y 2.38 % trimestral (informe §5) | Mensual con el riesgo repartido: igual de segura que la trimestral y la etiqueta llega antes |
| Reparto entre deportes | Un solo Holm con las familias de los tres deportes; un tercio del riesgo por deporte y Holm dentro | La app de un deporte no lee el registro de los otros dos: con un Holm global contaría familias de menos y la cuenta del 5 % dejaría de cuadrar | Por deporte |
| Familias con la etiqueta apagada por configuración (jugadores de NBA y NHL) | No cuentan hasta que se encienden; cuentan siempre | Si no contaran, encender el interruptor cuando la prueba «ya se ve bien» sería elegir después de mirar | Cuentan siempre |
| Suelos con líneas casi repetidas | Dejar 200 selecciones / 30 partidos; pedir más partidos | Familia sin ventaja con 7 líneas vecinas en 30 partidos: 0.137 % de etiquetas falsas en la primera revisión contra el 0.139 % permitido (informe §7) | Los suelos quedan como los escribió el usuario |

Decisiones que se apartan de lo que el líder dio por defecto, con su coste:

- **Reparto por deporte en vez de un Holm entre los tres.** Coste: un deporte con pocas familias examinadas tiene el
  listón algo más bajo que con el Holm global, y uno con muchas, algo más alto; el tercio de un deporte que no puede
  dar etiquetas no se aprovecha. Alternativa si se prefiere el Holm global: pasar a `core.mixing.weights` el registro
  de los otros dos deportes.
- **Las familias apagadas cuentan.** Coste: familias que hoy no pueden llevar etiqueta suben el listón de las demás de
  su deporte (con dos familias más, hasta 8 puntos menos de potencia a los tres meses y hasta 5.5 a los seis:
  informe §6).
- **30 grupos independientes para examinar.** Además de los suelos, la prueba pide 30 partidos (o 30 días, en la
  evidencia antigua guardada por día) porque con menos el error típico es demasiado incierto para un listón tan
  exigente. Con la evidencia por partido coincide con el suelo de 30 partidos del usuario.

## 5. Qué cambió en el código

| Archivo | Cambio |
|---|---|
| `core/validation.py` | `gate` (la regla), `mixture_sums`, `checkpoint`, `look_verdict`, `proven`, `rule_text`; además la tabla por familia de la sección 9 (`family_table`), las correcciones comparadas y `adjusted_value` |
| `core/mixing.py` | Sumas por familia, día y partido (`match_id`); `evidence` (archivo + registro, cada partido una vez, gana el registro); `fitted_w`; `Weight.proven` y `beats_market` = la prueba superada; `rule_text` |
| `core/selection.py` | Motivo «familia sin prueba superada frente al mercado» |
| `analysis/value.py`, `analysis/tracking.py` | Bandera «Sin prueba», sin monto; el lado que se registra no cambia |
| `analysis/dossier.py`, `sports/dossier.py` | La frase de la regla (una llamada), la leyenda de la bandera nueva, la celda de familia y la de cuota mínima |
| `core/template.py` | El prompt dice qué es «sin prueba» y cuándo puede haber CON VALOR (`plantilla-8`) |
| `ui/components.py`, `ui/page_value.py`, `ui/page_ladders.py`, `DATA_DICTIONARY.md` | Textos de la bandera nueva y del monto |
| `ui/page_export.py` | La calculadora de «comparar con una cuota» ya no sugiere monto |
| `config/w_evidence.csv` | NBA y NHL con una fila por partido (mismas sumas por día que lo publicado); fútbol tal como lo publicó el líder con futbol-v8 |
| `tools/validation_report.py` | Tablas de la sección 9, veredicto con la regla conectada, aperturas incoherentes descartadas |
| `tools/validation_season.py` | Riesgo de un año y potencia, con datos inventados y con las filas reales |
| `tools/validation_study.py` | Estudios de una sola mirada (tamaño de la prueba, correcciones) |

Pruebas: `tests/test_validation.py`, `test_validation_gate.py`, `test_validation_season.py`,
`test_validation_report.py`, `test_validation_study.py`, y casos nuevos en `test_value.py`, `test_tracking.py`,
`test_sports_selection.py`, `test_dossier.py`, `test_core_quality.py` y `test_fix_wave_ui.py`.

Coste en la app: pesos y veredicto de un deporte tardan unos 0.2 s por análisis (unos 2 s la primera vez, mientras se
cargan las librerías).

## 6. Límites

- El 5 % es de un año de revisiones (12) y tres deportes. Cada año nuevo vuelve a gastar otro 5 %.
- La prueba sortea partidos, no meses. Si toda la evidencia de una familia es de un mes raro (total de NBA en
  diciembre: el «más de» salió 9.8 puntos porcentuales más de lo que decía la cuota), ese «clima» mueve todas las filas
  a la vez y la prueba no lo ve como una sola observación. Hoy ese efecto es de 0.3 errores típicos; el listón pide
  unos 3.3.
- Regenerar el archivo de evidencia con otro modelo es volver a mirar los mismos partidos, y esas miradas no están en
  la cuenta de 12. No se debe elegir la versión del modelo por su veredicto aquí.
- El peso `w` se sigue ajustando por selecciones (no se tocó: «el peso conserva la estimación de hoy»): tres líneas
  vecinas pesan como tres. Hoy apenas influye porque el freno del ajuste domina.
- La prueba histórica no es una prueba limpia: los ajustes de los modelos se eligieron con esta misma temporada.
- Pasar la prueba no es ganar dinero: compara con bwin sin margen y el usuario apuesta en Rushbet o BetPlay con margen.
- Las aperturas de bwin que guarda 365Scores tienen un defecto conocido (a veces pegadas al lado contrario, sobre todo
  en el total de NHL). Solo afectan a la columna «apertura contra el cierre» del informe, que las descarta (informe §8).

## 7. Vecinos conocidos (no se diseñó para ellos)

- Otra rama va a registrar y liquidar filas de jugadores en NBA y NHL. Llegarán a 200 selecciones en días. Su etiqueta
  está apagada por configuración, pero cuentan entre las examinadas (apartado 4).
- Otra rama dará grupo propio a las filas de primera mitad y primer cuarto de NBA (`core.mixing.group`), que serán
  solo informativas. Cuando lleguen a los suelos serán familias examinadas de más en NBA.
- Las filas de fútbol del archivo de evidencia las regenera el líder (hoy, con futbol-v8). Este código no da por
  finales esas filas.
- `README.md` (lo edita el líder) lista las banderas de fútbol en dos sitios y le falta «Sin prueba».
