from __future__ import annotations

import time

from evdev import InputDevice, ecodes
from rich.console import Console

# Keep the first hardware test deliberately gentle and brief.
TEST_STRENGTH_PERCENT = 3
TEST_DURATION_SECONDS = 2.0
MAX_TEST_STRENGTH_PERCENT = 3


def run_autocenter_test(device: InputDevice) -> None:
    """Run a brief, low-strength hardware autocenter check, then disable it."""
    ff_codes = device.capabilities().get(ecodes.EV_FF, [])

    if ecodes.FF_AUTOCENTER not in ff_codes:
        raise RuntimeError(
            "The G27 does not report FF_AUTOCENTER support."
        )

    strength = min(
        max(TEST_STRENGTH_PERCENT, 0),
        MAX_TEST_STRENGTH_PERCENT,
    )
    value = round(0xFFFF * strength / 100)

    console = Console()
    console.print(
        "[bold yellow]Force-feedback check[/bold yellow]\n"
        f"Autocenter strength: {strength}% for "
        f"{TEST_DURATION_SECONDS:.1f} seconds."
    )
    console.print(
        "Place the wheel securely on a stable surface. "
        "Keep fingers and objects clear of the wheel's movement."
    )
    console.input("[dim]Press Enter to start the brief test, or Ctrl+C to cancel.[/dim]")

    try:
        device.write(ecodes.EV_FF, ecodes.FF_AUTOCENTER, value)
        device.syn()
        time.sleep(TEST_DURATION_SECONDS)
    finally:
        # FF_AUTOCENTER is a device setting, so explicitly return it to zero.
        try:
            device.write(ecodes.EV_FF, ecodes.FF_AUTOCENTER, 0)
            device.syn()
            console.print("[green]Autocenter disabled.[/green]")
        except OSError as exc:
            console.print(
                "[bold red]Could not reset autocenter to zero:[/bold red] "
                f"{exc}"
            )
            raise
