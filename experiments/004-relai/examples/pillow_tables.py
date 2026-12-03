"""Export real single-channel Pillow operations as ordered, exhaustive byte tables."""
import argparse
from pathlib import Path

from PIL import Image, ImageChops


def tables():
    inputs = range(256)
    x = Image.frombytes("L", (256, 256), bytes(value for value in inputs for _ in inputs))
    y = Image.frombytes("L", (256, 256), bytes(inputs) * 256)
    # Basic per-channel operators with an L-mode image result and default parameters.
    for name in (
        "difference", "lighter", "subtract", "add", "darker", "multiply", "screen",
        "add_modulo", "subtract_modulo", "hard_light", "soft_light", "overlay",
    ):
        yield name, getattr(ImageChops, name)(x, y)
    # Four change masks and four highlight masks on the same pair of source pixels.
    changed = ImageChops.difference(x, y)
    light = ImageChops.add(x, y)
    for threshold in (8, 24, 64, 128):
        for label, image in (("change", changed), ("highlight", light)):
            yield f"{label}_{threshold}", image.point([int(v > threshold) for v in inputs])
    # New post-processing cases for the palette strategy: tone correction,
    # posterization and a narrow band. Values are 8-bit intensities.
    yield "gamma_difference", changed.point([round(255 * (v / 255) ** 2.2) for v in inputs])
    yield "posterized_sum", light.point([v & 0xE0 for v in inputs])
    yield "band_difference", changed.point([255 if 12 <= v <= 27 else 0 for v in inputs])
    yield "gamma_sum", light.point([round(255 * (v / 255) ** 0.6) for v in inputs])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    folder = parser.parse_args().directory
    folder.mkdir(parents=True, exist_ok=True)
    for index, (name, image) in enumerate(tables(), start=1):
        (folder / f"{index:02}-{name}.lut").write_bytes(image.tobytes())
