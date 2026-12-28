"""Derive a readable light and dark palette from one brand colour."""

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
DARK_SURFACE = (32, 36, 39)
DARK_PANEL = (21, 24, 26)


def _parse(value):
    return tuple(int(value[i : i + 2], 16) for i in (1, 3, 5))


def _hex(rgb):
    return "#" + "".join(f"{round(channel):02x}" for channel in rgb)


def _luminance(rgb):
    red, green, blue = (
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        for c in (channel / 255 for channel in rgb)
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first, second):
    """WCAG contrast ratio between two RGB colours."""
    light, dark = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _until_readable(rgb, background, towards, ratio):
    for step in range(21):
        mixed = tuple(c + (t - c) * step / 20 for c, t in zip(rgb, towards))
        if contrast(mixed, background) >= ratio:
            return mixed
    return towards


def _text_on(rgb):
    return max(WHITE, BLACK, key=lambda text: contrast(rgb, text))


def _mix(rgb, towards, share):
    return tuple(c + (t - c) * share for c, t in zip(rgb, towards))


def _sidebar(brand, colour):
    """
    A sidebar in a deep shade of one colour, in both themes. Text is light on it, so
    everything inside takes the dark one of each pair of colours.
    """
    # Dark enough for white, with room for the lighter shades below.
    deep = _until_readable(colour, WHITE, BLACK, 11)
    shades = {}
    for panel in (deep, _mix(DARK_PANEL, deep, 0.45)):
        chosen = _mix(panel, WHITE, 0.15)
        for name, shade in {
            "panel": panel,
            "surface": _mix(panel, WHITE, 0.1),
            "hover": chosen,
            "chosen": chosen,
            "muted": _mix(panel, WHITE, 0.8),
            "line": _mix(panel, WHITE, 0.24),
            "control": _mix(panel, WHITE, 0.55),
            "accent": _until_readable(brand, chosen, WHITE, 5.5),
        }.items():
            shades.setdefault(name, []).append(_hex(shade))
    # "color-scheme" below would make light-dark() forget which theme the page has. A
    # registered colour is worked out on :root, and handed down as it is.
    registered = "".join(
        f"@property --br-sidebar-{name} "
        '{ syntax: "<color>"; inherits: true; initial-value: #000; }\n'
        for name in shades
    )
    pairs = "".join(
        f"  --br-sidebar-{name}: light-dark({light}, {night});\n"
        for name, (light, night) in shades.items()
    )
    used = "".join(f"  --br-{name}: var(--br-sidebar-{name});\n" for name in shades)
    return (
        f"{registered}:root {{\n{pairs}}}\n"
        f".br-sidebar {{\n  color-scheme: dark;\n{used}}}\n"
    )


def stylesheet(accent, sidebar=None):
    """``sidebar`` is another colour, or ``"accent"`` for the same one."""
    brand = _parse(accent)
    # 5.5 rather than the 4.5 minimum leaves room for tinted backgrounds.
    link = _until_readable(brand, WHITE, BLACK, 5.5)
    dark = _until_readable(brand, DARK_SURFACE, WHITE, 6.5)
    pairs = {
        "brand": (brand, dark),
        "on-brand": (_text_on(brand), _text_on(dark)),
        "accent": (link, dark),
    }
    lines = [
        f"  --br-{name}: light-dark({_hex(light)}, {_hex(night)});"
        for name, (light, night) in pairs.items()
    ]
    css = ":root {\n" + "\n".join(lines) + "\n}\n"
    if sidebar:
        css += _sidebar(brand, brand if sidebar == "accent" else _parse(sidebar))
    return css
