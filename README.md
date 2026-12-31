# G27 Garage

A Linux hardware monitor and force-feedback controller for the Logitech G27 Racing Wheel. Built with Python, uv, python-evdev, Rich, and PySide6 / Qt 6.

## Features in 0.3.1

- Finds the G27 by its stable /dev/input/by-id path, with USB vendor/product fallback.
- Displays the steering axis with its reported raw range and normalized position.
- Displays the verified throttle, brake, and clutch axes with pressed percentages.
- Displays the D-pad, every reported button, and the current H-pattern gear.
- Detects neutral when no gear switch is active, and reverse as R.
- Reads events without grabbing the device, so other applications can continue using it.
- Offers an opt-in, continuous hardware autocenter mode with an interactive 1–100% strength slider and a warning from 67%.
- Includes a Qt desktop GUI with live steering, pedal, gear, and force-feedback controls.
- Draws a circular virtual steering wheel that rotates through 900° lock-to-lock (−450° to +450°), with a live angle readout.
- Saves user preferences and restores them on subsequent launches.

## Requirements

- Linux with the G27 recognized as an evdev input device.
- Python 3.11 or newer.
- [uv](https://docs.astral.sh/uv/).
- PySide6 / Qt 6 for the graphical interface (installed by `uv sync`).
- Permission to read the G27 event device.

## Run

Clone the repository and enter it:

    git clone https://github.com/tarannietz-a11y/G27-Garage.git
    cd G27-Garage

Sync the project and run the terminal dashboard:

    uv sync
    uv run g27-garage

Start the graphical desktop application:

    uv run g27-garage-gui

Both interfaces use the same saved settings and G27 hardware mappings. Use Ctrl+C to exit the terminal dashboard or close the GUI window.

## Force feedback: continuous autocenter

The G27 reports `FF_CONSTANT` and `FF_AUTOCENTER`, but not `FF_SPRING`. G27 Garage uses the driver's built-in autocenter setting. This applies a restoring force that increases with steering deflection and continues for as long as the dashboard runs.

Start the dashboard with continuous autocenter:

    uv run g27-garage --autocenter

The mode asks for confirmation and starts at 20% strength. It has no timeout. While the dashboard is open, use the left/right arrow keys (or - / +) to move the on-screen strength slider in 1% steps. Press 1–9 to select a single-digit value directly, or 0 to select 100%. The adjustable range is 1–100%. At 67% and above, the dashboard displays a high-force warning but does not lock the slider; higher settings remain selectable. High settings can cause strong wheel movement, so keep the wheel securely mounted and keep hands and objects clear. Press Ctrl+C to exit; G27 Garage then explicitly sets autocenter back to zero. A normal `uv run g27-garage` starts with force feedback disabled.

The steering panel marks the wheel as `CENTERED` whenever its reported position is within ±1% of the axis midpoint. This is a display tolerance; the spring remains active inside that range so it can return the wheel again after a small movement.

Keep the wheel securely mounted and keep fingers and objects clear of its movement.

## CLI help

Show all command-line options, saved setting names, and usage examples:

    uv run g27-garage -h

The short `-h` and long `--help` options are equivalent.

## Saved settings

G27 Garage stores user preferences in:

    ~/.config/g27-garage/config.json

If `XDG_CONFIG_HOME` is set, that directory is used instead. The configuration stores the last-used autocenter strength and whether autocenter should start by default. The initial defaults are 20% strength and autocenter disabled at startup.

Changes made with the live strength controls are saved immediately. The file is written atomically and is kept private to the current user.

Set the default startup mode:

    uv run g27-garage --enable-autocenter-default
    uv run g27-garage --disable-autocenter-default

These commands save the preference and launch the dashboard in the selected mode. To override the saved preference for only one launch, use:

    uv run g27-garage --autocenter
    uv run g27-garage --no-autocenter

Inspect the saved settings without opening the wheel:

    uv run g27-garage --show-config

## Select a device manually

The default device is:

    /dev/input/by-id/usb-046d_G27_Racing_Wheel-event-joystick

To use another event device:

    uv run g27-garage --device /dev/input/event10

The program verifies the Logitech USB vendor and G27 product IDs before opening it.

## Input mapping

The G27 pedal axes are inverted: when released they report the maximum raw value (255), and when fully pressed they report the minimum (0). The dashboard converts this to an intuitive pressed percentage: 0% means released and 100% means fully pressed. The verified mapping is throttle ABS_Z, brake ABS_RZ, and clutch ABS_Y.

| Input | Linux event code |
| --- | --- |
| Steering | ABS_X |
| Throttle (gas) | ABS_Z |
| Brake | ABS_RZ |
| Clutch | ABS_Y |
| D-pad horizontal | ABS_HAT0X |
| D-pad vertical | ABS_HAT0Y |

### H-pattern shifter

The gear position is derived from the active key state:

| Gear | Linux event code | Kernel name |
| --- | ---: | --- |
| 1 | 300 | KEY_300 |
| 2 | 301 | KEY_301 |
| 3 | 302 | KEY_302 |
| 4 | 303 | BTN_DEAD |
| 5 | 704 | BTN_TRIGGER_HAPPY1 |
| 6 | 705 | BTN_TRIGGER_HAPPY2 |
| Reverse | 710 | BTN_TRIGGER_HAPPY7 |
| Neutral | — | No gear key active |

The dashboard also checks active keys when it starts, so it can show a gear that was already selected before launch.

Button codes are shown numerically and by kernel name where one is available. Unknown names do not prevent those buttons from being monitored.

## Development

    uv sync
    uv run python -m g27_garage

