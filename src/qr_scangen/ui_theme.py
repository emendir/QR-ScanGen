"""Unified typography and control sizing for the application UI.

All windows/widgets derive their fonts and key control heights from these
constants so headings, buttons, list items, and body text stay consistent.
"""

from __future__ import annotations

from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication, QWidget

# Unified type scale (points).
BODY_POINT_SIZE = 12
HEADING_POINT_SIZES = {1: 16, 2: 14, 3: 13}
BUTTON_POINT_SIZE = 12
LIST_ITEM_POINT_SIZE = 12

# Unified control metrics (pixels).
HEADING_HEIGHTS = {1: 36, 2: 32, 3: 34}
BUTTON_MIN_HEIGHT = 34
LIST_ITEM_HEIGHT = 34
EMPTY_PREFERRED_HEIGHT = 48


def _make_font(
    base: QFont | None,
    point_size: int,
    weight: QFont.Weight,
) -> QFont:
    font = QFont(base) if base is not None else QFont()
    font.setPointSize(point_size)
    font.setWeight(weight)
    return font


def body_font(base: QFont | None = None) -> QFont:
    return _make_font(base, BODY_POINT_SIZE, QFont.Weight.Normal)


def heading_font(level: int = 1, base: QFont | None = None) -> QFont:
    return _make_font(
        base,
        HEADING_POINT_SIZES[level],
        QFont.Weight.Bold,
    )


def button_font(base: QFont | None = None) -> QFont:
    return _make_font(base, BUTTON_POINT_SIZE, QFont.Weight.Medium)


def list_item_font(base: QFont | None = None) -> QFont:
    return _make_font(base, LIST_ITEM_POINT_SIZE, QFont.Weight.Normal)


def apply_application_font(app: QApplication):
    """Raise the default font used by every widget and dialog."""
    app.setFont(body_font(app.font()))


def style_heading(widget: QWidget, level: int = 1):
    widget.setFont(heading_font(level, widget.font()))
    widget.setMinimumHeight(HEADING_HEIGHTS[level])


def style_body(widget: QWidget):
    widget.setFont(body_font(widget.font()))


def style_button(widget: QWidget):
    widget.setFont(button_font(widget.font()))
    widget.setMinimumHeight(BUTTON_MIN_HEIGHT)


def style_list(widget: QWidget):
    widget.setFont(list_item_font(widget.font()))
