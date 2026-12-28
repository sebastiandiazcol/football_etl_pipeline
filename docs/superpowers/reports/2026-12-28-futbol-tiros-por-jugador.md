# Remates y tiros a puerta por jugador con los minutos como rango (futbol-v11)

## Qué fallaba

La fórmula anterior usaba un solo número de minutos esperados. En un suplente ese número ya descontaba que podía no entrar,
pero si no entra la casa anula la apuesta. En los partidos de elección, de los suplentes que entraron:

| Mercado | Decía | Pasaba |
|---|---|---|
| 1+ remate | 23,5 % | 36,2 % |
| 2+ remates | 4,7 % | 12,8 % |
| 1+ a puerta | 9,6 % | 17,0 % |

En titulares los remates ya estaban bien.

## Qué cambia

- Minutos: todos los casos del papel de hoy (titular, suplente o mezcla), no el promedio. En un suplente, «si entra».
- Una entrada de suplente cuenta 6,2 minutos de más, medidos comparando a cada jugador consigo mismo.
- A puerta = remates × la parte que va a puerta, acercada a la de su posición.

## Cómo se midió

302 partidos recalculados solo con lo anterior a cada uno; 140 tienen jugadores con número. Los 79 más antiguos (antes del
2026-12-06) sirvieron para elegir y los 61 siguientes se miraron una sola vez. Regla escrita antes de mirar: se publica si
mejora con seguridad, o si empata y corrige promesas infladas en 70 % o más. Brier, negativo = mejor; intervalo del 90 %
remuestreando partidos enteros.

| Partidos no vistos | Remates | A puerta |
|---|---|---|
| Con alineación | 0,1358 → 0,1325 (−0,0034 [−0,0056; −0,0012]) | 0,1075 → 0,1066 (−0,0009 [−0,0023; +0,0005]) |
| Solo titulares | −0,0005 [−0,0023; +0,0012] | −0,0009 [−0,0025; +0,0007] |
| Suplentes que entraron | −0,0118 [−0,0184; −0,0053] | −0,0007 [−0,0041; +0,0027] |
| Antes de la alineación | −0,0014 [−0,0045; +0,0016] | +0,0005 [−0,0012; +0,0021] |

Selecciones de 70 % o más con alineación, en los no vistos:

| | Antes | Ahora |
|---|---|---|
| Remates | dice 83,8 %, pasa 80,9 % (467) | dice 82,8 %, pasa 82,7 % (398) |
| A puerta | dice 76,0 %, pasa 59,5 % (37) | dice 72,6 %, pasa 64,3 % (14) |

## Límites

- La mejora está en los suplentes. En titulares, que es donde más se apuesta, es un empate.
- Antes de conocer la alineación también es un empate.
- Tiros a puerta de 60 % o más sigue saliendo por encima de lo que pasa, con pocos casos.
- Contra la casa solo hay 2 partidos con cuota guardada (146 selecciones de Rushbet) y ahí lo nuevo salió algo peor que lo
  anterior: Brier 0,2012 contra 0,1946; la casa, con su margen dentro, 0,2150. También queda un poco más lejos de la casa
  (13,6 puntos contra 12,2). Dos partidos no alcanzan para decir nada; se vuelve a mirar con el registro en vivo.
- En titulares lo nuevo no se queda corto: en los no vistos, 1+ remate dice 56,7 % y pasa 56,4 %; 2+, 29,3 % y 30,1 %.
- La binomial negativa se probó y predice peor que Poisson una vez que los minutos son un rango.
- La medición supone que el papel es el que tuvo cada jugador y mira solo a los que jugaron.
