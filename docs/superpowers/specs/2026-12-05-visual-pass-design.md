# Diseño: pase visual de la app

Fecha: 2026-12-05. Aprobado por el dueño ("arranca con el pase visual") sobre la propuesta de 6 puntos.
Alcance: solo presentación (`ui/`, `app.py`, `.streamlit/config.toml`). Ningún cambio en `analysis/` ni en datos.

## Intención
La app ya muestra lo correcto; se ve genérica: tema por defecto de Streamlit, cabecera plana, tiles iguales,
textos de ayuda largos, gráficos con márgenes y leyendas dispares. Objetivo: que se lea limpia, con jerarquía
clara a distancia, coherente en claro y oscuro, y que el ojo caiga primero en la señal más firme.

## Objetivos
1. Tema propio en `.streamlit/config.toml` (claro y oscuro), fuente Inter, radios y bordes consistentes.
2. Cabecera de partido tipo marcador: equipos con color, competición, fecha y hora, árbitro, resumen de bajas.
3. Resumen con jerarquía: un tile héroe (señal más firme) grande, cuatro secundarios compactos, ranking de
   señales con barras de intervalo.
4. Jerarquía tipográfica única en todas las pestañas (4 tamaños), textos de ayuda a tooltips, menos títulos.
5. Gráficos unificados: márgenes, leyenda, títulos cortos, ejes en español, marcas finas, símbolos además de
   color en el mapa de tiros, altura adaptada; paleta validada (CVD) para claro y oscuro.
6. Enlace directo `?home=&away=&game=&n=` que abre un análisis (sirve para compartir y para capturas automáticas).
7. Revisión en pantalla real con capturas (Playwright) claro y oscuro, antes y después; reglas de acabado
   del skill `craft` (sin degradados, sin brillos, neutros afinados, espaciado en escala de 4 px, elevación
   solo con bordes finos, estados diseñados).

## No-objetivos
- No cambiar modelos, pesos, mercados ni dossier (salvo tokens de color en gráficos).
- No rediseño para móvil (se evita el desborde horizontal, nada más).
- No fuentes autoalojadas (Inter por Google Fonts; si no carga, cae a sans-serif del sistema).

## Tokens (validados con `dataviz/scripts/validate_palette.js`)
| Uso | Claro | Oscuro |
|---|---|---|
| Fondo / fondo secundario | `#FAFAF9` / `#F4F4F5` | `#0F1115` / `#171A21` |
| Tinta / tinta secundaria | `#1C1917` / `#57534E` | `#E7E5E4` / `#A8A29E` |
| Borde | `#E7E5E4` | `#2A2E37` |
| Primario (local) | `#2563EB` | `#3B82F6` |
| Visitante | `#EA580C` | `#EA580C` |
| En contra / neutro | `#A1A1AA` | `#71717A` |
| Atípico | `#DC2626` | `#F87171` |
| Nivel Alta / Media / Baja | `#15803D` / `#B45309` / `#71717A` | `#4ADE80` / `#FBBF24` / `#A1A1AA` |
| Tiros: Gol / Atajado / Fallado / Poste / Bloqueado | `#047857` / `#2563EB` / `#EA580C` / `#7C3AED` / `#A1A1AA` | `#059669` / `#3B82F6` / `#EA580C` / `#8B5CF6` / `#71717A` |

Símbolos del mapa de tiros (segunda codificación): Gol estrella, Atajado círculo, Fallado equis, Poste
diamante, Bloqueado cuadrado. Los colores de nivel son de estado: siempre con su etiqueta de texto.

## Decisiones
- Modo claro/oscuro se detecta con `st.context.theme.type`; los gráficos y el CSS de tiles leen los tokens
  de ese modo. Si falla la detección, se asume claro.
- Tipografía: 4 tamaños (2.0 rem héroe, 1.25 rem título de sección, 1 rem cuerpo, 0.8 rem etiqueta), peso y
  color antes que tamaño; números en columnas con `tabular-nums`; el héroe con cifras proporcionales.
- CSS solo sobre contenedores con `key` (`.st-key-...`), nunca sobre clases internas de Streamlit.
- Capturas de referencia en `docs/screenshots/` (claro y oscuro de Resumen y Rendimiento) para el README.

## Qué queda al constructor
Textos exactos, orden de columnas, alturas finales tras ver las capturas.
