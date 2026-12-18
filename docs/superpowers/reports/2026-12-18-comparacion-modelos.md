# Comparación de modelos — temporada actual

Cada partido se predijo solo con partidos anteriores a su día (sin pretemporada y sin temporada anterior).
Parámetros elegidos en el primer tramo (validación); las cifras son del segundo tramo (prueba), que no influyó en la
elección. Regla aprobada: se queda el mejor; si empatan (intervalo del 95 % de la diferencia cruza el 0), se queda
el método simple. Sin cuotas históricas: la prueba contra la casa (B) empieza con las cuotas guardadas desde hoy.


## Baloncesto · NBA

Partidos de temporada regular de la temporada actual: 398. Con predicción de todos los candidatos: 320. Prueba (desde 22/11/2026): n = 161.

Método simple elegido en validación: vida media 10 partidos, k = 5 (k sin validar fuera de esta muestra).

| Vida media (partidos) | k | Log loss validación | n |
|---|---|---|---|
| 10 | 5 | 0.6131 | 159 |
| 5 | 5 | 0.6133 | 159 |
| 20 | 5 | 0.6139 | 159 |
| 10 | 2 | 0.6175 | 159 |
| 5 | 2 | 0.6180 | 159 |
| 20 | 2 | 0.6184 | 159 |
| 10 | 10 | 0.6191 | 159 |
| 20 | 10 | 0.6196 | 159 |
| 5 | 10 | 0.6201 | 159 |
| 10 | 0 | 0.6317 | 159 |
| 20 | 0 | 0.6323 | 159 |
| 5 | 0 | 0.6340 | 159 |
| 20 | 20 | 0.6353 | 159 |
| 10 | 20 | 0.6353 | 159 |
| 5 | 20 | 0.6373 | 159 |

Modelo construido elegido en validación: vida media 7 días, ridge 5.

### Ganador (con prórroga) · n = 161

| | Brier | Log loss | Favoritos ≥70 %: n · prob. media · acierto (IC 95 %) |
|---|---|---|---|
| Liga + ventaja local | 0.2505 | 0.6942 | 0 |
| Método simple | 0.2298 | 0.6511 | 45 · 77.6% · 77.8% (64%–89%) |
| Modelo construido (2A-1) | 0.2406 | 0.6751 | 15 · 75.5% · 73.3% (47%–93%) |

### Total y margen (incluye prórroga) · error absoluto medio en puntos · n = 161

| | Total | Margen (local − visitante) |
|---|---|---|
| Liga + ventaja local | 14.08 | 11.38 |
| Método simple | 14.32 | 10.72 |
| Modelo construido (2A-1) | 14.01 | 11.05 |

### Decisión (se queda el simple salvo mejora con IC 95 % por debajo de 0)

- **Ganador (log loss):** se queda **Método simple**. Liga + ventaja local − simple: +0.0431 (IC 95 % [-0.0151, +0.0986]); Modelo construido (2A-1) − simple: +0.0240 (IC 95 % [-0.0074, +0.0541]).
- **Total (error absoluto):** se queda **Método simple**. Liga + ventaja local − simple: -0.2408 (IC 95 % [-1.2094, +0.7270]); Modelo construido (2A-1) − simple: -0.3126 (IC 95 % [-0.8122, +0.1870]).
- **Margen (error absoluto):** se queda **Método simple**. Liga + ventaja local − simple: +0.6540 (IC 95 % [-0.2537, +1.5694]); Modelo construido (2A-1) − simple: +0.3273 (IC 95 % [-0.2336, +0.8523]).

## Hockey · NHL

Partidos de temporada regular de la temporada actual: 558. Con predicción de todos los candidatos: 473. Prueba (desde 15/11/2026): n = 237.

Método simple elegido en validación: vida media 20 partidos, k = 10 (k sin validar fuera de esta muestra).

| Vida media (partidos) | k | Log loss validación | n |
|---|---|---|---|
| 20 | 10 | 0.6661 | 236 |
| 10 | 10 | 0.6662 | 236 |
| 20 | 20 | 0.6670 | 236 |
| 10 | 20 | 0.6674 | 236 |
| 5 | 10 | 0.6678 | 236 |
| 5 | 20 | 0.6694 | 236 |
| 10 | 5 | 0.6713 | 236 |
| 20 | 5 | 0.6715 | 236 |
| 20 | 40 | 0.6723 | 236 |
| 5 | 5 | 0.6726 | 236 |
| 10 | 40 | 0.6728 | 236 |
| 5 | 40 | 0.6748 | 236 |

### Ganador (con prórroga y penaltis) · n = 237

| | Brier | Log loss | Favoritos ≥70 %: n · prob. media · acierto (IC 95 %) |
|---|---|---|---|
| Liga + ventaja local | 0.2512 | 0.6955 | 0 |
| Método simple | 0.2474 | 0.6892 | 28 · 73.9% · 60.7% (43%–79%) |

### Total y margen (60 minutos, sin prórroga ni penaltis) · error absoluto medio en goles · n = 237

| | Total | Margen (local − visitante) |
|---|---|---|
| Liga + ventaja local | 1.97 | 2.02 |
| Método simple | 2.00 | 2.04 |

### Decisión (se queda el simple salvo mejora con IC 95 % por debajo de 0)

- **Ganador (log loss):** se queda **Método simple**. Liga + ventaja local − simple: +0.0063 (IC 95 % [-0.0257, +0.0373]).
- **Total (error absoluto):** se queda **Método simple**. Liga + ventaja local − simple: -0.0336 (IC 95 % [-0.1004, +0.0350]).
- **Margen (error absoluto):** se queda **Método simple**. Liga + ventaja local − simple: -0.0144 (IC 95 % [-0.1187, +0.0851]).
