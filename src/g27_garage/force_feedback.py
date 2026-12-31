from __future__ import annotations

from evdev import InputDevice, ecodes

# The first continuous mode uses a deliberately low fixed strength.
AUTOCENTER_STRENGTH_PERCENT = 3
CENTER_TOLERANCE_PERCENT = 1.0


def _write_autocenter(device: InputDevice, strength_percent: int) -> None:
    if ecodes.FF_AUTOCENTER not in device.capabilities().get(ecodes.EV_FF, []):
        raise RuntimeError("The G27 does not report FF_AUTOCENTER support.")

    if not 0 <= strength_percent <= 100:
        raise ValueError("Autocenter strength must be between 0 and 100 percent.")

    value = round(0xFFFF * strength_percent / 100)

    try:
        device.write(ecodes.EV_FF, ecodes.FF_AUTOCENTER, value)
        device.syn()
    except Exception:
        # If enabling fails partway through, make a best-effort attempt to
        # leave the wheel's autocenter setting disabled.
        try:
            device.write(ecodes.EV_FF, ecodes.FF_AUTOCENTER, 0)
            device.syn()
        except OSError:
            pass
        raise


def enable_autocenter(
    device: InputDevice,
    strength_percent: int = AUTOCENTER_STRENGTH_PERCENT,
) -> None:
    """Enable the G27's built-in centering force until explicitly disabled."""
    if not 1 <= strength_percent <= 5:
        raise ValueError(
            "For this initial implementation, autocenter strength must be "
            "between 1 and 5 percent."
        )

    _write_autocenter(device, strength_percent)


def disable_autocenter(device: InputDevice) -> None:
    """Explicitly disable the G27's built-in centering force."""
    _write_autocenter(device, 0)
