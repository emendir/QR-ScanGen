"""Off-GUI-thread camera frame processing.

The GUI thread hands a detached QImage to `FrameWorker.process` through a
queued signal and gets back a ready-to-paint QImage plus any decoded payload.
Everything expensive - grayscale conversion, zbar decoding, scaling and the
overlay drawing - happens here, on the worker thread.
"""

import cv2
import numpy as np
from pyzbar.pyzbar import ZBarSymbol, decode
from PyQt6.QtCore import QElapsedTimer, QObject, QPoint, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPolygon

from .imaging import qimage_to_gray_array


# Long-edge cap for the image handed to zbar. Deliberately generous so that
# detection is unchanged in practice; lower it to trade range for CPU.
DECODE_MAX_EDGE = 1280

# Only look for QR codes. Without this zbar also runs every 1-D linear
# scanner over each frame, which is the single largest CPU cost.
QR_SYMBOLS = [ZBarSymbol.QRCODE]

_OVERLAY_OUTLINE = QColor(0, 255, 0)
_OVERLAY_TEXT = QColor(0, 0, 255)


def decode_qr(gray: np.ndarray):
    """Return the first QR symbol found in a 2-D uint8 grayscale array."""
    for symbol in decode(gray, symbols=QR_SYMBOLS):
        return symbol
    return None


def _downscale_for_decode(gray: np.ndarray) -> tuple[np.ndarray, float]:
    """Shrink `gray` so its long edge is at most DECODE_MAX_EDGE.

    Returns the image and the factor its coordinates were multiplied by.
    """
    height, width = gray.shape[:2]
    long_edge = max(width, height)
    if long_edge <= DECODE_MAX_EDGE:
        return gray, 1.0

    factor = DECODE_MAX_EDGE / long_edge
    resized = cv2.resize(
        gray,
        (max(1, int(width * factor)), max(1, int(height * factor))),
        interpolation=cv2.INTER_AREA,
    )
    return resized, factor


def decode_image(image: QImage):
    """Look for a QR code in `image`.

    Returns (symbol_or_None, coordinate_scale), where coordinate_scale maps
    symbol coordinates back onto `image`'s own pixels.
    """
    gray = qimage_to_gray_array(image)
    gray, factor = _downscale_for_decode(gray)
    return decode_qr(gray), 1.0 / factor


def draw_overlay(image: QImage, symbol, coordinate_scale: float) -> None:
    """Draw the detected outline and payload onto `image`, in place.

    Painting a QImage off the GUI thread is fine (unlike a QPixmap).
    `coordinate_scale` maps symbol coordinates onto `image`'s pixels.
    """
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        points = [
            QPoint(int(point.x * coordinate_scale), int(point.y * coordinate_scale))
            for point in symbol.polygon
        ]
        if len(points) > 1:
            painter.setPen(QPen(_OVERLAY_OUTLINE, 3))
            painter.drawPolygon(QPolygon(points))

        font = QFont()
        font.setPixelSize(max(10, image.width() // 32))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QPen(_OVERLAY_TEXT))

        left = int(symbol.rect.left * coordinate_scale)
        top = int(symbol.rect.top * coordinate_scale)
        painter.drawText(
            QPoint(left, max(font.pixelSize(), top)),
            symbol.data.decode(errors="replace"),
        )
    finally:
        painter.end()


def build_display(image: QImage, target_w: int, target_h: int, symbol, scale: float):
    """Scale `image` to fit the target box and draw `symbol` on it, if any."""
    display = image.scaled(
        max(1, target_w),
        max(1, target_h),
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.FastTransformation,
    )
    if symbol is not None and image.width() > 0:
        # QPainter cannot paint on 1-bit/indexed images, and a grayscale
        # source could not show the coloured overlay anyway.
        display = display.convertToFormat(QImage.Format.Format_RGB32)
        draw_overlay(display, symbol, scale * display.width() / image.width())
    return display


class FrameWorker(QObject):
    """Lives on its own QThread; owns no state shared with the GUI thread."""

    # display image, decoded payload or None, generation
    result_ready = pyqtSignal(QImage, object, int)

    def __init__(self, parent=None):
        super().__init__(parent)

    @pyqtSlot(QImage, int, int, int)
    def process(self, image: QImage, target_w: int, target_h: int, generation: int):
        symbol = None
        scale = 1.0

        symbol, scale = decode_image(image)

        display = build_display(image, target_w, target_h, symbol, scale)
        data = symbol.data.decode(errors="replace") if symbol is not None else None

        self.result_ready.emit(display, data, generation)
