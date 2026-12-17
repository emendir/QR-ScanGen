# Handover: Settings sidebar UI for QR-ScanGen

## Goal

Implement a hideable settings sidebar in the PyQt6 app to edit the persisted
configuration that was added in commit `216d64e` ("feat: persist camera
preferences and other config").

## Current state

- `src/qr_scangen/config.py` owns `Config` (dataclass, JSON in
  `QStandardPaths.AppConfigLocation/config.json`, atomic save, corrupt-safe
  load) plus pure camera bookkeeping (`sync_cameras`, `select_camera`).
- Persisted fields:
  - `clipboard.update_from_clipboard`, `clipboard.push_to_clipboard`
  - `cameras.known_cams` (`id_hex -> {name, preference:int}`, 0 = unrated),
    `cameras.last_used_cam`, `cameras.startup_priority`
    (ordered list of `highest_preference`, `last_used`, `any`),
    `cameras.switch_to_new_cams` (`never` | `always` | `only_if_unpreferred`)
  - `ui.scanner_enabled`, `ui.window_geometry`
- `src/qr_scangen/scangen.py` loads config into `self.config`; clipboard flags
  are read dynamically via `self.config.clipboard.*`; `search_for_cameras()`
  calls `sync_cameras()` / `select_camera()`, saves, and starts the chosen
  camera. `main()` sets org/app names (`tech.emendir` / `QR-ScanGen`).
- `app.setOrganizationName` / `setApplicationName` MUST be set before
  `Config.load()`.
- UI is loaded from `main_gui.ui` via `loadUiType` (falls back to generated
  `main_gui.py`); the `.ui` has an empty `QMenuBar`. Prefer building the
  settings UI in Python rather than editing/regenerating the `.ui`.

## Agreed design (decisions already made with the user)

1. **Container**: `QDockWidget("Settings")` in `Qt.LeftDockWidgetArea`,
   hidden by default, `Closable | Movable`. Added via `addDockWidget` so it
   sits outside the central layout and does not disturb `apply_layout()` /
   `get_frame_width()`.
2. **Toggle control**: gear `QToolButton` as
   `self.menubar.setCornerWidget(btn, Qt.TopRightCorner)`, toggling dock
   visibility and staying in sync via `visibilityChanged`. Icon:
   `QIcon.fromTheme("preferences-system")` with a `"⚙"` text fallback.
   (Known caveat: corner widgets do not render on macOS native menubar.)
3. **Live-apply**: every edit mutates `self.config` and calls
   `self.config.save()` immediately (no Apply/Cancel buttons). Camera-related
   edits trigger `search_for_cameras()` so selection reflects changes now.
   Flipping `update_from_clipboard` false -> true at runtime must also connect
   `QApplication.clipboard().dataChanged` to `sync_from_clipboard` (it is only
   connected in `__init__` when initially true).
4. **Clipboard**: two checkboxes for the two clipboard flags.
5. **Switch-to-new-cams**: `QComboBox` with the three enum values (labels e.g.
   Never / Always / Only if current camera has no preference).
6. **Startup priority**: `QListWidget` with
   `setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)`, fixed 3 rows
   labelled for `highest_preference`, `last_used`, `any`; persist row order to
   `startup_priority` (map labels <-> enum values, not raw strings in the UI).
7. **Camera preferences**: a SINGLE `QListWidget` with two pinned, non-draggable
   header rows: "Preferred (in order)" and "No preference".
   - Preferred bucket = `preference > 0`, shown top-to-bottom in preference
     order.
   - No-preference bucket = `preference == 0`.
   - Reordering the preferred bucket rewrites preferences as a strict
     descending rank `N..1` (top = highest) so existing `select_camera()`
     logic is unchanged.
   - Dragging an unrated item up into the preferred section promotes it at
     the drop rank; dragging a rated item down demotes it to 0.
   - Requires a small `QListWidget` subclass overriding drag/drop handling to
     prevent items being dropped above the first header or crossing headers;
     headers themselves must not be draggable/selectable.
8. **Known cameras / forget**:
   - List the full `known_cams` ledger, not just connected cameras.
   - Mark cameras not currently connected with "(offline)", based on the
     current device list.
   - Provide a "Forget selected" button/action to remove an entry from
     `known_cams`.
   - **IMPORTANT refinement (user request): do NOT allow forgetting the
     currently active camera** (and possibly no connected camera? At minimum
     the active camera). Disable the Forget action / show it disabled when the
     selected entry is the active camera; forgetting a connected non-active
     camera is transient anyway since `sync_cameras()` re-registers it, but
     the hard rule is: active camera must not be forgettable.
9. **Live refresh on camera attach/detach (user request)**: the settings
   widget must update live when cameras are plugged/unplugged. Hook the
   existing `media_devices.videoInputsChanged` / `search_for_cameras()` path
   (or a dedicated signal callback) so the dock's camera list re-renders
   online/offline status and any newly auto-registered cameras without losing
   the user's selection/drag state where reasonable. Be careful to avoid
   rebuilding while the user is mid-drag (`InternalMove`) if that cancels the
   drag; ideally update only when the visible content actually changed, or
   defer/guard with a flag.
10. **Bottom action**: "Reset to defaults" button (with confirmation dialog is
    nice; restore defaults in `Config`, save, refresh UI and camera search).
11. `scanner_enabled` and `window_geometry` are NOT shown in the sidebar.

## Suggested implementation layout

- New `src/qr_scangen/settings_panel.py`:
  - `SettingsPanel(QWidget)` taking callbacks / signal to notify owner of
    changes (`settings_changed = pyqtSignal(str)` or category signals:
    camera / clipboard).
  - `ReorderListWidget(QListWidget)` for startup priority.
  - `CameraBucketList(QListWidget)` with header handling, drag/drop
    enforcement, promote/demote/rank rewrite, offline markers, active-camera
    awareness, `forget_selected()`.
  - `get_gear_icon()` helper.
- `src/qr_scangen/scangen.py`:
  - Create dock + corner button in `__init__` (after `setupUi`); keep
    reference to `self.settings_dock` and `self.settings_panel`.
  - Pass current cameras + active camera id into panel; expose a method
    `refresh_settings_panel()` called from `search_for_cameras()` after
    `sync_cameras`/selection so attach/detach updates the panel live.
  - Handle panel changes: save config, reconnect clipboard signal when
    `update_from_clipboard` turns true, re-run `search_for_cameras()` on
    camera preference/priority/switch changes (watch for recursion between
    `search_for_cameras` -> panel refresh -> signals; block signals while
    populating).
  - Active-camera guard for Forget: panel must know current camera id and
    refuse/disable forgetting that entry.
- `src/qr_scangen/config.py`: likely only add a small `Config.reset_to_defaults()`
  or use constructing fresh `Config(path=...)`; no schema change needed.
- `tests/ManualTesting.md`: add manual checks:
  - toggle dock via gear button
  - clipboard checkboxes affect behavior
  - switch-to-new-cams combo
  - drag-reorder startup priority persists and changes startup selection
  - drag cameras between preferred/unpreferred buckets; rank persists
  - offline marker appears/disappears live on hot-plug/unplug
  - newly attached camera appears in list live (unrated section)
  - Forget disabled for active camera, works for other/disconnected entries
  - reset to defaults
  - restart persists all settings
- `CHANGELOG.md`: update Unreleased entry.

## Testing/environment notes

- Dev venv: `.venv/bin/python`. Headless Qt testing can use
  `QT_QPA_PLATFORM=offscreen`; `QMediaDevices` may be unavailable/no cameras
  in CI, so keep camera-list rendering robust with zero cameras.
- Byte-compile check: `.venv/bin/python -m py_compile src/qr_scangen/*.py`.
- The logic in `config.py` was previously sanity-tested with a temp config
  path; add similar checks if extending selection/config behavior.
