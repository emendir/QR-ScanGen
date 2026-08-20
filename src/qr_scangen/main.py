from .wifi_utils import connect_to_wifi_dbus, connect_to_wifi_pywifi
from PyQt6.QtGui import QImage

from PyQt6.QtMultimedia import (
    QCamera,
    QCameraDevice,
    QMediaCaptureSession,
    QMediaDevices,
    QVideoSink,
)
from PIL import UnidentifiedImageError
import sys
from time import sleep
from threading import Event, Lock
from PyQt6 import QtCore, QtGui, QtWidgets
import subprocess
from PyQt6.QtWidgets import QFileDialog
import copy
from PIL.ImageQt import ImageQt
import qrcode
from threading import Thread
from PIL import Image
from PyQt6 import QtGui, QtCore, QtWidgets
from PyQt6.QtWidgets import QMainWindow, QApplication, QRadioButton
from PyQt6.uic import loadUiType
from PyQt6.QtGui import QPixmap
import cv2
import numpy as np
from PyQt6.QtCore import pyqtSignal, Qt
import time
import os
import pyperclip
import webbrowser
import platform

from pyzbar.pyzbar import decode

from PyQt6.QtWidgets import QFileDialog, QMessageBox
from PyQt6.QtGui import QImageReader
from PIL import Image
from pyzbar.pyzbar import decode
import io

if __file__ and os.path.exists(__file__):
    os.chdir(os.path.dirname(__file__))


from dataclasses import dataclass
from PyQt6.QtWidgets import QFileDialog, QMessageBox
from PyQt6.QtGui import QImageReader
import io


from dataclasses import dataclass

from PyQt6.QtMultimedia import QCameraDevice


@dataclass
class CameraInfo:
    """Information about a Qt camera device."""

    device: QCameraDevice

    @property
    def name(self) -> str:
        return self.device.description()

    @property
    def id(self) -> bytes:
        return bytes(self.device.id())

    @property
    def resolution(self):
        # Useful if you want to display supported resolutions.
        return self.device.videoFormats()


def qr_decoder(image):
    gray_img = cv2.cvtColor(image, 0)
    qr_code = decode(gray_img)

    for obj in qr_code:
        points = obj.polygon
        (x, y, w, h) = obj.rect
        pts = np.array(points, np.int32)
        pts = pts.reshape((-1, 1, 2))
        cv2.polylines(image, [pts], True, (0, 255, 0), 3)

        cv2.putText(
            image,
            obj.data.decode(),
            (x, y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (255, 0, 0),
            2,
        )
        return {"image": image, "type": obj.type, "data": obj.data}


abs_dir = os.path.join(os.path.abspath(os.path.dirname(__file__)))
if os.path.exists(os.path.join(abs_dir, "ScanGen.ui")):
    os.chdir(abs_dir)
    Ui_MainWindow, QMainWindow = loadUiType("ScanGen.ui")
else:
    from .ScanGen import Ui_MainWindow


class ScanGen(QMainWindow, Ui_MainWindow):
    data = ""
    update_qr_code_sig = pyqtSignal()
    update_text_sig = pyqtSignal()
    activate_camera_sig = pyqtSignal()

    current_camera_info: CameraInfo | None = None
    radio_buttons: list[QRadioButton] = []
    closing = False

    def __init__(self, app: QApplication):
        self.qapplication = app
        self.text_lock = Lock()
        self.qr_code_lock = Lock()
        self.video_frame_lock = Lock()
        self.qr_code_width_desired = 0
        self.qr_code_width_current = 0
        self.layout_portrait = False

        super(ScanGen, self).__init__()
        self.setupUi(self)
        bundle_dir = getattr(
            sys, "_MEIPASS", os.path.abspath(os.path.dirname(__file__))
        )
        self.setWindowIcon(QtGui.QIcon(os.path.join(bundle_dir, "Icon.svg")))
        self.setWindowTitle("QR ScanGen")
        self.update_text_sig.connect(self.update_text)
        self.update_qr_code_sig.connect(self.sig_update_qr_code)
        self.text_txbx.textChanged.connect(self.text_changed)
        self.qr_code_lbl.mousePressEvent = self.save_qr_file
        self.save_qr_btn.clicked.connect(self.save_qr_file)
        self.load_qr_btn.clicked.connect(self.ask_load_qr_file)
        self.loaded_qr_file_lndt.textChanged.connect(self.on_qr_file_edit)
        self.enable_scanner_chckbx.checkStateChanged.connect(self.on_checkbox_changed)
        self.loaded_qr_filepath = ""

        self.activate_camera_sig.connect(self.search_for_cameras)

        # Qt Multimedia
        self.media_devices = QMediaDevices()
        self.capture_session = QMediaCaptureSession()
        self.video_sink = QVideoSink()

        self.capture_session.setVideoSink(self.video_sink)
        self.video_sink.videoFrameChanged.connect(self.on_video_frame)

        self.camera: QCamera | None = None
        self.current_camera_info: CameraInfo | None = None

        # Camera list changes when devices are plugged/unplugged.
        self.media_devices.videoInputsChanged.connect(self.search_for_cameras)
        self.search_for_cameras()

        print("ready")

    def on_camera_error(self, *args, **kwargs):
        print("CAMERA ERROR:")
        for arg in args:
            print(arg)
        for key, value in kwargs.values():
            print(key)
            print(value)
        print("")

    def is_scanning_enabled(self) -> bool:
        return self.enable_scanner_chckbx.isChecked()

    def on_checkbox_changed(self, e):
        print("Checkbox changed.")
        with self.qr_code_lock:
            if not self.is_scanning_enabled():
                self.scanner_video_lbl.clear()
                self.stop_camera()
            else:
                self.search_for_cameras()

    def text_changed(self, _=None):
        if self.text_txbx.toPlainText() != self.data:
            with self.text_lock:
                self.data = self.text_txbx.toPlainText()
                self.update_qr_code_sig.emit()

    def update_text(self):
        self.text_txbx.setPlainText(self.data)

    def sig_update_qr_code(self):
        self.update_qr_code()
        # self.resizeEvent()

    def update_qr_code(self):
        qr_code = self.generate_qr_code(self.data)

        image = ImageQt((qr_code.get_image()))
        self.qr_code_lbl.setPixmap(QtGui.QPixmap.fromImage(image))

    def list_cameras(self) -> list[CameraInfo]:
        """Return cameras currently available through Qt Multimedia."""
        return [CameraInfo(device) for device in QMediaDevices.videoInputs()]

    def change_camera(self):
        button = self.sender()
        self.current_camera_info = button.camera_info

        self.start_camera(self.current_camera_info)

        self.enable_scanner_chckbx.setChecked(True)

    def search_for_cameras(self):
        print("Enumerating cameras...")
        cameras = self.list_cameras()

        if not cameras:
            self.stop_camera()
            self.current_camera_info = None
            print("No cameras found.")

        # Preserve the current camera if it still exists.
        if not self.current_camera_info and len(cameras) > 0:
            self.current_camera_info = cameras[0]
        self.update_camera_list(cameras)
        self.start_camera(self.current_camera_info)

    def start_camera(self, camera_info: CameraInfo):
        if not camera_info:
            return

        if self.camera and self.camera.cameraDevice().id() == camera_info.id:
            return
        self.stop_camera()

        print("Starting camera...")
        try:
            self.camera = QCamera(camera_info.device)

            self.capture_session.setCamera(self.camera)

            self.camera.errorOccurred.connect(self.on_camera_error)

            self.camera.start()
        except:
            print("FAILED")

    def stop_camera(self):
        if self.camera is not None:
            try:
                print("Stopping camera...")
                self.camera.stop()
                self.capture_session.setCamera(None)
                self.camera.deleteLater()
                self.camera = None
            except Exception as e:
                print(e)

    def pause_camera(self):
        self.camera.stop()

    def resume_camera(self):
        if self.camera:
            self.camera.start()

    def video_frame_to_cv(self, frame):
        if frame.isValid() is False:
            return None

        image = frame.toImage()

        if image.isNull():
            return None

        image = image.convertToFormat(QImage.Format.Format_RGBA8888)

        width = image.width()
        height = image.height()

        ptr = image.bits()
        ptr.setsize(image.sizeInBytes())

        array = np.frombuffer(
            ptr,
            dtype=np.uint8,
        ).reshape((height, width, 4))

        # QImage owns the memory, so make a copy before the QImage
        # can disappear.
        return cv2.cvtColor(
            array.copy(),
            cv2.COLOR_RGBA2BGR,
        )

    def on_video_frame(self, frame):
        if self.video_frame_lock.locked():
            return
        with self.video_frame_lock:
            self.resize_if_needed()

            if not self.is_scanning_enabled():
                return

            image = self.video_frame_to_cv(frame)

            if image is None:
                return

            with self.qr_code_lock:
                self.process_image(image)
            sleep(0.05)  # reduce CPU usage

    def update_camera_list(self, cameras: list[CameraInfo]):
        for radio_button in self.radio_buttons:
            radio_button.deleteLater()

        self.radio_buttons.clear()

        for cam_info in cameras:
            radio_button = QRadioButton(
                cam_info.name,
                self.available_cams_frame,
            )

            radio_button.camera_info = cam_info

            if self.current_camera_info and cam_info.id == self.current_camera_info.id:
                radio_button.setChecked(True)

            radio_button.clicked.connect(self.change_camera)

            self.left_frm_lyt.addWidget(radio_button)
            self.radio_buttons.append(radio_button)

    def process_image(self, image):
        result = qr_decoder(image)
        if result is not None:
            image = result["image"]
            data = result["data"].decode()
            with self.text_lock:
                if data != self.data:
                    self.data = data
                    self.update_text_sig.emit()
                    self.update_qr_code_sig.emit()
                    Thread(target=self.run_qr_actions, args=()).start()
        camera_image = convert_cv_qt(
            image,
            self.scanner_video_lbl.width() - 5,
            self.scanner_video_lbl.height() - 5,
        )
        self.scanner_video_lbl.setPixmap(camera_image)

        return result

    def run_qr_actions(self):
        # COPY
        try:
            # pyperclip.copy(self.data)
            self.copy_to_clipboard(self.data)
        except Exception as e:
            print(e)

        # WIFI analysis
        try:
            elements = [e.split(":") for e in self.data.split(";")]
            if (
                len(elements) > 2
                and elements[0][0] == "WIFI"
                and elements[0][1] == "S"
                and elements[1][0] == "T"
                and elements[2][0] == "P"
            ):
                ssid = elements[0][2]
                auth_type = elements[1][1]
                password = elements[2][1]

                try:
                    connect_to_wifi_pywifi(ssid, auth_type, password)
                except Exception:
                    # handling permission denied error on linux
                    if platform.system() == "Linux":
                        connect_to_wifi_dbus(ssid, auth_type, password)
        except Exception as e:
            import traceback

            traceback.print_exc()
            print(e)

        try:
            if is_website(self.data):
                webbrowser.open_new_tab(self.data)
        except Exception as e:
            print(e)

    def generate_qr_code(self, text):
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_L,
            box_size=3,
            border=10,  # number of pixels is  this * box_size
        )
        qr.add_data(text)  # give QRCode object our text to encode
        qr.make(fit=True)  # generate QR code from our text
        # we would like our QR code to be about as high as the camera image displayed
        desired_width = min(
            self.qr_code_inner_frm.height(),
            self.qr_code_inner_frm.width(),
        )
        self.qr_code_width_current = desired_width

        # if self.qr_code_width_desired != self.qr_code_width_current:
        #     self.resizeEvent()
        # get the number of squares along an edge of the QR code
        qr_height_squares = len(qr.get_matrix())
        # calculate how many pixels should be used to display one square of the QR code
        qr.box_size = max(1, int((desired_width - 30) / (qr_height_squares))) + 1
        return qr.make_image()  # generate and return QR code image

    def ask_load_qr_file(self, eventargs):
        scanner_active = self.is_scanning_enabled()
        if scanner_active:
            self.pause_camera()
        # Build the filter from the image formats supported by Qt.
        formats = [
            bytes(fmt).decode("ascii").lower()
            for fmt in QImageReader.supportedImageFormats()
        ]

        extensions = " ".join(f"*.{fmt}" for fmt in formats)

        filepath, _ = QFileDialog.getOpenFileName(
            parent=self,
            caption="Open QR Code Image",
            directory="",
            filter=f"Images ({extensions});;All Files (*)",
        )

        if not filepath:
            if scanner_active:
                self.resume_camera()
            return
        self.load_qr_file(filepath)

    def on_qr_file_edit(self, eventargs):
        filepath = self.loaded_qr_file_lndt.text()
        if filepath != self.loaded_qr_filepath:
            self.load_qr_file(filepath)

    def load_qr_file(self, filepath: str):
        if not (filepath and os.path.exists(filepath)):
            return

        self.loaded_qr_filepath = filepath

        self.enable_scanner_chckbx.setChecked(False)

        try:
            with Image.open(filepath) as image:
                # Convert formats/modes such as RGBA, palette, grayscale, etc.
                # into something pyzbar can reliably consume.
                _image = image.convert("RGB")
                image = np.array(_image)

        except (UnidentifiedImageError, OSError) as exc:
            QMessageBox.warning(
                self,
                "Unable to Read Image",
                f"The selected file could not be opened as an image:\n\n{exc}",
            )
            return

        except Exception as exc:
            QMessageBox.warning(
                self,
                "QR Code Error",
                f"The QR code could not be decoded:\n\n{exc}",
            )
            return
        with self.qr_code_lock:
            success = self.process_image(image)
            print("Loaded QR from Image File!")
            with self.text_lock:
                self.loaded_qr_file_lndt.setText(filepath)

        if success is None:
            QMessageBox.information(
                self,
                "QR Code",
                "No QR code was found in the selected image.",
            )
            return

    def save_qr_file(self, eventargs):
        """Saves the currently displayed QR-Code to a file,
        after opening a file dialog asking the user for the file path"""
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_L,
            box_size=10,
            border=5,  # number of pixels is  this * box_size
        )
        qr.add_data(self.data)  # give QRCode object our text to encode
        qr.make(fit=True)  # generate QR code from our text
        image = qr.make_image()  # generate and return QR code image

        scanner_active = self.is_scanning_enabled()
        if scanner_active:
            self.pause_camera()
        filepath, ok = QFileDialog.getSaveFileName(
            parent=self,
            caption="Save QR Code",
            directory="",
            filter=("Images (*.png)"),
        )
        if filepath:
            if filepath[-4:].lower() != ".png":
                filepath += ".png"
            print(f"Saving file: {filepath}")
            if not image.save(filepath, format="PNG"):
                print("Failed to save:", filepath)

        if scanner_active:
            self.resume_camera()

    def closeEvent(self, event):
        self.closing = True
        event.accept()

    def copy_to_clipboard(self, text: str):
        self.qapplication.clipboard().setText(text)

    def resize_if_needed(self):
        resize_needed = self.qr_code_width_desired != self.qr_code_width_current
        if not resize_needed:
            if self.layout_portrait:
                frame_width = self.get_frame_width()
                resize_needed = self.left_frm.width() != (frame_width)
            else:  # landscape layout
                frame_width = self.get_frame_width()
                resize_needed = self.left_frm.width() != (frame_width)
        if resize_needed:
            self.resizeEvent()

    def get_frame_width(self):
        if self.layout_portrait:
            frame_width = int(self.images_frm.width()) - 40
        else:  # landscape layout
            frame_width = int(self.images_frm.width() / 2) - 20
        return frame_width

    def resizeEvent(self, _=None):
        if self.closing:
            return
        self.text_txbx.setFixedHeight(self.height() // 6)

        if self.layout_portrait and self.width() > self.height() + 10:
            self.layout_portrait = False
        elif not self.layout_portrait and self.width() < self.height() - 10:
            self.layout_portrait = True

        if self.layout_portrait:
            frame_width = self.get_frame_width()
            self.left_frm.setFixedWidth(frame_width)
            self.qr_code_frm.setFixedHeight(int(self.height() / 3))
            if not self.right_frm_lyt.isEmpty():
                self.right_frm_lyt.removeWidget(self.qr_code_frm)
                self.left_frm_lyt.insertWidget(0, self.qr_code_frm)
                self.right_frm.setVisible(False)
        else:  # landscape layout
            frame_width = self.get_frame_width()
            self.left_frm.setFixedWidth(frame_width)
            self.right_frm.setFixedWidth(frame_width)
            if self.right_frm_lyt.isEmpty():
                self.left_frm_lyt.removeWidget(self.qr_code_frm)
                self.right_frm_lyt.addWidget(self.qr_code_frm)
                self.right_frm.setVisible(True)
            self.qr_code_frm.setFixedHeight(int(self.right_frm.height() - 40))

        qr_code_width = min(
            self.qr_code_inner_frm.width(), self.qr_code_inner_frm.height()
        )
        border = 0
        self.qr_crop_frm.setFixedWidth(qr_code_width - border)
        self.qr_crop_frm.setFixedHeight(qr_code_width - border)
        self.qr_code_lbl.setFixedWidth = qr_code_width - border
        self.qr_code_lbl.setFixedHeight(qr_code_width - border)
        self.save_qr_btn.setFixedWidth(qr_code_width - border)
        self.qr_code_width_desired = qr_code_width
        if self.qr_code_width_desired != self.qr_code_width_current:
            self.update_qr_code_sig.emit()


def convert_cv_qt(cv_img, width, height):
    """Convert from an opencv image to QPixmap"""
    rgb_image = cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB)
    h, w, ch = rgb_image.shape
    bytes_per_line = ch * w
    convert_to_Qt_format = QtGui.QImage(
        rgb_image.data, w, h, bytes_per_line, QtGui.QImage.Format.Format_RGB888
    )
    p = convert_to_Qt_format.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatio)
    return QPixmap.fromImage(p)


def is_website(text):
    return text.startswith("https://") or text.startswith("http://")


def get_camera_name(camera_index):
    if platform.system() == "Linux":
        return ""
    else:
        return ""


def main():
    app = QApplication(sys.argv)
    main = ScanGen(app)
    main.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
