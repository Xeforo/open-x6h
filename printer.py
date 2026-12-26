"""Печать на X6h через Linux BlueZ. Справка: python printer.py -h."""

import argparse
import asyncio
import os
import shutil
import subprocess
from pathlib import Path

from bleak import BleakClient, BleakScanner
from bleak.exc import BleakError
from PIL import Image, ImageDraw, ImageFont, ImageOps

WIDTH = 384
ADDRESS_FILE = Path(__file__).resolve().parent / "local/address.txt"
WRITE = "0000ae01-0000-1000-8000-00805f9b34fb"
NOTIFY = "0000ae02-0000-1000-8000-00805f9b34fb"


def load_image(path):
    with Image.open(path) as src:
        rgba = ImageOps.exif_transpose(src).convert("RGBA")
        img = Image.new("L", rgba.size, 255)
        img.paste(rgba.convert("L"), mask=rgba.getchannel("A"))
        height = max(1, round(img.height * WIDTH / img.width))
        return img.resize((WIDTH, height), Image.Resampling.LANCZOS)


def render(args):
    if args.image:
        return load_image(args.image).convert("1")

    font = ImageFont.truetype(args.font, args.size)
    lines = []
    for paragraph in args.text.expandtabs(4).split("\n"):
        line = ""
        for char in paragraph:
            if font.getlength(line + char) > WIDTH - 16:
                if char == " ":
                    lines.append(line)
                    line = ""
                    continue
                before, _, after = line.rpartition(" ")
                if before and font.getlength(after + char) <= WIDTH - 16:
                    lines.append(before)
                    line = after
                else:
                    lines.append(line)
                    line = ""
            line += char
        lines.append(line)
    step = sum(font.getmetrics()) + 4
    img = Image.new("L", (WIDTH, 16 + step * len(lines)), 255)
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        draw.text((8, 8 + step * i), line, font=font, fill=0)
    return img.point(lambda x: 255 if x >= 160 else 0, "1")


def frame(cmd, data):
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ (7 if crc & 128 else 0)) & 255
    return (
        b"Qx"
        + bytes([cmd, 0])
        + len(data).to_bytes(2, "little")
        + data
        + bytes([crc, 255])
    )


def commands(img, energy=5000, delay=10):
    if img.mode != "1" or img.width != WIDTH:
        raise ValueError("Ожидается монохромное изображение шириной 384 точки")
    yield frame(0xA4, b"3")
    yield frame(0xAF, energy.to_bytes(2, "little"))
    yield frame(0xBE, b"\x00")
    # Pillow: белый = 1, старший бит слева. X6h: чёрный = 1, младший слева.
    table = bytes(255 - int(f"{i:08b}"[::-1], 2) for i in range(256))
    pixels = img.tobytes().translate(table)
    stride = WIDTH // 8
    for y in range(img.height):
        if y % 200 == 0:
            yield frame(0xBD, bytes([delay]))
        yield frame(0xA2, pixels[y * stride : (y + 1) * stride])
    yield frame(0xBD, bytes([25]))
    for _ in range(2):
        yield frame(0xA1, bytes([48, 0]))


async def run(address, img, energy=5000, delay=10):
    device = await BleakScanner.find_device_by_address(address, timeout=10)
    if not device:
        raise RuntimeError("Принтер не найден. Включите его и отключите от телефона.")
    # Для двухрежимного X6h обычный Device1.Connect может выбрать Classic.
    if (
        shutil.which("busctl")
        and isinstance(device.details, dict)
        and "path" in device.details
    ):
        connection = await asyncio.to_thread(
            subprocess.run,
            [
                "busctl",
                "--timeout=12s",
                "call",
                "org.bluez",
                device.details["path"],
                "org.bluez.Bearer.LE1",
                "Connect",
            ],
            capture_output=True,
            check=False,
        )
        if connection.returncode == 0:
            for _ in range(30):
                prop = await asyncio.to_thread(
                    subprocess.run,
                    [
                        "busctl",
                        "get-property",
                        "org.bluez",
                        device.details["path"],
                        "org.bluez.Device1",
                        "ServicesResolved",
                    ],
                    capture_output=True,
                    check=False,
                )
                if prop.stdout.strip() == b"b true":
                    break
                await asyncio.sleep(0.2)

    ready = asyncio.Event()
    ready.set()
    statuses = asyncio.Queue()
    buffer = bytearray()

    def notify(_, data):
        buffer.extend(data)
        while len(buffer) >= 8:
            if not buffer.startswith(b"Qx"):
                del buffer[0]
                continue
            size = 8 + int.from_bytes(buffer[4:6], "little")
            if len(buffer) < size:
                return
            packet = buffer[:size]
            del buffer[:size]
            if packet[2] == 0xAE:
                if packet[6] == 0x10:
                    ready.clear()
                elif packet[6] == 0:
                    ready.set()
            elif packet[2] == 0xA3:
                statuses.put_nowait(packet[6])

    async with BleakClient(device) as client:
        await client.start_notify(NOTIFY, notify)
        characteristic = client.services.get_characteristic(WRITE)
        if characteristic is None:
            raise RuntimeError("Не найден канал записи X6h")
        chunk = min(177, characteristic.max_write_without_response_size)

        async def send(packet):
            for i in range(0, len(packet), chunk):
                await asyncio.wait_for(ready.wait(), 20)
                await client.write_gatt_char(
                    WRITE, packet[i : i + chunk], response=False
                )
                await asyncio.sleep(0.005)

        async def status():
            await send(frame(0xA3, b"\x00"))
            state = await asyncio.wait_for(statuses.get(), 15)
            faults = ["нет бумаги", "открыта крышка", "перегрев", "низкий заряд"]
            if state & 15:
                raise RuntimeError(
                    ", ".join(f for i, f in enumerate(faults) if state & (1 << i))
                )
            return state

        state = await status()
        if img is None:
            print(
                device.name,
                "—",
                "печатает" if state & 128 else "готов к печати",
                f"({state:#04x})",
            )
            return
        if state & 128:
            raise RuntimeError("Принтер занят")
        for packet in commands(img, energy, delay):
            await send(packet)
        await status()
        print("Данные отправлены на", device.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("text", nargs="?", help="текст для печати")
    source.add_argument("--image", help="файл изображения")
    source.add_argument(
        "--status", action="store_true", help="проверить принтер без печати"
    )
    parser.add_argument(
        "--address", default=os.getenv("X6_ADDRESS"), help="MAC-адрес принтера"
    )
    parser.add_argument(
        "--energy",
        type=int,
        choices=[4000, 5000, 6000, 8000],
        default=5000,
        help="нагрев (по умолчанию 5000)",
    )
    parser.add_argument(
        "--delay",
        type=int,
        choices=[10, 15, 30, 60],
        default=10,
        help="задержка строки (по умолчанию 10)",
    )
    parser.add_argument("--font", default="DejaVuSans.ttf")
    parser.add_argument("--size", default=30, type=int, help="размер шрифта в пикселях")
    parser.add_argument("--preview", help="сохранить PNG без печати")
    args = parser.parse_args()
    if args.status and args.preview:
        parser.error("Для предпросмотра нужен текст или изображение")
    if not 6 <= args.size <= 120:
        parser.error("Размер шрифта: 6–120")
    try:
        img = None if args.status else render(args)
        if args.preview:
            img.save(args.preview, "PNG")
        else:
            if not args.address and ADDRESS_FILE.is_file():
                args.address = ADDRESS_FILE.read_text().strip()
            if not args.address:
                parser.error("Укажите --address или задайте X6_ADDRESS")
            asyncio.run(run(args.address, img, args.energy, args.delay))
    except TimeoutError:
        parser.exit(1, "Принтер не ответил вовремя. Проверьте подключение и бумагу.\n")
    except (BleakError, OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"Ошибка: {exc}\n")


if __name__ == "__main__":
    main()
