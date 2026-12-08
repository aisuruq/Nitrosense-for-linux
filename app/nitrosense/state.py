# SPDX-FileCopyrightText: 2026 Steban Martínez Gutiérrez (Sunshide.com)
# SPDX-License-Identifier: GPL-2.0-or-later
"""Persistent settings, the Linux counterpart of HKLM\\SOFTWARE\\OEM\\NitroSense.

The firmware forgets fan and keyboard settings on some power transitions and
cannot report everything back (fan behavior, Windows key), so the last chosen
values are stored and re-applied at boot and after resume, like PSSvc does.
"""

from __future__ import annotations

import copy
import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from typing import Callable, Iterator

from .hw import FANS, Hardware

SYSTEM_STATE = "/var/lib/nitrosense/state.json"

DEFAULTS = {
    "operating_mode": "default",
    "fan_mode": "auto",                 # auto | max | custom
    "fans": {
        "cpu": {"auto": False, "percent": 70},
        "gpu": {"auto": False, "percent": 30},
    },
    "coolboost": False,
    "keyboard": {
        "effect": "static",
        "brightness": 100,
        "speed": 4,
        "direction": 1,
        "color": "ff0000",
        "zones": ["ff0000", "ff0000", "ff0000", "ff0000"],
        "timeout": False,
        # software-animated modes (effects.py); mode None = use the firmware effect above
        "dynamic": {"mode": None, "color1": "ff3b00", "color2": "0066ff", "speed": 5},
    },
    "win_key": True,
    "lcd_overdrive": None,              # None: leave the firmware value alone
    "temperature_unit": "C",
}


def _merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        elif key in out:
            out[key] = value
    return out


def state_path() -> str:
    """Return the only supported configuration file."""
    return SYSTEM_STATE


@contextmanager
def _locked(shared: bool = False) -> Iterator[None]:
    directory = os.path.dirname(SYSTEM_STATE)
    os.makedirs(directory, exist_ok=True)
    lock_path = os.path.join(directory, ".state.lock")
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o664)
    try:
        fcntl.flock(fd, fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def validate(state: dict) -> list[str]:
    """Validate the persisted schema before it is used or written."""
    errors = []
    if not isinstance(state, dict):
        return ["configuration must be a JSON object"]
    if state.get("operating_mode") not in {"quiet", "default", "extreme", "turbo"}:
        errors.append("operating_mode must be quiet, default, extreme or turbo")
    if state.get("fan_mode") not in {"auto", "max", "custom"}:
        errors.append("fan_mode must be auto, max or custom")
    fans = state.get("fans")
    if not isinstance(fans, dict):
        errors.append("fans must be an object")
    else:
        for fan in FANS:
            cfg = fans.get(fan)
            if not isinstance(cfg, dict):
                errors.append(f"fans.{fan} must be an object")
                continue
            if not isinstance(cfg.get("auto"), bool):
                errors.append(f"fans.{fan}.auto must be boolean")
            percent = cfg.get("percent")
            if isinstance(percent, bool) or not isinstance(percent, int) or not 0 <= percent <= 100:
                errors.append(f"fans.{fan}.percent must be an integer from 0 to 100")
    kb = state.get("keyboard")
    if not isinstance(kb, dict):
        errors.append("keyboard must be an object")
    else:
        if kb.get("effect") not in {"static", "breathing", "neon", "wave", "shifting", "zoom"}:
            errors.append("keyboard.effect is invalid")
        brightness = kb.get("brightness")
        if isinstance(brightness, bool) or not isinstance(brightness, int) or brightness not in {0, 25, 50, 75, 100}:
            errors.append("keyboard.brightness must be 0, 25, 50, 75 or 100")
        speed = kb.get("speed")
        if isinstance(speed, bool) or not isinstance(speed, int) or not 1 <= speed <= 9:
            errors.append("keyboard.speed must be an integer from 1 to 9")
        direction = kb.get("direction")
        if direction not in {1, 2}:
            errors.append("keyboard.direction must be 1 or 2")
        for name in ("color",):
            if not isinstance(kb.get(name), str) or not _valid_hex(kb.get(name)):
                errors.append(f"keyboard.{name} must be an RRGGBB colour")
        zones = kb.get("zones")
        if not isinstance(zones, list) or len(zones) != 4 or any(
            not isinstance(color, str) or not _valid_hex(color) for color in zones
        ):
            errors.append("keyboard.zones must contain four RRGGBB colours")
        if not isinstance(kb.get("timeout"), bool):
            errors.append("keyboard.timeout must be boolean")
        dyn = kb.get("dynamic")
        if not isinstance(dyn, dict):
            errors.append("keyboard.dynamic must be an object")
        else:
            if dyn.get("mode") not in {None, "thermal", "aurora", "load", "ember"}:
                errors.append("keyboard.dynamic.mode is invalid")
            for name in ("color1", "color2"):
                if not isinstance(dyn.get(name), str) or not _valid_hex(dyn.get(name)):
                    errors.append(f"keyboard.dynamic.{name} must be an RRGGBB colour")
            dyn_speed = dyn.get("speed")
            if isinstance(dyn_speed, bool) or not isinstance(dyn_speed, int) or not 1 <= dyn_speed <= 9:
                errors.append("keyboard.dynamic.speed must be an integer from 1 to 9")
    if not isinstance(state.get("coolboost"), bool):
        errors.append("coolboost must be boolean")
    if not isinstance(state.get("win_key"), bool):
        errors.append("win_key must be boolean")
    lcd = state.get("lcd_overdrive")
    if lcd is not None and not isinstance(lcd, bool):
        errors.append("lcd_overdrive must be boolean or null")
    if state.get("temperature_unit") not in {"C", "F"}:
        errors.append("temperature_unit must be C or F")
    return errors


def _valid_hex(value: str) -> bool:
    return len(value) == 6 and all(c in "0123456789abcdef" for c in value.lower())


def load() -> dict:
    loaded = load_validated()
    return copy.deepcopy(loaded) if loaded is not None else copy.deepcopy(DEFAULTS)


def load_validated() -> dict | None:
    with _locked(shared=True):
        try:
            with open(SYSTEM_STATE) as f:
                loaded = json.load(f)
        except FileNotFoundError:
            return None
        except (OSError, json.JSONDecodeError):
            return None
        merged = _merge(DEFAULTS, loaded if isinstance(loaded, dict) else {})
        if validate(merged):
            return None
        return merged


def save(state: dict) -> str:
    merged = _merge(DEFAULTS, state if isinstance(state, dict) else {})
    errors = validate(merged)
    if errors:
        raise ValueError("; ".join(errors))
    with _locked():
        path = state_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".state-")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(merged, f, indent=2)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, 0o664)
            os.replace(tmp, path)
            directory_fd = os.open(os.path.dirname(path), os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except Exception:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
            raise
    return path


def update(mutator: Callable[[dict], None]) -> dict:
    """Atomically load, mutate and save one complete state object."""
    with _locked():
        try:
            with open(SYSTEM_STATE) as f:
                loaded = json.load(f)
        except FileNotFoundError:
            loaded = {}
        except (OSError, json.JSONDecodeError):
            loaded = {}
        state = _merge(DEFAULTS, loaded if isinstance(loaded, dict) else {})
        if validate(state):
            state = copy.deepcopy(DEFAULTS)
        mutator(state)
        merged = _merge(DEFAULTS, state)
        errors = validate(merged)
        if errors:
            raise ValueError("; ".join(errors))
        os.makedirs(os.path.dirname(SYSTEM_STATE), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(SYSTEM_STATE), prefix=".state-")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(merged, f, indent=2)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, 0o664)
            os.replace(tmp, SYSTEM_STATE)
            directory_fd = os.open(os.path.dirname(SYSTEM_STATE), os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except Exception:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
            raise
        return merged


def apply_fans(hw: Hardware, state: dict) -> list[str]:
    errors = []
    mode = state["fan_mode"]
    for fan in FANS:
        cfg = state["fans"][fan]
        try:
            if mode == "custom":
                hw.set_fan(fan, "auto" if cfg["auto"] else "custom", cfg["percent"])
            else:
                hw.set_fan(fan, mode)
        except Exception as e:
            errors.append(f"{fan.upper()} fan: {e}")
    return errors


def apply_keyboard(hw: Hardware, state: dict) -> None:
    kb = state["keyboard"]
    if kb["dynamic"]["mode"]:
        # the animation loop paints the zones; the firmware only needs the static base
        hw.set_kb_backlight("static", kb["brightness"])
        return
    hw.set_kb_backlight(kb["effect"], kb["brightness"], kb["speed"], kb["direction"], kb["color"])
    if kb["effect"] == "static":
        for zone, color in enumerate(kb["zones"], start=1):
            hw.set_kb_zone(zone, color)


def apply(hw: Hardware, state: dict) -> list[str]:
    """Apply every stored setting; returns the list of errors (empty on success)."""
    errors = validate(state)
    if errors:
        return [f"invalid configuration: {e}" for e in errors]
    errors = []
    steps = [
        ("operating mode", lambda: hw.set_mode(state["operating_mode"])),
        ("CoolBoost", lambda: hw.set_coolboost(state["coolboost"])),
        ("keyboard", lambda: apply_keyboard(hw, state)),
        ("backlight timeout", lambda: hw.set_kb_timeout(state["keyboard"]["timeout"])),
        ("Windows key", lambda: hw.set_win_key(state["win_key"])),
    ]
    if state.get("lcd_overdrive") is not None:
        steps.append(("LCD overdrive", lambda: hw.set_lcd_overdrive(state["lcd_overdrive"])))

    fan_errors = apply_fans(hw, state)
    errors.extend(f"fans: {error}" for error in fan_errors)
    for name, step in steps:
        try:
            step()
        except Exception as e:  # keep applying the rest, report at the end
            errors.append(f"{name}: {e}")
    return errors
