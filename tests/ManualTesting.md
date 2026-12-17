## Startup Scenarios

- [ ] start without camera
- [ ] start with HTTPS URL in the clipboard
    - [ ] generates QR code for URL
    - [ ] doesn't open in web browser
- [ ] start with `UPDATE_FROM_CLIPBOARD = False`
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
- [ ] scan with `PUSH_TO_CLIPBOARD = False` leaves clipboard unchanged
- [ ] external clipboard change with `UPDATE_FROM_CLIPBOARD = False` is ignored
- [ ] clearing clipboard or copying non-text does not clear QR data
- [ ] copy externally while app is unfocused, then refocus app
    - [ ] QR data updates to copied text
- [ ] manually edit QR text, switch away and back without clipboard change
    - [ ] manual edit is not overwritten by stale clipboard
