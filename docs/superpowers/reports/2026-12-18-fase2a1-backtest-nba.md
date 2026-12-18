# Backtest Baloncesto · NBA — modelo de equipo (Fase 2A-1)

Partidos de temporada regular usados: 398. Predichos en prueba: 161 (desde 22/11/2026); en todo el periodo: 320.

Cada partido se predijo solo con partidos anteriores a su día. Vida media y ridge elegidos en el primer tramo (validación); las cifras de abajo son del segundo tramo (prueba), que no influyó en la elección.

**Parámetros elegidos:** vida media 14 días, ridge 5.

| Vida media | Ridge | Verosimilitud media (validación) | Partidos |
|---|---|---|---|
| 14 | 5 | -7.782 | 159 |
| 21 | 5 | -7.783 | 159 |
| 30 | 5 | -7.784 | 159 |
| 45 | 5 | -7.786 | 159 |
| 60 | 5 | -7.787 | 159 |
| 7 | 5 | -7.788 | 159 |
| 1000 | 5 | -7.791 | 159 |
| 7 | 1 | -7.793 | 159 |
| 14 | 1 | -7.811 | 159 |
| 21 | 1 | -7.820 | 159 |
| 30 | 1 | -7.826 | 159 |
| 45 | 1 | -7.832 | 159 |
| 60 | 1 | -7.835 | 159 |
| 1000 | 20 | -7.838 | 159 |
| 60 | 20 | -7.844 | 159 |
| 1000 | 1 | -7.844 | 159 |
| 45 | 20 | -7.846 | 159 |
| 30 | 20 | -7.850 | 159 |
| 21 | 20 | -7.855 | 159 |
| 14 | 20 | -7.864 | 159 |
| 7 | 20 | -7.887 | 159 |
| 1000 | 50 | -7.895 | 159 |
| 60 | 50 | -7.901 | 159 |
| 45 | 50 | -7.903 | 159 |
| 30 | 50 | -7.907 | 159 |
| 21 | 50 | -7.912 | 159 |
| 14 | 50 | -7.919 | 159 |
| 7 | 50 | -7.936 | 159 |

## Ganador (incluye prórroga)

| | Brier | Log loss |
|---|---|---|
| Modelo | 0.2330 | 0.6578 |
| Modelo simple (% victorias) | 0.2404 | 0.6864 |
| Media de liga (gana el local) | 0.2505 | 0.6942 |

Modelo − modelo simple (% victorias): Brier -0.0074 (IC 95 % [-0.0304, +0.0144]), log loss -0.0286 (IC 95 % [-0.0910, +0.0284]). Negativo = mejor el modelo.

Modelo − media de liga (gana el local): Brier -0.0175 (IC 95 % [-0.0381, +0.0033]), log loss -0.0365 (IC 95 % [-0.0812, +0.0095]). Negativo = mejor el modelo.

### Calibración (probabilidad del local)

| Tramo | Partidos | Prob. media | Ganó el local |
|---|---|---|---|
| 0–30 % | 8 | 24.6% | 37.5% |
| 30–40 % | 17 | 35.7% | 23.5% |
| 40–50 % | 36 | 45.5% | 47.2% |
| 50–60 % | 42 | 55.0% | 45.2% |
| 60–70 % | 36 | 64.5% | 52.8% |
| 70–80 % | 19 | 74.1% | 94.7% |
| 80–100 % | 3 | 82.8% | 66.7% |

**Favoritos del modelo con 70 % o más:** 30 partidos, probabilidad media 75.3%, ganaron 83.3% (IC 95 % 70.0%–96.7%).

## Total y hándicap (error absoluto medio, puntos)

| | Total | Margen (local − visitante) |
|---|---|---|
| Modelo | 14.24 | 10.80 |
| Modelo simple (% victorias) | 14.05 | 10.54 |
| Media de liga (gana el local) | 14.08 | 11.38 |

Modelo − modelo simple (% victorias): total +0.19 (IC 95 % [-0.25, +0.65]), margen +0.26 (IC 95 % [-0.12, +0.66]).

Modelo − media de liga (gana el local): total +0.16 (IC 95 % [-0.65, +0.97]), margen -0.58 (IC 95 % [-1.31, +0.15]).

Intervalo del 80 % del modelo: contiene el total real en 81% de los partidos y el margen en 85% (lo ideal es 80 %).

Puntos por equipo: error medio 8.97.

## Límites

- No hay cuotas históricas: no se compara con el mercado sin margen ni se calcula retorno ni diferencia frente a la cuota de cierre. No se simulan retornos con cuotas inventadas; las cuotas se empiezan a guardar en la Fase 3.
- Toda probabilidad de este modelo va marcada «EN PRUEBA» (menos de 200 partidos liquidados con cuota).
- Solo temporada actual: sin contracción hacia la temporada previa (no descargada).
- Sin ajuste por bajas ni por minutos sin competencia; sin mitades, cuartos ni props (Fase 2A-2).
- Muestra pequeña: los intervalos son anchos; una diferencia cuyo intervalo cruza el 0 no está demostrada.
