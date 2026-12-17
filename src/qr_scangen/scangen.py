import os
from PyQt6.QtCore import QByteArray, QElapsedTimer, pyqtSignal, pyqtSlot
import platform
import sys
import webbrowser

import qrcode
from PyQt6 import QtGui
from PyQt6.QtCore import (
    QSize,
    QRunnable,
    QSignalBlocker,
    QThread,
    QThreadPool,
    QTimer,
    Qt,
)
from PyQt6.QtGui import QImage, QImageReader, QPixmap
from PyQt6.QtMultimedia import (
    QCamera,
    QCameraDevice,
    QMediaCaptureSession,
    QMediaDevices,
    QVideoSink,
)
from PyQt6.QtWidgets import (
    QApplication,
    QDockWidget,
    QFileDialog,
    QMainWindow,
    QMessageBox,
    QRadioButton,
    QToolButton,
)
from PyQt6.uic import loadUiType

from .config import Config
from .frame_worker import FrameWorker, build_display, decode_image
from .imaging import qr_matrix_to_qimage, build_qr_code
from .settings_panel import SettingsPanel, get_gear_icon
from .ui_theme import (
    apply_application_font,
    heading_font,
    style_body,
    style_button,
    style_heading,
)
from .wifi_utils import connect_to_wifi_dbus, connect_to_wifi_pywifi

if __file__ and os.path.exists(__file__):
    os.chdir(os.path.dirname(__file__))


from dataclasses import dataclass

# How long to wait after the last keystroke or resize before regenerating the
# QR code. Keeps typing and window dragging smooth.
QR_REFRESH_DELAY_MS = 30

# Additional delay between processing camera frames for CPU usage throttling.
# (pause between result end of one processing and start of next)
DECODE_INTERVAL_MS = 50  # valua >= 0

# Give Wayland compositors a moment to deliver the clipboard selection offer
# after the window is shown or activated.
CLIPBOARD_ACTIVATION_DELAY_MS = 100

# Delay before checking whether a clipboard write was accepted.
CLIPBOARD_VERIFY_DELAY_MS = 100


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
    def key(self) -> str:
        """Stable string identifier used in persisted configuration."""
        return self.id.hex()

    @property
    def resolution(self):
        # Useful if you want to display supported resolutions.
        return self.device.videoFormats()


abs_dir = os.path.join(os.path.abspath(os.path.dirname(__file__)))
if os.path.exists(os.path.join(abs_dir, "main_gui.ui")):
    os.chdir(abs_dir)
    Ui_MainWindow, QMainWindow = loadUiType("main_gui.ui")
else:
    from .main_gui import Ui_MainWindow


class ScanGen(QMainWindow, Ui_MainWindow):
    """QR-ScanGen application QMainWindow class.

    In addition to the GUI, coordinates QR scanning.

    The GUI Thread owns QCamera, which sends frames to self.worker_thread
    for processing.
    """

    frame_ready = pyqtSignal(QImage, int, int, int)

    radio_buttons: list[QRadioButton] = []
    closing = False

    def __init__(self, app: QApplication):
        self.qapplication = app
        self.data = ""
        self.layout_portrait = False

        apply_application_font(app)
        super(ScanGen, self).__init__()
        self.config = Config.load()
        self.setupUi(self)
        self._apply_ui_fonts()
        if self.config.ui.window_geometry:
            try:
                self.restoreGeometry(
                    QByteArray.fromBase64(
                        self.config.ui.window_geometry.encode("ascii")
                    )
                )
            except Exception as e:
                print(f"Could not restore window geometry: {e}")
        bundle_dir = getattr(
            sys, "_MEIPASS", os.path.abspath(os.path.dirname(__file__))
        )
        self.setWindowIcon(QtGui.QIcon(os.path.join(bundle_dir, "Icon.svg")))
        self.setWindowTitle("QR ScanGen")
        self._setup_settings_dock()
        self.text_txbx.textChanged.connect(self.text_changed)
        self.qr_code_lbl.mousePressEvent = self.save_qr_file
        self.save_qr_btn.clicked.connect(self.save_qr_file)
        self.load_qr_btn.clicked.connect(self.ask_load_qr_file)
        self.loaded_qr_file_lndt.textChanged.connect(self.on_qr_file_edit)
        self.enable_scanner_chckbx.setChecked(self.config.ui.scanner_enabled)
        self.enable_scanner_chckbx.checkStateChanged.connect(self.on_checkbox_changed)
        self.loaded_qr_filepath = ""

        # Debounce machinery for QR regeneration,
        # avoiding immediate regeneration per keystroke and resize event.
        self.qr_refresh_timer = QTimer(self)
        self.qr_refresh_timer.setSingleShot(True)
        self.qr_refresh_timer.setInterval(QR_REFRESH_DELAY_MS)
        self.qr_refresh_timer.timeout.connect(self.refresh_qr_code)
        # stores QR-data and QR-Code size, for determing QR regeneration need
        self._qr_cache_key: tuple[str, float] | None = None

        # Separate thread for processing frames.
        self.worker_thread = QThread(self)
        self.worker = FrameWorker()
        self.worker.moveToThread(self.worker_thread)
        self.frame_ready.connect(self.worker.process)
        self.worker.result_ready.connect(self.on_frame_processed)
        self.worker_thread.start()

        # Machinery to avoid sending frames to worker too often
        self._decode_pending = False  # whether a frame is currently being processed
        self._generation = 0  # track state, detect outdated processing results
        # manage delays between frame processing
        # (pause between result end of one processing and start of next)
        self._since_last_decode = QElapsedTimer()
        self._since_last_decode.start()

        # Qt Camera Interface
        self.media_devices = QMediaDevices()
        self.capture_session = QMediaCaptureSession()
        self.video_sink = QVideoSink()

        self.capture_session.setVideoSink(self.video_sink)
        self.video_sink.videoFrameChanged.connect(self.on_video_frame)

        # object for keeping track of user-selected camera
        self.current_camera_info: CameraInfo | None = None
        # Qt camera interface object
        self.camera: QCamera | None = None

        # Camera list changes when devices are plugged/unplugged.
        self._previous_cam_ids: set[str] | None = None
        self.media_devices.videoInputsChanged.connect(self.search_for_cameras)
        self.search_for_cameras()

        app.aboutToQuit.connect(self.shutdown)

        # mainly needed to set layout on first startup
        self.check_layout_timer = QTimer(self)
        self.check_layout_timer.setInterval(QR_REFRESH_DELAY_MS)
        self.check_layout_timer.timeout.connect(self.relayout_if_needed)
        self.check_layout_timer.start()

        # Clipboard integration. The last-seen value filters out our own
        # clipboard writes and repeated or stale clipboard offers (notably on
        # Wayland when the window is activated).
        self._last_clipboard_text: str | None = None
        self._pending_clipboard_push: str | None = None
        self._writing_clipboard = False
        self._clipboard_activation_connected = False
        self._clipboard_data_connected = False
        self.clipboard_sync_timer = QTimer(self)
        self.clipboard_sync_timer.setSingleShot(True)
        self.clipboard_sync_timer.setInterval(CLIPBOARD_ACTIVATION_DELAY_MS)
        self.clipboard_sync_timer.timeout.connect(self.sync_from_clipboard)
        self.clipboard_verify_timer = QTimer(self)
        self.clipboard_verify_timer.setSingleShot(True)
        self.clipboard_verify_timer.setInterval(CLIPBOARD_VERIFY_DELAY_MS)
        self.clipboard_verify_timer.timeout.connect(self.verify_clipboard_push)
        if self.config.clipboard.update_from_clipboard:
            self._ensure_clipboard_connection()
            self.sync_from_clipboard()
        self.text_txbx.setFocus()

        print("ready")

    def is_scanning_enabled(self) -> bool:
        """Check whether we should be currently scanning with the camera."""
        return self.enable_scanner_chckbx.isChecked()

    def on_checkbox_changed(self, e):
        print("Checkbox changed.")
        self._generation += 1
        enabled = self.is_scanning_enabled()
        if self.config.ui.scanner_enabled != enabled:
            self.config.ui.scanner_enabled = enabled
            self.config.save()
        if not enabled:
            self.scanner_video_lbl.clear()
            self.stop_camera()
        else:
            self.search_for_cameras()

    def _apply_ui_fonts(self):
        """Apply the shared typography/sizing scheme to the main window."""
        style_heading(self.label)
        self.label.setMaximumHeight(16777215)
        style_button(self.load_qr_btn)
        style_button(self.save_qr_btn)
        style_body(self.enable_scanner_chckbx)
        style_body(self.loaded_qr_file_lndt)
        style_body(self.text_txbx)

    # ------------------------------------------------------------------
    # Settings sidebar
    # ------------------------------------------------------------------

    def _setup_settings_dock(self):
        """Create the hidden-by-default settings dock and its toggle button."""
        self.settings_dock = QDockWidget("Settings", self)
        self.settings_dock.setObjectName("settingsDock")
        self.settings_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetClosable
            | QDockWidget.DockWidgetFeature.DockWidgetMovable
        )
        self.settings_panel = SettingsPanel(self.config, self.settings_dock)
        self.settings_dock.setWidget(self.settings_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.settings_dock)
        self.settings_dock.hide()

        self.settings_panel.clipboard_changed.connect(
            self.on_settings_clipboard_changed
        )
        self.settings_panel.camera_settings_changed.connect(
            self.on_settings_camera_changed
        )
        self.settings_panel.settings_reset.connect(self.on_settings_reset)

        self.settings_toggle_button = QToolButton(self)
        self.settings_toggle_button.setCheckable(True)
        self.settings_toggle_button.setAutoRaise(True)
        self.settings_toggle_button.setToolTip("Settings")
        self.settings_toggle_button.setIconSize(QSize(22, 22))
        gear_icon = get_gear_icon()
        if gear_icon.isNull():
            self.settings_toggle_button.setText("⚙")
            self.settings_toggle_button.setToolButtonStyle(
                Qt.ToolButtonStyle.ToolButtonTextOnly
            )
            self.settings_toggle_button.setFont(
                heading_font(1, self.settings_toggle_button.font())
            )
        else:
            self.settings_toggle_button.setIcon(gear_icon)
        self.settings_toggle_button.clicked.connect(self.set_settings_dock_visible)
        self.menubar.setCornerWidget(
            self.settings_toggle_button, Qt.Corner.TopRightCorner
        )
        self.settings_dock.visibilityChanged.connect(
            self.on_settings_dock_visibility_changed
        )

    def set_settings_dock_visible(self, visible: bool):
        self.settings_dock.setVisible(bool(visible))

    def on_settings_dock_visibility_changed(self, visible: bool):
        if hasattr(self, "settings_toggle_button"):
            with QSignalBlocker(self.settings_toggle_button):
                self.settings_toggle_button.setChecked(visible)

    def refresh_settings_panel(self, cameras: list[CameraInfo] | None = None):
        """Sync the settings panel with current cameras / active camera."""
        if not hasattr(self, "settings_panel"):
            return
        if cameras is None:
            cameras = self.list_cameras()
        available = [(cam.key, cam.name) for cam in cameras]
        active_id = self.current_camera_info.key if self.current_camera_info else None
        self.settings_panel.update_cameras(available, active_id)

    def on_settings_clipboard_changed(self):
        if not self.config.clipboard.push_to_clipboard:
            self._clear_pending_clipboard_push()
        self._ensure_clipboard_connection()

    def on_settings_camera_changed(self):
        self.search_for_cameras()

    def on_settings_reset(self):
        self._ensure_clipboard_connection()
        enabled = self.config.ui.scanner_enabled
        with QSignalBlocker(self.enable_scanner_chckbx):
            self.enable_scanner_chckbx.setChecked(enabled)
        if enabled:
            self.search_for_cameras()
        else:
            self.scanner_video_lbl.clear()
            self.stop_camera()
            self.refresh_settings_panel()
        self.settings_panel.refresh_from_config()

    # ------------------------------------------------------------------
    # Text and QR code generation
    # ------------------------------------------------------------------

    def text_changed(self, _=None):
        """Eventhandler for edits to the QR data text box."""
        if self.text_txbx.toPlainText() != self.data:
            self.data = self.text_txbx.toPlainText()
            self._clear_pending_clipboard_push()
            self.qr_refresh_timer.start()

    def set_qr_data(self, data: str):
        """Set the QR payload and refresh the UI immediately."""
        self.data = data
        self._clear_pending_clipboard_push()

        # Blocking the signal stops setPlainText from bouncing back through
        # text_changed.
        with QSignalBlocker(self.text_txbx):
            self.text_txbx.setPlainText(data)

        self.refresh_qr_code()

    def refresh_qr_code(self):
        """Regenerate the displayed QR code, unless nothing relevant changed."""
        size = min(
            self.qr_code_inner_frm.height(),
            self.qr_code_inner_frm.width(),
        )
        cache_key = (self.data, size)
        if cache_key == self._qr_cache_key:
            return
        self._qr_cache_key = cache_key

        qr = build_qr_code(self.data)
        image = qr_matrix_to_qimage(qr.get_matrix(), size)
        self.qr_code_lbl.setPixmap(QPixmap.fromImage(image))

    # ------------------------------------------------------------------
    # Cameras
    # ------------------------------------------------------------------

    def list_cameras(self) -> list[CameraInfo]:
        """Get the cameras currently available through Qt Multimedia."""
        return [CameraInfo(device) for device in QMediaDevices.videoInputs()]

    def search_for_cameras(self):
        """Start a camera after searching availability and updating GUI."""
        print("Enumerating cameras...")
        cameras = self.list_cameras()
        available = [(cam.key, cam.name) for cam in cameras]
        _new_ids, changed = self.config.sync_cameras(available)

        # Detect cameras attached since the previous enumeration. Skip on the
        # first enumeration so startup selection follows startup_priority.
        if self._previous_cam_ids is None:
            newly_attached = []
        else:
            newly_attached = [
                cam.key for cam in cameras if cam.key not in self._previous_cam_ids
            ]
        self._previous_cam_ids = {cam.key for cam in cameras}

        by_key = {cam.key: cam for cam in cameras}
        current_id = self.current_camera_info.key if self.current_camera_info else None
        target_id = self.config.select_camera(available, current_id, newly_attached)
        target = by_key.get(target_id) if target_id else None

        if target is None:
            self.stop_camera()
            self.current_camera_info = None
            if not cameras:
                print("No cameras found.")
        else:
            self.current_camera_info = target

        if changed:
            self.config.save()

        self.update_camera_list(cameras)
        self.start_camera(self.current_camera_info)
        self.refresh_settings_panel(cameras)

    def change_camera(self):
        """Eventhandler for user selecting a camera radio button"""
        button = self.sender()
        self.current_camera_info = button.camera_info

        self.start_camera(self.current_camera_info)
        self.refresh_settings_panel()

        self.enable_scanner_chckbx.setChecked(True)

    def start_camera(self, camera_info: CameraInfo | None):
        """Start scanning using the given camera."""
        if not camera_info:
            return

        if self.camera and self.camera.cameraDevice().id() == camera_info.id:
            self._record_last_used(camera_info.key)
            return
        self.stop_camera()

        print("Starting camera...")
        try:
            self._generation += 1
            self.camera = QCamera(camera_info.device)

            self.capture_session.setCamera(self.camera)

            self.camera.errorOccurred.connect(self.on_camera_error)

            self.camera.start()
            self._record_last_used(camera_info.key)
        except Exception as e:
            print("FAILED:", e)

    def _record_last_used(self, cam_key: str):
        """Persist the last successfully used camera identifier."""
        if self.config.cameras.last_used_cam != cam_key:
            self.config.cameras.last_used_cam = cam_key
            self.config.save()

    def stop_camera(self):
        """Stop scanning with the camera."""
        if self.camera is not None:
            try:
                print("Stopping camera...")
                self._generation += 1
                self.camera.stop()
                self.capture_session.setCamera(None)
                self.camera.deleteLater()
                self.camera = None
            except Exception as e:
                print(e)

    def pause_camera(self):
        """Pause scanning and camera usage, remaining ready to resume."""
        if self.camera:
            self.camera.stop()

    def resume_camera(self):
        """Resume scanning after having paused."""
        if self.camera:
            self.camera.start()

    def on_camera_error(self, *args, **kwargs):
        """Eventhandler for camera errors."""
        print("CAMERA ERROR:")
        for arg in args:
            print(arg)
        for key, value in kwargs.items():
            print(key)
            print(value)
        print("")

    def update_camera_list(self, cameras: list[CameraInfo]):
        """Update GUI radio buttons for user camera selection."""
        for radio_button in self.radio_buttons:
            radio_button.deleteLater()

        self.radio_buttons.clear()

        for cam_info in cameras:
            radio_button = QRadioButton(
                cam_info.name,
                self.available_cams_frame,
            )
            style_body(radio_button)

            radio_button.camera_info = cam_info

            if self.current_camera_info and cam_info.id == self.current_camera_info.id:
                radio_button.setChecked(True)

            radio_button.clicked.connect(self.change_camera)

            self.left_frm_lyt.addWidget(radio_button)
            self.radio_buttons.append(radio_button)

    # ------------------------------------------------------------------
    # Frame pipeline
    # ------------------------------------------------------------------

    def on_video_frame(self, frame):
        """Hand the frame to the worker thread or drop frame.

        This runs in the Qt event loop, so it must stay cheap: no decoding,
        no relayout.
        """
        # drop frame if an older frame is still being processed
        if self.closing or self._decode_pending:
            return
        if self._since_last_decode.elapsed() < DECODE_INTERVAL_MS:
            return
        if not self.is_scanning_enabled() or not frame.isValid():
            return

        image = frame.toImage()
        if image.isNull():
            return

        # Detach from the video frame's mapped buffer before the image
        # crosses a thread boundary.
        image = image.copy()

        self._decode_pending = True
        self.frame_ready.emit(
            image,
            self.scanner_video_lbl.width() - 5,
            self.scanner_video_lbl.height() - 5,
            self._generation,
        )

    @pyqtSlot(QImage, object, int)
    def on_frame_processed(self, image: QImage, data, generation: int):
        """Handle result of analysed frame from from worker thread."""
        self._decode_pending = False
        self._since_last_decode.restart()

        if self.closing or generation != self._generation:
            return  # stale: the camera or the checkbox changed meanwhile
        if not self.is_scanning_enabled():
            return

        self.scanner_video_lbl.setPixmap(QPixmap.fromImage(image))

        self.apply_scanned_data(data)

    def apply_scanned_data(self, data: str):
        """Adopt a freshly scanned payload."""
        if data is None or data == self.data:
            return
        self.set_qr_data(data)
        if not self.isActiveWindow():
            self.claim_focus()
        self.push_to_clipboard(data)

        # Everything else is slow and Qt-free, so it goes to the thread pool.
        QThreadPool.globalInstance().start(QrActionsRunnable(data))

    # ------------------------------------------------------------------
    # File load / save
    # ------------------------------------------------------------------

    def ask_load_qr_file(self, eventargs=None):
        """Allow user to select file for loading."""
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

    def on_qr_file_edit(self, eventargs=None):
        """Handle edits to loaded QR file text box."""
        filepath = self.loaded_qr_file_lndt.text()
        if filepath != self.loaded_qr_filepath:
            self.load_qr_file(filepath)

    def load_qr_file(self, filepath: str):
        """Load and process the given image file."""
        if not (filepath and os.path.exists(filepath)):
            return

        self.loaded_qr_filepath = filepath

        self.enable_scanner_chckbx.setChecked(False)

        image = QImage(filepath)
        if image.isNull():
            QMessageBox.warning(
                self,
                "Unable to Read Image",
                f"The selected file could not be opened as an image:\n\n{filepath}",
            )
            return

        # A one-shot, user-initiated decode: cheap enough to do inline rather
        # than round-tripping through the worker thread.
        symbol, scale = decode_image(image)
        display = build_display(
            image,
            self.scanner_video_lbl.width() - 5,
            self.scanner_video_lbl.height() - 5,
            symbol,
            scale,
        )
        self.scanner_video_lbl.setPixmap(QPixmap.fromImage(display))

        with QSignalBlocker(self.loaded_qr_file_lndt):
            self.loaded_qr_file_lndt.setText(filepath)

        if symbol is None:
            QMessageBox.information(
                self,
                "QR Code",
                "No QR code was found in the selected image.",
            )
            return

        print("Loaded QR from Image File!")
        data = symbol.data.decode(errors="replace")
        if data != self.data:
            self.apply_scanned_data(data)

    def save_qr_file(self, eventargs=None):
        """Offer user to save the currently displayed QR-Code to a file."""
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

    # ------------------------------------------------------------------
    # Lifecycle and layout
    # ------------------------------------------------------------------

    def showEvent(self, event):
        super().showEvent(event)
        handle = self.windowHandle()
        if handle is not None and not self._clipboard_activation_connected:
            handle.activeChanged.connect(self.on_window_active_changed)
            self._clipboard_activation_connected = True
        # Retry after showing as well: on Wayland the window may already be
        # active here, without emitting activeChanged again.
        if self.config.clipboard.update_from_clipboard:
            self.clipboard_sync_timer.start()

    def on_window_active_changed(self):
        if not self.isActiveWindow():
            return
        if self.config.clipboard.update_from_clipboard:
            self.clipboard_sync_timer.start()
            return
        pending = self._pending_clipboard_push
        if pending is not None and pending == self.data:
            self._attempt_clipboard_push(pending)

    def on_clipboard_data_changed(self):
        # On Wayland, clipboard events are only authoritative while focused.
        # An unfocused write is rejected by the compositor and Qt then emits
        # dataChanged with the previous clipboard value; ignore such stale
        # events (activation sync will re-check once focused).
        if self._writing_clipboard:
            return
        if self.is_wayland() and not self.isActiveWindow():
            return
        if self._pending_clipboard_push is not None:
            # Confirmation of our own writes happens through the verify timer,
            # which runs after any deferred Wayland cancellation events.
            return
        self.sync_from_clipboard()

    def sync_from_clipboard(self):
        """Adopt clipboard text if it changed externally.

        Also used for startup capture and as a Wayland activation retry.
        Empty or non-text clipboard content is ignored so it does not clear
        the current QR data. A pending local push takes precedence over the
        clipboard until it is confirmed on the clipboard.
        """
        if self.closing or not self.config.clipboard.update_from_clipboard:
            return
        pending = self._pending_clipboard_push
        if pending is not None:
            if pending != self.data or not self.config.clipboard.push_to_clipboard:
                self._clear_pending_clipboard_push()
            else:
                data = self.paste_from_clipboard()
                if data == pending:
                    self._confirm_clipboard_push(pending)
                else:
                    self._attempt_clipboard_push(pending)
                return

        data = self.paste_from_clipboard()
        if not data:
            return
        if data == self._last_clipboard_text:
            return
        self._last_clipboard_text = data
        if data == self.data:
            return
        self.set_qr_data(data)

    def closeEvent(self, event):
        self._save_window_geometry()
        self.shutdown()
        event.accept()

    def _save_window_geometry(self):
        try:
            geometry = bytes(self.saveGeometry().toBase64()).decode("ascii")
            if self.config.ui.window_geometry != geometry:
                self.config.ui.window_geometry = geometry
                self.config.save()
        except Exception as e:
            print(f"Could not save window geometry: {e}")

    def shutdown(self):
        """Tear down the camera and the worker thread. Idempotent.

        Also wired to QApplication.aboutToQuit, so the worker thread is joined
        even when the app exits without a closeEvent.
        """
        if self.closing:
            return
        self.closing = True
        self.qr_refresh_timer.stop()
        self.clipboard_sync_timer.stop()
        self.clipboard_verify_timer.stop()

        try:
            self.video_sink.videoFrameChanged.disconnect(self.on_video_frame)
        except TypeError:
            pass  # already disconnected

        self.stop_camera()

        self.worker_thread.quit()
        self.worker_thread.wait(2000)
        QThreadPool.globalInstance().waitForDone(1000)

    def _ensure_clipboard_connection(self):
        """Connect clipboard change notifications if not connected yet."""
        if (
            self.config.clipboard.update_from_clipboard
            and not self._clipboard_data_connected
        ):
            self.qapplication.clipboard().dataChanged.connect(
                self.on_clipboard_data_changed
            )
            self._clipboard_data_connected = True

    def is_wayland(self) -> bool:
        return self.qapplication.platformName().startswith("wayland")

    def can_push_to_clipboard(self) -> bool:
        """Whether the platform allows writing the clipboard right now.

        Wayland only lets the focused client set the selection. Attempting it
        while unfocused causes Qt to lose ownership and report the old
        clipboard contents as changed, which would fight with scanned data.
        """
        return not self.is_wayland() or self.isActiveWindow()

    def claim_focus(self):
        """Best-effort request to focus the window (Wayland may decline)."""
        self.raise_()
        self.activateWindow()

    def push_to_clipboard(self, text: str):
        """Push a scanned payload, deferring the write if Wayland needs focus."""
        if not self.config.clipboard.push_to_clipboard:
            self._clear_pending_clipboard_push()
            return
        self._pending_clipboard_push = text
        self.clipboard_verify_timer.stop()
        self._attempt_clipboard_push(text)

    def _clear_pending_clipboard_push(self):
        self._pending_clipboard_push = None
        self.clipboard_verify_timer.stop()

    def _confirm_clipboard_push(self, text: str):
        self._last_clipboard_text = text
        self._clear_pending_clipboard_push()

    def _attempt_clipboard_push(self, text: str):
        if (
            not self.config.clipboard.push_to_clipboard
            or self._pending_clipboard_push != text
            or text != self.data
            or not self.can_push_to_clipboard()
        ):
            return
        self._copy_to_clipboard_safely(text)
        self.clipboard_verify_timer.start()

    def verify_clipboard_push(self):
        """Confirm a clipboard write after Wayland cancellation has settled."""
        pending = self._pending_clipboard_push
        if (
            self.closing
            or pending is None
            or pending != self.data
            or not self.config.clipboard.push_to_clipboard
        ):
            self._clear_pending_clipboard_push()
            return
        if not self.can_push_to_clipboard():
            return
        if self.paste_from_clipboard() == pending:
            self._confirm_clipboard_push(pending)

    def _copy_to_clipboard_safely(self, text: str):
        # QClipboard must only be touched from the GUI thread.
        try:
            self.copy_to_clipboard(text)
        except Exception as e:
            print(e)

    def copy_to_clipboard(self, text: str):
        self._writing_clipboard = True
        try:
            self.qapplication.clipboard().setText(text)
        finally:
            self._writing_clipboard = False

    def paste_from_clipboard(self) -> str:
        return self.qapplication.clipboard().text()

    def get_frame_width(self):
        """Get currently desired width of right_frm and left_frm."""
        if self.layout_portrait:
            frame_width = int(self.images_frm.width()) - 40
        else:  # landscape layout
            frame_width = int(self.images_frm.width() / 2) - 20
        return frame_width

    def relayout_if_needed(self) -> bool:
        """Check whether we need to update the layout of GUI."""
        relayout_needed = self.left_frm.width() != self.get_frame_width()
        if relayout_needed:
            # print("RELAYOUT")
            self.apply_layout()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.closing:
            return
        self.apply_layout()
        self.qr_refresh_timer.start()

    def apply_layout(self):
        self.text_txbx.setFixedHeight(self.height() // 6)

        if self.layout_portrait and self.width() > self.height() + 10:
            self.layout_portrait = False
        elif not self.layout_portrait and self.width() < self.height() - 10:
            self.layout_portrait = True

        frame_width = self.get_frame_width()
        self.left_frm.setFixedWidth(frame_width)
        self.right_frm.setFixedWidth(frame_width)

        if self.layout_portrait:
            if not self.right_frm_lyt.isEmpty():
                self.right_frm_lyt.removeWidget(self.qr_code_frm)
                self.left_frm_lyt.insertWidget(0, self.qr_code_frm)
                self.right_frm.setVisible(False)
                self.qr_code_frm.setMinimumHeight(0)
                self.qr_code_frm.setMaximumHeight(16777215)
        else:  # landscape layout
            if self.right_frm_lyt.isEmpty():
                self.left_frm_lyt.removeWidget(self.qr_code_frm)
                self.right_frm_lyt.addWidget(self.qr_code_frm)
                self.right_frm.setVisible(True)
            self.qr_code_frm.setFixedHeight(max(0, int(self.right_frm.height() - 40)))


class QrActionsRunnable(QRunnable):
    """Runs the side effects of a scan off the GUI thread.

    The payload is passed by value so this never reads shared state.
    """

    def __init__(self, data: str):
        super().__init__()
        self.data = data

    def run(self):
        run_qr_actions(self.data)


def run_qr_actions(data: str):
    # WIFI analysis
    try:
        elements = [e.split(":") for e in data.split(";")]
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
        if is_website(data):
            webbrowser.open_new_tab(data)
    except Exception as e:
        print(e)


def is_website(text):
    return text.startswith("https://") or text.startswith("http://")


def main():
    app = QApplication(sys.argv)
    app.setOrganizationName("tech.emendir")
    app.setApplicationName("QR-ScanGen")
    app.setDesktopFileName("tech.emendir.QR-ScanGen")
    main = ScanGen(app)
    main.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
