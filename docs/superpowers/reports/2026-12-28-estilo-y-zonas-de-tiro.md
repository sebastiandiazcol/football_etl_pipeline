# Estilo de equipo (SVD) y zonas de tiro (NMF): medido, no entra

Sección 2 del pedido: «PCA y NMF solo se quedan si mejoran la validación». No la mejoran. La app no cambia.

## Cómo se midió

- Se corrige la media que ya publica la app y se mira si el error baja. Error: desviación de Poisson por fila (en NBA, dividida
  por la dispersión de cada mercado); menos es mejor. Diferencia contra la app, intervalo del 90 % remuestreando partidos.
- Cada partido usa solo datos anteriores a su día. Se elige con los partidos más viejos (selección) y se juzga con los
  posteriores. Excepción: los ejes del SVD y la escala se sacan de toda la selección, así que ahí son algo optimistas.
- Es una criba sobre la media, no sobre las probabilidades finales. Si hubiera pasado, tocaba repetirla con ellas.
- Coordenadas de NBA comprobadas contra la caja: los triples intentados que salen de la posición coinciden en 98,5 % de
  10.968 filas de jugador.

## Zonas de tiro: reparto del jugador por zona, cruzado con lo que concede el rival

| Deporte y mercado | Variante | Selección | Posteriores |
|---|---|---|---|
| NBA, triples | NMF de 4, aciertos concedidos | −0,0046 [−0,0089; −0,0002] | +0,0013 [−0,0032; +0,0057] |
| NBA, triples | zonas sin NMF, aciertos | −0,0040 [−0,0086; +0,0006] | +0,0022 [−0,0025; +0,0070] |
| NBA, puntos | zonas sin NMF, aciertos | −0,0034 [−0,0070; +0,0002] | −0,0010 [−0,0056; +0,0037] |
| NBA, puntos | NMF de 3, intentos | −0,0014 [−0,0041; +0,0015] | −0,0036 [−0,0069; −0,0001] |
| Fútbol, remates | NMF de 3 | −0,0053 [−0,0102; −0,0006] | −0,0019 [−0,0059; +0,0023] |
| Fútbol, a puerta | NMF de 3 | −0,0022 [−0,0048; +0,0006] | −0,0003 [−0,0022; +0,0015] |

NBA: 113 partidos de selección y 78 posteriores. Fútbol: 78 y 61, jugadores con 15 partidos o más. La desviación de partida es
cercana a 1 (0,8 en tiros a puerta), así que incluso la mejor cifra es una mejora de 0,5 %. Ninguna variante mejora en las dos
ventanas con el intervalo fuera del cero. En puntos de NBA los intentos por zona van en la buena dirección en las dos: es lo
único que vale repetir con más partidos.

## Estilo de equipo: SVD de 18 o 19 rasgos (hechos y permitidos), de 1 a 4 componentes

| Deporte y mercado | Mejor variante en la selección | Selección | Posteriores |
|---|---|---|---|
| NBA, ocho mercados de jugador | 1 componente, freno fuerte | +0,0025 [−0,0007; +0,0056] | −0,0025 [−0,0069; +0,0019] |
| Fútbol, remates por equipo | 1 componente | +0,0044 [−0,0240; +0,0340] | +0,0090 [−0,0259; +0,0469] |
| Fútbol, tiros a puerta por equipo | 2 componentes | −0,0219 [−0,0556; +0,0117] | +0,0134 [−0,0345; +0,0595] |
| Fútbol, córners por equipo | 1 componente | +0,0058 [−0,0152; +0,0278] | −0,0272 [−0,0738; +0,0206] |

Fútbol: 145 partidos de liga de selección y 96 posteriores. Con más componentes empeora: en remates, 4 componentes dan +0,069 a
+0,074 en los posteriores, con el intervalo por encima de cero.

## Decisión

No se conecta nada. Lo más probable es que la muestra (unos 30 partidos por equipo) no alcance para separar estilo de ruido.
Repetir zonas de NBA en puntos cuando haya unos 200 partidos posteriores al 22 de diciembre.
