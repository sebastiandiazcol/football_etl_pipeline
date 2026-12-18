# Parte A — verificación NBA/NHL (temporada actual)

Parámetros elegidos con la primera mitad de la temporada; todas las cifras son de la segunda mitad.

## Baloncesto · NBA

Corte validación/prueba: 22/11/2026 (mitad de los partidos evaluables, el mismo del informe de comparación).

### Configuración elegida: vida media 10, k 5, variantes ninguna

Log loss prueba 0.6511 (n = 161), Brier 0.2298.

Calibración por tramos (probabilidad del local):

| Tramo | n | Esperado | Observado |
|---|---|---|---|
| 0–30 % | 16 | 22.4 % | 37.5 % |
| 30–40 % | 19 | 36.3 % | 42.1 % |
| 40–50 % | 33 | 44.6 % | 33.3 % |
| 50–60 % | 34 | 54.8 % | 50.0 % |
| 60–70 % | 30 | 64.9 % | 50.0 % |
| 70–80 % | 17 | 73.9 % | 76.5 % |
| 80–100 % | 12 | 82.8 % | 100.0 % |

### Jugadores: k (minutos «de previa») por estadística

Desvío de Poisson medio (menor es mejor). k elegido con validación; prueba solo informa.

| Estadística | k | Validación | Prueba | n validación | n prueba |
|---|---|---|---|---|---|
| pts | 30 | 4.0222 | 3.8320 | 3051 | 4269 |
| pts | 60 | 3.9498 | 3.8169 | 3051 | 4269 |
| pts | 120 | 3.8906 | 3.8005 | 3051 | 4269 |
| pts | 240 | 3.8864 | 3.7941 | 3051 | 4269 |
| pts | 480 | 3.9597 | 3.8241 | 3051 | 4269 |
| pts | 960 | 4.0860 | 3.9150 | 3051 | 4269 |
| reb | 30 | 1.7052 | 1.6414 | 3051 | 4269 |
| reb | 60 | 1.6907 | 1.6350 | 3051 | 4269 |
| reb | 120 | 1.6949 | 1.6310 | 3051 | 4269 |
| reb | 240 | 1.7412 | 1.6405 | 3051 | 4269 |
| reb | 480 | 1.8398 | 1.6862 | 3051 | 4269 |
| reb | 960 | 1.9680 | 1.7865 | 3051 | 4269 |
| ast | 30 | 1.5475 | 1.4381 | 3051 | 4269 |
| ast | 60 | 1.5108 | 1.4279 | 3051 | 4269 |
| ast | 120 | 1.4858 | 1.4185 | 3051 | 4269 |
| ast | 240 | 1.4964 | 1.4180 | 3051 | 4269 |
| ast | 480 | 1.5544 | 1.4440 | 3051 | 4269 |
| ast | 960 | 1.6426 | 1.5105 | 3051 | 4269 |
| fg3m | 30 | 1.3603 | 1.2232 | 3051 | 4269 |
| fg3m | 60 | 1.3294 | 1.2206 | 3051 | 4269 |
| fg3m | 120 | 1.3180 | 1.2246 | 3051 | 4269 |
| fg3m | 240 | 1.3351 | 1.2415 | 3051 | 4269 |
| fg3m | 480 | 1.3809 | 1.2793 | 3051 | 4269 |
| fg3m | 960 | 1.4411 | 1.3391 | 3051 | 4269 |

Elegidos: pts = 240, reb = 60, ast = 120, fg3m = 120

## Hockey · NHL

Corte validación/prueba: 15/11/2026 (mitad de los partidos evaluables, el mismo del informe de comparación).

### Variantes (log loss del ganador; moneda = 0,693)

| Variante | Validación | Prueba | Dif. vs base (IC 95 %) | Empate 60' previsto | Empate 60' real | Fav. ≥70 % | n prueba |
|---|---|---|---|---|---|---|---|
| base k=10 | 0.6691 | 0.6915 | +0.0000 (+0.0000, +0.0000) | 15.7 % | 21.9 % | 26 | 237 |
| empates | 0.6699 | 0.6903 | -0.0012 (-0.0031, +0.0007) | 20.4 % | 21.9 % | 25 | 237 |
| empates + descanso | 0.6661 | 0.6892 | -0.0023 (-0.0067, +0.0020) | 20.5 % | 21.9 % | 28 | 237 |
| empates + portero | 0.6677 | 0.6958 | +0.0042 (-0.0053, +0.0145) | 20.3 % | 21.9 % | 32 | 237 |
| empates + descanso + portero | 0.6641 | 0.6948 | +0.0033 (-0.0072, +0.0143) | 20.4 % | 21.9 % | 36 | 237 |
| más contracción k=20 | 0.6694 | 0.6865 | -0.0050 (-0.0126, +0.0024) | 16.0 % | 21.9 % | 10 | 237 |
| k=20 + empates + descanso | 0.6670 | 0.6848 | -0.0067 (-0.0163, +0.0020) | 20.5 % | 21.9 % | 10 | 237 |
| k=40 | 0.6745 | 0.6848 | -0.0067 (-0.0223, +0.0082) | 16.2 % | 21.9 % | 0 | 237 |

### Configuración elegida: vida media 20, k 20, variantes ['tie', 'b2b']

Log loss prueba 0.6848 (n = 237), Brier 0.2457.

Calibración por tramos (probabilidad del local):

| Tramo | n | Esperado | Observado |
|---|---|---|---|
| 0–30 % | 2 | 28.4 % | 50.0 % |
| 30–40 % | 20 | 36.1 % | 35.0 % |
| 40–50 % | 62 | 46.0 % | 45.2 % |
| 50–60 % | 96 | 55.1 % | 51.0 % |
| 60–70 % | 49 | 63.8 % | 59.2 % |
| 70–80 % | 8 | 72.9 % | 62.5 % |

Empates a 60 min: previstos 20.5 %, reales 21.9 %.

### Jugadores: k (minutos «de previa») por estadística

Desvío de Poisson medio (menor es mejor). k elegido con validación; prueba solo informa.

| Estadística | k | Validación | Prueba | n validación | n prueba |
|---|---|---|---|---|---|
| goals | 30 | 0.7908 | 0.7017 | 7829 | 9831 |
| goals | 60 | 0.7260 | 0.6704 | 7829 | 9831 |
| goals | 120 | 0.6782 | 0.6431 | 7829 | 9831 |
| goals | 240 | 0.6479 | 0.6216 | 7829 | 9831 |
| goals | 480 | 0.6326 | 0.6077 | 7829 | 9831 |
| goals | 960 | 0.6277 | 0.6017 | 7829 | 9831 |
| assists | 30 | 0.9639 | 0.8611 | 7829 | 9831 |
| assists | 60 | 0.9007 | 0.8391 | 7829 | 9831 |
| assists | 120 | 0.8548 | 0.8186 | 7829 | 9831 |
| assists | 240 | 0.8269 | 0.8012 | 7829 | 9831 |
| assists | 480 | 0.8158 | 0.7898 | 7829 | 9831 |
| assists | 960 | 0.8167 | 0.7865 | 7829 | 9831 |
| points | 30 | 1.0879 | 0.9901 | 7829 | 9831 |
| points | 60 | 1.0324 | 0.9752 | 7829 | 9831 |
| points | 120 | 0.9912 | 0.9598 | 7829 | 9831 |
| points | 240 | 0.9668 | 0.9457 | 7829 | 9831 |
| points | 480 | 0.9591 | 0.9372 | 7829 | 9831 |
| points | 960 | 0.9636 | 0.9370 | 7829 | 9831 |
| sog | 30 | 1.3403 | 1.2783 | 7821 | 9817 |
| sog | 60 | 1.3095 | 1.2689 | 7821 | 9817 |
| sog | 120 | 1.2795 | 1.2565 | 7821 | 9817 |
| sog | 240 | 1.2613 | 1.2443 | 7821 | 9817 |
| sog | 480 | 1.2609 | 1.2392 | 7821 | 9817 |
| sog | 960 | 1.2739 | 1.2462 | 7821 | 9817 |

Elegidos: goals = 960, assists = 480, points = 480, sog = 480

«Anotará» (al menos 1 gol), segunda mitad:

| Tramo | n | Esperado | Observado |
|---|---|---|---|
| 0–5 % | 969 | 4.2 % | 4.4 % |
| 5–10 % | 1735 | 7.4 % | 6.9 % |
| 10–15 % | 2106 | 12.6 % | 10.8 % |
| 15–20 % | 2068 | 17.3 % | 16.2 % |
| 20–30 % | 2286 | 24.0 % | 24.6 % |
| 30–40 % | 602 | 33.0 % | 31.2 % |
| 40–100 % | 65 | 44.5 % | 56.9 % |
