# NBA: escenario «falta un compañero» (28/12/2026)

**Qué responde.** Si hoy no juega una figura (24 minutos esperados o más) que sí jugó el último partido de su equipo, ¿cómo
quedan las líneas de sus compañeros?

**Por qué solo bajas nuevas.** Las dos pruebas anteriores repartían los minutos de toda la lista de bajas y no mejoraban: si la
figura ya venía faltando, los minutos recientes de los compañeros ya lo reflejan y se contaba dos veces.

**Regla fijada antes de mirar.** Elegir con partidos anteriores al 2026-12-11 00:30 UTC; juzgar una vez con los posteriores;
publicar solo si el intervalo del 90 % (remuestreo de partidos enteros) del log loss de los ocho mercados queda bajo 0.

| Diferencia de log loss contra el motor sin el escenario | Selección (46 partidos) | No vistos (56 partidos) |
|---|---|---|
| Sabiendo exactamente quién jugó | -0,0335 [-0,0498, -0,0174] | -0,0130 [-0,0250, -0,0011] |
| Con lo que la app sabe antes del partido (lo publicado) | -0,0322 [-0,0471, -0,0177] | -0,0121 [-0,0227, -0,0017] |

- Error de minutos de los compañeros en los no vistos: 4,95 a 4,52.
- Fórmula: se reparte el 70 % de los minutos de la figura (minutos x margen hasta 42), con peso doble para su misma posición.
- Subir la tasa por minuto (más tiros, más asistencias) se probó en selección y no mejoró: no se usa.
- Zona del 62 al 80 % en los no vistos: dice 69,0 % y pasa 68,0 %.

**Límites.** Son pocos partidos. En los 12 más recientes (23 al 26 de diciembre) la mejora con la lista exacta es casi nula
(-0,0018). Mercado por mercado, casi todos los intervalos tocan el 0. Se midió contra el propio motor, no contra las cuotas de
la casa: no demuestra ventaja. La comprobación «con lo que la app sabe» se hizo después de abrir los no vistos, para ver si la
mejora aguantaba, no para elegir. Los valores típicos del motor (tasas por posición, escenarios de minutos) incluyen partidos
hasta el 21/12 en las dos columnas que se comparan. En el dossier, el cambio del motor se suma al número impreso (que sale de
la simulación conjunta); lo medido es el motor solo.

**Qué hace el dossier.** Tabla «Escenarios: falta un compañero» en la sección 5 con las filas impresas y hasta tres figuras por
equipo; si una figura está en duda o de baja, además las seis líneas que más cambian. Todo en `scenarios.missing_teammate` del
JSON. No crea, sube ni quita selecciones. Se apaga con `missing_teammate = false` en `config/sports/nba.toml`.
