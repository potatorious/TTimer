"""Draw the face at high resolution so the small tick marks stay crisp."""

from math import cos, pi, sin
from pathlib import Path
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

SIZE = 256
CENTER = SIZE / 2
RADIUS = 75
HUB = 16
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
        side = SIZE * scale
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

        def circle(radius, dy=0):
            r = int(radius * scale)
            y = center + int(dy * scale)
            return center - r, y - r, center + r, y + r

        if seconds >= 3600:
            draw.ellipse(circle(RADIUS), fill=RED)
        elif seconds > 0:
            draw.pieslice(circle(RADIUS), -90 - seconds / 10, -90, fill=RED)
        face.paste(self.marks, mask=self.marks)
        x, y = point(seconds / 60, RADIUS + 1)
        tip = round(x * scale), round(y * scale)
        # Only the central dial casts a shadow.
        margin = int((CENTER - RADIUS - 10) * scale)
        shadow = Image.new("L", (face.width - 2 * margin, face.height - 2 * margin))
        shade = ImageDraw.Draw(shadow)
        shade.line((center - margin, center - margin + 2 * scale,
                    tip[0] - margin, tip[1] - margin + 2 * scale), fill=55, width=4 * scale)
        shade.ellipse(tuple(v - margin for v in circle(HUB + 1, 4)), fill=100)
        face.paste("#241423", (margin, margin, face.width - margin, face.height - margin),
                   shadow.filter(ImageFilter.GaussianBlur(2 * scale)))
        draw.line((center, center, *tip), fill="#fffdfa", width=3 * scale)
        draw.ellipse(circle(HUB), fill="#c3c2c7")
        draw.ellipse(circle(HUB - 0.5, -1), fill="#fffefa")
        draw.ellipse(circle(HUB - 2), fill="#f7f6f2")
        if playing:
            for x in (-4, 1):
                draw.rounded_rectangle((center + x * scale, center - 5 * scale,
                                        center + (x + 3) * scale, center + 5 * scale),
                                       scale, fill="#777780")
        elif seconds:
            draw.polygon([(center - 3 * scale, center - 5 * scale),
                          (center + 5 * scale, center),
                          (center - 3 * scale, center + 5 * scale)], fill="#777780")
        return face.resize((self.size, self.size), Image.Resampling.LANCZOS)
