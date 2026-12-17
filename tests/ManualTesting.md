## Startup Scenarios

- [x] start without camera
- start with HTTPS URL in the clipboard
    - [x] generates QR code for URL
    - [x] doesn't open in web browser
- start with `clipboard.update_from_clipboard` set to `false` in the config file
    - [x] does not read clipboard into QR data

## Runtime Behaviour

- [x] hot plug additional cameras
- [x] hot-unplug camera with a remaining camera
- [x] hot-unplug camera with no remaining cameras
- [x] load image
- [x] save image
- scan url
    - [x] copies to clipboard
    - [x] opens URL in web browser
- [x] external clipboard change updates QR text and code
- [x] own scan-to-clipboard write does not echo/reprocess
- [x] scan with `clipboard.push_to_clipboard` set to `false` in the config file leaves clipboard unchanged
- [x] external clipboard change with `clipboard.update_from_clipboard` set to `false` is ignored
- [x] clearing clipboard or copying non-text does not clear QR data
- manually edit QR text, switch away and back without clipboard change
    - [x] manual edit is not overwritten by stale clipboard
- XWayland: unfocus app, scan a new QR code
    - [x] scanned data is immediately pushed to clipboard
- Wayland: unfocus app, scan without external clipboard change, then refocus
    - [x] scanned data is pushed to clipboard and retained
- Wayland: unfocus app, copy externally without scanning, then refocus
    - [x] QR data adopts newly copied clipboard text
- Wayland: unfocus app, copy externally, scan a QR code on a system where it can't claim focus
    - [x] QR data stays on scanned data
    - [x] focusing app replaces clipboard with scanned data

## Settings Sidebar

- [x] gear button toggles the Settings dock; dock is hidden on startup
- [x] closing the dock via its close button unchecks the gear button
- [x] clipboard checkboxes apply immediately and persist across restart
    - [x] unchecking "Update from clipboard" ignores external clipboard changes
    - [x] re-checking "Update from clipboard" resumes clipboard updates
    - [x] unchecking "Push scanned data to clipboard" leaves clipboard unchanged
- [x] switch-to-new-cams combo applies to newly attached cameras and persists
- [x] drag-reorder startup priority persists and changes startup selection
- [x] drag camera within Preferred changes rank N..1 and persists
- [x] drag unrated camera into Preferred promotes it at drop rank
- [x] drag preferred camera into No preference demotes it to 0
- [x] Preferred bucket always has a blank drop slot before No preference
- [x] cannot drop a camera above the first pinned header; headers cannot be dragged
- [x] offline marker appears/disappears live on hot-plug/unplug
- [x] newly attached camera appears in No preference section live
- [x] Forget is disabled for the active camera, works for other/disconnected entries
- [x] reset to defaults asks for confirmation, restores defaults, and refreshes UI/cameras
- [x] restart persists all settings
