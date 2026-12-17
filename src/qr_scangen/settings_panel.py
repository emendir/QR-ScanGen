"""Settings sidebar UI.

The panel edits the persisted :class:`~qr_scangen.config.Config` live: every
change is saved immediately and the owner is notified through category
signals so camera enumeration and clipboard listeners can react.
"""

from __future__ import annotations

from PyQt6.QtCore import QMimeData, QSize, QSignalBlocker, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QDrag, QIcon
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QGroupBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .config import (
    DEFAULT_STARTUP_PRIORITY,
    SWITCH_TO_NEW_CAMS_VALUES,
    CameraPref,
    Config,
)
from .ui_theme import (
    EMPTY_PREFERRED_HEIGHT,
    HEADING_HEIGHTS,
    LIST_ITEM_HEIGHT,
    body_font,
    heading_font,
    list_item_font,
    style_body,
    style_button,
    style_heading,
    style_list,
)

PRIORITY_LABELS = {
    "highest_preference": "Highest camera preference",
    "last_used": "Last used camera",
    "any": "Any available camera",
}

SWITCH_LABELS = {
    "never": "Never",
    "always": "Always",
    "only_if_unpreferred": "Only if current camera has no preference",
}

PREFERRED_HEADER = "Preferred (in order)"
NO_PREFERENCE_HEADER = "No preference"

CAMERA_ID_ROLE = int(Qt.ItemDataRole.UserRole)
HEADER_ROLE = CAMERA_ID_ROLE + 1
PLACEHOLDER_ROLE = CAMERA_ID_ROLE + 2
PRIORITY_VALUE_ROLE = CAMERA_ID_ROLE


def get_gear_icon() -> QIcon:
    """Return the themed settings icon, which may be null on some themes."""
    return QIcon.fromTheme("preferences-system")


def _normalized_priority(values: list[str] | tuple[str, ...]) -> list[str]:
    result: list[str] = []
    for value in values:
        if value in PRIORITY_LABELS and value not in result:
            result.append(value)
    for value in DEFAULT_STARTUP_PRIORITY:
        if value not in result:
            result.append(value)
    return result


class ReorderListWidget(QListWidget):
    """Compact internal-move list used for startup priority ordering."""

    order_changed = pyqtSignal()
    drag_started = pyqtSignal()
    drag_finished = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._dragging = False
        style_list(self)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    @property
    def is_dragging(self) -> bool:
        return self._dragging

    def current_values(self) -> list[str]:
        values: list[str] = []
        for row in range(self.count()):
            item = self.item(row)
            value = item.data(PRIORITY_VALUE_ROLE) if item else None
            if isinstance(value, str):
                values.append(value)
        return values

    def update_fixed_height(self):
        count = self.count()
        if count == 0:
            return
        row_height = self.sizeHintForRow(0)
        if row_height <= 0:
            row_height = self.fontMetrics().height() + 8
        self.setFixedHeight(count * row_height + 2 * self.frameWidth() + 4)

    def startDrag(self, supportedActions):
        self._dragging = True
        self.drag_started.emit()
        try:
            super().startDrag(supportedActions)
        finally:
            self._dragging = False
            self.drag_finished.emit()

    def dropEvent(self, event):
        super().dropEvent(event)
        QTimer.singleShot(0, self.order_changed.emit)


class CameraBucketList(QListWidget):
    """Known-camera ledger with pinned Preferred / No preference headers.

    Preferred items are shown top-to-bottom in descending preference rank.
    Dragging inside the preferred bucket rewrites the strict ranking; dragging
    between buckets promotes (to the drop rank) or demotes (to 0).
    """

    order_changed = pyqtSignal(list, list)
    forget_requested = pyqtSignal(str)
    selection_changed = pyqtSignal()
    drag_started = pyqtSignal()
    drag_finished = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._active_id: str | None = None
        self._preferred_count = 0
        self._no_preference_header_row = 1
        self._signature: tuple | None = None
        self._dragging = False
        self._drag_camera_id: str | None = None

        style_list(self)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setMinimumHeight(120)
        self.itemSelectionChanged.connect(self.selection_changed.emit)

    @property
    def is_dragging(self) -> bool:
        return self._dragging

    # ------------------------------------------------------------------
    # Population
    # ------------------------------------------------------------------

    def _make_header(self, text: str) -> QListWidgetItem:
        item = QListWidgetItem(text)
        item.setFlags(
            item.flags()
            & ~(
                Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsDragEnabled
                | Qt.ItemFlag.ItemIsDropEnabled
            )
        )
        item.setFont(heading_font(3, self.font()))
        item.setSizeHint(QSize(0, HEADING_HEIGHTS[3]))
        item.setData(HEADER_ROLE, True)
        return item

    def _make_placeholder(self) -> QListWidgetItem:
        """Blank drop area between Preferred items and No preference."""
        item = QListWidgetItem("")
        item.setFlags(
            item.flags()
            & ~(
                Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsDragEnabled
                | Qt.ItemFlag.ItemIsDropEnabled
            )
        )
        item.setSizeHint(QSize(0, EMPTY_PREFERRED_HEIGHT))
        item.setData(PLACEHOLDER_ROLE, True)
        item.setToolTip("Drop cameras here to add them to Preferred")
        return item

    def _make_camera(
        self,
        cid: str,
        pref: CameraPref,
        offline: bool,
        active: bool,
    ) -> QListWidgetItem:
        label = pref.name or f"Unknown camera ({cid[:8]})"
        if offline:
            label += " (offline)"
        if active:
            label += " (active)"
        item = QListWidgetItem(label)
        item.setFlags(
            Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
            | Qt.ItemFlag.ItemIsDragEnabled
            | Qt.ItemFlag.ItemIsDropEnabled
        )
        item.setFont(list_item_font(self.font()))
        item.setSizeHint(QSize(0, LIST_ITEM_HEIGHT))
        item.setData(CAMERA_ID_ROLE, cid)
        item.setToolTip(cid)
        return item

    def _add_headers_and_items(
        self,
        preferred_header: QListWidgetItem,
        no_pref_header: QListWidgetItem,
        preferred_items: list[QListWidgetItem],
        unrated_items: list[QListWidgetItem],
    ):
        self.addItem(preferred_header)
        for item in preferred_items:
            self.addItem(item)
        self._preferred_count = len(preferred_items)
        # Keep a permanent empty drop slot before the No preference header so
        # the Preferred bucket always has a visible drop target at its end.
        self.addItem(self._make_placeholder())
        self._no_preference_header_row = self.count()
        self.addItem(no_pref_header)
        for item in unrated_items:
            self.addItem(item)

    def populate(
        self,
        known_cams: dict[str, CameraPref],
        online_ids: set[str],
        active_id: str | None,
    ) -> bool:
        """Rebuild the list, preserving selection when possible.

        Returns ``True`` when the visible content changed and the list was
        rebuilt. Unchanged refreshes are skipped entirely (which also keeps
        this safe to call from frequent camera enumeration paths).
        """
        self._active_id = active_id
        preferred = sorted(
            ((cid, pref) for cid, pref in known_cams.items() if pref.preference > 0),
            key=lambda pair: (
                -pair[1].preference,
                pair[1].name.lower(),
                pair[0],
            ),
        )
        unrated = sorted(
            ((cid, pref) for cid, pref in known_cams.items() if pref.preference <= 0),
            key=lambda pair: (pair[1].name.lower(), pair[0]),
        )

        signature = (
            active_id,
            tuple(
                (cid, pref.name, pref.preference, cid in online_ids)
                for cid, pref in preferred
            ),
            tuple((cid, pref.name, cid in online_ids) for cid, pref in unrated),
        )
        expected_count = 3 + len(preferred) + len(unrated)
        if signature == self._signature and self.count() == expected_count:
            return False
        self._signature = signature

        selected = self.selected_camera_id()
        preferred_items: list[QListWidgetItem] = []
        for cid, pref in preferred:
            preferred_items.append(
                self._make_camera(
                    cid,
                    pref,
                    offline=cid not in online_ids,
                    active=cid == active_id,
                )
            )
        unrated_items: list[QListWidgetItem] = []
        for cid, pref in unrated:
            unrated_items.append(
                self._make_camera(
                    cid,
                    pref,
                    offline=cid not in online_ids,
                    active=cid == active_id,
                )
            )
        with QSignalBlocker(self):
            self.clear()
            self._add_headers_and_items(
                self._make_header(PREFERRED_HEADER),
                self._make_header(NO_PREFERENCE_HEADER),
                preferred_items,
                unrated_items,
            )
            self._restore_selection(selected)
        return True

    def _restore_selection(self, cid: str | None):
        if cid is None:
            return
        for row in range(self.count()):
            item = self.item(row)
            if item is not None and item.data(CAMERA_ID_ROLE) == cid:
                self.setCurrentItem(item)
                item.setSelected(True)
                self.scrollToItem(item)
                return

    # ------------------------------------------------------------------
    # Selection / forgetting
    # ------------------------------------------------------------------

    def selected_camera_id(self) -> str | None:
        items = self.selectedItems()
        if not items:
            return None
        item = items[0]
        if item.data(HEADER_ROLE):
            return None
        cid = item.data(CAMERA_ID_ROLE)
        return cid if isinstance(cid, str) and cid else None

    def can_forget_selected(self) -> bool:
        cid = self.selected_camera_id()
        return cid is not None and cid != self._active_id

    def forget_selected(self) -> bool:
        if not self.can_forget_selected():
            return False
        cid = self.selected_camera_id()
        if cid is None:
            return False
        self.forget_requested.emit(cid)
        return True

    # ------------------------------------------------------------------
    # Drag and drop
    # ------------------------------------------------------------------

    def startDrag(self, supportedActions):
        item = self.currentItem()
        if item is None or item.data(HEADER_ROLE):
            return
        cid = item.data(CAMERA_ID_ROLE)
        if not isinstance(cid, str) or not cid:
            return
        self._drag_camera_id = cid
        self._dragging = True
        self.drag_started.emit()
        try:
            mime = QMimeData()
            mime.setData("application/x-qr-scangen-camera", cid.encode("utf-8"))
            drag = QDrag(self)
            drag.setMimeData(mime)
            rect = self.visualItemRect(item)
            if rect.isValid() and not rect.isEmpty():
                drag.setPixmap(self.viewport().grab(rect))
                drag.setHotSpot(rect.center() - rect.topLeft())
            # Drive the drag directly instead of using QAbstractItemView's
            # InternalMove implementation, which removes the dragged source
            # row after a move drop. We reorder the rows ourselves in
            # dropEvent and let the owner persist the preference changes.
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            self._dragging = False
            self._drag_camera_id = None
            self.drag_finished.emit()

    def _apply_visual_order(
        self,
        preferred_ids: list[str],
        unrated_ids: list[str],
        select_id: str | None = None,
    ):
        """Move existing rows to match the logical bucket order."""
        headers: list[QListWidgetItem] = []
        items: dict[str, QListWidgetItem] = {}
        with QSignalBlocker(self):
            # takeItem keeps the Python wrapper alive; clear() deletes items.
            while self.count():
                item = self.takeItem(0)
                if item is None:
                    continue
                if item.data(HEADER_ROLE):
                    headers.append(item)
                    continue
                cid = item.data(CAMERA_ID_ROLE)
                if isinstance(cid, str):
                    items[cid] = item

            preferred_header = (
                headers[0] if len(headers) > 0 else self._make_header(PREFERRED_HEADER)
            )
            no_pref_header = (
                headers[1]
                if len(headers) > 1
                else self._make_header(NO_PREFERENCE_HEADER)
            )
            self._add_headers_and_items(
                preferred_header,
                no_pref_header,
                [items[cid] for cid in preferred_ids if cid in items],
                [items[cid] for cid in unrated_ids if cid in items],
            )
            if select_id is not None:
                self._restore_selection(select_id)

    def _drop_target(self, y: int) -> tuple[bool, int] | None:
        """Map a viewport y coordinate to (to_preferred, insertion_index).

        Returns ``None`` for positions above the first header, which prevents
        items from being dropped outside the pinned header layout.
        """
        boundary = self.count()
        for row in range(self.count()):
            rect = self.visualRect(self.model().index(row, 0))
            if rect.isValid() and y < rect.center().y():
                boundary = row
                break
        if boundary <= 0:
            return None
        preferred_count = self._preferred_count
        no_pref_header_row = self._no_preference_header_row
        if boundary <= no_pref_header_row:
            return True, min(boundary - 1, preferred_count)
        return False, boundary - (no_pref_header_row + 1)

    def _camera_ids(self) -> tuple[list[str], list[str]]:
        preferred: list[str] = []
        unrated: list[str] = []
        preferred_count = self._preferred_count
        for row in range(1, preferred_count + 1):
            item = self.item(row)
            cid = item.data(CAMERA_ID_ROLE) if item else None
            if isinstance(cid, str):
                preferred.append(cid)
        for row in range(self._no_preference_header_row + 1, self.count()):
            item = self.item(row)
            cid = item.data(CAMERA_ID_ROLE) if item else None
            if isinstance(cid, str):
                unrated.append(cid)
        return preferred, unrated

    def _simulate_move(
        self,
        source: str,
        to_preferred: bool,
        insert_index: int,
    ) -> tuple[list[str], list[str]] | None:
        preferred, unrated = self._camera_ids()
        if source in preferred:
            orig_index = preferred.index(source)
            preferred.remove(source)
            if to_preferred and orig_index < insert_index:
                insert_index -= 1
        elif source in unrated:
            orig_index = unrated.index(source)
            unrated.remove(source)
            if not to_preferred and orig_index < insert_index:
                insert_index -= 1
        else:
            return None

        if to_preferred:
            insert_index = max(0, min(insert_index, len(preferred)))
            preferred.insert(insert_index, source)
        else:
            insert_index = max(0, min(insert_index, len(unrated)))
            unrated.insert(insert_index, source)
        return preferred, unrated

    def dragEnterEvent(self, event):
        if event.source() is self and self._drag_camera_id is not None:
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.source() is not self or self._drag_camera_id is None:
            event.ignore()
            return
        if self._drop_target(event.position().toPoint().y()) is None:
            event.ignore()
            return
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()

    def dropEvent(self, event):
        if event.source() is not self or self._drag_camera_id is None:
            event.ignore()
            return
        target = self._drop_target(event.position().toPoint().y())
        if target is None:
            event.ignore()
            return
        result = self._simulate_move(self._drag_camera_id, *target)
        if result is None:
            event.ignore()
            return
        preferred, unrated = result
        source_id = self._drag_camera_id
        self._apply_visual_order(preferred, unrated, select_id=source_id)
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()
        QTimer.singleShot(
            0,
            lambda p=preferred, u=unrated: self.order_changed.emit(p, u),
        )


class SettingsPanel(QWidget):
    """Live-applied settings sidebar panel."""

    clipboard_changed = pyqtSignal()
    camera_settings_changed = pyqtSignal()
    settings_reset = pyqtSignal()

    def __init__(self, config: Config, parent: QWidget | None = None):
        super().__init__(parent)
        self.config = config
        self._updating = False
        self._cameras: list[tuple[str, str]] = []
        self._active_camera_id: str | None = None
        self._pending_refresh = False
        self._build_ui()
        self.refresh_from_config()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        self.setFont(body_font(self.font()))
        layout = QVBoxLayout(self)

        clipboard_group = QGroupBox("Clipboard")
        clipboard_group.setFont(heading_font(1, clipboard_group.font()))
        clipboard_layout = QVBoxLayout(clipboard_group)
        self.update_clipboard_chk = QCheckBox("Update from clipboard")
        style_body(self.update_clipboard_chk)
        self.push_clipboard_chk = QCheckBox("Push scanned data to clipboard")
        style_body(self.push_clipboard_chk)
        clipboard_layout.addWidget(self.update_clipboard_chk)
        clipboard_layout.addWidget(self.push_clipboard_chk)
        layout.addWidget(clipboard_group)

        cameras_group = QGroupBox("Cameras")
        cameras_group.setFont(heading_font(1, cameras_group.font()))
        cameras_layout = QVBoxLayout(cameras_group)

        priority_label = QLabel("Startup camera priority (top = first):")
        style_heading(priority_label, 2)
        cameras_layout.addWidget(priority_label)
        self.priority_list = ReorderListWidget()
        cameras_layout.addWidget(self.priority_list)

        switch_label = QLabel("When a new camera is attached:")
        style_heading(switch_label, 2)
        cameras_layout.addWidget(switch_label)
        self.switch_combo = QComboBox()
        style_body(self.switch_combo)
        for value in SWITCH_TO_NEW_CAMS_VALUES:
            self.switch_combo.addItem(SWITCH_LABELS[value], value)
        self.switch_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.switch_combo.setMinimumContentsLength(12)
        cameras_layout.addWidget(self.switch_combo)

        preferences_label = QLabel("Camera preferences:")
        style_heading(preferences_label, 2)
        cameras_layout.addWidget(preferences_label)
        self.camera_list = CameraBucketList()
        cameras_layout.addWidget(self.camera_list, 1)

        self.forget_btn = QPushButton("Forget selected")
        style_button(self.forget_btn)
        self.forget_btn.setEnabled(False)
        cameras_layout.addWidget(self.forget_btn)
        layout.addWidget(cameras_group, 1)

        self.reset_btn = QPushButton("Reset to defaults")
        style_button(self.reset_btn)
        layout.addWidget(self.reset_btn)

        self.update_clipboard_chk.toggled.connect(self._on_clipboard_toggled)
        self.push_clipboard_chk.toggled.connect(self._on_clipboard_toggled)
        self.priority_list.order_changed.connect(self._on_priority_reordered)
        self.switch_combo.currentIndexChanged.connect(self._on_switch_changed)
        self.camera_list.order_changed.connect(self._on_camera_order_changed)
        self.camera_list.forget_requested.connect(self._on_forget_requested)
        self.camera_list.selection_changed.connect(self._update_forget_button)
        for widget in (self.camera_list, self.priority_list):
            widget.drag_started.connect(self._on_drag_started)
            widget.drag_finished.connect(self._on_drag_finished)
        self.forget_btn.clicked.connect(self.camera_list.forget_selected)
        self.reset_btn.clicked.connect(self._on_reset_clicked)

    # ------------------------------------------------------------------
    # Refreshing from config / owner state
    # ------------------------------------------------------------------

    def update_cameras(
        self,
        available: list[tuple[str, str]],
        active_id: str | None,
    ):
        """Update current device availability / active camera and re-render."""
        self._cameras = list(available)
        self._active_camera_id = active_id
        if self._any_dragging():
            self._pending_refresh = True
            return
        self._populate_camera_list()

    def refresh_from_config(self):
        """Push current config values into all widgets."""
        if self._any_dragging():
            self._pending_refresh = True
            return
        self._updating = True
        try:
            self.update_clipboard_chk.setChecked(
                self.config.clipboard.update_from_clipboard
            )
            self.push_clipboard_chk.setChecked(self.config.clipboard.push_to_clipboard)
            switch_index = self.switch_combo.findData(
                self.config.cameras.switch_to_new_cams
            )
            if switch_index >= 0:
                self.switch_combo.setCurrentIndex(switch_index)
            self._populate_priority_list(self.config.cameras.startup_priority)
        finally:
            self._updating = False
        self._populate_camera_list()

    def _populate_priority_list(self, priority: list[str]):
        values = _normalized_priority(priority)
        if (
            self.priority_list.count() == len(values)
            and self.priority_list.current_values() == values
        ):
            return
        with QSignalBlocker(self.priority_list):
            self.priority_list.clear()
            for value in values:
                item = QListWidgetItem(PRIORITY_LABELS.get(value, value))
                item.setFont(list_item_font(self.priority_list.font()))
                item.setSizeHint(QSize(0, LIST_ITEM_HEIGHT))
                item.setData(PRIORITY_VALUE_ROLE, value)
                self.priority_list.addItem(item)
        self.priority_list.update_fixed_height()

    def _populate_camera_list(self):
        online_ids = {cid for cid, _name in self._cameras}
        self.camera_list.populate(
            self.config.cameras.known_cams,
            online_ids,
            self._active_camera_id,
        )
        self._update_forget_button()

    def _update_forget_button(self):
        enabled = self.camera_list.can_forget_selected()
        self.forget_btn.setEnabled(enabled)
        if (
            self._active_camera_id is not None
            and self.camera_list.selected_camera_id() == self._active_camera_id
        ):
            self.forget_btn.setToolTip("The active camera cannot be forgotten")
        else:
            self.forget_btn.setToolTip("")

    def _any_dragging(self) -> bool:
        return self.camera_list.is_dragging or self.priority_list.is_dragging

    def _on_drag_started(self):
        pass

    def _on_drag_finished(self):
        if self._pending_refresh:
            QTimer.singleShot(0, self._apply_deferred_refresh)

    def _apply_deferred_refresh(self):
        if self._any_dragging():
            return
        if not self._pending_refresh:
            return
        self._pending_refresh = False
        self.refresh_from_config()

    # ------------------------------------------------------------------
    # Clipboard handlers
    # ------------------------------------------------------------------

    def _on_clipboard_toggled(self, _checked: bool = False):
        if self._updating:
            return
        update = self.update_clipboard_chk.isChecked()
        push = self.push_clipboard_chk.isChecked()
        if (
            self.config.clipboard.update_from_clipboard == update
            and self.config.clipboard.push_to_clipboard == push
        ):
            return
        self.config.clipboard.update_from_clipboard = update
        self.config.clipboard.push_to_clipboard = push
        self.config.save()
        self.clipboard_changed.emit()

    # ------------------------------------------------------------------
    # Camera handlers
    # ------------------------------------------------------------------

    def _on_priority_reordered(self):
        if self._updating:
            return
        values = _normalized_priority(self.priority_list.current_values())
        if values == self.config.cameras.startup_priority:
            return
        self.config.cameras.startup_priority = values
        self.config.save()
        self.camera_settings_changed.emit()

    def _on_switch_changed(self, _index: int = 0):
        if self._updating:
            return
        value = self.switch_combo.currentData()
        if value not in SWITCH_TO_NEW_CAMS_VALUES:
            return
        if self.config.cameras.switch_to_new_cams == value:
            return
        self.config.cameras.switch_to_new_cams = value
        self.config.save()
        self.camera_settings_changed.emit()

    def _on_camera_order_changed(
        self,
        preferred_ids: list[str],
        unrated_ids: list[str],
    ):
        known = self.config.cameras.known_cams
        changed = False
        rank = len(preferred_ids)
        for index, cid in enumerate(preferred_ids):
            entry = known.get(cid)
            if entry is None:
                continue
            new_preference = rank - index
            if entry.preference != new_preference:
                entry.preference = new_preference
                changed = True
        for cid in unrated_ids:
            entry = known.get(cid)
            if entry is not None and entry.preference != 0:
                entry.preference = 0
                changed = True
        if changed:
            self.config.save()
        self._populate_camera_list()
        if changed:
            self.camera_settings_changed.emit()

    def _on_forget_requested(self, cid: str):
        if cid == self._active_camera_id:
            return
        if cid not in self.config.cameras.known_cams:
            return
        del self.config.cameras.known_cams[cid]
        if self.config.cameras.last_used_cam == cid:
            self.config.cameras.last_used_cam = None
        self.config.save()
        self._populate_camera_list()
        self.camera_settings_changed.emit()

    # ------------------------------------------------------------------
    # Reset
    # ------------------------------------------------------------------

    def _on_reset_clicked(self):
        answer = QMessageBox.question(
            self,
            "Reset Settings",
            "Reset all settings to defaults?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.config.reset_to_defaults()
        self.config.save()
        self.refresh_from_config()
        self.settings_reset.emit()
