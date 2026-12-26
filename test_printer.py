import unittest
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from calibrate import atkinson
from printer import WIDTH, commands, frame, load_image, render


class PrinterTests(unittest.TestCase):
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
