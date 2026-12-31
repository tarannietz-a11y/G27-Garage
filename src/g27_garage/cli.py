from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
from typing import Any

from evdev import InputDevice, ecodes, list_devices
from rich import box
from rich.columns import Columns
from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import __version__
from .force_feedback import (
    AUTOCENTER_STRENGTH_PERCENT,
    CENTER_TOLERANCE_PERCENT,
    disable_autocenter,
    enable_autocenter,
)

VENDOR_ID = 0x046D
PRODUCT_ID = 0xC29B

DEFAULT_DEVICE = Path(
    "/dev/input/by-id/usb-046d_G27_Racing_Wheel-event-joystick"
)

STEERING_CODE = ecodes.ABS_X
PEDALS = (
    ("THROTTLE", ecodes.ABS_Z),
    ("BRAKE", ecodes.ABS_RZ),
    ("CLUTCH", ecodes.ABS_Y),
)

# G27 H-pattern shifter: these buttons stay active while a gear is selected.
GEAR_CODES = {
    1: 300,
    2: 301,
    3: 302,
    4: 303,
    5: 704,
    6: 705,
    -1: 710,  # Reverse
}

HAT_X_CODE = ecodes.ABS_HAT0X
HAT_Y_CODE = ecodes.ABS_HAT0Y

console = Console()


def open_g27(requested_path: str | None = None) -> InputDevice:
    """Open the G27, preferring its stable by-id path."""
    candidates: list[str] = []

    if requested_path:
        candidates.append(requested_path)
    else:
        if DEFAULT_DEVICE.exists():
            candidates.append(str(DEFAULT_DEVICE))
        candidates.extend(list_devices())

    seen: set[str] = set()
    errors: list[str] = []

    for path in candidates:
        if path in seen:
            continue
        seen.add(path)

        try:
            device = InputDevice(path)
        except (OSError, PermissionError) as exc:
            errors.append(f"{path}: {exc}")
            continue

        if (
            device.info.vendor == VENDOR_ID
            and device.info.product == PRODUCT_ID
        ):
            return device

        device.close()

        if requested_path:
            raise RuntimeError(
                "The selected device is not a Logitech G27 "
                f"(expected USB ID {VENDOR_ID:04x}:{PRODUCT_ID:04x})."
            )

    if errors and not candidates:
        details = "; ".join(errors)
        raise RuntimeError(f"Could not inspect input devices: {details}")

    raise RuntimeError(
        "G27 not found. Check the USB connection and read permissions "
        "for the event device."
    )


def key_name(code: int) -> str:
    """Return a readable Linux input name, preserving unknown key codes."""
    name = ecodes.bytype.get(ecodes.EV_KEY, {}).get(code)

    if isinstance(name, tuple):
        # Linux sometimes publishes aliases for the same numeric code.
        return name[-1]

    if isinstance(name, str):
        return name

    return f"KEY_{code}"


def build_state(device: InputDevice) -> dict[str, Any]:
    """Build the initial state from the device's reported capabilities."""
    abs_info = dict(
        device.capabilities(absinfo=True).get(ecodes.EV_ABS, [])
    )

    active_keys = set(device.active_keys())

    return {
        "abs_info": abs_info,
        "axes": {
            code: info.value
            for code, info in abs_info.items()
        },
        "keys": {
            code: code in active_keys
            for code in device.capabilities().get(ecodes.EV_KEY, [])
        },
        "hat_x": 0,
        "hat_y": 0,
    }


def normalized_value(value: int, info: Any) -> float:
    span = info.max - info.min
    if span <= 0:
        return 0.0
    return (value - info.min) / span


def make_steering_panel(
    state: dict[str, Any],
    autocenter_enabled: bool = False,
) -> Panel:
    info = state["abs_info"].get(STEERING_CODE)
    if info is None:
        return Panel("ABS_X is not reported by this device.", title="STEERING")

    value = state["axes"].get(STEERING_CODE, info.value)
    normalized = normalized_value(value, info)
    percent = (normalized * 2.0) - 1.0
    percent = max(-1.0, min(1.0, percent))

    width = 34
    marker = round((percent + 1.0) * 0.5 * width)
    marker = max(0, min(width, marker))

    meter = Text("L ", style="dim")
    meter.append("━" * marker, style="cyan")
    meter.append("●", style="bold bright_green")
    meter.append("━" * (width - marker), style="cyan")
    meter.append(" R", style="dim")

    content = Table.grid(expand=True)
    content.add_row(
        Text(f"{percent * 100:+6.1f} %", style="bold", justify="center")
    )
    content.add_row(meter)
    content.add_row(
        Text(
            f"RAW {value}    RANGE {info.min} … {info.max}",
            style="dim",
            justify="center",
        )
    )

    if not autocenter_enabled:
        center_label = Text("AUTOCENTER OFF", style="dim")
    elif abs(percent * 100.0) <= CENTER_TOLERANCE_PERCENT:
        center_label = Text("CENTERED · within ±1%", style="bold green")
    else:
        center_label = Text("RETURNING TO CENTER", style="bold yellow")
    content.add_row(center_label)

    return Panel(content, title="STEERING · ABS_X", border_style="cyan")


def make_pedals_panel(state: dict[str, Any]) -> Panel:
    table = Table(
        expand=True,
        box=box.SIMPLE,
        show_header=True,
        header_style="bold",
    )
    table.add_column("PEDAL")
    table.add_column("RAW", justify="right")
    table.add_column("PRESSED", justify="right")

    for name, code in PEDALS:
        info = state["abs_info"].get(code)
        if info is None:
            table.add_row(name, "—", "Unavailable")
            continue

        value = state["axes"].get(code, info.value)
        span = info.max - info.min
        # The G27 pedal axes are inverted: released=max, fully pressed=min.
        pressed = (
            (info.max - value) / span * 100.0
            if span > 0
            else 0.0
        )
        pressed = max(0.0, min(100.0, pressed))

        table.add_row(
            name,
            str(value),
            f"{pressed:5.1f} %",
        )

    return Panel(
        table,
        title="PEDALS · PRESSURE",
        border_style="yellow",
    )



def make_shifter_panel(state: dict[str, Any]) -> Panel:
    """Display the currently selected H-pattern gear."""
    active_gears = [
        gear
        for gear, code in GEAR_CODES.items()
        if state["keys"].get(code, False)
    ]

    if len(active_gears) > 1:
        gear_label = "MULTIPLE"
        detail = "More than one gear switch is active"
        style = "bold red"
    elif not active_gears:
        gear_label = "N"
        detail = "NEUTRAL"
        style = "bold bright_white"
    else:
        gear = active_gears[0]
        gear_label = "R" if gear == -1 else str(gear)
        detail = "REVERSE" if gear == -1 else f"GEAR {gear}"
        style = "bold bright_green"

    content = Table.grid(expand=True)
    content.add_row(
        Text(gear_label, style=style, justify="center")
    )
    content.add_row(
        Text(detail, style="dim", justify="center")
    )
    return Panel(
        content,
        title="H-PATTERN SHIFTER",
        border_style="green" if len(active_gears) <= 1 else "red",
    )


def make_hat_panel(state: dict[str, Any]) -> Panel:
    horizontal = {-1: "LEFT", 0: "CENTER", 1: "RIGHT"}
    vertical = {-1: "UP", 0: "CENTER", 1: "DOWN"}

    table = Table.grid(expand=True)
    table.add_row("Horizontal", horizontal.get(state["hat_x"], "UNKNOWN"))
    table.add_row("Vertical", vertical.get(state["hat_y"], "UNKNOWN"))

    return Panel(table, title="D-PAD", border_style="magenta")


def make_buttons_panel(state: dict[str, Any]) -> Panel:
    table = Table.grid(expand=True, padding=(0, 1))
    entries: list[Text] = []

    for code, pressed in sorted(state["keys"].items()):
        label = f"{code}: {key_name(code)}"
        entry = Text(label)
        entry.append("  ●" if pressed else "  ·",
                     style="bold green" if pressed else "dim")
        if not pressed:
            entry.stylize("dim", 0, len(label))
        entries.append(entry)

    columns = 4
    for start in range(0, len(entries), columns):
        row = entries[start : start + columns]
        while len(row) < columns:
            row.append(Text(""))
        table.add_row(*row)

    if not entries:
        table.add_row(Text("No buttons reported", style="dim"))

    pressed_count = sum(state["keys"].values())
    title = f"BUTTON MATRIX · {pressed_count} PRESSED"
    return Panel(table, title=title, border_style="green")


def render_dashboard(
    device: InputDevice,
    state: dict[str, Any],
    autocenter_enabled: bool = False,
) -> Table:
    header = Text(
        f"G27 GARAGE  ·  v{__version__}",
        style="bold bright_white",
        justify="center",
    )
    subtitle = Text(
        f"{device.name}  |  USB {device.info.vendor:04x}:{device.info.product:04x}",
        style="dim",
        justify="center",
    )

    heading = Table.grid(expand=True)
    heading.add_row(header)
    heading.add_row(subtitle)
    if autocenter_enabled:
        heading.add_row(
            Text(
                f"AUTO-CENTER ACTIVE · {AUTOCENTER_STRENGTH_PERCENT}%",
                style="bold green",
                justify="center",
            )
        )

    layout = Table.grid(expand=True, padding=(0, 0))
    layout.add_row(Panel(heading, border_style="green"))
    layout.add_row(make_steering_panel(state, autocenter_enabled))
    layout.add_row(
        Columns(
            [
                make_pedals_panel(state),
                make_shifter_panel(state),
                make_hat_panel(state),
            ],
            equal=True,
            expand=True,
        )
    )
    layout.add_row(make_buttons_panel(state))
    return layout


async def read_events(
    device: InputDevice,
    state: dict[str, Any],
) -> None:
    """Consume evdev events without exclusively grabbing the wheel."""
    async for event in device.async_read_loop():
        if event.type == ecodes.EV_ABS:
            state["axes"][event.code] = event.value

            if event.code == HAT_X_CODE:
                state["hat_x"] = event.value
            elif event.code == HAT_Y_CODE:
                state["hat_y"] = event.value

        elif event.type == ecodes.EV_KEY:
            if event.code in state["keys"]:
                # Values 1 and 2 mean press and repeat; 0 means release.
                state["keys"][event.code] = event.value != 0


async def run_dashboard(
    device: InputDevice,
    autocenter_enabled: bool = False,
) -> None:
    state = build_state(device)
    reader: asyncio.Task[None] | None = None
    autocenter_active = False

    try:
        if autocenter_enabled:
            enable_autocenter(device, AUTOCENTER_STRENGTH_PERCENT)
            autocenter_active = True
            console.print(
                f"[green]Autocenter active at {AUTOCENTER_STRENGTH_PERCENT}%.[/green] "
                "It stays active until G27 Garage exits."
            )

        reader = asyncio.create_task(read_events(device, state))

        with Live(
            render_dashboard(device, state, autocenter_active),
            console=console,
            screen=True,
            refresh_per_second=20,
        ) as live:
            while not reader.done():
                live.update(
                    render_dashboard(device, state, autocenter_active)
                )
                await asyncio.sleep(0.05)

        # Propagate a disconnect or read error from the event task.
        await reader
    finally:
        if reader is not None:
            if not reader.done():
                reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)

        if autocenter_active:
            disable_autocenter(device)
            console.print("\n[green]Autocenter disabled.[/green]")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="g27-garage",
        description="Live hardware monitor for the Logitech G27.",
    )
    parser.add_argument(
        "--device",
        help="event-device path (auto-detected by default)",
    )
    parser.add_argument(
        "--autocenter",
        action="store_true",
        help="keep the G27's low-strength centering force active until exit",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    device: InputDevice | None = None

    try:
        device = open_g27(args.device)
        console.print(
            f"[green]G27 detected:[/green] {device.name} "
            f"({device.path})"
        )
        if args.autocenter:
            console.print(
                "[yellow]The wheel will apply a gentle 3% centering force "
                "while this dashboard is running.[/yellow]"
            )
            console.print(
                "Secure the wheel mount and keep fingers and objects clear "
                "of the wheel movement."
            )
            confirmed = console.input("Enable continuous autocenter? [y/N]: ")
            if confirmed.strip().lower() not in {"y", "yes", "j", "ja"}:
                console.print("[dim]Autocenter not enabled.[/dim]")
                return

        asyncio.run(
            run_dashboard(device, autocenter_enabled=args.autocenter)
        )
    except KeyboardInterrupt:
        console.print("\n[dim]G27 Garage stopped.[/dim]")
    except (OSError, RuntimeError) as exc:
        console.print(f"[bold red]G27 Garage error:[/bold red] {exc}")
        raise SystemExit(1) from exc
    finally:
        if device is not None:
            device.close()


if __name__ == "__main__":
    main()
