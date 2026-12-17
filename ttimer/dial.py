"""Draw the face at high resolution so the small tick marks stay crisp."""

from math import cos, pi, sin
from pathlib import Path
import os

from PIL import Image, ImageDraw, ImageFont

SIZE = 200
DESIGN_SIZE = 256
CENTER = DESIGN_SIZE / 2
RADIUS = 75
HUB = 13
HANDLE_RADIUS = 35
HANDLE_HALF_WIDTH = 3.5
RED = "#ff061b"
CASE = "#303039"
FACE = "#eeeef8"
INK = "#191927"
FONTS = Path(os.environ["WINDIR"]) / "Fonts"


def point(minutes, radius):
    angle = minutes * pi / 30
    return CENTER - radius * sin(angle), CENTER - radius * cos(angle)


class Dial:
    def __init__(self, size, scale=4):
        self.size = size
        self.scale = scale
        side = DESIGN_SIZE * scale
        self.face = Image.new("RGB", (side, side), CASE)
        draw = ImageDraw.Draw(self.face)

        # Concentric case, recessed lip and enamel face.
        for inset, radius, color in (
            (0, 54, "#20212a"), (1, 53, "#45454e"), (2, 52, CASE),
            (11, 44, "#1d1d26"), (12, 43, "#71717b"), (13, 42, "#aaaab3"),
            (14, 41, "#d1d1da"), (16, 39, "#e2e2ec"), (18, 37, FACE),
        ):
            a = inset * scale
            draw.rounded_rectangle((a, a, side - a - 1, side - a - 1), radius * scale, fill=color)

        numbers = ImageFont.truetype(str(FONTS / "consolab.ttf"), 16 * scale)
        for minute in range(0, 60, 5):
            x, y = point(minute, 97)
            draw.text((x * scale, y * scale), str(minute), font=numbers, fill=INK, anchor="mm")
        label = ImageFont.truetype(str(FONTS / "consola.ttf"), 10 * scale)
        draw.text((184 * scale, 229 * scale), "TTimer", font=label, fill="#525260", anchor="mm")
        self.marks = Image.new("RGBA", self.face.size)
        ticks = ImageDraw.Draw(self.marks)
        for minute in range(60):
            major = minute % 5 == 0
            start = point(minute, 74 if major else 76)
            end = point(minute, 83 if major else 80)
            ticks.line(tuple(round(v * scale) for v in (*start, *end)), fill=INK if major else "#454553",
                       width=round(1.75 * scale) if major else scale)

    def image(self, seconds, playing=False):
        face = self.face.copy()
        draw = ImageDraw.Draw(face)
        scale = self.scale
        center = int(CENTER * scale)

        def circle(radius):
            r = int(radius * scale)
            return center - r, center - r, center + r, center + r

        if seconds >= 3600:
            draw.ellipse(circle(RADIUS), fill=RED)
        elif seconds > 0:
            draw.pieslice(circle(RADIUS), -90 - seconds / 10, -90, fill=RED)
        face.paste(self.marks, mask=self.marks)
        # Local coordinates along and across the rotating handle.
        dx, dy = point(seconds / 60, 1)
        dx, dy = dx - CENTER, dy - CENTER

        def knob_point(length, offset):
            return (round(center + scale * (length * dx - offset * dy)),
                    round(center + scale * (length * dy + offset * dx)))

        length = HANDLE_RADIUS - HANDLE_HALF_WIDTH
        end_x, end_y = knob_point(length, 0)
        for inset, color in ((0, INK), (1, "#404047"), (1.5, "#28282f")):
            width = HANDLE_HALF_WIDTH - inset
            r = width * scale
            edge = [(8, width + 6), (13, width + 1), (16, width), (length, width)]
            outline = edge + [(x, -y) for x, y in reversed(edge)]
            draw.polygon([knob_point(x, y) for x, y in outline], fill=color)
            draw.ellipse((end_x - r, end_y - r, end_x + r, end_y + r), fill=color)
            draw.ellipse(circle(HUB - inset), fill=color)

        if playing:
            for x in (-4, 1):
                draw.rectangle((center + x * scale, center - 5 * scale,
                                center + (x + 3) * scale - 1, center + 5 * scale - 1),
                               fill="white")
        elif seconds:
            draw.polygon([(center - 3 * scale, center - 5 * scale),
                          (center + 6 * scale, center),
                          (center - 3 * scale, center + 5 * scale)], fill="white")
        return face.resize((self.size, self.size), Image.Resampling.LANCZOS)
