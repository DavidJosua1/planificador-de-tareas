"""Verdi, la cara del planificador: su dibujo, lo que dice y la cabecera donde sale.

Es el cubo verde del juego (`docs/juego.html`), con sus mismas medidas y colores.
No decide nada: solo resume lo que el solver ya calculó, con frases fijas.

Complejidad temporal: O(1); el dibujo tiene un número fijo de piezas.
"""

import base64
import html
import math

SALUDA = "saluda"
PENSANDO = "pensando"
CONTENTO = "contento"
PREOCUPADO = "preocupado"
SUSTO = "susto"
ANIMOS = (SALUDA, PENSANDO, CONTENTO, PREOCUPADO, SUSTO)

TITULO = "Planificador inteligente de tareas"
_LETRA = "Consolas,'Cascadia Mono','Lucida Console',monospace"

_OSCURO = "#132a1b"
_AMARILLO = "#ffe066"
_ROSA = "#ff8fab"
_MADERA = "#6b4a2a"


def mensaje(
    tareas: int, estado: str | None, planificadas: int = 0, en_riesgo: int = 0
) -> tuple[str, str]:
    """El ánimo de Verdi y su frase. `estado` es el del plan, o None si no hay plan."""
    if estado is None:
        if tareas == 0:
            return PENSANDO, "Este día está vacío. Agrega tareas o eventos en «Día»."
        return SALUDA, "¡Hola! Soy Verdi. Pulsa «Planificar» y te armo el día."
    if estado == "INFEASIBLE":
        return SUSTO, "Lo obligatorio no cabe. En «Plan» te muestro el motivo."
    if estado == "UNKNOWN":
        return SUSTO, "No encontré un plan a tiempo. En «Plan» te cuento más."

    entran = f"Entran {planificadas} de {tareas} tareas."
    if en_riesgo:
        plazos = "1 plazo en riesgo" if en_riesgo == 1 else f"{en_riesgo} plazos en riesgo"
        return PREOCUPADO, f"Ojo: {plazos}. {entran}"
    if planificadas < tareas:
        return PREOCUPADO, f"{entran} En «Plan» ves por qué las demás no."
    if tareas == 0:
        return CONTENTO, "¡Listo! No hay tareas que acomodar."
    todas = "Entra tu tarea" if tareas == 1 else f"Entran las {tareas} tareas"
    return CONTENTO, f"¡Listo! {todas} y ningún plazo peligra."


# --- El dibujo ----------------------------------------------------------------


def _azar(n: int) -> float:
    """El mismo azar fijo con el que el juego pinta su textura."""
    valor = math.sin(n * 127.1) * 43758.5453
    return valor - math.floor(valor)


def _rect(x: float, y: float, ancho: float, alto: float, color: str, mas: str = "") -> str:
    return f'<rect x="{x:g}" y="{y:g}" width="{ancho:g}" height="{alto:g}" fill="{color}"{mas}/>'


def _centrado(x: float, y: float, ancho: float, alto: float, color: str, mas: str = "") -> str:
    return _rect(x - ancho / 2, y - alto / 2, ancho, alto, color, mas)


def _piel(sombra: str = "") -> str:
    """Una cara de 100 × 100 con los 8 × 8 píxeles verdes, y su sombra encima."""
    pixeles = []
    for fila in range(8):
        for columna in range(8):
            v = _azar(columna * 13 + fila * 7 + 3)
            color = "#86f7a4" if v > 0.8 else "#43d46c" if v > 0.3 else "#30b257"
            pixeles.append(_rect(columna * 12.5, fila * 12.5, 12.7, 12.7, color))
    if sombra:
        pixeles.append(_rect(0, 0, 100, 100, sombra))
    return "".join(pixeles)


def _cubo() -> str:
    arriba = f'<g transform="matrix(1,0,-.16,.14,-34,-64)">{_piel("rgba(255,255,255,.22)")}</g>'
    lado = f'<g transform="matrix(.16,-.14,0,1,50,-50)">{_piel("rgba(0,30,10,.34)")}</g>'
    frente = f'<g transform="translate(-50,-50)">{_piel()}</g>'
    return arriba + lado + frente


def _antena() -> str:
    return (
        _rect(5, -78, 6, 22, _OSCURO)
        + _rect(-0.5, -94, 17, 17, _AMARILLO, f' stroke="{_MADERA}" stroke-width="1.5"')
    )


def _cara(animo: str) -> str:
    piezas = []
    alto_ojo = 38 if animo == SUSTO else 32
    for lado in (-1, 1):
        x = lado * 23
        piezas.append(_centrado(x, -8, 28, alto_ojo, "#fff"))
        piezas.append(_centrado(x - lado * 2, -6, 16, 20, _OSCURO))
        piezas.append(_centrado(x + 2, -12, 6, 6, "#fff"))
        piezas.append(_centrado(x, -8, 29, alto_ojo + 1, "#43d46c", ' class="parpado"'))
        ceja_y = -38 if animo == SUSTO else -33
        giro = f' transform="rotate({-lado * 17} {x} {ceja_y})"' if animo == PREOCUPADO else ""
        piezas.append(_centrado(x, ceja_y, 24, 5.5, _OSCURO, giro))
        piezas.append(_centrado(lado * 37, 15, 13, 8, _ROSA))

    if animo == CONTENTO:  # boca abierta, con lengua
        piezas.append(_centrado(0, 25, 24, 18, _OSCURO) + _centrado(0, 31, 14, 6, "#ff6b81"))
    elif animo == SUSTO:
        piezas.append(_centrado(0, 28, 16, 20, _OSCURO))
    elif animo == PREOCUPADO:  # la sonrisa, al revés, y una gota de sudor
        piezas.append(_centrado(0, 23, 22, 6.5, _OSCURO))
        piezas += [_centrado(lado * 14, 29, 6.5, 6.5, _OSCURO) for lado in (-1, 1)]
        piezas.append('<path d="M41 -38 q9 13 0 19 q-9 -6 0 -19z" fill="#8fd3ff"/>')
    else:
        piezas.append(_centrado(0, 25, 22, 6.5, _OSCURO))
        piezas += [_centrado(lado * 14, 19, 6.5, 6.5, _OSCURO) for lado in (-1, 1)]
    return "".join(piezas)


def _mano(x: float, y: float, clase: str = "") -> str:
    mas = ' stroke="#1f8a48" stroke-width="2"' + (f' class="{clase}"' if clase else "")
    return _centrado(x, y, 22, 22, "#43d46c", mas)


def _manos(animo: str) -> str:
    if animo == SALUDA:
        return _mano(-74, 16) + _mano(82, -30, "saluda")
    if animo == CONTENTO:
        return _mano(-72, -30) + _mano(82, -30)
    if animo == SUSTO:
        return _mano(-68, 8) + _mano(76, 8)
    return _mano(-74, 16) + _mano(82 if animo == PREOCUPADO else 74, 18)


def _lupa() -> str:
    return (
        f'<g transform="translate(90,-10)">'
        f'<rect x="-21" y="-21" width="42" height="42" fill="rgba(191,232,255,.55)" '
        f'stroke="{_MADERA}" stroke-width="8"/>'
        f'<rect x="-14" y="22" width="9" height="30" fill="{_MADERA}" transform="rotate(14 -10 36)"/>'
        "</g>"
    )


_ANIMACION = (
    "<style>.parpado{opacity:0}"
    "@media (prefers-reduced-motion:no-preference){"
    ".flota{animation:flota 2.6s ease-in-out infinite}"
    ".parpado{animation:parpadeo 3.4s infinite}"
    ".saluda{animation:saluda .7s ease-in-out infinite alternate}}"
    "@keyframes flota{50%{transform:translateY(-5px)}}"
    "@keyframes parpadeo{0%,92%{opacity:0}93%,96%{opacity:1}97%,100%{opacity:0}}"
    "@keyframes saluda{to{transform:translate(5px,-9px)}}</style>"
)


def dibujar(animo: str = SALUDA) -> str:
    """Verdi como SVG, con la cara y los brazos de ese ánimo."""
    if animo not in ANIMOS:
        raise ValueError(f"Ánimo desconocido: {animo}")
    extra = _lupa() if animo == PENSANDO else ""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-104 -102 220 178" '
        'shape-rendering="crispEdges">'
        f"{_ANIMACION}"
        '<ellipse cx="6" cy="68" rx="58" ry="7" fill="rgba(0,0,0,.22)"/>'
        f'<g class="flota">{_antena()}{_cubo()}{_cara(animo)}{_manos(animo)}{extra}</g>'
        "</svg>"
    )


def imagen(animo: str) -> str:
    """El dibujo listo para un `<img src=...>`."""
    codificado = base64.b64encode(dibujar(animo).encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{codificado}"


# --- La cabecera --------------------------------------------------------------


def cabecera(animo: str, frase: str) -> str:
    """El escenario de arriba: el título, Verdi en el centro y su globo de diálogo.

    Va con sus propios colores, así se ve igual en el tema claro y en el oscuro.
    """
    return (
        '<div style="background:#a8d4f8;border:4px solid #1f2430;'
        "box-shadow:inset 3px 3px 0 rgba(255,255,255,.7),6px 6px 0 rgba(0,0,0,.25);"
        'margin:0 6px 6px 0">'
        '<div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:center;'
        'gap:8px 22px;padding:10px 18px 0">'
        f'<h1 style="flex:1 1 240px;margin:0;padding:0;text-align:right;color:#14213d;'
        f'font-family:{_LETRA};font-size:clamp(19px,1.75vw,28px);line-height:1.2;text-wrap:balance">{TITULO}</h1>'
        f'<img src="{imagen(animo)}" alt="Verdi, {animo}" '
        'style="width:150px;height:auto;margin-bottom:-6px">'
        '<div style="flex:1 1 240px;text-align:left">'
        f'<div style="display:inline-block;max-width:340px;padding:10px 14px;'
        "background:#04120a;border:3px solid #3dff7a;color:#e8fff0;"
        f'font-family:{_LETRA};font-size:15px;font-weight:700;line-height:1.35">'
        f"{html.escape(frase)}</div></div>"
        "</div>"
        '<div style="height:14px;background:#5aa344;border-top:4px solid #3f7d2c"></div>'
        '<div style="height:10px;background:#7a5230"></div>'
        "</div>"
    )
