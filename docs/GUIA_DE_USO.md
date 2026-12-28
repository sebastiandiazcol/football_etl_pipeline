# Guía de uso

Para quien usa la app, sin tecnicismos. Lo técnico está en el [README](../README.md).

## Qué hace

Eliges **un** partido de fútbol, NBA o NHL. La app junta los últimos partidos de los dos equipos, calcula probabilidades,
las compara con las cuotas de Rushbet y BetPlay y arma un archivo listo para pegar en una IA.

No apuesta por ti y no promete ganancias. Hoy ningún mercado ha demostrado ganarle a la casa.

## Pasos

### Fútbol

1. Entra con tu usuario y clave, y pulsa **Fútbol**.
2. Elige la fecha y el partido.
3. Deja 20 partidos por equipo y pulsa **Confirmar y analizar**.
4. Espera. Si los equipos ya se analizaron tarda de segundos a un par de minutos; si son nuevos, varios minutos.
5. Abre la pestaña **Exportar** y pulsa **Descargar archivo para la IA (.md)**. Baja también **datos_completos.json**.
6. Pega o sube los dos en tu IA. Las instrucciones para la IA ya vienen al principio del archivo.

### NBA y NHL

1. Pulsa **Baloncesto** o **Hockey** y elige el partido.
2. Pulsa **Exportar dossier**. La app baja sola los partidos que falten y consulta las cuotas (1 a 3 minutos).
3. Descarga **Resumen (Markdown)** y **datos_completos.json**, o **Ambos (ZIP)**.
4. Súbelos a tu IA.

No hace falta pulsar «Consultar cuotas» antes: exportar ya las consulta.

## Cuándo exportar

| Deporte | Mejor momento | Por qué |
|---|---|---|
| Fútbol | Cuando salga la alineación oficial, cerca de una hora antes | Antes, los titulares son estimados |
| NBA | Cerca del inicio, con las bajas ya anunciadas | Una baja de última hora cambia las líneas de sus compañeros |
| NHL | El mismo día, con los dos porteros confirmados | Sin portero confirmado el archivo sale **sin selecciones** |

Vuelve a exportar si pasa mucho tiempo: las cuotas envejecen. Con el partido empezado la app no exporta.

## Cómo leer el archivo

| Palabra | Qué significa |
|---|---|
| **CON VALOR** | Posible ventaja sobre la casa. Solo puede salir en mercados que hayan demostrado, con resultados, que aciertan más que ella. **Hoy sale vacía, y es lo correcto** |
| **CANDIDATA** | Solo diversión: lo que menos pierde en las cuotas 1.30–1.60 y 1.65–2.35. A la larga pierde lo que dice «Resultado medio por 100» |
| **Cuota mínima** | Si la casa paga menos que esto, no la tomes |
| **Modelo** | Lo que calcula la app con los últimos partidos |
| **Mercado** | Lo que piensa la casa, quitándole su ganancia |
| **Mezcla** | Las dos juntas. Es la probabilidad que manda |
| **Intervalo 90 %** | Entre qué valores puede estar la probabilidad. Ancho = poca seguridad |
| **Muestra** | Cuántos partidos hay detrás del número |
| **Fallan un solo filtro** | Lo que casi pasa y por qué no. No es para apostar |
| **Qué confirmar** | Lo que debes revisar antes: cuota de ahora, titulares, dudas |
| **Calidad** | ALTA, MEDIA o BAJA. Con BAJA no hay selecciones |
| **Sin dato** | No se sabe. No es cero |

Que algo sea probable no lo hace rentable: una probabilidad del 70 % a cuota 1.35 pierde plata a la larga
(0,70 × 1,35 = 0,945).

## Combinadas del mismo partido (fútbol)

En la pestaña **Combinadas**, «Arma la tuya» deja juntar mercados de equipo y de jugadores. La app no multiplica las
probabilidades: juega el partido 20.000 veces y cuenta en cuántas se cumple todo a la vez.

Compara la **cuota justa** que da la app con la que muestre el boleto de Rushbet. Si el boleto paga menos, no hay valor. Esa
comparación la haces tú: la app no lee las cuotas de las combinadas del mismo partido.

## Problemas comunes

| Qué ves | Qué hacer |
|---|---|
| La app dice que está dormida | Pulsa el botón para despertarla y espera un minuto |
| No salen cuotas | Deja la página abierta unos segundos: las trae tu navegador. Si no, pulsa **Actualizar cuotas** (fútbol) o vuelve a exportar (NBA y NHL). Un bloqueador de anuncios o una VPN pueden impedirlo |
| «Partido no encontrado» en fútbol | En **Cuotas y valor** elige a mano el partido de la casa |
| «DATOS DESACTUALIZADOS» en NBA o NHL | Pulsa **Actualizar datos** y vuelve a exportar |
| NHL «sin selecciones» | Falta confirmar un portero. Vuelve más tarde |
| Un jugador sin probabilidad | Tiene menos de 15 partidos o acaba de volver de una ausencia larga |
| Dice que 365Scores bloqueó o pidió parar | Espera 15 minutos. No insistas |
| «Hay una versión recalculada» | La hizo el trabajo automático, que puede no alcanzar a leer Rushbet ni BetPlay. Si le faltan cuotas, exporta tú de nuevo |

## Lo que pasa solo

- Cada día se bajan los partidos terminados de NBA y NHL.
- Dos veces al día se revisa qué predicciones acertaron.
- El día 1 de cada mes se revisa si algún mercado ya le gana a la casa. Si lo logra, CON VALOR empieza a mostrarlo.

Cada partido que analizas antes de que empiece suma datos para esa revisión.

## Juego responsable

Son estimaciones, no garantías. Apuesta solo lo que puedas perder, no persigas pérdidas y para si deja de ser un juego.
