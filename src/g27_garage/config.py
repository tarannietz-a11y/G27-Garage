from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


DEFAULT_AUTOCENTER_STRENGTH_PERCENT = 20
MIN_AUTOCENTER_STRENGTH_PERCENT = 1
MAX_AUTOCENTER_STRENGTH_PERCENT = 100


class ConfigError(ValueError):
    """Raised when the saved G27 Garage configuration is invalid."""


@dataclass
class AppConfig:
    """User preferences persisted between G27 Garage launches."""

    autocenter_enabled: bool = False
    autocenter_strength_percent: int = DEFAULT_AUTOCENTER_STRENGTH_PERCENT


def config_path() -> Path:
    """Return the XDG-compliant per-user configuration file path."""
    xdg_config_home = os.environ.get("XDG_CONFIG_HOME")
    base = (
        Path(xdg_config_home).expanduser()
        if xdg_config_home
        else Path.home() / ".config"
    )
    return base / "g27-garage" / "config.json"


def _validate_config(data: dict[str, Any]) -> AppConfig:
    enabled = data.get("autocenter_enabled", False)
    if not isinstance(enabled, bool):
        raise ConfigError("'autocenter_enabled' must be true or false.")

    strength = data.get(
        "autocenter_strength_percent",
        DEFAULT_AUTOCENTER_STRENGTH_PERCENT,
    )
    if isinstance(strength, bool) or not isinstance(strength, int):
        raise ConfigError("'autocenter_strength_percent' must be an integer.")
    if not MIN_AUTOCENTER_STRENGTH_PERCENT <= strength <= MAX_AUTOCENTER_STRENGTH_PERCENT:
        raise ConfigError(
            "'autocenter_strength_percent' must be between "
            f"{MIN_AUTOCENTER_STRENGTH_PERCENT} and "
            f"{MAX_AUTOCENTER_STRENGTH_PERCENT}."
        )

    return AppConfig(
        autocenter_enabled=enabled,
        autocenter_strength_percent=strength,
    )


def load_config(path: Path | None = None) -> AppConfig:
    """Load saved preferences, returning defaults when no file exists."""
    target = path or config_path()

    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return AppConfig()
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ConfigError(f"Could not read configuration at {target}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ConfigError(f"Configuration at {target} must contain a JSON object.")

    return _validate_config(raw)


def save_config(config: AppConfig, path: Path | None = None) -> Path:
    """Atomically save preferences so partial writes cannot corrupt the file."""
    target = path or config_path()
    validated = _validate_config(asdict(config))
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)

    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            json.dump(asdict(validated), handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())

        os.chmod(temporary_path, 0o600)
        os.replace(temporary_path, target)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()

    return target
