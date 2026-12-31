from __future__ import annotations

from evdev import InputDevice, ecodes

# Keep the initial interactive range deliberately gentle.
AUTOCENTER_STRENGTH_PERCENT = 3
MIN_AUTOCENTER_STRENGTH_PERCENT = 1
MAX_AUTOCENTER_STRENGTH_PERCENT = 5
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
        # If updating fails, make a best-effort attempt to leave autocenter off.
        try:
            device.write(ecodes.EV_FF, ecodes.FF_AUTOCENTER, 0)
            device.syn()
        except OSError:
            pass
        raise


def set_autocenter_strength(
    device: InputDevice,
    strength_percent: int,
) -> None:
    """Set the active autocenter strength within the guarded 1–5% range."""
    if not MIN_AUTOCENTER_STRENGTH_PERCENT <= strength_percent <= MAX_AUTOCENTER_STRENGTH_PERCENT:
        raise ValueError(
            "Autocenter strength must be between "
            f"{MIN_AUTOCENTER_STRENGTH_PERCENT} and "
            f"{MAX_AUTOCENTER_STRENGTH_PERCENT} percent."
        )

    _write_autocenter(device, strength_percent)


def enable_autocenter(
    device: InputDevice,
    strength_percent: int = AUTOCENTER_STRENGTH_PERCENT,
) -> None:
    """Enable the G27's built-in centering force until explicitly disabled."""
    set_autocenter_strength(device, strength_percent)


def disable_autocenter(device: InputDevice) -> None:
    """Explicitly disable the G27's built-in centering force."""
    _write_autocenter(device, 0)
