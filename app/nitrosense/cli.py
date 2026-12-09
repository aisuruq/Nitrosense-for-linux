# SPDX-FileCopyrightText: 2026 Steban Martínez Gutiérrez (Sunshide.com)
# SPDX-License-Identifier: GPL-2.0-or-later
"""nitrosense-ctl: command line control of the Acer Nitro gaming features."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time

from . import __version__, effects, lightd, state as st
from .hw import FANS, KB_DIRECTIONS, KB_EFFECTS, DriverMissing, Hardware, NoPermission

ON_OFF = {"on": True, "off": False, "1": True, "0": False}


def _color(value: str) -> str:
    value = value.lstrip("#").lower()
    if not re.fullmatch(r"[0-9a-f]{6}", value):
        raise argparse.ArgumentTypeError("use an RRGGBB colour, for example ff0000")
    return value


def _percent_or_auto(value: str):
    if value == "auto":
        return "auto"
    try:
        n = int(value)
    except (TypeError, ValueError) as e:
        raise argparse.ArgumentTypeError("use a percentage from 0 to 100 or 'auto'") from e
    if not 0 <= n <= 100:
        raise argparse.ArgumentTypeError("percentage must be from 0 to 100")
    return n


def cmd_status(hw: Hardware, args) -> int:
    errors = []
    data = {
        "available": hw.available,
        "writable": hw.writable(),
        "cpu_temp": None, "gpu_temperature": None, "vram_temperature": None,
        "gpu_temp": None, "system_temp": None,
        "cpu_fan_rpm": None, "gpu_fan_rpm": None,
        "operating_mode": None, "operating_modes": [],
        "fans": {},
        "state_file": st.SYSTEM_STATE,
        "state_exists": os.path.isfile(st.SYSTEM_STATE),
        "state_valid": st.load_validated() is not None,
    }

    def t(v):
        return "n/d" if v is None else f"{v:.0f} °C"

    try:
        s = hw.sensors()
        data.update(
            cpu_temp=s.cpu_temp,
            gpu_temperature=s.gpu_core_temp,
            vram_temperature=s.gpu_vram_temp,
            gpu_temp=s.gpu_core_temp,  # Backward-compatible alias for GPU Core.
            system_temp=s.sys_temp,
            cpu_fan_rpm=s.cpu_fan,
            gpu_fan_rpm=s.gpu_fan,
        )
    except (OSError, DriverMissing, ValueError) as e:
        errors.append(f"sensores/hwmon: {e}")

    if not hw.available:
        errors.append("The 'nitrosense' driver is not loaded. Run: sudo modprobe nitrosense")
        data["errors"] = errors
        if args.json:
            print(json.dumps(data, indent=2))
        else:
            print("NitroSense    no disponible")
            print(f"CPU            {t(data['cpu_temp']):>8}")
            print(f"GPU Core       {t(data['gpu_temperature']):>8}")
            print(f"GPU VRAM       {t(data['vram_temperature']):>8}")
            print(f"System         {t(data['system_temp']):>8}")
            print("Diagnosis     The 'nitrosense' driver is not loaded")
            print("Action        Run: sudo modprobe nitrosense", file=sys.stderr)
        return 2

    for key, getter in (("operating_mode", hw.get_mode), ("operating_modes", hw.mode_choices)):
        try:
            data[key] = getter()
        except (OSError, DriverMissing, ValueError) as e:
            errors.append(f"{key}: {e}")
    for fan in FANS:
        try:
            data["fans"][fan] = vars(hw.get_fan(fan))
        except (OSError, DriverMissing, ValueError) as e:
            data["fans"][fan] = None
            errors.append(f"{fan.upper()} fan: {e}")
    for key, getter in (("coolboost", hw.get_coolboost), ("kb_timeout", hw.get_kb_timeout),
                        ("lcd_overdrive", hw.get_lcd_overdrive), ("win_key", hw.get_win_key)):
        try:
            data[key] = getter()
        except (OSError, DriverMissing, ValueError) as e:
            data[key] = None
            errors.append(f"{key}: {e}")
    try:
        data["keyboard"] = vars(hw.get_kb_backlight())
        data["keyboard"]["zones"] = [hw.get_kb_zone(z) for z in range(1, 5)]
    except (OSError, DriverMissing, ValueError) as e:
        data["keyboard"] = None
        errors.append(f"keyboard: {e}")
    data["errors"] = errors

    if args.json:
        print(json.dumps(data, indent=2))
        return 0

    print(f"CPU            {t(data['cpu_temp']):>8}   fan {data['cpu_fan_rpm'] or 0:>5} RPM")
    print(f"GPU Core       {t(data['gpu_temperature']):>8}")
    print(f"GPU VRAM       {t(data['vram_temperature']):>8}")
    print(f"GPU fan        {data['gpu_fan_rpm'] or 0:>5} RPM")
    print(f"System         {t(data['system_temp']):>8}")
    print(f"Mode           {data['operating_mode']}  (available: {' '.join(data['operating_modes'])})")
    for f in FANS:
        fan = data["fans"][f]
        if fan:
            print(f"{f.upper()} fan {fan['mode']}" + (f" {fan['percent']} %" if fan["mode"] == "custom" else ""))
        else:
            print(f"{f.upper()} fan n/a")
    print(f"CoolBoost      {data['coolboost']}")
    if data["keyboard"]:
        kb = data["keyboard"]
        print(f"Keyboard       effect {kb['effect']}, brightness {kb['brightness']} %, zones {' '.join(kb['zones'])}")
        dyn = st.load()["keyboard"]["dynamic"]["mode"]
        if dyn:
            print(f"Dynamic mode   {dyn}")
    print(f"Configuration  {'valid' if data['state_valid'] else 'missing or invalid'}")
    for error in errors:
        print(f"Diagnosis      {error}")
    return 1 if errors else 0


def cmd_mode(hw: Hardware, args) -> int:
    if args.mode is None:
        print(hw.get_mode())
        return 0
    hw.set_mode(args.mode)
    st.update(lambda state: state.update(operating_mode=args.mode))
    return 0


def cmd_fan(hw: Hardware, args) -> int:
    requested = st.load()
    changed_fans = {}

    if args.mode != "custom" and (args.cpu is not None or args.gpu is not None):
        print("nitrosense-ctl: --cpu/--gpu доступны только в режиме fan custom", file=sys.stderr)
        return 1

    if args.mode == "custom" and (args.cpu is not None or args.gpu is not None):
        target_fans = [
            fan for fan in FANS
            if getattr(args, fan) is not None
        ]
    else:
        target_fans = list(FANS)

    if args.mode == "custom":
        for fan in target_fans:
            value = getattr(args, fan)
            if value == "auto":
                requested["fans"][fan]["auto"] = True
            elif value is not None:
                requested["fans"][fan] = {"auto": False, "percent": value}

    failed = False
    for fan in target_fans:
        cfg = requested["fans"][fan]
        try:
            if args.mode == "custom":
                hw.set_fan(fan, "auto" if cfg["auto"] else "custom", cfg["percent"])
            else:
                hw.set_fan(fan, args.mode)
        except Exception as error:
            failed = True
            print(f"nitrosense-ctl: {fan.upper()} fan: {error}", file=sys.stderr)
        else:
            changed_fans[fan] = cfg

    def mutate(state):
        for fan, cfg in changed_fans.items():
            state["fans"][fan] = cfg
            state["fan_modes"][fan] = args.mode
        if not failed and len(changed_fans) == len(FANS):
            state["fan_mode"] = args.mode
            state["fan_modes"] = {"cpu": None, "gpu": None}

    if changed_fans:
        st.update(mutate)
    return 1 if failed else 0


def cmd_toggle(setter, key_path):
    def run(hw: Hardware, args) -> int:
        value = ON_OFF[args.state]
        setter(hw, value)
        def mutate(state):
            target = state
            for key in key_path[:-1]:
                target = target[key]
            target[key_path[-1]] = value
        st.update(mutate)
        return 0
    return run


def cmd_kb(hw: Hardware, args) -> int:
    state = st.load()
    kb = state["keyboard"]
    was_dynamic = kb["dynamic"]["mode"] is not None
    kb["dynamic"]["mode"] = None
    kb["effect"] = args.effect
    for key in ("brightness", "speed", "color"):
        if getattr(args, key) is not None:
            kb[key] = getattr(args, key)
    if args.direction is not None:
        kb["direction"] = KB_DIRECTIONS[args.direction]
    if args.zones:
        zones = args.zones + [args.zones[-1]] * (4 - len(args.zones))
        kb["zones"] = zones[:4]
    st.save(state)
    if was_dynamic:
        lightd.set_dynamic(hw, state)   # stops the animation, then applies the firmware effect
    else:
        st.apply_keyboard(hw, state)
    return 0


def cmd_light(hw: Hardware, args) -> int:
    if args.mode == "run":
        return lightd.run(hw)
    if args.mode == "list":
        for mode, (label, description) in effects.MODES.items():
            print(f"{mode:<8} {label}: {description}")
        return 0
    state = st.load()
    kb = state["keyboard"]
    dyn = kb["dynamic"]
    dyn["mode"] = None if args.mode == "off" else args.mode
    for key in ("color1", "color2", "speed"):
        if getattr(args, key) is not None:
            dyn[key] = getattr(args, key)
    if args.brightness is not None:
        kb["brightness"] = args.brightness
    st.save(state)
    lightd.set_dynamic(hw, state)
    return 0


def cmd_restore(hw: Hardware, args) -> int:
    if not os.path.exists(st.SYSTEM_STATE):
        return 0
    errors = []
    for attempt in range(3):
        state = st.load_validated()
        if state is None:
            return 0
        errors = st.apply(hw, state)
        if not errors:
            return 0
        if attempt < 2:
            time.sleep(0.5)
    for e in errors:
        print(f"nitrosense-ctl: {e}", file=sys.stderr)
    return 1 if errors else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="nitrosense-ctl", description="Acer NitroSense controls for Linux")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("status", help="temperatures, fans and current settings")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("mode", help="view or change operating mode")
    s.add_argument("mode", nargs="?", choices=["quiet", "default", "extreme", "turbo"])
    s.set_defaults(func=cmd_mode)

    s = sub.add_parser("fan", help="fan mode: auto, max or custom")
    s.add_argument("mode", choices=["auto", "max", "custom"])
    s.add_argument("--cpu", type=_percent_or_auto, help="0-100 or 'auto' (custom mode only)")
    s.add_argument("--gpu", type=_percent_or_auto, help="0-100 or 'auto' (custom mode only)")
    s.set_defaults(func=cmd_fan)

    for name, setter, path, help_text in (
        ("coolboost", lambda hw, v: hw.set_coolboost(v), ["coolboost"], "CoolBoost on/off"),
        ("winkey", lambda hw, v: hw.set_win_key(v), ["win_key"],         "Windows/Menu keys on/off"),
        ("overdrive", lambda hw, v: hw.set_lcd_overdrive(v), ["lcd_overdrive"], "LCD overdrive on/off"),
        ("kbtimeout", lambda hw, v: hw.set_kb_timeout(v), ["keyboard", "timeout"],
         "turn off backlight after 30 s of inactivity"),
    ):
        s = sub.add_parser(name, help=help_text)
        s.add_argument("state", choices=["on", "off"])
        s.set_defaults(func=cmd_toggle(setter, path))

    s = sub.add_parser("kb", help="keyboard lighting")
    s.add_argument("effect", choices=list(KB_EFFECTS))
    s.add_argument("--brightness", type=int, choices=[0, 25, 50, 75, 100])
    s.add_argument("--speed", type=int, choices=range(1, 10), metavar="1-9")
    s.add_argument("--direction", choices=list(KB_DIRECTIONS))
    s.add_argument("--color", type=_color, help="RRGGBB effect colour")
    s.add_argument("--zones", type=_color, nargs="+", metavar="RRGGBB",
                   help="four zone colours in static mode")
    s.set_defaults(func=cmd_kb)

    s = sub.add_parser("light", help="software-animated dynamic lighting modes")
    s.add_argument("mode", choices=[*effects.MODES, "off", "list", "run"],
                   help="thermal, aurora, load, ember; 'off' restores the firmware effect, "
                        "'list' describes modes, 'run' executes the animation")
    s.add_argument("--color1", type=_color, help="first colour (aurora)")
    s.add_argument("--color2", type=_color, help="second colour (aurora)")
    s.add_argument("--speed", type=int, choices=range(1, 10), metavar="1-9")
    s.add_argument("--brightness", type=int, choices=[0, 25, 50, 75, 100])
    s.set_defaults(func=cmd_light)

    s = sub.add_parser("restore", help="reapply saved settings")
    s.set_defaults(func=cmd_restore)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    hw = Hardware()
    try:
        if args.command == "status":
            return args.func(hw, args)
        hw.require()
        return args.func(hw, args)
    except (KeyError, TypeError, ValueError) as e:
        print(f"nitrosense-ctl: invalid configuration or response ({e})", file=sys.stderr)
        return 1
    except (DriverMissing, NoPermission, RuntimeError) as e:
        print(f"nitrosense-ctl: {e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"nitrosense-ctl: the firmware rejected the command ({e.strerror or e})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
