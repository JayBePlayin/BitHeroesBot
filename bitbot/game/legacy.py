"""The scale the bot's learned data was made at.

The glyphs of the game's numbers and the pictures of the saved drops were learned from the game drawn 720 x 537 pixels large (the size the bot docks it at, BASE_SIZE). Readers that rely on them look at the game at
that scale: a picture of another size is brought to it first."""

from PIL import Image

from bitbot.winsys.capture import BASE_SIZE

WIDTH = 720
SCALE = WIDTH / BASE_SIZE[0]
SIZE = (WIDTH, round(BASE_SIZE[1] * SCALE))


def view(picture: Image.Image) -> Image.Image:
    return picture.resize(SIZE, Image.NEAREST) if picture.size != SIZE else picture


def point(x: float, y: float) -> tuple[int, int]:
    """A base position at the learned scale."""
    return round(x * SCALE), round(y * SCALE)


def box(left: float, top: float, right: float, bottom: float) -> tuple[int, int, int, int]:
    return round(left * SCALE), round(top * SCALE), round(right * SCALE), round(bottom * SCALE)
