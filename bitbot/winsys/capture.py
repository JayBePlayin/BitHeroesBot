"""Pictures of the game, in the bot's base coordinates.

Every position the bot knows is measured on a game drawn BASE_SIZE pixels large: the size the bot docks the game at.
The game draws its text and items pixel for pixel the same at that size every time, which the bot's learned glyphs and
saved item pictures rely on. A capture of a game drawn at another size is brought to BASE_SIZE, so positions still
work, but reading text is only reliable at BASE_SIZE."""

from PIL import Image
import mss

from bitbot.winsys.gamewin import GameWindow

# Physical pixels (the bot keeps the game this size whatever the display scaling)
BASE_SIZE = (720, 537)


def grab(left: int, top: int, width: int, height: int) -> Image.Image:
    """A part of the screen, in physical pixels. A new capture context each time: they can't be shared by threads."""
    with mss.mss() as screen:
        shot = screen.grab({"left": left, "top": top, "width": width, "height": height})
    return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


class GameCapture:

    def __init__(self, window: GameWindow):
        self.window = window

    def picture(self) -> Image.Image:
        """The whole game, BASE_SIZE large."""
        left, top, width, height = self.window.client_rect()
        image = grab(left, top, width, height)
        if image.size != BASE_SIZE:
            image = image.resize(BASE_SIZE, Image.NEAREST)
        return image

    def region(self, box: tuple[int, int, int, int]) -> Image.Image:
        """A box of the game (left, top, right, bottom in base coordinates), BASE_SIZE scale. Only that part of the
        screen is read, which is much faster than a whole picture."""
        left, top, width, height = self.window.client_rect()
        sx, sy = width / BASE_SIZE[0], height / BASE_SIZE[1]
        x1, y1, x2, y2 = box
        screen_box = (round(left + x1 * sx), round(top + y1 * sy), max(1, round((x2 - x1) * sx)), max(1, round((y2 - y1) * sy)))
        image = grab(*screen_box)
        if image.size != (x2 - x1, y2 - y1):
            image = image.resize((x2 - x1, y2 - y1), Image.NEAREST)
        return image

    def to_screen(self, x: float, y: float) -> tuple[int, int]:
        """Screen position of a point of the game given in base coordinates."""
        left, top, width, height = self.window.client_rect()
        return round(left + x * width / BASE_SIZE[0]), round(top + y * height / BASE_SIZE[1])

    def scale(self) -> float:
        """How much bigger than BASE_SIZE the game is drawn."""
        _, _, width, _ = self.window.client_rect()
        return width / BASE_SIZE[0]
