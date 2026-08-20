"""Pure image helpers shared by the GUI thread and the frame worker.

Nothing in here touches widgets, so it is safe to call from any thread.
"""

import qrcode
import numpy as np
from PyQt6.QtGui import QImage


def qimage_to_gray_array(image: QImage) -> np.ndarray:
    """Convert a QImage into a 2-D uint8 grayscale array.

    This is what zbar wants natively (Y800), so handing it the result of this
    function skips all of pyzbar's internal conversion.

    The returned array is a copy: a view would alias the QImage's buffer, which
    may be freed as soon as the (possibly temporary) converted image goes away.
    """
    if image.format() != QImage.Format.Format_Grayscale8:
        image = image.convertToFormat(QImage.Format.Format_Grayscale8)

    width = image.width()
    height = image.height()
    stride = image.bytesPerLine()  # rows are padded, so this is >= width

    pointer = image.constBits()
    pointer.setsize(image.sizeInBytes())

    rows = np.frombuffer(pointer, dtype=np.uint8).reshape((height, stride))
    return np.array(rows[:, :width])


def qr_matrix_to_qimage(matrix, target_px: int) -> QImage:
    """Render a QR code module matrix straight into a grayscale QImage.

    Much cheaper than `qrcode`'s `make_image()` + `PIL.ImageQt`, which is what
    made regenerating the QR code on every keystroke expensive.
    """
    modules = np.array(matrix, dtype=bool)
    module_count = modules.shape[0]

    # Integer scaling keeps the modules crisp and the result within target_px.
    scale = max(1, target_px // module_count) if target_px > 0 else 1

    pixels = np.where(modules, np.uint8(0), np.uint8(255))
    if scale > 1:
        pixels = np.kron(pixels, np.ones((scale, scale), dtype=np.uint8))

    size = pixels.shape[0]
    image = QImage(
        pixels.tobytes(),
        size,
        size,
        size,  # bytes per line
        QImage.Format.Format_Grayscale8,
    )
    # Detach from the temporary bytes object.
    return image.copy()


def build_qr_code(text: str) -> qrcode.QRCode:
    """Create a QR code image from text."""
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=3,
        border=5,  # number of pixels is  this * box_size
    )
    qr.add_data(text)  # give QRCode object our text to encode
    qr.make(fit=True)  # generate QR code from our text
    return qr
