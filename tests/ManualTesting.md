## Startup Scenarios

- [ ] start without camera
- [ ] start with HTTPS URL in the clipboard
    - [ ] generates QR code for URL
    - [ ] doesn't open in web browser
- [ ] start with `clipboard.update_from_clipboard` set to `false` in the config file
    - [ ] does not read clipboard into QR data

## Runtime Behaviour

- [ ] hot plug additional cameras
- [ ] hot-unplug camera with a remaining camera
- [ ] hot-unplug camera with no remaining cameras
- [ ] load image
- [ ] save image
- [ ] scan url
    - [ ] copies to clipboard
    - [ ] opens URL in web browser
- [ ] external clipboard change updates QR text and code
- [ ] own scan-to-clipboard write does not echo/reprocess
- [ ] scan with `clipboard.push_to_clipboard` set to `false` in the config file leaves clipboard unchanged
- [ ] external clipboard change with `clipboard.update_from_clipboard` set to `false` is ignored
- [ ] clearing clipboard or copying non-text does not clear QR data
- [ ] manually edit QR text, switch away and back without clipboard change
    - [ ] manual edit is not overwritten by stale clipboard
- unfocus app, scan a new QR code
    - [ ] app window requests focus
- Wayland: unfocus app, scan without external clipboard change, then refocus
    - [x] scanned data is pushed to clipboard and retained
- Wayland: unfocus app, copy externally without scanning, then refocus
    - [x] QR data adopts newly copied clipboard text
- Wayland: unfocus app, copy externally, scan a QR code on a system where it can't claim focus
    - [x] QR data stays on scanned data
    - [x] focusing app replaces clipboard with scanned data

## Settings Sidebar

- [ ] gear button toggles the Settings dock; dock is hidden on startup
- [ ] closing the dock via its close button unchecks the gear button
- [ ] clipboard checkboxes apply immediately and persist across restart
    - [ ] unchecking "Update from clipboard" ignores external clipboard changes
    - [ ] re-checking "Update from clipboard" resumes clipboard updates
    - [ ] unchecking "Push scanned data to clipboard" leaves clipboard unchanged
- [ ] switch-to-new-cams combo applies to newly attached cameras and persists
- [ ] drag-reorder startup priority persists and changes startup selection
- [ ] drag camera within Preferred changes rank N..1 and persists
- [ ] drag unrated camera into Preferred promotes it at drop rank
- [ ] drag preferred camera into No preference demotes it to 0
- [ ] Preferred bucket always has a blank drop slot before No preference
- [ ] cannot drop a camera above the first pinned header; headers cannot be dragged
- [ ] offline marker appears/disappears live on hot-plug/unplug
- [ ] newly attached camera appears in No preference section live
- [ ] Forget is disabled for the active camera, works for other/disconnected entries
- [ ] reset to defaults asks for confirmation, restores defaults, and refreshes UI/cameras
- [ ] restart persists all settings
