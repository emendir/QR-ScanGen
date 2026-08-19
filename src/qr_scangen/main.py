from .wifi_utils import connect_to_wifi_dbus, connect_to_wifi_pywifi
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


@dataclass
class CameraInfo:
    """Structure to store info about a camera."""

    port: int
    name: str
    width: int
    height: int
    fps: int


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
    search_for_cameras_sig = pyqtSignal()
    update_camera_list_sig = pyqtSignal(list)

    current_camera_info: CameraInfo | None = None
    radio_buttons: list[QRadioButton] = []
    closing = False

    def __init__(self, app: QApplication):
        self.qapplication = app
        self.testing_camera_ports = Lock()
        self.text_lock = Lock()
        self.qr_code_width = 0

        super(ScanGen, self).__init__()
        self.setupUi(self)
        bundle_dir = getattr(
            sys, "_MEIPASS", os.path.abspath(os.path.dirname(__file__))
        )
        self.setWindowIcon(QtGui.QIcon(os.path.join(bundle_dir, "Icon.svg")))
        self.setWindowTitle("QR ScanGen")
        self.layed_out_vertically = False
        self.camera_initialised = Event()
        self.update_text_sig.connect(self.update_text)
        self.update_qr_code_sig.connect(self.sig_update_qr_code)
        self.search_for_cameras_sig.connect(self.search_for_cameras)
        self.update_camera_list_sig.connect(self.udpate_camera_list)
        self.text_txbx.textChanged.connect(self.text_changed)
        self.qr_code_lbl.mousePressEvent = self.save_qr_file
        self.save_qr_btn.clicked.connect(self.save_qr_file)
        self.load_qr_btn.clicked.connect(self.ask_load_qr_file)
        self.loaded_qr_file_lndt.textChanged.connect(self.on_qr_file_edit)

        Thread(target=self.run_scanner, args=()).start()
        # self.search_for_cameras_sig.emit()
        print("ready")

    def text_changed(self, _=None):
        if self.text_txbx.toPlainText() != self.data:
            with self.text_lock:
                self.data = self.text_txbx.toPlainText()
                self.update_qr_code_sig.emit()

    def copy_to_clipboard(self, text: str):
        self.qapplication.clipboard().setText(text)

    def resizeEvent(self, _=None):
        if self.closing:
            return
        self.update_qr_code()
        self.text_txbx.setFixedHeight(self.height() // 6)

        if self.width() < self.height() - 10:
            frame_width = int(self.images_frm.width()) - 60
            self.left_frm.setFixedWidth(frame_width)
            self.qr_code_frm.setFixedHeight(int(self.height() / 3))
            # portrait layout
            self.layed_out_vertically = True
            if not self.right_frm_lyt.isEmpty():
                self.right_frm_lyt.removeWidget(self.qr_code_frm)
                self.left_frm_lyt.insertWidget(0, self.qr_code_frm)
                self.right_frm.setVisible(False)
        elif self.width() > self.height() + 10:
            # landscape layout
            frame_width = int(self.images_frm.width() / 2) - 30
            self.left_frm.setFixedWidth(frame_width)
            self.right_frm.setFixedWidth(frame_width)
            self.layed_out_vertically = False
            if self.right_frm_lyt.isEmpty():
                self.left_frm_lyt.removeWidget(self.qr_code_frm)
                self.right_frm_lyt.addWidget(self.qr_code_frm)
                self.right_frm.setVisible(True)
            self.qr_code_frm.setFixedHeight(int(self.right_frm.height() - 10))

        qr_code_width = (
            min(self.qr_code_inner_frm.width(), self.qr_code_inner_frm.height()) - 10
        )
        self.qr_crop_frm.setFixedWidth(qr_code_width)
        self.qr_crop_frm.setFixedHeight(qr_code_width)
        self.qr_code_lbl.setFixedWidth = qr_code_width
        self.qr_code_lbl.setFixedHeight(qr_code_width)
        self.save_qr_btn.setFixedWidth(qr_code_width)

    def sig_update_qr_code(self):
        self.update_qr_code()
        self.resizeEvent()

    def update_qr_code(self):
        qr_code = self.generate_qr_code(self.data)

        image = ImageQt((qr_code.get_image()))
        self.qr_code_width = image.width()
        self.qr_code_lbl.setPixmap(QtGui.QPixmap.fromImage(image))

    def update_text(self):
        self.text_txbx.setPlainText(self.data)

    def list_camera_ports(self) -> list[CameraInfo]:
        """
        Test the ports and returns a tuple with the available ports and the ones that are working.
        """
        non_working_ports: list[int] = []
        available_cameras: list[CameraInfo] = []

        # iterate through ports starting at 0.
        # if there are more than 5 non working ports stop the testing.
        dev_port = 0
        while len(non_working_ports) < 6:
            self.update_qr_code_sig.emit()  # force resize window on startup
            if self.current_camera_info and dev_port == self.current_camera_info.port:
                available_cameras.append(self.current_camera_info)
            else:
                camera = cv2.VideoCapture(dev_port)
                if camera.isOpened():
                    is_reading, img = camera.read()
                    w = camera.get(3)
                    h = camera.get(4)
                    if is_reading:
                        width = int(camera.get(cv2.CAP_PROP_FRAME_WIDTH))
                        height = int(camera.get(cv2.CAP_PROP_FRAME_HEIGHT))
                        fps = camera.get(cv2.CAP_PROP_FPS)
                        camera_name = get_camera_name(dev_port)

                        camera_info = CameraInfo(
                            port=dev_port,
                            name=camera_name,
                            width=width,
                            height=height,
                            fps=fps,
                        )
                        available_cameras.append(camera_info)

                else:
                    non_working_ports.append(dev_port)
                camera.release()
            dev_port += 1
        if (
            not self.current_camera_info and available_cameras
        ):  # if Scanner currently doesn't know which camera to use
            self.current_camera_info = available_cameras[0]
        return available_cameras

    def change_camera(self, e):
        self.current_camera_info = self.sender().camera_info
        self.enable_scanner_chckbx.setChecked(True)

    def search_for_cameras(self):
        if self.testing_camera_ports.locked():
            return

        def _search_for_cameras():
            if self.testing_camera_ports.locked():
                return
            with self.testing_camera_ports:
                working_cameras = self.list_camera_ports()
                self.update_camera_list_sig.emit(working_cameras)

        Thread(target=_search_for_cameras, args=()).start()

    def udpate_camera_list(self, working_cameras: list[CameraInfo]):
        for radio_button in self.radio_buttons:
            try:
                radio_button.deleteLater()
            except:
                pass
        for cam_info in working_cameras:
            label = f"{cam_info.port} {cam_info.name}"
            radio_button = QRadioButton(label, self.available_cams_frame)
            radio_button.camera_info = cam_info
            if (
                self.current_camera_info
                and cam_info.port == self.current_camera_info.port
            ):
                radio_button.setChecked(True)
            radio_button.clicked.connect(self.change_camera)
            self.left_frm_lyt.addWidget(radio_button)
            self.radio_buttons.append(radio_button)

    def run_scanner(self):
        # camera usage session loop (new iteration only when user changes camera)
        while True:
            if self.closing:
                return
            if not self.enable_scanner_chckbx.isChecked():
                self.scanner_video_lbl.clear()
                sleep(0.1)
                continue
            self.search_for_cameras_sig.emit()
            while self.current_camera_info is None:
                time.sleep(1)
                print("Waiting for cameras...")
                self.search_for_cameras_sig.emit()
            print(f"Got camera: {self.current_camera_info.port}")
            current_camera_port = copy.deepcopy(self.current_camera_info.port)
            cap = cv2.VideoCapture(current_camera_port)

            try:
                while (
                    not self.closing
                    and current_camera_port == self.current_camera_info.port
                    and self.enable_scanner_chckbx.isChecked()
                ):
                    ret, frame = cap.read()
                    result = qr_decoder(frame)
                    if result is not None:
                        frame = result["image"]
                        data = result["data"].decode()
                        with self.text_lock:
                            if data != self.data:
                                self.data = data
                                self.update_text_sig.emit()
                                self.update_qr_code_sig.emit()
                                Thread(target=self.run_qr_actions, args=()).start()
                    camera_image = convert_cv_qt(
                        frame,
                        self.scanner_video_lbl.width() - 5,
                        self.scanner_video_lbl.height() - 5,
                    )
                    self.scanner_video_lbl.setPixmap(camera_image)
                    if not self.camera_initialised.is_set():
                        self.camera_initialised.set()
                        self.resizeEvent()

                    # code = cv2.waitKey(10)
                    # if code == ord('q'):
                    #     cap.release()
                    #
                    #     break
            except Exception as error:
                print(error)
                if self.current_camera_info:
                    print(f"Error working with camera {self.current_camera_info.port}")
                else:
                    print("Error while camera off.")

                self.scanner_video_lbl.clear()
                self.current_camera_info = None
                # self.search_for_cameras_sig.emit()
                # while self.current_camera_info is None:
                #     time.sleep(0.1)

                # self.search_for_cameras()
            finally:
                cap.release()
            if self.closing:
                return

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
            border=5,  # number of pixels is  this * box_size
        )
        qr.add_data(text)  # give QRCode object our text to encode
        qr.make(fit=True)  # generate QR code from our text
        # we would like our QR code to be about as high as the camera image displayed
        if self.camera_initialised.is_set():
            desired_height = (
                min(
                    self.qr_code_inner_frm.height(),
                    self.qr_code_inner_frm.width(),
                )
                - 2
            )
        else:
            desired_height = 300
        # get the number of squares along an edge of the QR code
        qr_height_squares = len(qr.get_matrix())
        # calculate how many pixels should be used to display one square of the QR code
        qr.box_size = max(1, int((desired_height) / (qr_height_squares))) + 1
        # diff = desired_height - (qr_height_squares) * qr.box_size
        # qr.border += int(diff / qr.box_size)
        return qr.make_image()  # generate and return QR code image

    def ask_load_qr_file(self, eventargs):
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
            return
        self.load_qr_file(filepath)

    def on_qr_file_edit(self, eventargs):
        if not self.text_lock.locked():
            self.load_qr_file(self.loaded_qr_file_lndt.text())

    def load_qr_file(self, filepath: str):
        if not (filepath and os.path.exists(filepath)):
            return

        self.enable_scanner_chckbx.setChecked(False)

        try:
            with Image.open(filepath) as image:
                # Convert formats/modes such as RGBA, palette, grayscale, etc.
                # into something pyzbar can reliably consume.
                image = image.convert("RGB")

                results = decode(image)

                qr_result = next(
                    (obj for obj in results if obj.type == "QRCODE"),
                    None,
                )

                if qr_result is None:
                    QMessageBox.information(
                        self,
                        "QR Code",
                        "No QR code was found in the selected image.",
                    )
                    return

                data = qr_result.data.decode(
                    "utf-8",
                    errors="replace",
                )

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
        print("Loaded QR from Image File!")

        with self.text_lock:
            if data != self.data:
                self.data = data
                self.update_text_sig.emit()
                self.update_qr_code_sig.emit()
                Thread(target=self.run_qr_actions, args=()).start()
            self.loaded_qr_file_lndt.setText(filepath)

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

    def closeEvent(self, event):
        self.closing = True
        event.accept()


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
