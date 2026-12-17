"""Persisted application configuration.

Settings are stored as JSON in the XDG config directory (resolved through
``QStandardPaths`` so Flatpak and platform conventions are respected).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from PyQt6.QtCore import QStandardPaths

CONFIG_VERSION = 1

DEFAULT_STARTUP_PRIORITY = ["highest_preference", "last_used", "any"]
SWITCH_TO_NEW_CAMS_VALUES = ("never", "always", "only_if_unpreferred")
DEFAULT_SWITCH_TO_NEW_CAMS = "only_if_unpreferred"


def config_dir() -> Path:
    location = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.AppConfigLocation
    )
    if not location:
        location = os.path.join(os.path.expanduser("~"), ".config", "QR-ScanGen")
    return Path(location)


@dataclass
class ClipboardConfig:
    update_from_clipboard: bool = True
    push_to_clipboard: bool = True


@dataclass
class CameraPref:
    name: str = ""
    preference: int = 0


@dataclass
class CameraConfig:
    # camera id (hex) -> preferences
    known_cams: dict[str, CameraPref] = field(default_factory=dict)
    last_used_cam: str | None = None
    startup_priority: list[str] = field(
        default_factory=lambda: list(DEFAULT_STARTUP_PRIORITY)
    )
    switch_to_new_cams: str = DEFAULT_SWITCH_TO_NEW_CAMS


@dataclass
class UIConfig:
    scanner_enabled: bool = True
    window_geometry: str | None = None


@dataclass
class Config:
    clipboard: ClipboardConfig = field(default_factory=ClipboardConfig)
    cameras: CameraConfig = field(default_factory=CameraConfig)
    ui: UIConfig = field(default_factory=UIConfig)
    version: int = CONFIG_VERSION
    path: Path | None = None

    # ------------------------------------------------------------------
    # Load / save
    # ------------------------------------------------------------------

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        """Load the config file, falling back to defaults on any problem."""
        if path is None:
            path = config_dir() / "config.json"
        config = cls(path=Path(path))
        try:
            with open(config.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except FileNotFoundError:
            return config
        except Exception as e:
            print(f"Could not read config ({config.path}): {e}")
            return config

        if not isinstance(raw, dict):
            return config

        config._apply(raw)
        return config

    def _apply(self, raw: dict):
        clipboard = raw.get("clipboard")
        if isinstance(clipboard, dict):
            self.clipboard.update_from_clipboard = _as_bool(
                clipboard.get("update_from_clipboard"), True
            )
            self.clipboard.push_to_clipboard = _as_bool(
                clipboard.get("push_to_clipboard"), True
            )

        cameras = raw.get("cameras")
        if isinstance(cameras, dict):
            known = cameras.get("known_cams")
            if isinstance(known, dict):
                self.cameras.known_cams = {}
                for cid, value in known.items():
                    if not isinstance(cid, str):
                        continue
                    if isinstance(value, dict):
                        self.cameras.known_cams[cid] = CameraPref(
                            name=_as_str(value.get("name"), ""),
                            preference=_as_int(value.get("preference"), 0),
                        )
                    elif _is_int(value):
                        # Tolerate bare-integer preference values.
                        self.cameras.known_cams[cid] = CameraPref(
                            name="", preference=value
                        )
            last_used = cameras.get("last_used_cam")
            self.cameras.last_used_cam = (
                last_used if isinstance(last_used, str) and last_used else None
            )
            priority = cameras.get("startup_priority")
            if isinstance(priority, list):
                cleaned = [p for p in priority if isinstance(p, str)]
                if cleaned:
                    self.cameras.startup_priority = cleaned
            switch = cameras.get("switch_to_new_cams")
            if switch in SWITCH_TO_NEW_CAMS_VALUES:
                self.cameras.switch_to_new_cams = switch

        ui = raw.get("ui")
        if isinstance(ui, dict):
            self.ui.scanner_enabled = _as_bool(ui.get("scanner_enabled"), True)
            geometry = ui.get("window_geometry")
            self.ui.window_geometry = geometry if isinstance(geometry, str) else None

    def to_dict(self) -> dict:
        return {
            "version": CONFIG_VERSION,
            "clipboard": {
                "update_from_clipboard": self.clipboard.update_from_clipboard,
                "push_to_clipboard": self.clipboard.push_to_clipboard,
            },
            "cameras": {
                "known_cams": {
                    cid: {"name": pref.name, "preference": pref.preference}
                    for cid, pref in self.cameras.known_cams.items()
                },
                "last_used_cam": self.cameras.last_used_cam,
                "startup_priority": list(self.cameras.startup_priority),
                "switch_to_new_cams": self.cameras.switch_to_new_cams,
            },
            "ui": {
                "scanner_enabled": self.ui.scanner_enabled,
                "window_geometry": self.ui.window_geometry,
            },
        }

    def save(self):
        """Persist the config atomically. Errors are logged, not raised."""
        if self.path is None:
            self.path = config_dir() / "config.json"
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.to_dict(), f, indent=2)
                f.write("\n")
            os.replace(tmp, self.path)
        except Exception as e:
            print(f"Could not write config ({self.path}): {e}")

    def reset_to_defaults(self):
        """Restore all settings to their defaults, keeping the file path."""
        defaults = Config()
        self.clipboard = defaults.clipboard
        self.cameras = defaults.cameras
        self.ui = defaults.ui
        self.version = defaults.version

    # ------------------------------------------------------------------
    # Camera bookkeeping
    # ------------------------------------------------------------------

    def preference(self, cid: str) -> int:
        entry = self.cameras.known_cams.get(cid)
        return entry.preference if entry else 0

    def sync_cameras(self, available: list[tuple[str, str]]) -> tuple[list[str], bool]:
        """Register available cameras and migrate renumbered identifiers.

        ``available`` is a list of ``(camera_id, name)`` pairs in device
        enumeration order. Returns ``(new_ids, changed)`` where ``new_ids``
        are genuinely newly attached cameras that were added with preference
        0, and ``changed`` indicates whether persistent data was modified.
        """
        known = self.cameras.known_cams
        changed = False
        new_ids: list[str] = []

        available_ids = [cid for cid, _ in available]
        name_counts: dict[str, int] = {}
        for _, name in available:
            if name:
                name_counts[name] = name_counts.get(name, 0) + 1

        for cid, name in available:
            if cid in known:
                if name and not known[cid].name:
                    known[cid].name = name
                    changed = True
                continue

            # Name fallback: only when the name uniquely identifies both a
            # stored entry and a currently attached device.
            migrated = False
            if name and name_counts.get(name) == 1:
                matches = [
                    old_id
                    for old_id, entry in known.items()
                    if entry.name == name
                ]
                if len(matches) == 1:
                    old_id = matches[0]
                    entry = known.pop(old_id)
                    known[cid] = entry
                    if self.cameras.last_used_cam == old_id:
                        self.cameras.last_used_cam = cid
                    changed = True
                    migrated = True

            if not migrated:
                known[cid] = CameraPref(name=name, preference=0)
                new_ids.append(cid)
                changed = True

        return new_ids, changed

    def select_camera(
        self,
        available: list[tuple[str, str]],
        current_id: str | None,
        new_ids: list[str],
    ) -> str | None:
        """Choose which available camera should be active.

        Keeps the current camera when still present, unless a newly attached
        camera should trigger an automatic switch. Otherwise applies the
        configured ``startup_priority`` rules in order.
        """
        if not available:
            return None
        available_ids = [cid for cid, _ in available]

        if current_id is not None and current_id in available_ids:
            if new_ids and self._should_switch_to_new(current_id):
                return self._best_of(new_ids)
            return current_id

        return self._select_by_priority(available_ids)

    def _should_switch_to_new(self, current_id: str) -> bool:
        mode = self.cameras.switch_to_new_cams
        if mode == "always":
            return True
        if mode == "only_if_unpreferred":
            return self.preference(current_id) <= 0
        return False  # never

    def _best_of(self, ids: list[str]) -> str | None:
        if not ids:
            return None
        return max(ids, key=lambda cid: self.preference(cid))

    def _select_by_priority(self, available_ids: list[str]) -> str | None:
        for rule in self.cameras.startup_priority:
            if rule == "highest_preference":
                rated = [cid for cid in available_ids if self.preference(cid) > 0]
                if rated:
                    best_pref = max(self.preference(cid) for cid in rated)
                    tied = [cid for cid in rated if self.preference(cid) == best_pref]
                    last = self.cameras.last_used_cam
                    if last in tied:
                        return last
                    return tied[0]
            elif rule == "last_used":
                last = self.cameras.last_used_cam
                if last in available_ids:
                    return last
            elif rule == "any":
                return available_ids[0]
        return available_ids[0]


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _as_int(value, default: int) -> int:
    return value if _is_int(value) else default


def _as_bool(value, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def _as_str(value, default: str) -> str:
    return value if isinstance(value, str) else default
