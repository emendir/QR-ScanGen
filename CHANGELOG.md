## Unreleased

- Feature: persist clipboard flags, camera preferences, scanner state and window geometry to the XDG config directory
- Feature: hideable settings sidebar to edit clipboard, startup priority, new-camera switching, camera preferences, and forget known cameras
- Feature: larger unified typography and control sizing across the window, with a three-level heading hierarchy and a permanent drop slot for the Preferred camera bucket

## v2.3.0 (2026-12-17)

- Feature: configure camera preferences
- Fix: On Wayland, generate QR code from clipboard immediately on startup was broken

## v2.2.0 (2026-08-21)

- Feature: on startup, generate QR code from text in clipboard

## v2.1.1 (2026-08-20)

- Fix: fixed crash on zero cameras
- Fix: reduced load on CPU and improved GUI responsivity

## v2.1.0 (2026-08-20)

- Feature: Show loaded image files
- Fix: show camera names

## v2.0.3 (2026-08-19)

- Feature: load images with QR-Codes
- Feature: button to save QR-Code to image file
- Fix: copy to clipboard now works on flatpak

## v1.4.0 (2025-06-12)

- QR generator now works when no cameras are connected
- for WiFi connections on Linux, implemented D-Bus to replace nmcli

## v1.3.1 (2025-02-9)

- bugfix: fixed crash on setting QR-Code text before camera initialised
- improved layout handling on resize, smartphone-friendly layout

## v1.3.0 (2024-03-25)

- migrated from PyQt5 to PyQt6

## v1.2.0 (2023-10-17)

- save QR code to file by clicking it

## v1.1.0 (2023-01-26)

- auto-connect to wifi networks now works on linux (provided that the nmcli tool is installed)
- automatically open scanned http and https URLs in a browser
