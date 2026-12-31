# G27 Garage

A live Linux hardware monitor for the Logitech G27 Racing Wheel. Built with Python, uv, python-evdev, and Rich.

## Features in 0.1.0

- Finds the G27 by its stable /dev/input/by-id path, with USB vendor/product fallback.
- Displays the steering axis with its reported raw range and normalized position.
- Displays all three pedal axes as raw Linux axis codes. Pedal names are intentionally not guessed.
- Displays the D-pad, every reported button, and the current H-pattern gear.
- Detects neutral when no gear switch is active, and reverse as R.
- Reads events without grabbing the device, so other applications can continue using it.
- Offers an opt-in, brief 3% hardware autocenter check; normal dashboard startup does not enable force feedback.

## Requirements

- Linux with the G27 recognized as an evdev input device.
- Python 3.11 or newer.
- [uv](https://docs.astral.sh/uv/).
- Permission to read the G27 event device.

## Run

Clone the repository and enter it:

    git clone https://github.com/tarannietz-a11y/G27-Garage.git
    cd G27-Garage

Sync the project and run the dashboard:

    uv sync
    uv run g27-garage

Use Ctrl+C to exit.

## Force-feedback check

The G27 reports `FF_CONSTANT` and `FF_AUTOCENTER`, but not `FF_SPRING`. The first test uses the wheel driver's built-in autocenter feature, which produces a restoring force that depends on steering deflection. It is intentionally limited to 3% for 2 seconds and asks for confirmation before starting. The setting is explicitly reset to zero afterward.

Run the test separately from the dashboard:

    uv run g27-garage --ffb-test

Keep the wheel securely mounted and keep fingers and objects clear of its movement. Force feedback remains disabled during normal dashboard startup.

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

