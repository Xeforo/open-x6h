"""Подготовка полноразмерных тестов для X6h без отправки на печать."""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from printer import WIDTH, load_image


def atkinson(image):
    w, h = image.size
    pixels = list(image.convert("F").get_flattened_data())
    result = Image.new("1", image.size)
    for y in range(h):
        for x in range(w):
            value = pixels[y * w + x]
            level = 255 if value >= 128 else 0
            result.putpixel((x, y), level)
            error = (value - level) / 8
            for dx, dy in ((1, 0), (2, 0), (-1, 1), (0, 1), (1, 1), (0, 2)):
                if 0 <= x + dx < w and y + dy < h:
                    pixels[(y + dy) * w + x + dx] += error
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    parser.add_argument("--output", type=Path, default=Path("local/calibration"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    photo = ImageOps.autocontrast(load_image(args.image)).point(
        lambda x: 255 * (x / 255) ** 0.78
    )
    photo = photo.filter(ImageFilter.UnsharpMask(1.2, 100, 3))
    variants = [("Floyd-Steinberg", photo.convert("1")), ("Atkinson", atkinson(photo))]
    font = ImageFont.truetype("DejaVuSans.ttf", 19)
    for label, energy, delay in [("A", 5000, 10), ("B", 4000, 10), ("C", 5000, 15)]:
        for n, (method, image) in enumerate(variants, 1):
            page = Image.new("1", (WIDTH, image.height + 36), 255)
            page.paste(image, (0, 36))
            title = f"{label}{n}  {method}  E={energy} D={delay}"
            ImageDraw.Draw(page).text(
                (WIDTH // 2, 16), title, font=font, anchor="mm", fill=0
            )
            path = args.output / f"{label}{n}.png"
            page.save(path)
            print(
                f'python printer.py --image "{path}" --energy {energy} --delay {delay}'
            )


if __name__ == "__main__":
    main()
