# Combinadas del mismo partido leídas de la simulación, con los jugadores dentro (2026-12-28)

**Qué cambia.** La pestaña «Combinadas» multiplicaba las patas que no fueran de goles del mismo período. Ahora las lee juntas de las
20.000 vueltas de `analysis/match_sim.py`, y acepta patas de jugador (remates, tiros a puerta, gol, faltas, tarjeta).
Ninguna probabilidad suelta cambia: ni la de un equipo ni la de un jugador.

**Cómo entran los jugadores.** Cada vuelta ya trae lo del equipo; al jugador le toca una parte (reparto binomial) y la tabla se
ajusta para respetar su probabilidad publicada. El gol sale de sus tiros a puerta y estos de sus remates. Un segundo
compañero se reparte lo que dejó el primero. Solo se sortean los jugadores de la combinada, suponiendo que juegan.

## Mediciones

302 partidos analizados como se veían antes de jugarse; 240 hasta el 2026-12-05 y 62 desde el 2026-12-06.

**1. ¿Lo del jugador crece en proporción a lo de su equipo?** Exponente (0 = nada que ver, 1 = proporcional), rango del 90 %:

| | hasta el 5 dic | desde el 6 dic |
|---|---|---|
| remates | 1,00 [0,94, 1,05] | 0,99 [0,89, 1,06] |
| tiros a puerta | 0,96 [0,91, 1,02] | 1,00 [0,94, 1,12] |
| goles | 1,00 [0,94, 1,11] | 0,98 [0,86, 1,06] |
| faltas | 1,03 [0,94, 1,09] | 1,03 [0,97, 1,09] |
| tarjetas | 0,90 [0,81, 1,02] | 0,94 [0,84, 1,04] |

Es 1 en todo: el reparto proporcional basta y no hay parámetro que ajustar.

**2. ¿Acierta más que multiplicar?** 15.461 combinadas de dos patas (todas de «más de» o «1 o más»). Mejora = milésimas de error logarítmico que se
quitan (más es mejor), rango del 90 % remuestreando partidos completos. Partidos desde el 6 de diciembre:

| patas | multiplicando | vueltas | pasó | mejora |
|---|---|---|---|---|
| todas (5.995) | 31,7 % | 34,3 % | 35,1 % | 5,6 [1,2, 9,5] |
| remates + córners del equipo | 35,6 % | 44,0 % | 46,6 % | 23,8 [2,3, 44,6] |
| remates + tiros a puerta del equipo | 36,1 % | 45,7 % | 47,5 % | 29,7 [2,3, 55,4] |
| tiros a puerta + goles del equipo | 37,6 % | 42,7 % | 46,6 % | 17,4 [2,1, 33,5] |
| jugador + su equipo, lo mismo | 33,3 % | 38,5 % | 41,5 % | 13,2 [1,8, 24,0] |
| mismo jugador, dos cosas | 31,7 % | 34,5 % | 32,5 % | 10,0 [−0,4, 18,5] |
| jugador + córners de su equipo | 32,6 % | 35,1 % | 39,5 % | 5,8 [−1,4, 13,1] |
| jugador + total del partido | 33,7 % | 37,1 % | 36,2 % | 2,2 [−4,1, 10,1] |
| dos compañeros / dos rivales | 31,7 / 32,2 % | 32,4 / 31,9 % | 31,9 / 30,5 % | empate |
| jugador + gana su equipo / goles del partido | 24,0 / 32,2 % | 24,5 / 32,7 % | 24,6 / 34,8 % | empate |

En los 240 anteriores la mejora de «todas» fue 6,0 [3,1, 9,1]. Ojo: los ligues entre conteos de equipo se midieron en parte con esos partidos, por eso
manda la tabla de los posteriores.

## Límites

- Mejora la cuenta de una combinada, no la de una apuesta suelta.
- No se comparó con las cuotas de combinadas del mismo partido de Rushbet: la casa también sabe que las patas van ligadas y paga
  menos que el producto. La cuota justa de la app se compara con la que muestre el boleto.
- Solo se midieron pares. Tres patas usan la misma cuenta.
- La correlación entre las faltas de un jugador y su propia tarjeta no se modela aparte.
