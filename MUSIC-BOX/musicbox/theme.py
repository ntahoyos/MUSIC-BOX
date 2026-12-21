"""Motor de temas de Music Box.

No depende de Kivy: solo calcula paletas de colores, de modo que se puede probar
en cualquier equipo. Todas las paletas son oscuras y se derivan de un tono (hue)
para que el texto blanco siempre conserve buen contraste.
"""
import colorsys

WHITE = (0.96, 0.94, 1, 1)
CUSTOM_NAME = 'Personalizado'
DEFAULT_THEME = {'name': 'Morado'}

# Orden en que se muestran en la pantalla de Apariencia.
THEME_NAMES = ['Morado', 'Azul', 'Rojo', 'Verde', 'Rosa', 'Naranja',
               'Turquesa', 'Dorado', 'Medianoche']
PRESET_HUES = {'Azul': 0.60, 'Rojo': 0.0, 'Verde': 0.36, 'Rosa': 0.92,
               'Naranja': 0.07, 'Turquesa': 0.49, 'Dorado': 0.13}
DEFAULT_LEVEL = 0.85

# Tema original de la app (se conserva exactamente igual que en 2.3.x).
CLASSIC = {
    'bg': (0.035, 0.027, 0.055, 1), 'panel': (0.085, 0.065, 0.12, 1),
    'panel2': (0.12, 0.085, 0.17, 1), 'accent': (0.68, 0.39, 1, 1),
    'accent_dark': (0.38, 0.18, 0.64, 1), 'muted': (0.65, 0.61, 0.7, 1),
    'soft': (0.16, 0.09, 0.25, 1), 'mini': (0.34, 0.16, 0.52, 1),
}


def _clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


def hsv(h, s, v):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, _clamp(s), _clamp(v))
    return (round(r, 3), round(g, 3), round(b, 3), 1)


def luminance(color):
    def channel(u):
        return u / 12.92 if u <= 0.03928 else ((u + 0.055) / 1.055) ** 2.4
    return 0.2126 * channel(color[0]) + 0.7152 * channel(color[1]) + 0.0722 * channel(color[2])


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _fill_for_white_text(h, s, v, minimum=4.5):
    """Oscurece el color hasta que el texto blanco se lea bien encima."""
    color = hsv(h, s, v)
    while contrast(color, WHITE) < minimum and v > 0.05:
        v -= 0.02
        color = hsv(h, s, v)
    return color


def _accent_for(h, background, minimum=5.5):
    """Acento brillante; si el tono es oscuro (azules) se aclara hasta leerse bien."""
    sat = 0.55
    color = hsv(h, sat, 1.0)
    while contrast(color, background) < minimum and sat > 0.1:
        sat -= 0.05
        color = hsv(h, sat, 1.0)
    return color


def _soft_for(h, accent, minimum=5.0):
    """Fondo suave de botones secundarios, con el acento legible encima."""
    v = 0.30
    color = hsv(h, 0.62, v)
    while contrast(accent, color) < minimum and v > 0.05:
        v -= 0.02
        color = hsv(h, 0.62, v)
    return color


def build_palette(hue, level=DEFAULT_LEVEL, black=False):
    """Paleta completa a partir de un tono (0-1) y la intensidad del fondo (0-1)."""
    hue = float(hue) % 1.0
    t = _clamp(float(level))
    sat = 0.50 + 0.30 * t
    bg_v = 0.05 + 0.17 * t
    if black:
        bg, panel, panel2 = (0, 0, 0, 1), hsv(hue, 0.20, 0.09), hsv(hue, 0.20, 0.14)
    else:
        bg = hsv(hue, sat, bg_v)
        panel = hsv(hue, sat - 0.05, bg_v + 0.065)
        panel2 = hsv(hue, sat - 0.08, bg_v + 0.125)
    accent = _accent_for(hue, panel2)
    return {
        'bg': bg, 'panel': panel, 'panel2': panel2,
        'accent': accent,
        'accent_dark': _fill_for_white_text(hue, 0.72, 0.70),
        'muted': hsv(hue, 0.14, 0.86),
        'soft': _soft_for(hue, accent),
        'mini': _fill_for_white_text(hue, 0.70, 0.55),
    }


def resolve_theme(theme):
    """Convierte lo guardado en `data['theme']` en una paleta. Nunca lanza errores."""
    try:
        theme = theme if isinstance(theme, dict) else {}
        name = theme.get('name', DEFAULT_THEME['name'])
        if name == CUSTOM_NAME:
            return build_palette(float(theme.get('hue', 0.6)), float(theme.get('level', DEFAULT_LEVEL)))
        if name == 'Medianoche':
            return build_palette(0.746, 0, black=True)
        if name in PRESET_HUES:
            return build_palette(PRESET_HUES[name], DEFAULT_LEVEL)
    except (TypeError, ValueError):
        pass
    return dict(CLASSIC)


def theme_label(theme):
    name = theme.get('name') if isinstance(theme, dict) else None
    return name if name in THEME_NAMES or name == CUSTOM_NAME else DEFAULT_THEME['name']
