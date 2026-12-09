# SPDX-FileCopyrightText: 2026 Steban Martínez Gutiérrez (Sunshide.com)
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for the Python side (hw backend, persistent state, CLI) on a fake sysfs.

Run: python3 -m unittest discover -s tests -v
"""
import io
import ctypes
import json
import os
import signal
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from nitrosense import cli, effects, hw, i18n, lightd, state as st  # noqa: E402
from nitrosense.hw import GAMING_GUID, GENERIC_GUID, Hardware, calibrate  # noqa: E402

GAMING_FILES = {
    "operating_mode": "default",
    "operating_mode_choices": "quiet default extreme turbo",
    "kb_backlight": "0 0 100 0 000000",
    "kb_zone1": "000000", "kb_zone2": "000000", "kb_zone3": "000000", "kb_zone4": "000000",
    "win_key": "unknown",
    "lcd_overdrive": "0",
}
HWMON_FILES = {
    "name": "nitrosense",
    "temp1_input": "45000", "temp3_input": "32000",
    "fan1_input": "2200", "fan2_input": "2100",
    "pwm1": "128", "pwm1_enable": "2", "pwm2": "128", "pwm2_enable": "2",
}
GENERIC_FILES = {"coolboost": "0", "kb_timeout": "0"}


def make_tree(root):
    gaming = os.path.join(root, "bus/wmi/devices", GAMING_GUID)
    generic = os.path.join(root, "bus/wmi/devices", GENERIC_GUID)
    hwmon = os.path.join(gaming, "hwmon/hwmon7")
    for base, files in ((gaming, GAMING_FILES), (generic, GENERIC_FILES), (hwmon, HWMON_FILES)):
        os.makedirs(base, exist_ok=True)
        for name, value in files.items():
            with open(os.path.join(base, name), "w") as f:
                f.write(value + "\n")
    thermal = os.path.join(root, "class/thermal")
    for zone, sensor_type, temperature in (
        ("thermal_zone1", "x86_pkg_temp", "44000"),
        ("thermal_zone7", "SEN3", "81000"),
    ):
        zone_path = os.path.join(thermal, zone)
        os.makedirs(zone_path, exist_ok=True)
        with open(os.path.join(zone_path, "type"), "w") as f:
            f.write(sensor_type + "\n")
        with open(os.path.join(zone_path, "temp"), "w") as f:
            f.write(temperature + "\n")
    return gaming, generic, hwmon


def load_json(path):
    with open(path) as f:
        return json.load(f)


def read(base, name):
    with open(os.path.join(base, name)) as f:
        return f.read().strip()


class FakeSysfsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sysfs = os.path.join(self.tmp.name, "sys")
        self.gaming, self.generic, self.hwmon = make_tree(self.sysfs)
        self.state_file = os.path.join(self.tmp.name, "lib/state.json")
        os.makedirs(os.path.dirname(self.state_file))
        patches = [
            mock.patch.dict(os.environ, {"NITROSENSE_SYSFS": self.sysfs,
                                         "XDG_CONFIG_HOME": os.path.join(self.tmp.name, "cfg")}),
            mock.patch.object(st, "SYSTEM_STATE", self.state_file),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)
        self.hw = Hardware()


class HardwareTest(FakeSysfsTest):
    def test_discovery(self):
        self.assertTrue(self.hw.available)
        self.assertEqual(self.hw.hwmon, self.hwmon)

    def test_missing_driver(self):
        hw = Hardware(os.path.join(self.tmp.name, "empty"))
        self.assertFalse(hw.available)
        with mock.patch("nitrosense.hw._read_nvml_gpu_temperature", return_value=None):
            sensors = hw.sensors()
        self.assertIsNone(sensors.cpu_temp)
        self.assertIsNone(sensors.gpu_core_temp)
        self.assertIsNone(sensors.gpu_vram_temp)

    def test_external_temperature_sources_work_without_nitrosense_driver(self):
        sysfs = os.path.join(self.tmp.name, "external-sensors")
        zone = os.path.join(sysfs, "class/thermal/thermal_zone2")
        os.makedirs(zone)
        with open(os.path.join(zone, "type"), "w") as f:
            f.write("SEN3\n")
        with open(os.path.join(zone, "temp"), "w") as f:
            f.write("81000\n")
        hw_without_driver = Hardware(sysfs)
        with mock.patch("nitrosense.hw._read_nvml_gpu_temperature", return_value=52.0):
            sensors = hw_without_driver.sensors()
        self.assertFalse(hw_without_driver.available)
        self.assertIsNone(sensors.cpu_temp)
        self.assertEqual((sensors.gpu_core_temp, sensors.gpu_vram_temp), (52.0, 81.0))

    def test_sensors(self):
        with mock.patch("nitrosense.hw._read_nvml_gpu_temperature", return_value=50.0):
            s = self.hw.sensors()
        self.assertEqual((s.cpu_temp, s.gpu_core_temp, s.gpu_vram_temp, s.sys_temp),
                         (45.0, 50.0, 81.0, 32.0))
        self.assertEqual((s.cpu_fan, s.gpu_fan), (2200, 2100))

    def test_sensors_keep_cpu_and_vram_when_nvml_is_unavailable(self):
        with mock.patch("nitrosense.hw._read_nvml_gpu_temperature", return_value=None):
            sensors = self.hw.sensors()
        self.assertEqual(sensors.cpu_temp, 45.0)
        self.assertIsNone(sensors.gpu_core_temp)
        self.assertEqual(sensors.gpu_vram_temp, 81.0)
        self.assertEqual(sensors.sys_temp, 32.0)
        self.assertEqual((sensors.cpu_fan, sensors.gpu_fan), (2200, 2100))

    def test_vram_temperature_uses_sen3_and_ignores_zero(self):
        with open(os.path.join(self.sysfs, "class/thermal/thermal_zone7/temp"), "w") as f:
            f.write("0\n")
        self.assertIsNone(self.hw._read_gpu_vram_temperature())

    def test_nvml_temperature_returns_none_when_library_is_missing(self):
        with mock.patch("nitrosense.hw.ctypes.util.find_library", return_value=None), \
                mock.patch("nitrosense.hw.ctypes.CDLL", side_effect=OSError("missing")):
            self.assertIsNone(hw._read_nvml_gpu_temperature())

    def test_nvml_temperature_uses_pci_id_and_rejects_zero(self):
        def fake_nvml(temperature, read_status=0):
            library = mock.Mock()
            library.nvmlInit_v2.return_value = 0

            def get_handle(bus_id, device_out):
                ctypes.cast(device_out, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.c_void_p(1)
                return 0

            def get_temperature(_device, sensor, temperature_out):
                self.assertEqual(sensor, hw.NVML_TEMPERATURE_GPU)
                ctypes.cast(temperature_out, ctypes.POINTER(ctypes.c_uint))[0] = temperature
                return read_status

            library.nvmlDeviceGetHandleByPciBusId_v2.side_effect = get_handle
            library.nvmlDeviceGetTemperature.side_effect = get_temperature
            return library

        library = fake_nvml(52)
        with mock.patch("nitrosense.hw.ctypes.util.find_library", return_value="libnvidia-ml.so"), \
                mock.patch("nitrosense.hw.ctypes.CDLL", return_value=library):
            self.assertEqual(hw._read_nvml_gpu_temperature(), 52.0)
        self.assertEqual(library.nvmlDeviceGetHandleByPciBusId_v2.call_args.args[0],
                         b"00000000:01:00.0")
        library = fake_nvml(0)
        with mock.patch("nitrosense.hw.ctypes.util.find_library", return_value="libnvidia-ml.so"), \
                mock.patch("nitrosense.hw.ctypes.CDLL", return_value=library):
            self.assertIsNone(hw._read_nvml_gpu_temperature())
        library = fake_nvml(52, read_status=1)
        with mock.patch("nitrosense.hw.ctypes.util.find_library", return_value="libnvidia-ml.so"), \
                mock.patch("nitrosense.hw.ctypes.CDLL", return_value=library):
            self.assertIsNone(hw._read_nvml_gpu_temperature())

    def test_fan_custom_writes_speed_before_mode(self):
        self.hw.set_fan("gpu", "custom", 30)
        self.assertEqual(read(self.hwmon, "pwm2"), "76")      # round(30 * 255 / 100)
        self.assertEqual(read(self.hwmon, "pwm2_enable"), "1")
        self.assertEqual(self.hw.get_fan("gpu").mode, "custom")
        self.assertEqual(self.hw.get_fan("gpu").percent, 30)

    def test_fan_custom_sequence_enable_then_pwm(self):
        calls = []
        original = self.hw._set

        def record(base, name, value):
            calls.append((name, value))
            original(base, name, value)

        self.hw._set = record
        self.hw.set_fan("cpu", "custom", 60)
        self.assertEqual(calls, [("pwm1_enable", 1), ("pwm1", 153)])

    def test_fan_rejects_invalid_pwm(self):
        for value in (-1, 101, True, 12.5, "50"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.hw.set_fan("cpu", "custom", value)

    def test_auto_and_max_report_no_fake_custom_percent(self):
        self.hw.set_fan("cpu", "auto")
        self.assertEqual(vars(self.hw.get_fan("cpu")), {"mode": "auto", "percent": 0})
        self.hw.set_fan("cpu", "max")
        self.assertEqual(vars(self.hw.get_fan("cpu")), {"mode": "max", "percent": 0})

    def test_fan_max_and_auto(self):
        self.hw.set_fan("cpu", "max")
        self.assertEqual(read(self.hwmon, "pwm1_enable"), "0")
        self.hw.set_fan("cpu", "auto")
        self.assertEqual(read(self.hwmon, "pwm1_enable"), "2")

    def test_calibration_matches_nitrosense(self):
        # zone_kb_adjust = {0.8, 1, 1}, Math.Floor
        self.assertEqual(calibrate("ffffff"), "ccffff")
        self.assertEqual(calibrate("0a0b0c"), "080b0c")

    def test_kb_effects(self):
        self.hw.set_kb_backlight("wave", 75, 5, 1, "ff8000")
        self.assertEqual(read(self.gaming, "kb_backlight"), "3 5 75 1 cc8000")
        self.hw.set_kb_backlight("neon", 50, 3, 2, "ff0000")   # neon: no colour, no direction
        self.assertEqual(read(self.gaming, "kb_backlight"), "2 3 50 0 000000")
        self.hw.set_kb_backlight("static", 100, 9, 2, "ffffff")
        self.assertEqual(read(self.gaming, "kb_backlight"), "0 0 100 0 000000")

    def test_toggles(self):
        self.hw.set_coolboost(True)
        self.hw.set_kb_timeout(True)
        self.hw.set_win_key(False)
        self.hw.set_lcd_overdrive(True)
        self.assertEqual(read(self.generic, "coolboost"), "1")
        self.assertEqual(read(self.generic, "kb_timeout"), "1")
        self.assertEqual(read(self.gaming, "win_key"), "0")
        self.assertEqual(read(self.gaming, "lcd_overdrive"), "1")


class StateTest(FakeSysfsTest):
    def test_defaults_and_merge(self):
        with open(self.state_file, "w") as f:
            json.dump({"fan_mode": "max", "keyboard": {"brightness": 25}, "bogus": 1}, f)
        s = st.load()
        self.assertEqual(s["fan_mode"], "max")
        self.assertEqual(s["keyboard"]["brightness"], 25)
        self.assertEqual(s["keyboard"]["effect"], "static")   # default kept
        self.assertNotIn("bogus", s)

    def test_null_fan_mode_overrides_migrate_and_preserve_auto_fans(self):
        with open(self.state_file, "w") as f:
            json.dump({
                "fan_mode": "custom",
                "fan_modes": None,
                "fans": {
                    "cpu": {"auto": True, "percent": 70},
                    "gpu": {"auto": True, "percent": 30},
                },
            }, f)
        loaded = st.load_validated()
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded["fan_modes"], {"cpu": None, "gpu": None})
        calls = []
        with mock.patch.object(
            self.hw, "set_fan",
            side_effect=lambda fan, mode, *_: calls.append((fan, mode)),
        ):
            self.assertEqual(st.apply_fans(self.hw, loaded), [])
        self.assertEqual(calls, [("cpu", "auto"), ("gpu", "auto")])

    def test_apply_everything(self):
        s = st.load()
        s.update(operating_mode="extreme", fan_mode="custom", coolboost=True, win_key=False)
        s["fans"]["cpu"] = {"auto": True, "percent": 10}
        s["fans"]["gpu"] = {"auto": False, "percent": 100}
        s["keyboard"]["zones"] = ["ff0000", "00ff00", "0000ff", "ffffff"]
        self.assertEqual(st.apply(self.hw, s), [])
        self.assertEqual(read(self.gaming, "operating_mode"), "extreme")
        self.assertEqual(read(self.hwmon, "pwm1_enable"), "2")      # custom + auto checkbox
        self.assertEqual(read(self.hwmon, "pwm2_enable"), "1")
        self.assertEqual(read(self.hwmon, "pwm2"), "255")
        self.assertEqual(read(self.gaming, "kb_zone1"), "cc0000")
        self.assertEqual(read(self.gaming, "kb_zone4"), "ccffff")
        self.assertEqual(read(self.generic, "coolboost"), "1")
        self.assertEqual(read(self.gaming, "win_key"), "0")
        self.assertEqual(read(self.gaming, "lcd_overdrive"), "0")   # None: untouched

    def test_apply_sets_profile_before_both_fans(self):
        state = st.load()
        calls = []
        with (
            mock.patch.object(self.hw, "set_mode", side_effect=lambda mode: calls.append(("mode", mode))),
            mock.patch.object(self.hw, "set_fan", side_effect=lambda fan, *args: calls.append(("fan", fan))),
            mock.patch.object(self.hw, "set_coolboost"),
            mock.patch.object(st, "apply_keyboard"),
            mock.patch.object(self.hw, "set_kb_timeout"),
            mock.patch.object(self.hw, "set_win_key"),
        ):
            self.assertEqual(st.apply(self.hw, state), [])
        self.assertEqual(calls, [("mode", "default"), ("fan", "cpu"), ("fan", "gpu")])

    def test_mode_failure_does_not_prevent_fan_or_other_settings(self):
        state = st.load()
        calls = []
        with (
            mock.patch.object(self.hw, "set_mode", side_effect=OSError("profile unavailable")),
            mock.patch.object(self.hw, "set_fan", side_effect=lambda fan, *args: calls.append(fan)),
            mock.patch.object(self.hw, "set_coolboost", side_effect=lambda _: calls.append("coolboost")),
            mock.patch.object(st, "apply_keyboard", side_effect=lambda *_: calls.append("keyboard")),
            mock.patch.object(self.hw, "set_kb_timeout"),
            mock.patch.object(self.hw, "set_win_key"),
        ):
            errors = st.apply(self.hw, state)
        self.assertTrue(any("operating mode: profile unavailable" in error for error in errors))
        self.assertEqual(calls, ["cpu", "gpu", "coolboost", "keyboard"])

    def test_static_keyboard_apply_sets_zones_before_backlight_effect(self):
        state = st.load()
        calls = []
        with (
            mock.patch.object(
                self.hw, "set_kb_zone",
                side_effect=lambda zone, color: calls.append(("zone", zone)),
            ),
            mock.patch.object(
                self.hw, "set_kb_backlight",
                side_effect=lambda effect, *_: calls.append(("effect", effect)),
            ),
        ):
            st.apply_keyboard(self.hw, state)
        self.assertEqual(calls, [("zone", 1), ("zone", 2), ("zone", 3), ("zone", 4),
                                 ("effect", "static")])

    def test_apply_reports_errors_and_continues(self):
        self.hw.generic = None          # APGeAction block missing on this machine
        s = st.load()
        s["operating_mode"] = "quiet"
        errors = st.apply(self.hw, s)
        self.assertEqual(len(errors), 2)
        self.assertIn("CoolBoost", errors[0])
        self.assertIn("backlight timeout", errors[1])
        self.assertEqual(read(self.gaming, "operating_mode"), "quiet")
        self.assertEqual(read(self.hwmon, "pwm1_enable"), "2")    # later steps still applied

    def test_save_roundtrip(self):
        s = st.load()
        s["coolboost"] = True
        self.assertEqual(st.save(s), self.state_file)
        self.assertTrue(st.load()["coolboost"])

    def test_corrupt_json_falls_back_to_defaults(self):
        with open(self.state_file, "w") as f:
            f.write("{ invalid")
        s = st.load()
        self.assertEqual(s, st.DEFAULTS)

    def test_save_and_update_refuse_to_overwrite_corrupt_json(self):
        corrupt = "{ invalid"
        with open(self.state_file, "w") as f:
            f.write(corrupt)

        with self.assertRaisesRegex(ValueError, "damaged"):
            st.save(st.load())
        with self.assertRaisesRegex(ValueError, "damaged"):
            st.update(lambda s: s.update(coolboost=True))

        with open(self.state_file) as f:
            self.assertEqual(f.read(), corrupt)

    def test_update_refuses_invalid_existing_configuration(self):
        with open(self.state_file, "w") as f:
            json.dump({"operating_mode": "invalid"}, f)

        with self.assertRaisesRegex(ValueError, "invalid"):
            st.update(lambda s: s.update(coolboost=True))

        saved = load_json(self.state_file)
        self.assertEqual(saved["operating_mode"], "invalid")

    def test_save_rejects_invalid_configuration(self):
        s = st.load()
        s["fans"]["cpu"]["percent"] = 101
        with self.assertRaises(ValueError):
            st.save(s)

    def test_save_permissions_are_group_writable(self):
        st.save(st.load())
        self.assertEqual(os.stat(self.state_file).st_mode & 0o777, 0o664)
        lock = os.path.join(os.path.dirname(self.state_file), ".state.lock")
        self.assertTrue(os.path.exists(lock))
        self.assertEqual(os.stat(lock).st_mode & 0o777, 0o664)

    def test_apply_fans_reports_partial_errors(self):
        s = st.load()
        s["fan_mode"] = "custom"
        s["fans"]["cpu"] = {"auto": False, "percent": 60}
        s["fans"]["gpu"] = {"auto": False, "percent": 70}

        def set_fan(fan, mode, percent=None):
            if fan == "cpu":
                raise OSError("error CPU")

        self.hw.set_fan = set_fan
        errors = st.apply_fans(self.hw, s)
        self.assertEqual(len(errors), 1)
        self.assertIn("CPU", errors[0])

    def test_concurrent_updates_preserve_other_fields(self):
        st.save(st.load())

        def update_coolboost(value):
            st.update(lambda s: s.update(coolboost=value))

        def update_fan(value):
            st.update(lambda s: s.update(operating_mode=value))

        threads = [
            threading.Thread(target=update_coolboost, args=(True,)),
            threading.Thread(target=update_fan, args=("turbo",)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        saved = st.load()
        self.assertTrue(saved["coolboost"])
        self.assertEqual(saved["operating_mode"], "turbo")


class CliTest(FakeSysfsTest):
    def run_cli(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(list(argv))
        return code, out.getvalue()

    def run_cli_with_error(self, *argv):
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_status_json(self):
        with mock.patch("nitrosense.hw._read_nvml_gpu_temperature", return_value=52.0):
            code, out = self.run_cli("status", "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertTrue(data["available"])
        self.assertIn("state_file", data)
        self.assertEqual(data["errors"], [])
        self.assertEqual(data["cpu_temp"], 45.0)
        self.assertEqual(data["gpu_temperature"], 52.0)
        self.assertEqual(data["vram_temperature"], 81.0)
        self.assertEqual(data["gpu_temp"], data["gpu_temperature"])
        self.assertEqual(data["operating_modes"], ["quiet", "default", "extreme", "turbo"])
        self.assertEqual(data["fans"]["cpu"]["mode"], "auto")
        self.assertEqual(data["keyboard"]["zones"], ["000000"] * 4)

    def test_status_text(self):
        with mock.patch("nitrosense.hw._read_nvml_gpu_temperature", return_value=52.0):
            code, out = self.run_cli("status")
        self.assertEqual(code, 0)
        self.assertIn("45 °C", out)
        self.assertIn("GPU Core", out)
        self.assertIn("GPU VRAM", out)
        self.assertIn("52 °C", out)

    def test_mode_and_fan(self):
        self.assertEqual(self.run_cli("mode", "turbo")[0], 0)
        self.assertEqual(read(self.gaming, "operating_mode"), "turbo")
        self.assertEqual(self.run_cli("fan", "custom", "--cpu", "60", "--gpu", "auto")[0], 0)
        self.assertEqual(read(self.hwmon, "pwm1"), "153")
        self.assertEqual(read(self.hwmon, "pwm1_enable"), "1")
        self.assertEqual(read(self.hwmon, "pwm2_enable"), "2")
        saved = load_json(self.state_file)
        self.assertEqual(saved["operating_mode"], "turbo")
        self.assertEqual(saved["fans"]["cpu"], {"auto": False, "percent": 60})
        self.assertEqual(saved["fan_modes"], {"cpu": None, "gpu": None})

    def test_custom_fan_cpu_only_changes_cpu(self):
        st.save(st.load())
        calls = []
        original_set_fan = self.hw.set_fan

        def set_fan(fan, mode, percent=None):
            calls.append((fan, mode, percent))
            original_set_fan(fan, mode, percent)

        with (
            mock.patch.object(cli, "Hardware", return_value=self.hw),
            mock.patch.object(self.hw, "set_fan", side_effect=set_fan),
        ):
            code, _out, err = self.run_cli_with_error(
                "fan", "custom", "--cpu", "55"
            )

        saved = st.load()
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(calls, [("cpu", "custom", 55)])
        self.assertEqual(saved["fans"]["cpu"], {"auto": False, "percent": 55})
        self.assertEqual(saved["fans"]["gpu"], st.DEFAULTS["fans"]["gpu"])
        self.assertEqual(saved["fan_modes"], {"cpu": "custom", "gpu": None})
        self.assertEqual(saved["fan_mode"], "auto")

    def test_custom_fan_gpu_only_changes_gpu(self):
        st.save(st.load())
        calls = []
        original_set_fan = self.hw.set_fan

        def set_fan(fan, mode, percent=None):
            calls.append((fan, mode, percent))
            original_set_fan(fan, mode, percent)

        with (
            mock.patch.object(cli, "Hardware", return_value=self.hw),
            mock.patch.object(self.hw, "set_fan", side_effect=set_fan),
        ):
            code, _out, err = self.run_cli_with_error(
                "fan", "custom", "--gpu", "65"
            )

        saved = st.load()
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(calls, [("gpu", "custom", 65)])
        self.assertEqual(saved["fans"]["gpu"], {"auto": False, "percent": 65})
        self.assertEqual(saved["fans"]["cpu"], st.DEFAULTS["fans"]["cpu"])
        self.assertEqual(saved["fan_modes"], {"cpu": None, "gpu": "custom"})
        self.assertEqual(saved["fan_mode"], "auto")

    def test_custom_fan_without_arguments_applies_saved_both_fans(self):
        state = st.load()
        state["fan_mode"] = "custom"
        state["fan_modes"] = {"cpu": None, "gpu": None}
        state["fans"]["cpu"] = {"auto": False, "percent": 60}
        state["fans"]["gpu"] = {"auto": True, "percent": 30}
        st.save(state)
        calls = []
        original_set_fan = self.hw.set_fan

        def set_fan(fan, mode, percent=None):
            calls.append((fan, mode, percent))
            original_set_fan(fan, mode, percent)

        with (
            mock.patch.object(cli, "Hardware", return_value=self.hw),
            mock.patch.object(self.hw, "set_fan", side_effect=set_fan),
        ):
            code, _out, err = self.run_cli_with_error("fan", "custom")

        saved = st.load()
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(calls, [
            ("cpu", "custom", 60),
            ("gpu", "auto", 30),
        ])
        self.assertEqual(saved["fan_mode"], "custom")
        self.assertEqual(saved["fan_modes"], {"cpu": None, "gpu": None})

    def test_fan_cli_saves_only_successful_cpu_when_gpu_fails(self):
        st.save(st.load())
        original_set_fan = self.hw.set_fan
        calls = []

        def set_fan(fan, mode, percent=None):
            calls.append(fan)
            if fan == "gpu":
                raise OSError("GPU rejected mode")
            original_set_fan(fan, mode, percent)

        with mock.patch.object(cli, "Hardware", return_value=self.hw), \
                mock.patch.object(self.hw, "set_fan", side_effect=set_fan):
            code, _out, err = self.run_cli_with_error("fan", "custom", "--cpu", "90", "--gpu", "40")

        saved = st.load()
        self.assertEqual(code, 1)
        self.assertIn("GPU fan", err)
        self.assertEqual(calls, ["cpu", "gpu"])
        self.assertEqual(saved["fans"]["cpu"], {"auto": False, "percent": 90})
        self.assertEqual(saved["fans"]["gpu"], st.DEFAULTS["fans"]["gpu"])
        self.assertEqual(saved["fan_mode"], "auto")
        self.assertEqual(saved["fan_modes"], {"cpu": "custom", "gpu": None})
        self.assertEqual(saved["operating_mode"], "default")

    def test_fan_cli_saves_only_successful_gpu_when_cpu_fails(self):
        st.save(st.load())
        original_set_fan = self.hw.set_fan
        calls = []

        def set_fan(fan, mode, percent=None):
            calls.append(fan)
            if fan == "cpu":
                raise OSError("CPU rejected mode")
            original_set_fan(fan, mode, percent)

        with mock.patch.object(cli, "Hardware", return_value=self.hw), \
                mock.patch.object(self.hw, "set_fan", side_effect=set_fan):
            code, _out, err = self.run_cli_with_error("fan", "max")

        saved = st.load()
        self.assertEqual(code, 1)
        self.assertIn("CPU fan", err)
        self.assertEqual(calls, ["cpu", "gpu"])
        self.assertEqual(saved["fan_mode"], "auto")
        self.assertEqual(saved["fan_modes"], {"cpu": None, "gpu": "max"})

    def test_fan_cli_does_not_save_speed_when_pwm_write_fails(self):
        original_set = self.hw._set

        def fail_cpu_speed(base, name, value):
            if name == "pwm1":
                raise OSError("PWM speed rejected")
            original_set(base, name, value)

        with mock.patch.object(cli, "Hardware", return_value=self.hw), \
                mock.patch.object(self.hw, "_set", side_effect=fail_cpu_speed):
            code, _out, err = self.run_cli_with_error("fan", "custom", "--cpu", "80")

        saved = st.load()
        self.assertEqual(code, 1)
        self.assertIn("PWM speed rejected", err)
        self.assertEqual(saved["fans"]["cpu"], st.DEFAULTS["fans"]["cpu"])
        self.assertIsNone(saved["fan_modes"]["cpu"])
        self.assertEqual(saved["fan_mode"], "auto")


    def test_kb_and_toggles(self):
        self.assertEqual(self.run_cli("kb", "static", "--brightness", "50", "--zones", "ff0000", "00ff00")[0], 0)
        self.assertEqual(read(self.gaming, "kb_backlight"), "0 0 50 0 000000")
        self.assertEqual(read(self.gaming, "kb_zone2"), "00ff00")
        self.assertEqual(read(self.gaming, "kb_zone4"), "00ff00")   # last colour repeated
        self.assertEqual(self.run_cli("kb", "breathing", "--color", "#00FFFF", "--speed", "3")[0], 0)
        self.assertEqual(read(self.gaming, "kb_backlight"), "1 3 50 0 00ffff")
        self.assertEqual(self.run_cli("coolboost", "on")[0], 0)
        self.assertEqual(read(self.generic, "coolboost"), "1")
        self.assertEqual(self.run_cli("kbtimeout", "on")[0], 0)
        self.assertTrue(load_json(self.state_file)["keyboard"]["timeout"])

    def test_restore(self):
        self.run_cli("fan", "max")
        for name in ("pwm1_enable", "pwm2_enable"):
            with open(os.path.join(self.hwmon, name), "w") as f:
                f.write("2\n")
        self.assertEqual(self.run_cli("restore")[0], 0)
        self.assertEqual(read(self.hwmon, "pwm1_enable"), "0")
        self.assertEqual(read(self.hwmon, "pwm2_enable"), "0")
        self.assertEqual(self.run_cli("restore")[0], 0)
        self.assertEqual(read(self.hwmon, "pwm1_enable"), "0")
        self.assertEqual(read(self.hwmon, "pwm2_enable"), "0")

    def test_restore_does_not_apply_corrupt_or_missing_state(self):
        with open(self.state_file, "w") as f:
            f.write("{ broken")
        before = read(self.gaming, "operating_mode")
        self.assertEqual(self.run_cli("restore")[0], 0)
        self.assertEqual(read(self.gaming, "operating_mode"), before)

    def test_driver_missing_exit_code(self):
        with mock.patch.dict(os.environ, {"NITROSENSE_SYSFS": os.path.join(self.tmp.name, "none")}):
            err = io.StringIO()
            with mock.patch("sys.stderr", err):
                self.assertEqual(cli.main(["status"]), 2)
            self.assertIn("modprobe nitrosense", err.getvalue())


class I18nTest(FakeSysfsTest):
    def tearDown(self):
        i18n.set_language("es")

    def test_language_switch(self):
        i18n.set_language("en")
        self.assertEqual(i18n.tr("Ajustes"), "Settings")
        self.assertEqual(i18n.tr("Thermal"), "Thermal")
        i18n.set_language("es")
        self.assertEqual(i18n.tr("Ajustes"), "Ajustes")
        self.assertEqual(i18n.tr("Settings"), "Ajustes")
        self.assertEqual(i18n.tr("Thermal"), "Termómetro")

    def test_dynamic_mode_labels_are_translatable(self):
        i18n.set_language("es")
        self.assertEqual(i18n.tr(effects.MODES["thermal"][0]), "Termómetro")
        i18n.set_language("en")
        self.assertEqual(i18n.tr(effects.MODES["thermal"][0]), "Thermal")

    def test_mode_confirmation_messages_are_translated(self):
        i18n.set_language("en")
        self.assertEqual(
            i18n.tr("Operating mode changed to {mode}", mode="Quiet"),
            "Operating mode changed to Quiet",
        )
        i18n.set_language("es")
        self.assertEqual(
            i18n.tr("Operating mode changed to {mode}", mode="Silencio"),
            "Modo de funcionamiento cambiado a Silencio",
        )

    def test_language_persists_without_creating_hardware_state(self):
        self.assertEqual(i18n.load_language(), "es")
        i18n.save_language("en")
        self.assertEqual(i18n.load_language(), "en")
        self.assertFalse(os.path.exists(self.state_file))

    def test_invalid_saved_language_falls_back_to_spanish(self):
        os.makedirs(os.path.dirname(i18n.language_path()), exist_ok=True)
        with open(i18n.language_path(), "w") as f:
            f.write("xx\n")
        self.assertEqual(i18n.load_language(), "es")

    def test_invalid_language_cannot_be_saved(self):
        with self.assertRaises(ValueError):
            i18n.save_language("xx")


def channels(color):
    return effects.to_rgb(color)


class EffectsTest(unittest.TestCase):
    def test_every_mode_renders_four_colours(self):
        ctx = effects.Context(cpu_temp=55, gpu_core_temp=65, cpu_load=0.4)
        for mode in effects.MODES:
            for t in (0.0, 1.3, 77.7):
                colors = effects.render(mode, t, ctx)
                self.assertEqual(len(colors), 4, mode)
                for c in colors:
                    self.assertRegex(c, r"^[0-9a-f]{6}$")

    def test_gradient_clamps_and_interpolates(self):
        stops = effects.THERMAL_STOPS
        self.assertEqual(effects.gradient(stops, -50), (0, 0x40, 0xFF))
        self.assertEqual(effects.gradient(stops, 500), (0xFF, 0, 0))
        r, g, b = effects.gradient(stops, 40)       # half-way between blue and green
        self.assertAlmostEqual(g, (0x40 + 0xD0) / 2)

    def test_thermal_cpu_cold_gpu_hot(self):
        colors = effects.render("thermal", 0, effects.Context(cpu_temp=35, gpu_core_temp=80))
        left, right = channels(colors[0]), channels(colors[3])
        self.assertGreater(left[2], left[0])        # cold side is bluish
        self.assertGreater(right[0], right[2])      # hot side is reddish
        self.assertEqual(len(set(colors)), 4)       # a smooth ramp, not two blocks

    def test_thermal_sleeping_gpu_falls_back_to_cpu(self):
        colors = effects.render("thermal", 0, effects.Context(cpu_temp=60, gpu_core_temp=0))
        self.assertEqual(len(set(colors)), 1)
        self.assertEqual(effects.render("thermal", 0, effects.Context()), ["282828"] * 4)

    def test_thermal_pulses_only_when_hot(self):
        hot = effects.Context(cpu_temp=92, gpu_core_temp=92)
        self.assertNotEqual(effects.render("thermal", 0.05, hot), effects.render("thermal", 0.4, hot))
        warm = effects.Context(cpu_temp=60, gpu_core_temp=60)
        self.assertEqual(effects.render("thermal", 0.05, warm), effects.render("thermal", 0.4, warm))

    def test_load_bar_fills_zone_by_zone(self):
        def lit(load):
            colors = effects.render("load", 0, effects.Context(cpu_load=load))
            return [max(channels(c)) > 80 for c in colors]
        self.assertEqual(lit(0.0), [False] * 4)
        self.assertEqual(lit(0.5), [True, True, False, False])
        self.assertEqual(lit(1.0), [True] * 4)

    def test_aurora_stays_between_its_colours_and_loops(self):
        ctx = effects.Context(color1="ff0000", color2="0000ff", speed=5)
        for t in (0, 0.7, 3.1, 9.9):
            for c in effects.render("aurora", t, ctx):
                r, g, b = channels(c)
                self.assertEqual(g, 0)
                self.assertAlmostEqual(r + b, 255, delta=2)
        period = 1 / (0.04 * ctx.speed)
        self.assertEqual(effects.render("aurora", 1.0, ctx), effects.render("aurora", 1.0 + period, ctx))

    def test_ember_flickers_in_warm_tones(self):
        ctx = effects.Context(speed=5)
        seen = set()
        for i in range(40):
            for c in effects.render("ember", i * 0.1, ctx):
                r, g, b = channels(c)
                self.assertGreater(r, b)
                seen.add(c)
        self.assertGreater(len(seen), 20)


class CpuLoadTest(unittest.TestCase):
    def test_busy_fraction(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "stat")

            def write(user, idle):
                with open(path, "w") as f:
                    f.write(f"cpu  {user} 0 0 {idle} 0 0 0 0 0 0\ncpu0 1 2 3 4\n")
            write(100, 100)
            load = lightd.CpuLoad(path)
            write(175, 125)                     # +75 busy, +25 idle
            self.assertAlmostEqual(load.read(), 0.75)
            self.assertEqual(load.read(), 0.0)  # nothing elapsed

    def test_malformed_proc_stat_is_safe(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "stat")
            with open(path, "w") as f:
                f.write("malformed\n")
            load = lightd.CpuLoad(path)
            self.assertEqual(load.read(), 0.0)


class DynamicLightingTest(FakeSysfsTest):
    def setUp(self):
        super().setUp()
        self.calls = []

        def fake_systemctl(*args):
            self.calls.append(args)
            return SimpleNamespace(returncode=0, stderr="")
        patch = mock.patch.object(lightd, "_systemctl", fake_systemctl)
        patch.start()
        self.addCleanup(patch.stop)
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            self.addCleanup(signal.signal, sig, signal.getsignal(sig))

    def run_cli(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(list(argv))
        return code, out.getvalue()

    def zones(self):
        return [read(self.gaming, f"kb_zone{z}") for z in range(1, 5)]

    def test_light_command_starts_the_service_and_saves_state(self):
        self.assertEqual(self.run_cli("light", "aurora", "--color1", "#00ff00", "--speed", "3",
                                      "--brightness", "75")[0], 0)
        self.assertEqual(self.calls, [("enable", lightd.UNIT), ("reload-or-restart", lightd.UNIT)])
        saved = load_json(self.state_file)["keyboard"]
        self.assertEqual(saved["dynamic"]["mode"], "aurora")
        self.assertEqual((saved["dynamic"]["color1"], saved["dynamic"]["speed"]), ("00ff00", 3))
        self.assertEqual(read(self.gaming, "kb_backlight"), "0 0 100 0 000000")
        self.assertEqual(self.zones(), ["000000"] * 4)      # the loop paints them, not the CLI

    def test_dynamic_state_is_saved_before_starting_the_service(self):
        state = st.load()
        state["keyboard"]["dynamic"]["mode"] = "aurora"

        def verify_saved_state(*args):
            self.assertEqual(load_json(self.state_file)["keyboard"]["dynamic"]["mode"], "aurora")
            self.calls.append(args)
            return SimpleNamespace(returncode=0, stderr="")

        lightd._systemctl = verify_saved_state
        lightd.set_dynamic(self.hw, state)
        self.assertEqual(self.calls, [("enable", lightd.UNIT), ("reload-or-restart", lightd.UNIT)])

    def test_light_off_stops_first_then_restores_the_firmware_effect(self):
        self.run_cli("kb", "static", "--zones", "ff0000", "00ff00", "0000ff", "ffffff")
        self.run_cli("light", "ember")
        self.calls.clear()
        self.assertEqual(self.run_cli("light", "off")[0], 0)
        self.assertEqual(self.calls, [("disable", "--now", lightd.UNIT)])
        self.assertIsNone(load_json(self.state_file)["keyboard"]["dynamic"]["mode"])
        self.assertEqual(read(self.gaming, "kb_zone3"), "0000ff")

    def test_firmware_effect_cancels_the_dynamic_mode(self):
        self.run_cli("light", "thermal")
        self.calls.clear()
        self.assertEqual(self.run_cli("kb", "breathing", "--color", "00ffff")[0], 0)
        self.assertEqual(self.calls, [("disable", "--now", lightd.UNIT)])
        self.assertIsNone(load_json(self.state_file)["keyboard"]["dynamic"]["mode"])
        self.assertEqual(read(self.gaming, "kb_backlight"), "1 4 100 0 00ffff")

    def test_service_failure_is_reported(self):
        lightd._systemctl = lambda *a: SimpleNamespace(returncode=1, stderr="Failed to connect to bus")
        err = io.StringIO()
        with mock.patch("sys.stderr", err):
            self.assertNotEqual(cli.main(["light", "load"]), 0)
        self.assertIn("nitrosense-ctl light run", err.getvalue())

    def test_list(self):
        code, out = self.run_cli("light", "list")
        self.assertEqual(code, 0)
        for mode in effects.MODES:
            self.assertIn(mode, out)

    def test_restore_keeps_the_static_base_and_leaves_zones_to_the_loop(self):
        self.run_cli("light", "aurora")
        with open(os.path.join(self.gaming, "kb_zone1"), "w") as f:
            f.write("123456\n")
        self.assertEqual(self.run_cli("restore")[0], 0)
        self.assertEqual(read(self.gaming, "kb_zone1"), "123456")

    def test_loop_paints_the_zones_and_sets_the_base(self):
        self.run_cli("light", "aurora", "--color1", "ff0000", "--color2", "0000ff", "--brightness", "50")
        calls = []
        set_zone = self.hw.set_kb_zone
        set_backlight = self.hw.set_kb_backlight

        def record_zone(zone, color):
            calls.append(("zone", zone))
            set_zone(zone, color)

        def record_backlight(*args):
            calls.append(("backlight", args[0]))
            set_backlight(*args)

        with (
            mock.patch.object(self.hw, "set_kb_zone", side_effect=record_zone),
            mock.patch.object(self.hw, "set_kb_backlight", side_effect=record_backlight),
        ):
            self.assertEqual(lightd.run(self.hw, fps=40, max_seconds=0.5), 0)
        self.assertEqual(calls[:5], [("zone", 1), ("zone", 2), ("zone", 3), ("zone", 4),
                                     ("backlight", "static")])
        self.assertEqual(read(self.gaming, "kb_backlight"), "0 0 50 0 000000")
        zones = self.zones()
        self.assertEqual(len(set(zones)), 4)                # phase offset gives each zone its own colour
        for z in zones:
            self.assertRegex(z, r"^[0-9a-f]{6}$")

    def test_sighup_reloads_the_saved_mode(self):
        self.run_cli("light", "ember")

        def switch_off():
            state = st.load()
            state["keyboard"]["dynamic"]["mode"] = None
            st.save(state)
            os.kill(os.getpid(), signal.SIGHUP)
        timer = threading.Timer(0.3, switch_off)
        timer.start()
        started = time.monotonic()
        self.assertEqual(lightd.run(self.hw, fps=40, max_seconds=5), 0)
        timer.join()
        self.assertLess(time.monotonic() - started, 2)     # left on the reload, not on the timeout

    def test_loop_exits_at_once_when_no_mode_is_set(self):
        self.assertEqual(lightd.run(self.hw, fps=40, max_seconds=5), 0)
        self.assertEqual(self.zones(), ["000000"] * 4)

    def test_stop_service_failure_is_reported(self):
        lightd._systemctl = lambda *a: SimpleNamespace(
            returncode=1, stderr="Failed to disable unit"
        )
        state = st.load()
        state["keyboard"]["dynamic"]["mode"] = None
        with self.assertRaisesRegex(RuntimeError, "Could not stop"):
            lightd.stop_service()


class SystemFilesTest(unittest.TestCase):
    def test_installer_fails_before_dkms_changes_without_matching_headers(self):
        root = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(root, "install.sh")) as f:
            installer = f.read()
        header_check = installer.index('[[ -d "/lib/modules/$KVER/build" ]]')
        dkms_remove = installer.index('dkms remove -m nitrosense -v "$PKG_VERSION"')
        self.assertLess(header_check, dkms_remove)
        self.assertIn('dkms build -m nitrosense -v "$PKG_VERSION" -k "$KVER"', installer)
        self.assertIn('dkms install -m nitrosense -v "$PKG_VERSION" -k "$KVER" --force', installer)
        self.assertNotIn('/var/lib/dkms/nitrosense/*[!0-9.]*', installer)

    def test_restore_unit_exists_and_has_driver_ready_ordering(self):
        root = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(root, "data/nitrosense-restore.service")) as f:
            unit = f.read()
        self.assertIn("ConditionPathExists=/var/lib/nitrosense/state.json", unit)
        self.assertIn("After=systemd-udev-settle.service", unit)
        self.assertIn("/run/nitrosense-restore.lock", unit)
        self.assertIn("ExecStart=/usr/bin/flock", unit)

    def test_lights_unit_waits_for_driver_by_restarting_on_failure(self):
        root = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(root, "data/nitrosense-lights.service")) as f:
            unit = f.read()
        self.assertIn("ConditionPathExists=/var/lib/nitrosense/state.json", unit)
        self.assertNotIn("ConditionPathIsDirectory=/sys/bus/wmi/devices/", unit)
        self.assertIn("StartLimitIntervalSec=0", unit)
        self.assertIn("Restart=on-failure", unit)

    def test_resume_hook_logs_restore_result_and_never_fails_resume(self):
        root = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(root, "data/nitrosense-sleep")) as f:
            hook = f.read()
        self.assertIn('pre)', hook)
        self.assertIn('post)', hook)
        self.assertIn("NitroSense settings restored after resume", hook)
        self.assertIn("NitroSense restore after resume failed", hook)
        self.assertIn("logger -p user.err", hook)
        self.assertIn("exit 0", hook)


if __name__ == "__main__":
    unittest.main()
