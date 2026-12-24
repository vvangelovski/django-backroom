"""Derive a readable light and dark palette from one brand colour."""

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
DARK_SURFACE = (32, 36, 39)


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


def stylesheet(accent):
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
    return ":root {\n" + "\n".join(lines) + "\n}\n"
