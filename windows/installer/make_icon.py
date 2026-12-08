"""Render the tray icon (idle state, see app._icon_image) as a multi-size .ico."""
import sys

from PIL import Image, ImageDraw

S = 4  # draw at 256 px (64 px design x 4) for crisp downscales
image = Image.new("RGBA", (64 * S, 64 * S), (0, 0, 0, 0))
draw = ImageDraw.Draw(image)
draw.ellipse((2 * S, 2 * S, 62 * S, 62 * S), fill="#1565c0")
draw.rounded_rectangle((24 * S, 12 * S, 40 * S, 38 * S), radius=8 * S, fill="white")
draw.arc((16 * S, 22 * S, 48 * S, 46 * S), start=0, end=180, fill="white", width=4 * S)
draw.line((32 * S, 46 * S, 32 * S, 54 * S), fill="white", width=4 * S)
image.save(sys.argv[1], sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (256, 256)])
