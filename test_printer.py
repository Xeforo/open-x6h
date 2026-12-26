import unittest
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

from calibrate import atkinson
from printer import (
    WIDTH,
    check_alignment,
    commands,
    frame,
    load_image,
    parse_args,
    render,
    retract,
    run,
)


class PrinterTests(unittest.TestCase):
    def test_profiles(self):
        for quality, passes, delay in [
            ("normal", 1, 10),
            ("high", 2, 30),
            ("ultra", 4, 30),
        ]:
            args = parse_args(["--image", "x.jpg", "--quality", quality])
            self.assertEqual(
                (
                    args.passes,
                    args.delay,
                    args.energy,
                    args.cooldown,
                    args.retract_offset,
                ),
                (passes, delay, 5000, 0, 8),
            )
        args = parse_args(
            [
                "--image",
                "x.jpg",
                "--quality",
                "ultra",
                "--passes",
                "2",
                "--delay",
                "15",
                "--retract-offset",
                "0",
            ]
        )
        self.assertEqual((args.passes, args.delay, args.retract_offset), (2, 15, 0))

    def test_photo(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "portrait.png"
            Image.linear_gradient("L").resize((100, 140)).save(path)
            plain = render(parse_args(["--image", str(path)]))
            ultra = render(parse_args(["--image", str(path), "--quality", "ultra"]))
            self.assertEqual((ultra.mode, ultra.size), ("1", (384, 538)))
            self.assertNotEqual(plain.tobytes(), ultra.tobytes())

    def test_retract(self):
        self.assertEqual(retract(384, 8), frame(0xA0, b"\x88\x01\x11"))
        for height, offset in [(1, -1), (65535, 1)]:
            with self.assertRaises(ValueError):
                retract(height, offset)

    def test_protocol(self):
        self.assertEqual(frame(0xA3, b"\x00").hex(), "5178a30001000000ff")
        self.assertEqual(frame(0xAE, b"\x10").hex(), "5178ae0001001070ff")

    def test_raster(self):
        image = Image.new("1", (WIDTH, 201), 255)
        image.putpixel((0, 0), 0)
        packets = list(commands(image, 5000, 30))
        self.assertEqual(packets[1][6:8], b"\x88\x13")
        self.assertEqual(packets[4][6:-2], b"\x01" + bytes(47))
        self.assertEqual(packets.count(frame(0xBD, bytes([30]))), 2)
        self.assertEqual(packets[-2:], [frame(0xA1, bytes([48, 0]))] * 2)

    def test_image(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.png"
            Image.new("RGBA", (8, 2), (0, 0, 0, 0)).save(path)
            image = load_image(path)
            self.assertEqual(image.size, (384, 96))
            self.assertEqual(atkinson(image).getextrema(), (255, 255))

    def test_text_wrap(self):
        args = Namespace(image=None, font="DejaVuSans.ttf", size=30, text="Привет!")
        line = render(args)
        self.assertEqual(line.getextrema(), (0, 255))
        args.text *= 10
        self.assertGreater(render(args).height, line.height)


class JobTests(unittest.IsolatedAsyncioTestCase):
    async def test_g4(self):
        image = Image.new("1", (384, 538), 255)
        image.putpixel((150, 330), 0)
        with patch("printer.transfer") as send, patch("printer.asyncio.sleep") as sleep:
            await run("test", image, 5000, 30, passes=4)
            sleep.assert_not_awaited()
        stages = [list(call.args[1]) for call in send.await_args_list]
        full = list(commands(image, 5000, 30))
        back = [frame(0xA0, b"\x22\x02\x11")]
        self.assertEqual(stages, [full[:-2], back] * 3 + [full])

    async def test_stop_on_timeout(self):
        with patch("printer.transfer", side_effect=[None, TimeoutError]) as send:
            with self.assertRaises(TimeoutError):
                await run("test", Image.new("1", (384, 384)), passes=4)
            self.assertEqual(send.await_count, 2)

    async def test_alignment(self):
        with patch("printer.transfer") as send:
            await check_alignment("test", 0)
        first, back, last = [list(call.args[1]) for call in send.await_args_list]
        self.assertEqual(back, [retract(384, 0)])
        self.assertNotEqual(first, last[:-2])
        self.assertEqual(last[-1][2], 0xA1)
        self.assertEqual(first[-1][2], 0xBD)
