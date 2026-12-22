# Sección 1, fútbol: decisiones tomadas durante el trabajo

El plan dejaba puntos abiertos o no coincidía con lo que se encontró en los datos. Aquí está todo lo que se decidió sin preguntar: qué, por
qué y qué pasa si estuvo mal. «Sin costo» quiere decir que no se encontró ninguno con los 555 partidos guardados.

## Descargas y pausas

1. La liquidación mira si 365Scores está en pausa antes de cada partido, y una parada no cuenta como intento fallido. Es un estado de la fuente, no del partido. Sin costo.
2. Si la tarea de liquidación se detiene por un 429, lo escribe y termina bien: la siguiente reintenta. Si está mal: la parada solo se ve en el registro de la tarea.
3. Un tiempo agotado y un fallo de red dan el mismo aviso («sin respuesta a tiempo o error de red»). Si está mal: aviso menos preciso.
4. La fuerza de los rivales se pide de a uno y a **todos**, primero los de liga. Al principio dejé el tope de 40 segundos de antes; la revisión mostró que dejaba fuera a un tercio y que la probabilidad cambiaba al repetir el análisis. Si está mal: el primer análisis con rivales nuevos tarda 1 o 2 minutos.
5. Un 429 de Rushbet o BetPlay detiene las consultas 15 minutos y **no** manda la app a pedir las cuotas por tu navegador: sería esquivar la parada. Sin costo.
6. Un 403 de esas casas sigue como antes, sin pausa de 15 minutos. Si está mal: 403 repetidos.
7. Las pruebas automáticas tienen bloqueada la red. Sin costo.

## Una sola descarga por partido

8. Un partido sin estadísticas se reintenta una vez, y solo si se bajó en las 48 horas siguientes a jugarse. Los 44 incompletos de hoy son amistosos viejos: reintentarlos gastaría unas 176 peticiones para nada. Si está mal: uno que reciba sus estadísticas más tarde se queda sin ellas, marcado como «sin dato».
9. Solo se guardan partidos terminados y con marcador. Un aplazado ya no ocupa el lugar de uno jugado. Sin costo.
10. También la liquidación mira primero lo guardado. Si está mal: un partido que 365Scores corrija después no se actualiza.
11. Un reintento que la API contestó cuenta como intento; un corte de red, no. Si trae menos que lo guardado, se conserva lo guardado. Sin costo.
12. «Forzar re-descarga» pasó a llamarse «Volver a procesar los partidos guardados» y «Actualizar los N partidos», porque ya no vuelve a bajar. Si está mal: son dos textos.

## Cuarenta partidos por equipo

13. La app **no espera** a tener los 40: muestra el análisis con la muestra que pediste y completa el resto en segundo plano. Cada partido son 4 peticiones y unos 10 segundos; esperar serían de 7 a 9 minutos por equipo nuevo. Si está mal: el primer análisis de un equipo ve solo la muestra. Con la vida media de 6 del modelo actual, lo que pasa de 20 partidos pesa menos del 10 %.
14. La exportación programada y el asistente de consola usan su propia muestra de 20: en GitHub se empieza siempre de cero. Sin costo para el archivo.
15. Las tablas se reescriben en una sola operación y de a una. Antes, un fallo a mitad dejaba la tabla vacía. Sin costo.
16. La fuerza del rival ignora partidos sin marcador: un aplazado contaba como empate a −1 goles. Cambia entradas del modelo; va en futbol-v6.

## Sin dato es nulo

17. Se quitó el 0 automático de 50 columnas de equipo y jugador: convertía cada «sin dato» en 0. Si está mal: una columna olvidada saldría vacía en vez de 0.
18. Si se conoce el marcador de un solo equipo, se guarda ese; totales y resultado quedan vacíos, y la muestra salta el partido. Sin costo.
19. Un partido sin fecha no entra en análisis hacia atrás. Si está mal: falta un partido viejo en una prueba histórica.
20. Minutos de un jugador: 0 si fue suplente y no jugó; vacío si fue titular y no viene el dato. Sin costo.
21. Un gol sin minuto no se cuenta en la gráfica de minutos (antes iba al tramo 0–15). Sin costo.
22. «Quién marcó primero» queda vacío si los goles con minuto no explican el marcador, y una roja sin minuto no se pone en el minuto 0. Sin costo.
23. Tres lecturas volvían a convertir los vacíos en 0 (tasas de jugador, observado y liquidación). Con eso, un tiro sin dato hacía perder una apuesta de jugador. Si está mal: un jugador con pocos partidos se apoya más en la media de su posición.

## Controles

24. Dos eventos son el mismo solo si coincide también el minuto de adición: hay un doblete real a los 90+2 y 90+5. Sin costo.
25. La suma de jugadores no se compara en partidos con prórroga: la planilla cubre 120 minutos y el equipo 90. Si está mal: un error real en esos 11 partidos no se marca.
26. Tampoco se compara si falta la planilla de algún jugador. Si está mal: 90 de 1.110 filas quedan sin ese control.
27. En partidos con prórroga, el marcador de los 90 se compara con los goles hasta el 90. En 2 de 11 no coincide y quedan fuera de las muestras.
28. Un partido con prórroga y sin marcador a los 90 se marca «sin marcador», no se usa el final. Hoy no hay ninguno.
29. Una mitad que la API manda toda en ceros no se compara: sacaría un total bueno. Hoy no hay ninguno.
30. Si los goles de los jugadores no cuadran, se vacían solo los suyos: el marcador no se pone en duda. Con tiros y faltas se vacía también el equipo.
31. Goles al descanso: salen de los minutos de los goles; si no explican el marcador, del marcador al descanso de la API. Coinciden en 541 de 541. Si está mal: afecta a los 18 partidos que usan solo el segundo.
32. Los goles deben explicar el marcador de cada equipo, no solo el total. Sin costo.

## Liga antes del partido

33. Se guarda también etapa, grupo, jornada y minutos: en Colombia, Apertura, Clausura y cuadrangulares son etapas de una misma temporada. Si está mal: cuatro columnas de más.
34. 365Scores muestra solo un año atrás. Hay tabla solo si está la primera jornada; la media temporada anterior sí sirve para el promedio de goles. Si está mal: «sin dato» donde se podía dar tabla.
35. Una liga a medio bajar se marca, sigue donde iba y no se usa hasta estar completa. Si está mal: se repiten algunas páginas.
36. Un resultado se da por conocido dos horas después de empezar. Si está mal: un partido de menos en la tabla.
37. Las copas siguen con el promedio de antes: sus primeras rondas enfrentan a aficionados en casa contra profesionales. Si está mal: promedio menos preciso en copas, como hoy.
38. Un partido cuenta como terminado con 90 minutos o más. Si está mal: falta en la tabla uno ganado en los escritorios.
39. Antes del partido el paquete usa la tabla en vivo de 365Scores (desempates y sanciones oficiales). Si ya empezó, la calculada: antes mostraba resultados posteriores. Sin costo.
40. Los promedios de córners, tarjetas, faltas y tiros de la liga están listos, pero nadie los usa todavía: son para las secciones 2 y 4.

## Cuotas

41. Las cuotas viejas reciben su periodo y línea en la tarea de liquidación, no al abrir la app. Si está mal: quedan vacías hasta que corra la tarea.
42. El cierre se guarda para todos los mercados de cada casa, también bwin. Sin costo.

## Base compartida PC–nube

43. Si no responde, la app sigue cuando falta como mucho la mitad de los partidos, cuando la liga ya está completa, o cuando tú pulsas «Actualizar». Solo se detiene si tendría que bajar casi todo otra vez. Si está mal: hasta 10 partidos bajados dos veces.
44. Que no responda se trata igual que un 429: se detiene y lo dice. Sin costo.
45. Entre dos copias de un partido gana la más nueva. Sin costo.
46. Se guarda el JSON comprimido, uno por partido. Sin costo.
47. Solo se comparten ligas completas. Si está mal: una liga cortada en la nube empieza de nuevo (unos 50 s).
48. La exportación programada actualiza la liga igual que la app: si no, un mismo partido tendría dos promedios distintos. Si está mal: unos 50 s más por liga.
49. La app avisa cuando no pudo actualizar los partidos de un equipo, también si tiene guardados. Antes analizaba con menos sin decirlo.

## Forma de trabajo

50. Se trabajó en la misma carpeta, en una rama nueva, con copia previa de las bases. Si está mal: abrir la app local a mitad del trabajo usaba código sin terminar.
51. La copia de seguridad se hizo al principio y no al final. Si está mal: 150 MB más en OneDrive.
52. Unos cambios internos en las pruebas y en la consulta de partidos del día, para poder probarlos sin abrir la app. Sin costo.
53. Unos 35 archivos habían cambiado de tipo de fin de línea; se restauraron. Sin costo.
54. La última tarea se guardó antes de terminar la suite, para adelantar la revisión. Si está mal: un cambio más.

## Arreglos de la revisión final

55. La cuota de cierre va primero: un archivo programado que no acabaría antes del próximo cierre espera, o no se hace. Sin base compartida cada primer archivo tarda unos 9 minutos. Si está mal: con más de 4 partidos a la misma hora, los demás se quedan sin archivo nuevo, pero con su cuota de cierre.
56. Con el partido empezado no se registra nada, ni las cuotas pedidas segundos antes. Si está mal: se pierde una foto de cuotas del último minuto.
57. Probé a pedir los resultados de varios equipos en una sola consulta, para ir más rápido: devuelve 11 partidos entre los tres, y hacen falta 15 de cada uno. Se sigue de a uno.
58. Un partido que falla al construirse se quita de las tablas; no se deja su versión anterior, que podía traer ceros inventados. Si está mal: un partido menos en la muestra.
59. En el perfil de árbitros compartido, «sin dato» reemplaza al número anterior. Si está mal: una máquina con una copia incompleta borra un número hasta que otra lo publique.
60. Si Neon no responde, la tarea de cuotas de cierre falla en vez de decir «0 partidos». Si está mal: GitHub manda un correo por cada corrida fallida (una por hora mientras dure).
61. Dos sesiones que abren la app a la vez tras actualizar reconstruyen las dos. Si está mal: ese minuto se gasta dos veces.
62. Un gol en propia puerta no es un tiro de quien se lo mete. Había 50 (29 de defensores) y salían en la tabla de tiros por jugador como tiro a puerta y gol. No entraban en el modelo. Sin costo.

## Lo que el revisor dejó sin juzgar

63. **Usuario y clave por defecto en un repositorio público**, y la reconstrucción de la base antes de iniciar sesión. Son anteriores y me pediste no tocar el acceso. Si está mal: si la app de la nube no tiene `AUTH_USER` y `AUTH_PASSWORD` en sus secretos, cualquiera que lea el código entra. Se comprueba mirando: en ese caso la pantalla de acceso avisa «Credenciales por defecto activas».
64. La app se presenta a 365Scores como un navegador. Era así antes y ningún bloqueo lo exige. Si está mal: para la fuente no se distingue de una visita normal; cambiarlo es una línea.
65. Las páginas de NBA y NHL siguen con su propia pausa hasta que llegue su fase. Si está mal: a 365Scores le puede llegar una petición de fútbol y otra de NBA a la vez.
66. La prueba de velocidad que fallaba era del portátil, con el procesador frenado. Tras reiniciar pasa. Sin costo.
67. Con el procesador frenado hubo un «base bloqueada» en 248 escrituras. No se repitió. Si está mal: un partido se vuelve a procesar en la siguiente visita.
68. Los promedios móviles se siguen calculando aunque ninguna página los usa. Si está mal: unos segundos por actualización.
69. Abrir otro partido, también desde otra pestaña, reemplaza la descarga de historial en curso. Si está mal: ese historial se completa al volver a abrir el partido.
70. Editar el código con la app abierta puede crear un segundo control de pausa. Solo pasa al desarrollar. Si está mal: dos peticiones seguidas.
71. Cada partido analizado ocupa unos 0,4 MB en el registro de Neon, y unos 0,3 pasados 30 días, cuando la app borra las respuestas completas de las casas. Si está mal: el plan gratis (1 GB por proyecto) se llena hacia los 3.000 partidos.
72. Un jugador sin eventos en el partido queda con 0 tarjetas, no «sin dato». Hoy no hay ningún partido sin eventos con planilla.
73. Las fórmulas del modelo no se tocaron: son las secciones 2 a 4.

## Menores aplazados

Ninguno cambia una probabilidad. Dime si quieres alguno antes de seguir.

- El nombre de un árbitro nuevo no aparece hasta la siguiente descarga si el historial en segundo plano se corta.
- Dos partidos con prórroga y sin marcador claro a los 90 (4870812 y 4899387) nunca se liquidan.
- Un pronóstico cuya estadística no llegó se cierra «sin dato» de una vez, sin esperar el reintento de las 6 horas.
- El aviso «Control de datos» cuenta como estadísticas los tiros repetidos, y no menciona partidos sin marcador o sin fecha.
- Si la actualización de la liga falla por algo distinto de la base de datos, el análisis se corta en vez de seguir con lo guardado.
- Al revisar un partido ya jugado, cada cambio de ajustes vuelve a pedir la fuerza de los rivales (alrededor de un minuto).
- La app dice que la primera descarga de una liga tarda «un par de minutos»; medido, son unos 50 segundos.
