"""Typed simulation suites; native simulator semantics stay in sim-runner."""

from __future__ import annotations

import copy
import io
import json
import os
import re
import stat
import zipfile
from pathlib import Path

from . import __version__
from .child import Child
from .common import HilError, decode, digest

PREFIX = "embedded-hil-runner.simulation-"
FLAGS = {
    "execution_kind": "simulation",
    "hardware_access": False,
    "physical_board_verified": False,
    "authorization_granted": False,
    "target_cleanup_verified": False,
}
MODULES = {
    "__init__.py",
    "__main__.py",
    "backend.py",
    "cli.py",
    "common.py",
    "inspect.py",
    "plan.py",
    "process.py",
    "qemu.py",
    "run.py",
    "winjob.py",
    "assets/nrf52840-uart.repl",
    "assets/esp32c3-uart.json",
}
FLASH_MODULES = MODULES | {
    "flash_image.py",
    "qemu_flash.py",
    "assets/esp32c3-idf-flash.json",
}
GPIO_MODULES = FLASH_MODULES | {"gpio_timer.py", "assets/nrf52840-gpio-timer.repl"}
S3_MODULES = GPIO_MODULES | {"qemu_s3.py", "assets/esp32s3-idf-flash.json"}
FAULT_MODULES = S3_MODULES | {"gpio_fault.py"}
WASM_MODULES = FAULT_MODULES | {
    "esp_wasm.py",
    "assets/esp32c3-esp-wasm.json",
    "assets/esp_wasm_runner.mjs",
}
SENSOR_MODULES = WASM_MODULES | {"sensor.py", "assets/nrf52840-i2c-sensor.repl"}
SPI_MODULES = SENSOR_MODULES | {"spi_sensor.py", "assets/nrf52840-spi-sensor.repl"}
WATCHDOG_MODULES = SPI_MODULES | {"watchdog.py", "assets/nrf52840-watchdog.repl"}
RTC_MODULES = WATCHDOG_MODULES | {"rtc.py", "assets/nrf52840-rtc.repl"}
EGU_MODULES = RTC_MODULES | {"egu.py", "assets/nrf52840-egu.repl"}
GPIOTE_MODULES = EGU_MODULES | {"gpiote.py", "assets/nrf52840-gpiote.repl"}
PPI_MODULES = GPIOTE_MODULES | {"ppi.py", "assets/nrf52840-ppi.repl"}
UARTE_MODULES = PPI_MODULES | {"uarte_dma.py", "assets/nrf52840-uarte-dma.repl"}
ECB_MODULES = UARTE_MODULES | {"ecb.py", "assets/nrf52840-ecb.repl"}
CLOCK_MODULES = ECB_MODULES | {"clock.py", "assets/nrf52840-clock.repl"}
PDM_MODULES = CLOCK_MODULES | {"pdm.py", "assets/nrf52840-pdm.repl"}
INVENTORIES = {
    "0.2.0": MODULES,
    "0.3.0": FLASH_MODULES,
    "0.4.0": GPIO_MODULES,
    "0.5.0": S3_MODULES,
    "0.6.0": FAULT_MODULES,
    "0.7.0": WASM_MODULES,
    "0.8.0": SENSOR_MODULES,
    "0.9.0": SPI_MODULES,
    "0.10.0": WATCHDOG_MODULES,
    "0.11.0": RTC_MODULES,
    "0.12.0": EGU_MODULES,
    "0.13.0": GPIOTE_MODULES,
    "0.14.0": PPI_MODULES,
    "0.15.0": UARTE_MODULES,
    "0.16.0": ECB_MODULES,
    "0.17.0": CLOCK_MODULES,
    "0.18.0": PDM_MODULES,
}
PDM_PROFILE = "nrf52840-pdm-v1"
PDM_FAULTS = ("none", "pdm-short-maxcnt", "pdm-channel-swap")
PDM_LABELS = {
    "model_coverage_complete": False,
    "physical_timing_verified": False,
    "physical_audio_verified": False,
    "pdm_semantics": "Renode_1.17_synthetic_PCM_stereo_DMA_and_END_IRQ29",
}
CLOCK_PROFILE = "nrf52840-clock-v1"
CLOCK_FAULTS = ("none", "clock-lf-event-missing", "clock-lf-irq-mask")
CLOCK_LABELS = {
    "model_coverage_complete": False,
    "physical_timing_verified": False,
    "physical_clock_verified": False,
    "clock_semantics": "Renode_1.17_CLOCK_tasks_events_status_and_IRQ0",
}
ECB_PROFILE = "nrf52840-ecb-v1"
ECB_FAULTS = ("none", "plaintext-stuck", "context-redirect")
ECB_LABELS = {
    "model_coverage_complete": False,
    "physical_timing_verified": False,
    "event_time_alignment_verified": False,
    "crypto_hardware_verified": False,
    "cryptographic_security_qualified": False,
    "side_channel_resistance_verified": False,
    "ecb_semantics": "Renode_1.17_fixed_AES128_block_NIST_F1_1_not_security_certification",
    "fault_semantics": "fixed_monitor_plaintext_repeat_or_valid_alternate_context_pointer",
    "observation_semantics": "paused_model_SRAM_guest_handshake_not_encryption_latency",
}

UARTE_PROFILE = "nrf52840-uarte-dma-v1"
UARTE_FAULTS = ("none", "rx-short-buffer", "rx-pointer-shift")
UARTE_LABELS = {
    "model_coverage_complete": False,
    "physical_timing_verified": False,
    "event_time_alignment_verified": False,
    "dma_hardware_verified": False,
    "uart_electrical_behavior_verified": False,
    "uarte_semantics": "Renode_1.17_UARTE1_RX_PTR_MAXCNT_AMOUNT_events_and_guarded_SRAM",
    "fault_semantics": "fixed_monitor_short_MAXCNT_or_shifted_PTR_with_STARTRX_not_wire_fault",
    "observation_semantics": "paused_model_and_SRAM_before_guest_service_not_DMA_latency",
}

PPI_PROFILE = "nrf52840-ppi-v1"
PPI_FAULTS = ("none", "ppi-channel-disable", "ppi-fork-misroute")
PPI_LABELS = {
    "model_coverage_complete": False,
    "physical_timing_verified": False,
    "event_time_alignment_verified": False,
    "ppi_routing_verified": False,
    "ppi_semantics": "Renode_1.17_TIMER0_COMPARE0_CH0_TEP_FORK_GPIOTE_OUT_subset",
    "fault_semantics": "fixed_monitor_CHENCLR_or_FORK_TEP_not_physical_fault",
    "observation_semantics": "paused_registers_and_guest_GPIO_poll_not_event_time_alignment",
}

GPIOTE_PROFILE = "nrf52840-gpiote-v1"
GPIOTE_FAULTS = ("none", "gpiote-irq-mask", "gpiote-wrong-polarity")
GPIOTE_LABELS = {
    "model_coverage_complete": False,
    "physical_timing_verified": False,
    "ppi_routing_verified": False,
    "gpiote_semantics": "Renode_1.17_CONFIG_pin_edges_EVENTS_IN_INTEN_IRQ6",
    "fault_semantics": "fixed_monitor_INTENCLR_or_CONFIG_polarity_not_physical_fault",
    "observation_semantics": "paused_pre_post_registers_and_guest_ISR_not_electrical_time",
}
EGU_PROFILE = "nrf52840-egu-v1"
EGU_FAULTS = ("none", "egu-irq-mask", "egu-channel-misroute")
EGU_LABELS = {
    "model_coverage_complete": False,
    "physical_timing_verified": False,
    "ppi_routing_verified": False,
    "egu_semantics": "Renode_1.17_TASKS_TRIGGER_EVENTS_TRIGGERED_INTEN_IRQ20",
    "fault_semantics": "fixed_monitor_INTENCLR_or_TASK_channel_substitution_not_physical_fault",
    "observation_semantics": "paused_pre_post_registers_and_guest_ISR_samples_not_host_time",
}
RTC_PROFILE = "nrf52840-rtc-v1"
RTC_FAULTS = ("none", "rtc-stop", "rtc-irq-mask")
RTC_LABELS = {
    "model_coverage_complete": False,
    "physical_timing_verified": False,
    "low_power_behavior_verified": False,
    "rtc_semantics": "Renode_1.17_32768Hz_divider_and_COMPARE0_IRQ_not_LFCLK_hardware",
    "fault_semantics": "fixed_RTC_TASKS_STOP_or_INTENCLR_not_physical_fault",
    "observation_semantics": "paused_model_registers_and_guest_IRQ_samples_not_host_time",
}
SENSOR_PROFILE = "nrf52840-i2c-sensor-v1"
SPI_PROFILE = "nrf52840-spi-sensor-v1"
WATCHDOG_PROFILE = "nrf52840-watchdog-v1"
WATCHDOG_FAULTS = ("none", "feed-timer-stop", "watchdog-stop")
WATCHDOG_LABELS = {
    "model_coverage_complete": False,
    "physical_timing_verified": False,
    "physical_reset_verified": False,
    "low_power_behavior_verified": False,
    "watchdog_semantics": "Renode_1.17_running_state_dual_RR_magic_and_RequestReset",
    "fault_semantics": "fixed_model_timer_stop_or_LimitTimer_disable_not_physical_fault",
    "reset_evidence_semantics": "raw_watchdog_log_plus_guest_reboot_and_paused_snapshots",
    "timer_observation_semantics": "guest_250kHz_TIMER0_IRQ_capture_not_host_time",
}
SENSOR_PROFILES = (SENSOR_PROFILE, SPI_PROFILE)
SENSOR_FAULTS = ("none", "temperature-stuck", "temperature-offset")
SPI_FAULTS = ("none", "temperature-stuck", "frame-slip")
SENSOR_LABELS = {
    "model_coverage_complete": False,
    "physical_timing_verified": False,
    "sensor_accuracy_verified": False,
    "i2c_electrical_behavior_verified": False,
    "sensor_observation_semantics": "paused_model_property_and_register_snapshot_not_measurement",
    "sensor_sample_semantics": "guest_TWI0_register0_signed_byte_not_calibrated_temperature",
    "timer_observation_semantics": "guest_250kHz_TIMER0_IRQ_capture_not_host_time",
}
SPI_LABELS = {
    "model_coverage_complete": False,
    "physical_timing_verified": False,
    "sensor_accuracy_verified": False,
    "spi_electrical_behavior_verified": False,
    "sensor_observation_semantics": "paused_LM74_property_SPI_enable_and_TIMER0_snapshot",
    "sensor_sample_semantics": "guest_SPI_two_byte_word_and_signed_Q4_not_calibrated_temperature",
    "frame_slip_semantics": "one_monitor_Transmit_consumes_model_byte_not_wire_fault",
    "timer_observation_semantics": "guest_250kHz_TIMER0_IRQ_capture_not_host_time",
}
GPIO_PROFILE = "nrf52840-gpio-timer-v1"
FAULT_PROFILE = "nrf52840-gpio-timer-fault-v1"
FAULTS = ("none", "gpio-stuck-low", "gpio-stuck-high", "timer-stop", "timer-irq-mask")
FAULT_SCOPE = "fixed_paused_model_input_not_physical_fault_or_root_cause_proof"
S3_PROFILE = "esp32s3-idf-flash-v1"
WASM_PROFILE = "esp32c3-wasm-flash-v1"
FLASH_PROFILES = ("esp32c3-idf-flash-v1", S3_PROFILE)
SUCCESS = ("passed", "passed_with_model_limits")
PROFILES = {
    "embedded-sim-runner.plan.v1": ("nrf52840-uart-v1", "renode"),
    "embedded-sim-runner.qemu-plan.v1": ("esp32c3-ram-uart-v1", "espressif-qemu"),
    "embedded-sim-runner.qemu-flash-plan.v1": ("esp32c3-idf-flash-v1", "espressif-qemu"),
    "embedded-sim-runner.gpio-timer-plan.v1": (GPIO_PROFILE, "renode"),
    "embedded-sim-runner.qemu-s3-flash-plan.v1": (S3_PROFILE, "espressif-qemu-xtensa"),
    "embedded-sim-runner.gpio-fault-plan.v1": (FAULT_PROFILE, "renode"),
    "embedded-sim-runner.esp-wasm-plan.v1": (WASM_PROFILE, "espressif-esp-emulator-wasm"),
    "embedded-sim-runner.sensor-plan.v1": (SENSOR_PROFILE, "renode"),
    "embedded-sim-runner.spi-sensor-plan.v1": (SPI_PROFILE, "renode"),
    "embedded-sim-runner.watchdog-plan.v1": (WATCHDOG_PROFILE, "renode"),
    "embedded-sim-runner.rtc-plan.v1": (RTC_PROFILE, "renode"),
    "embedded-sim-runner.egu-plan.v1": (EGU_PROFILE, "renode"),
    "embedded-sim-runner.ecb-plan.v1": (ECB_PROFILE, "renode"),
    "embedded-sim-runner.clock-plan.v1": (CLOCK_PROFILE, "renode"),
    "embedded-sim-runner.pdm-plan.v1": (PDM_PROFILE, "renode"),
    "embedded-sim-runner.uarte-dma-plan.v1": (UARTE_PROFILE, "renode"),
    "embedded-sim-runner.ppi-plan.v1": (PPI_PROFILE, "renode"),
    "embedded-sim-runner.gpiote-plan.v1": (GPIOTE_PROFILE, "renode"),
}
BOOTSTRAP = (
    "import runpy,sys;sys.path.insert(0,sys.argv.pop(1));"
    'runpy.run_module("sim_runner",run_name="__main__")'
)


def require(value, message, code="INVALID_INPUT"):
    if not value:
        raise HilError(code, message)


def local(path: Path) -> Path:
    path = Path(os.path.abspath(path))
    require(not str(path).startswith(("\\\\", "//")), "local paths required")
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        require(
            not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
            "links/reparse points are not supported",
        )
    return path


def read(path: Path, maximum: int, expected=None) -> tuple[bytes, dict]:
    path = local(path)
    require(path.is_file(), "regular file required")
    with path.open("rb") as stream:
        data = stream.read(maximum + 1)
    require(len(data) <= maximum, "file exceeds byte budget", "LIMIT_EXCEEDED")
    sha = digest(data)
    if expected is not None:
        require(
            isinstance(expected, str) and re.fullmatch(r"[0-9a-f]{64}", expected), "invalid SHA-256"
        )
        require(sha == expected, "bound input changed", "INPUT_DRIFT")
    return data, {"path": str(path), "sha256": sha, "bytes": len(data)}


def exact(value, keys):
    require(isinstance(value, dict) and set(value) == set(keys), "unexpected document fields")
    return value


def json_new(path: Path, doc):
    data = (json.dumps(doc, indent=2, ensure_ascii=True, allow_nan=False) + "\n").encode()
    require(len(data) <= 1024 * 1024, "JSON exceeds 1 MiB", "LIMIT_EXCEEDED")
    with path.open("xb") as stream:
        stream.write(data)
    return read(path, 1024 * 1024)[1]


def package(data: bytes) -> dict[str, bytes]:
    try:
        return _package(data)
    except (zipfile.BadZipFile, KeyError, RuntimeError, NotImplementedError, UnicodeError) as error:
        raise HilError("INVALID_INPUT", "invalid simulator wheel") from error


def _package(data: bytes) -> dict[str, bytes]:
    require(len(data) <= 8 * 1024 * 1024, "simulator wheel exceeds byte budget")
    result = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        items = archive.infolist()
        require(
            len(items) <= 64 and len({i.filename.casefold() for i in items}) == len(items),
            "invalid wheel inventory",
        )
        require(sum(i.file_size for i in items) <= 8 * 1024 * 1024, "inflated wheel exceeds budget")
        versions = [
            version
            for version in INVENTORIES
            if f"embedded_sim_runner-{version}.dist-info/METADATA" in archive.namelist()
        ]
        require(len(versions) == 1, "requires sim-runner 0.2.0 through 0.18.0 wheel")
        version = versions[0]
        modules = INVENTORIES[version]
        metadata = f"embedded_sim_runner-{version}.dist-info/"
        for item in items:
            require(not item.flag_bits & 1, "encrypted wheel members unsupported")
            name = item.filename
            require(
                re.fullmatch(r"[A-Za-z0-9_./-]+", name)
                and all(p not in ("", ".", "..") for p in name.split("/")),
                "unsafe wheel member",
            )
            require(
                item.file_size <= 1024 * 1024 and not stat.S_ISLNK(item.external_attr >> 16),
                "invalid wheel member",
            )
            if name.startswith("sim_runner/"):
                relative = name.removeprefix("sim_runner/")
                require(relative in modules, "unexpected simulator module")
                result[relative] = archive.read(item)
            else:
                require(name.startswith(metadata), "unexpected wheel package")
        require(set(result) == modules, "incomplete simulator package")
        meta = archive.read(metadata + "METADATA").decode("utf-8")
        require(
            "\nName: embedded-sim-runner\n" in "\n" + meta
            and f"\nVersion: {version}\n" in "\n" + meta,
            "simulator wheel version differs",
        )
        require(
            all(
                "extra ==" in line
                for line in meta.splitlines()
                if line.startswith("Requires-Dist:")
            ),
            "simulator runtime dependencies unsupported",
        )
    return result


def compile_plan(spec_path: Path, expected=None) -> dict:
    raw, ref = read(spec_path, 65536, expected)
    spec = exact(
        decode(raw), ("schema_version", "python", "sim_runner_wheel", "cases", "timeout_seconds")
    )
    require(spec["schema_version"] == PREFIX + "spec.v1", "unsupported simulation spec")
    timeout = spec["timeout_seconds"]
    require(
        type(timeout) is int and 1 <= timeout <= 600, "component timeout must be 1..600 seconds"
    )
    inputs = {"spec": ref}
    for key in ("python", "sim_runner_wheel"):
        row = exact(spec[key], ("path", "sha256"))
        require(isinstance(row["path"], str), "input path must be a string")
        path = Path(row["path"])
        path = path if path.is_absolute() else Path(ref["path"]).parent / path
        data, inputs[key] = read(path, 8 * 1024 * 1024, row["sha256"])
        if key == "sim_runner_wheel":
            files = package(data)
    cases = spec["cases"]
    require(isinstance(cases, list) and 1 <= len(cases) <= 8, "select 1..8 simulation cases")
    selected = []
    identities = set()
    for row in cases:
        exact(row, ("id", "plan"))
        identity = row["id"]
        require(
            isinstance(identity, str)
            and re.fullmatch(r"[A-Za-z0-9_-]{1,40}", identity)
            and identity not in identities,
            "invalid/duplicate case ID",
        )
        identities.add(identity)
        require(
            identity.upper()
            not in {"CON", "PRN", "AUX", "NUL"}
            | {prefix + str(i) for prefix in ("COM", "LPT") for i in range(1, 10)},
            "reserved case ID",
        )
        native = exact(row["plan"], ("path", "sha256"))
        require(isinstance(native["path"], str), "native plan path must be a string")
        path = Path(native["path"])
        path = path if path.is_absolute() else Path(ref["path"]).parent / path
        data, reference = read(path, 65536, native["sha256"])
        doc = decode(data)
        require(isinstance(doc, dict), "native plan must be an object")
        profile = PROFILES.get(doc.get("schema_version"))
        require(profile is not None, "unsupported native plan")
        require(
            (doc.get("profile"), doc.get("backend")) == profile,
            "unsupported simulation profile",
        )
        require(
            profile[0] != "esp32c3-idf-flash-v1"
            or set(files)
            in (
                FLASH_MODULES,
                GPIO_MODULES,
                S3_MODULES,
                FAULT_MODULES,
                WASM_MODULES,
                SENSOR_MODULES,
                SPI_MODULES,
                WATCHDOG_MODULES,
                RTC_MODULES,
                EGU_MODULES,
                GPIOTE_MODULES,
                PPI_MODULES,
                UARTE_MODULES,
                ECB_MODULES,
                CLOCK_MODULES,
                PDM_MODULES,
            ),
            "Flash plans require sim-runner 0.3.0 through 0.18.0",
        )
        require(
            profile[0] != GPIO_PROFILE
            or set(files)
            in (
                GPIO_MODULES,
                S3_MODULES,
                FAULT_MODULES,
                WASM_MODULES,
                SENSOR_MODULES,
                SPI_MODULES,
                WATCHDOG_MODULES,
                RTC_MODULES,
                EGU_MODULES,
                GPIOTE_MODULES,
                PPI_MODULES,
                UARTE_MODULES,
                ECB_MODULES,
                CLOCK_MODULES,
                PDM_MODULES,
            ),
            "GPIO plans require sim-runner 0.4.0 through 0.18.0",
        )
        require(
            profile[0] != S3_PROFILE
            or set(files)
            in (
                S3_MODULES,
                FAULT_MODULES,
                WASM_MODULES,
                SENSOR_MODULES,
                SPI_MODULES,
                WATCHDOG_MODULES,
                RTC_MODULES,
                EGU_MODULES,
                GPIOTE_MODULES,
                PPI_MODULES,
                UARTE_MODULES,
                ECB_MODULES,
                CLOCK_MODULES,
                PDM_MODULES,
            ),
            "S3 plans require sim-runner 0.5.0 through 0.18.0",
        )
        require(
            profile[0] != FAULT_PROFILE
            or set(files)
            in (
                FAULT_MODULES,
                WASM_MODULES,
                SENSOR_MODULES,
                SPI_MODULES,
                WATCHDOG_MODULES,
                RTC_MODULES,
                EGU_MODULES,
                GPIOTE_MODULES,
                PPI_MODULES,
                UARTE_MODULES,
                ECB_MODULES,
                CLOCK_MODULES,
                PDM_MODULES,
            ),
            "fault plans require sim-runner 0.6.0 through 0.18.0",
        )
        require(
            profile[0] != WASM_PROFILE
            or set(files)
            in (
                WASM_MODULES,
                SENSOR_MODULES,
                SPI_MODULES,
                WATCHDOG_MODULES,
                RTC_MODULES,
                EGU_MODULES,
                GPIOTE_MODULES,
                PPI_MODULES,
                UARTE_MODULES,
                ECB_MODULES,
                CLOCK_MODULES,
                PDM_MODULES,
            ),
            "WASM plans require sim-runner 0.7.0 through 0.18.0",
        )
        require(
            profile[0] != SENSOR_PROFILE
            or set(files)
            in (
                SENSOR_MODULES,
                SPI_MODULES,
                WATCHDOG_MODULES,
                RTC_MODULES,
                EGU_MODULES,
                GPIOTE_MODULES,
                PPI_MODULES,
                UARTE_MODULES,
                ECB_MODULES,
                CLOCK_MODULES,
                PDM_MODULES,
            ),
            "sensor plans require sim-runner 0.8.0 through 0.18.0",
        )
        require(
            profile[0] != SPI_PROFILE
            or set(files)
            in (
                SPI_MODULES,
                WATCHDOG_MODULES,
                RTC_MODULES,
                EGU_MODULES,
                GPIOTE_MODULES,
                PPI_MODULES,
                UARTE_MODULES,
                ECB_MODULES,
                CLOCK_MODULES,
                PDM_MODULES,
            ),
            "SPI sensor plans require sim-runner 0.9.0 through 0.18.0",
        )
        require(
            profile[0] != WATCHDOG_PROFILE
            or set(files)
            in (
                WATCHDOG_MODULES,
                RTC_MODULES,
                EGU_MODULES,
                GPIOTE_MODULES,
                PPI_MODULES,
                UARTE_MODULES,
                ECB_MODULES,
                CLOCK_MODULES,
                PDM_MODULES,
            ),
            "watchdog plans require sim-runner 0.10.0 through 0.18.0",
        )
        require(
            profile[0] != RTC_PROFILE
            or set(files)
            in (
                RTC_MODULES,
                EGU_MODULES,
                GPIOTE_MODULES,
                PPI_MODULES,
                UARTE_MODULES,
                ECB_MODULES,
                CLOCK_MODULES,
                PDM_MODULES,
            ),
            "RTC plans require sim-runner 0.11.0 through 0.18.0",
        )
        require(
            profile[0] != EGU_PROFILE
            or set(files)
            in (
                EGU_MODULES,
                GPIOTE_MODULES,
                PPI_MODULES,
                UARTE_MODULES,
                ECB_MODULES,
                CLOCK_MODULES,
                PDM_MODULES,
            ),
            "EGU plans require sim-runner 0.12.0 through 0.18.0",
        )
        require(
            profile[0] != GPIOTE_PROFILE
            or set(files)
            in (
                GPIOTE_MODULES,
                PPI_MODULES,
                UARTE_MODULES,
                ECB_MODULES,
                CLOCK_MODULES,
                PDM_MODULES,
            ),
            "GPIOTE plans require sim-runner 0.13.0 through 0.18.0",
        )
        require(
            profile[0] != PPI_PROFILE
            or set(files) in (PPI_MODULES, UARTE_MODULES, ECB_MODULES, CLOCK_MODULES, PDM_MODULES),
            "PPI plans require sim-runner 0.14.0 through 0.18.0",
        )
        require(
            profile[0] != UARTE_PROFILE
            or set(files) in (UARTE_MODULES, ECB_MODULES, CLOCK_MODULES, PDM_MODULES),
            "UARTE plans require sim-runner 0.15.0 through 0.18.0",
        )
        require(
            profile[0] != ECB_PROFILE or set(files) in (ECB_MODULES, CLOCK_MODULES, PDM_MODULES),
            "ECB plans require sim-runner 0.16.0 through 0.18.0",
        )
        require(
            profile[0] != CLOCK_PROFILE
            or (
                (set(files) == CLOCK_MODULES and doc.get("runner_version") == "0.17.0")
                or (set(files) == PDM_MODULES and doc.get("runner_version") == "0.18.0")
            ),
            "CLOCK plans require sim-runner 0.17.0 or 0.18.0",
        )
        require(
            profile[0] != PDM_PROFILE
            or (set(files) == PDM_MODULES and doc.get("runner_version") == "0.18.0"),
            "PDM plans require sim-runner 0.18.0",
        )
        for key, value in {
            "execution_kind": "simulation",
            "hardware_access": False,
            "physical_board_verified": False,
            "physical_firmware_identity_verified": False,
        }.items():
            require(
                type(doc.get(key)) is type(value) and doc[key] == value, "invalid native boundary"
            )
        selected.append(
            {
                "id": identity,
                "plan": reference,
                "profile": doc["profile"],
                "backend": doc["backend"],
            }
        )
    return {
        "schema_version": PREFIX + "plan.v1",
        "runner_version": __version__,
        **FLAGS,
        "component_processes_started": False,
        "native_validation_performed": False,
        "inputs": inputs,
        "package_files": {k: digest(v) for k, v in files.items()},
        "cases": selected,
        "component_timeout_seconds": timeout,
        "retries": 0,
        "python_runtime_coverage": "hash_bound_interpreter_executable_and_trusted_standard_library",
    }


def load_plan(path: Path, sha: str) -> tuple[bytes, dict]:
    raw, _ = read(path, 65536, sha)
    doc = decode(raw)
    expected = compile_plan(Path(doc["inputs"]["spec"]["path"]), doc["inputs"]["spec"]["sha256"])
    require(
        json.dumps(doc, sort_keys=True) == json.dumps(expected, sort_keys=True),
        "suite plan differs from current inputs",
        "INPUT_DRIFT",
    )
    return raw, doc


def run(path: Path, sha: str, output: Path) -> dict:
    require(
        os.name == "nt",
        "simulation orchestration currently requires Windows",
        "UNSUPPORTED_PLATFORM",
    )
    raw, plan = load_plan(path, sha)
    output = local(output.parent) / output.name
    require(not output.exists() and not output.is_symlink(), "output directory exists")
    output.mkdir()
    (output / "plan.json").write_bytes(raw)
    (output / "source-spec.json").write_bytes(
        read(Path(plan["inputs"]["spec"]["path"]), 65536, plan["inputs"]["spec"]["sha256"])[0]
    )
    component = output / "component"
    bundle = package(
        read(
            Path(plan["inputs"]["sim_runner_wheel"]["path"]),
            8 * 1024 * 1024,
            plan["inputs"]["sim_runner_wheel"]["sha256"],
        )[0]
    )
    for name, data in bundle.items():
        target = component / "sim_runner" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    (output / "plans").mkdir()
    (output / "runs").mkdir()
    cases = [
        {"id": row["id"], "status": "not_run", "preflight_passed": False} for row in plan["cases"]
    ]
    calls = []
    errors = []
    trace_sources = []
    native_files = []

    def invoke(arguments):
        python = plan["inputs"]["python"]
        read(Path(python["path"]), 8 * 1024 * 1024, python["sha256"])
        for name, expected_hash in plan["package_files"].items():
            read(component / "sim_runner" / name, 1024 * 1024, expected_hash)
        name = f"call-{len(calls) + 1:03}"
        command = [python["path"], "-I", "-S", "-B", "-c", BOOTSTRAP, str(component), *arguments]
        try:
            child = Child(command, output, name, jsonl=False)
        except (HilError, OSError, RuntimeError) as error:
            calls.append(
                {
                    "name": name,
                    "arguments": arguments,
                    "exit_code": None,
                    "cleanup": {"process_tree_stopped": False, "capture_complete": False},
                    "error": "PROCESS_START_UNCERTAIN",
                }
            )
            with (output / "calls.jsonl").open("ab") as stream:
                stream.write((json.dumps(calls[-1], ensure_ascii=True) + "\n").encode())
            raise HilError(
                "PROCESS_START_UNCERTAIN", "component startup cleanup not observed"
            ) from error
        error = None
        code, stdout = None, b""
        try:
            code, stdout = child.control(plan["component_timeout_seconds"], lambda: None)
        except (HilError, KeyboardInterrupt) as caught:
            error = (
                caught
                if isinstance(caught, HilError)
                else HilError("CANCELLED", "simulation suite cancelled")
            )
        finally:
            cleanup = child.stop(5)
            record = {
                "name": name,
                "arguments": arguments,
                "exit_code": code,
                "cleanup": cleanup,
                "error": None if error is None else error.code,
            }
            calls.append(record)
            with (output / "calls.jsonl").open("ab") as stream:
                stream.write((json.dumps(record, ensure_ascii=True) + "\n").encode())
        require(
            cleanup["process_tree_stopped"] and cleanup["capture_complete"],
            "component cleanup incomplete",
            "CLEANUP_FAILED",
        )
        if error:
            raise error
        require(
            not cleanup["forced_termination"], "component was forcibly stopped", "COMPONENT_FAILED"
        )
        value = decode(stdout)
        require(isinstance(value, dict), "component returned no JSON object", "COMPONENT_FAILED")
        require(
            value.get("hardware_access") is False
            and value.get("physical_board_verified") is False
            and value.get("execution_kind") == "simulation",
            "component boundary differs",
            "COMPONENT_FAILED",
        )
        return code, value

    try:
        for row, state in zip(plan["cases"], cases, strict=True):
            staged = output / "plans" / (row["id"] + ".json")
            staged.write_bytes(read(Path(row["plan"]["path"]), 65536, row["plan"]["sha256"])[0])
            code, value = invoke(
                ["inspect-plan", "--plan", str(staged), "--sha256", row["plan"]["sha256"]]
            )
            require(
                code == 0
                and value.get("ok") is True
                and value.get("executables_started") is False
                and value.get("profile") == row["profile"],
                "native preflight failed",
                "PREFLIGHT_FAILED",
            )
            state["preflight_passed"] = True
        for row, state in zip(plan["cases"], cases, strict=True):
            state["status"] = "execution_attempted"
            staged = output / "plans" / (row["id"] + ".json")
            destination = output / "runs" / row["id"]
            code, value = invoke(
                [
                    "run",
                    "--plan",
                    str(staged),
                    "--sha256",
                    row["plan"]["sha256"],
                    "--output-dir",
                    str(destination),
                ]
            )
            report_path = destination / "report.json"
            report_data, reference = read(report_path, 1024 * 1024)
            require(
                decode(report_data) == value and value.get("profile") == row["profile"],
                "native response/report differs",
                "COMPONENT_FAILED",
            )
            inspect_code, inspected = invoke(
                ["inspect-report", "--report", str(report_path), "--sha256", reference["sha256"]]
            )
            require(
                inspect_code == 0
                and inspected.get("ok") is True
                and inspected.get("executables_started") is False
                and inspected.get(
                    "recorded_status" if row["profile"] == WASM_PROFILE else "report_status"
                )
                == value.get("status"),
                "native report integrity failed",
                "COMPONENT_FAILED",
            )
            require(
                type(value.get("ok")) is bool and code == (0 if value["ok"] else 1),
                "native exit/verdict mismatch",
                "COMPONENT_FAILED",
            )
            require(
                value.get("status") in (*SUCCESS, "failed")
                and value["ok"] is (value["status"] in SUCCESS),
                "native verdict mismatch",
                "COMPONENT_FAILED",
            )
            state.update(
                status=value["status"],
                report=reference,
                native_report_inspected=True,
                native_errors=value.get("errors"),
            )
            if row["profile"] in FLASH_PROFILES:
                state.update(model_limits(value))
            if row["profile"] == S3_PROFILE:
                state.update(s3_evidence(value))
            if row["profile"] == WASM_PROFILE:
                state.update(wasm_evidence(value))
            if row["profile"] in (GPIO_PROFILE, FAULT_PROFILE):
                state.update(gpio_evidence(value))
            if row["profile"] in SENSOR_PROFILES:
                state.update(sensor_evidence(value))
            if row["profile"] == WATCHDOG_PROFILE:
                state.update(watchdog_evidence(value))
            if row["profile"] == RTC_PROFILE:
                state.update(rtc_evidence(value))
            if row["profile"] == EGU_PROFILE:
                state.update(egu_evidence(value))
            if row["profile"] == ECB_PROFILE:
                state.update(ecb_evidence(value))
            if row["profile"] == CLOCK_PROFILE:
                state.update(clock_evidence(value))
            if row["profile"] == PDM_PROFILE:
                state.update(pdm_evidence(value))
            if row["profile"] == UARTE_PROFILE:
                state.update(uarte_evidence(value))
            if row["profile"] == PPI_PROFILE:
                state.update(ppi_evidence(value))
            if row["profile"] == GPIOTE_PROFILE:
                state.update(gpiote_evidence(value))
            native_files.append(report_path)
            for filename, artifact in value["artifacts"].items():
                require(native_artifact_name(filename), "invalid native artifact name")
                artifact_path = destination / filename
                read(artifact_path, 16 * 1024 * 1024, artifact["sha256"])
                native_files.append(artifact_path)
            trace_sources.append(
                {
                    "id": row["id"],
                    "format": "sim-runner-report",
                    "path": report_path.relative_to(output).as_posix(),
                    "sha256": reference["sha256"],
                    "clock_domain": "sim-" + row["id"],
                }
            )
            if not value["ok"]:
                raise HilError(
                    "SIMULATION_FAILED", "native simulation failed; subsequent cases not run"
                )
        load_plan(path, sha)
    except (HilError, OSError, ValueError, KeyError, TypeError, KeyboardInterrupt) as error:
        errors.append(
            {
                "code": getattr(
                    error,
                    "code",
                    "CANCELLED" if isinstance(error, KeyboardInterrupt) else "EVIDENCE_INVALID",
                ),
                "message": str(error)[:1024],
            }
        )
    trace_ref = None
    if trace_sources:
        trace_ref = json_new(
            output / "trace-input.json",
            {"schema_version": "embedded-trace.input.v1", "sources": trace_sources},
        )
    partial_names = {
        "plan.json",
        "runtime-lock.json",
        "firmware.elf",
        "firmware.bin",
        "model.json",
        "model.repl",
        "run.resc",
        "renode.config",
        "backend.stdout.bin",
        "backend.stderr.bin",
        "uart.bin",
        "report.json",
        "flash-input.bin",
        "flash-work.bin",
        "esp32c3-rom.bin",
        "esp32s3_rev0_rom.bin",
        "efuse-initial.bin",
        "efuse-work.bin",
        "runner.mjs",
    }
    for row in plan["cases"]:
        directory = output / "runs" / row["id"]
        if directory.is_dir():
            native_files += [
                p for p in directory.iterdir() if p.name in partial_names and p.is_file()
            ]
            native_files += [
                directory / name for name in WASM_COMPONENTS if (directory / name).is_file()
            ]
    evidence_paths = [p for p in output.iterdir() if p.is_file()]
    evidence_paths += (
        list((output / "plans").glob("*.json"))
        + list(component.rglob("*.py"))
        + list(component.rglob("*.json"))
        + list(component.rglob("*.repl"))
        + list(component.rglob("*.mjs"))
        + native_files
    )
    evidence = {
        p.relative_to(output).as_posix(): read(p, 16 * 1024 * 1024)[1] for p in evidence_paths
    }
    report = {
        "schema_version": PREFIX + "report.v1",
        **FLAGS,
        "ok": not errors,
        "status": "failed"
        if errors
        else (
            "passed_with_model_limits"
            if any(case["status"] == "passed_with_model_limits" for case in cases)
            else "passed"
        ),
        "plan_sha256": digest(raw),
        "component_start_attempted": bool(calls),
        "component_processes_started": any(
            c["cleanup"].get("owner_pid") is not None for c in calls
        ),
        "cases": cases,
        "calls": calls,
        "trace_input": trace_ref,
        "artifacts": evidence,
        "errors": errors,
        "emulator_processes_stopped": all(c["cleanup"]["process_tree_stopped"] for c in calls),
        "retries": 0,
    }
    json_new(output / "report.json", report)
    return report


def model_limits(native):
    require(
        native.get("model_coverage_complete") is False
        and native.get("security_features_verified") is False,
        "invalid Flash coverage claim",
        "COMPONENT_FAILED",
    )
    assertions = native.get("assertions")
    diagnostics = assertions.get("model_diagnostics") if isinstance(assertions, dict) else []
    require(isinstance(diagnostics, list), "invalid model diagnostics", "COMPONENT_FAILED")
    if native["ok"]:
        require(
            (native["status"] == "passed_with_model_limits") is bool(diagnostics),
            "model diagnostic status differs",
            "COMPONENT_FAILED",
        )
    return {
        "model_diagnostics": diagnostics,
        "model_coverage_complete": False,
        "security_features_verified": False,
    }


def gpio_evidence(native):
    """Summarize native declarations; only the simulator evaluates GPIO/IRQ policy."""
    fault = native.get("profile") == FAULT_PROFILE
    require(
        native.get("schema_version")
        == (
            "embedded-sim-runner.gpio-fault-report.v1"
            if fault
            else "embedded-sim-runner.gpio-timer-report.v1"
        )
        and native.get("model_coverage_complete") is False
        and native.get("physical_timing_verified") is False,
        "invalid GPIO report/coverage claim",
        "COMPONENT_FAILED",
    )
    labels = {
        "gpio_observation_semantics": "paused_model_register_snapshot_not_electrical_waveform",
        "timer_observation_semantics": "guest_reported_250kHz_capture_in_TIMER0_IRQ_not_host_time",
    }
    require(
        all(native.get(k) == v for k, v in labels.items()),
        "GPIO observation semantics differ",
        "COMPONENT_FAILED",
    )
    assertions = native.get("assertions")
    require(assertions is None or isinstance(assertions, dict), "invalid GPIO assertions")
    require(not native["ok"] or isinstance(assertions, dict), "passing GPIO assertions missing")
    samples, observations = None, None
    if assertions is not None:
        samples, observations = assertions.get("samples"), assertions.get("model_observations")
        require(
            isinstance(samples, list)
            and len(samples) <= 64
            and isinstance(observations, list)
            and len(observations) <= 16,
            "invalid GPIO evidence summary",
        )
    result = {
        "model_coverage_complete": False,
        "physical_timing_verified": False,
        **labels,
        "gpio_evidence": {"samples": samples, "model_observations": observations},
    }
    if fault:
        scenario = native.get("fault_scenario")
        require(
            scenario in FAULTS and native.get("fault_scope") == FAULT_SCOPE,
            "invalid fault identity",
        )
        if assertions is not None:
            require(
                type(assertions.get("nominal_regression_passed")) is bool
                and isinstance(assertions.get("fault"), dict)
                and assertions["fault"].get("id") == scenario
                and (
                    assertions["fault"].get("effect_observed") is None
                    or type(assertions["fault"].get("effect_observed")) is bool
                ),
                "invalid native fault declarations",
            )
        result.update(
            fault_scenario=scenario,
            fault_scope=FAULT_SCOPE,
            fault_request={
                "id": scenario,
                "requested_virtual_ms": None if scenario == "none" else 22,
            },
            fault_evidence=copy.deepcopy(assertions),
            native_errors=copy.deepcopy(native.get("errors")),
            virtual_time=copy.deepcopy(native.get("virtual_time")),
        )
    return result


def pdm_evidence(native):
    """Carry the native verdict and observations into the suite report."""
    require(
        native.get("schema_version") == "embedded-sim-runner.pdm-report.v1"
        and native.get("profile") == PDM_PROFILE
        and all(type(native.get(k)) is type(v) and native[k] == v for k, v in PDM_LABELS.items()),
        "invalid PDM identity/qualification",
    )
    fault, budget, assertions = (
        native.get(k) for k in ("fault_scenario", "virtual_time", "assertions")
    )
    require(type(fault) is str and fault in PDM_FAULTS, "invalid PDM fault")
    require(
        isinstance(budget, dict)
        and set(budget) == {"domain", "requested_ms", "completed"}
        and budget["domain"] == "renode_emulation"
        and type(budget["requested_ms"]) is int
        and budget["requested_ms"] == 2
        and type(budget["completed"]) is bool,
        "invalid PDM virtual budget",
    )
    require(
        isinstance(assertions, dict) or assertions is None and not native["ok"],
        "invalid PDM evidence",
    )
    if assertions is not None:
        require(
            assertions.get("fault_scenario") == fault
            and all(
                type(assertions.get(k)) is type(v) and assertions[k] == v
                for k, v in PDM_LABELS.items()
            )
            and type(assertions.get("nominal_regression_passed")) is bool
            and isinstance(assertions.get("samples"), list)
            and len(assertions["samples"]) <= 1
            and isinstance(assertions.get("model_observations"), list)
            and len(assertions["model_observations"]) in (0, 3),
            "invalid PDM declarations",
        )
        effect = exact(assertions.get("fault"), ("id", "effect_observed", "status"))
        value = effect["effect_observed"]
        require(
            effect["id"] == fault
            and (value is None or type(value) is bool)
            and effect["status"]
            == ("not_evaluated" if value is None else "observed" if value else "not_observed")
            and (fault != "none" or value is None)
            and (not native["ok"] or (fault == "none" and assertions["nominal_regression_passed"])),
            "invalid PDM effect",
        )
    return {
        **PDM_LABELS,
        "fault_scenario": fault,
        "fault_request": {"id": fault, "phase": None if fault == "none" else "pre_start"},
        "pdm_evidence": copy.deepcopy(assertions),
        "native_errors": copy.deepcopy(native.get("errors")),
        "virtual_time": copy.deepcopy(budget),
    }


def clock_evidence(native):
    """Carry the native verdict and observations into the suite report."""
    require(
        native.get("schema_version") == "embedded-sim-runner.clock-report.v1"
        and native.get("profile") == CLOCK_PROFILE
        and all(type(native.get(k)) is type(v) and native[k] == v for k, v in CLOCK_LABELS.items()),
        "invalid CLOCK identity/qualification",
    )
    fault, clock, assertions = (
        native.get(k) for k in ("fault_scenario", "virtual_time", "assertions")
    )
    require(type(fault) is str and fault in CLOCK_FAULTS, "invalid CLOCK fault")
    require(
        isinstance(clock, dict)
        and set(clock) == {"domain", "requested_ms", "completed"}
        and clock["domain"] == "renode_emulation"
        and type(clock["requested_ms"]) is int
        and clock["requested_ms"] == 40
        and type(clock["completed"]) is bool,
        "invalid CLOCK virtual budget",
    )
    require(
        isinstance(assertions, dict) or assertions is None and not native["ok"],
        "invalid CLOCK evidence",
    )
    if assertions is not None:
        require(
            assertions.get("fault_scenario") == fault
            and all(
                type(assertions.get(k)) is type(v) and assertions[k] == v
                for k, v in CLOCK_LABELS.items()
            )
            and type(assertions.get("nominal_regression_passed")) is bool
            and isinstance(assertions.get("samples"), list)
            and len(assertions["samples"]) <= 2
            and isinstance(assertions.get("model_observations"), list)
            and len(assertions["model_observations"]) in (0, 5),
            "invalid CLOCK declarations",
        )
        effect = exact(assertions.get("fault"), ("id", "effect_observed", "status"))
        value = effect["effect_observed"]
        require(
            effect["id"] == fault
            and (value is None or type(value) is bool)
            and effect["status"]
            == ("not_evaluated" if value is None else "observed" if value else "not_observed")
            and (fault != "none" or value is None),
            "invalid CLOCK effect",
        )
    return {
        **CLOCK_LABELS,
        "fault_scenario": fault,
        "fault_request": {"id": fault, "phase": None if fault == "none" else "PRE_SERVICE"},
        "clock_evidence": copy.deepcopy(assertions),
        "native_errors": copy.deepcopy(native.get("errors")),
        "virtual_time": copy.deepcopy(clock),
    }


def ecb_evidence(native):
    """Copy inspected bounded ECB declarations without replaying native policy."""
    require(
        native.get("schema_version") == "embedded-sim-runner.ecb-report.v1"
        and native.get("profile") == ECB_PROFILE
        and all(type(native.get(k)) is type(v) and native[k] == v for k, v in ECB_LABELS.items()),
        "invalid native ECB identity/qualification",
    )
    fault, clock, assertions = (
        native.get(k) for k in ("fault_scenario", "virtual_time", "assertions")
    )
    require(type(fault) is str and fault in ECB_FAULTS, "invalid ECB fault")
    require(
        isinstance(clock, dict)
        and set(clock) == {"domain", "requested_ms", "completed"}
        and clock["domain"] == "renode_emulation"
        and type(clock["requested_ms"]) is int
        and clock["requested_ms"] == 40
        and type(clock["completed"]) is bool,
        "invalid ECB clock",
    )
    require(assertions is None or isinstance(assertions, dict), "invalid ECB evidence")
    require(not native["ok"] or isinstance(assertions, dict), "passing ECB lacks evidence")
    if assertions is not None:
        require(
            type(assertions.get("nominal_regression_passed")) is bool
            and isinstance(assertions.get("samples"), list)
            and len(assertions["samples"]) <= 16
            and isinstance(assertions.get("model_observations"), list)
            and len(assertions["model_observations"]) <= 16,
            "invalid bounded ECB declarations",
        )
        effect = assertions.get("fault")
        require(
            isinstance(effect, dict)
            and effect.get("id") == fault
            and (effect.get("effect_observed") is None or type(effect["effect_observed"]) is bool),
            "invalid ECB effect",
        )
    return {
        **ECB_LABELS,
        "fault_scenario": fault,
        "fault_request": {"id": fault, "stimulus_index": None if fault == "none" else 4},
        "ecb_evidence": copy.deepcopy(assertions),
        "native_errors": copy.deepcopy(native.get("errors")),
        "virtual_time": copy.deepcopy(clock),
    }


def uarte_evidence(native):
    """Copy inspected bounded UARTE declarations without replaying native policy."""
    require(
        native.get("schema_version") == "embedded-sim-runner.uarte-dma-report.v1"
        and native.get("profile") == UARTE_PROFILE
        and all(type(native.get(k)) is type(v) and native[k] == v for k, v in UARTE_LABELS.items()),
        "invalid native UARTE identity/qualification",
    )
    fault, clock, assertions = (
        native.get(k) for k in ("fault_scenario", "virtual_time", "assertions")
    )
    require(type(fault) is str and fault in UARTE_FAULTS, "invalid UARTE fault")
    require(
        isinstance(clock, dict)
        and set(clock) == {"domain", "requested_ms", "completed"}
        and clock["domain"] == "renode_emulation"
        and type(clock["requested_ms"]) is int
        and clock["requested_ms"] == 40
        and type(clock["completed"]) is bool,
        "invalid UARTE clock",
    )
    require(assertions is None or isinstance(assertions, dict), "invalid UARTE evidence")
    require(not native["ok"] or isinstance(assertions, dict), "passing UARTE lacks evidence")
    if assertions is not None:
        require(
            type(assertions.get("nominal_regression_passed")) is bool
            and isinstance(assertions.get("samples"), list)
            and len(assertions["samples"]) <= 16
            and isinstance(assertions.get("model_observations"), list)
            and len(assertions["model_observations"]) <= 16,
            "invalid bounded UARTE declarations",
        )
        effect = assertions.get("fault")
        require(
            isinstance(effect, dict)
            and effect.get("id") == fault
            and (effect.get("effect_observed") is None or type(effect["effect_observed"]) is bool),
            "invalid UARTE effect",
        )
    return {
        **UARTE_LABELS,
        "fault_scenario": fault,
        "fault_request": {"id": fault, "stimulus_index": None if fault == "none" else 4},
        "uarte_evidence": copy.deepcopy(assertions),
        "native_errors": copy.deepcopy(native.get("errors")),
        "virtual_time": copy.deepcopy(clock),
    }


def ppi_evidence(native):
    """Copy inspected bounded PPI declarations without replaying native policy."""
    require(
        native.get("schema_version") == "embedded-sim-runner.ppi-report.v1"
        and native.get("profile") == PPI_PROFILE
        and all(type(native.get(k)) is type(v) and native[k] == v for k, v in PPI_LABELS.items()),
        "invalid native PPI identity/qualification",
    )
    fault, clock, assertions = (
        native.get(k) for k in ("fault_scenario", "virtual_time", "assertions")
    )
    require(type(fault) is str and fault in PPI_FAULTS, "invalid PPI fault")
    require(
        isinstance(clock, dict)
        and set(clock) == {"domain", "requested_ms", "completed"}
        and clock["domain"] == "renode_emulation"
        and type(clock["requested_ms"]) is int
        and clock["requested_ms"] == 40
        and type(clock["completed"]) is bool,
        "invalid PPI clock",
    )
    require(assertions is None or isinstance(assertions, dict), "invalid PPI evidence")
    require(not native["ok"] or isinstance(assertions, dict), "passing PPI lacks evidence")
    if assertions is not None:
        require(
            type(assertions.get("nominal_regression_passed")) is bool
            and isinstance(assertions.get("samples"), list)
            and len(assertions["samples"]) <= 16
            and isinstance(assertions.get("model_observations"), list)
            and len(assertions["model_observations"]) <= 16,
            "invalid bounded PPI declarations",
        )
        effect = assertions.get("fault")
        require(
            isinstance(effect, dict)
            and effect.get("id") == fault
            and (effect.get("effect_observed") is None or type(effect["effect_observed"]) is bool),
            "invalid PPI effect",
        )
    return {
        **PPI_LABELS,
        "fault_scenario": fault,
        "fault_request": {"id": fault, "stimulus_index": None if fault == "none" else 4},
        "ppi_evidence": copy.deepcopy(assertions),
        "native_errors": copy.deepcopy(native.get("errors")),
        "virtual_time": copy.deepcopy(clock),
    }


def gpiote_evidence(native):
    """Copy inspected bounded GPIOTE declarations without replaying native policy."""
    require(
        native.get("schema_version") == "embedded-sim-runner.gpiote-report.v1"
        and native.get("profile") == GPIOTE_PROFILE
        and all(
            type(native.get(k)) is type(v) and native[k] == v for k, v in GPIOTE_LABELS.items()
        ),
        "invalid native GPIOTE identity/qualification",
    )
    fault, clock, assertions = (
        native.get(k) for k in ("fault_scenario", "virtual_time", "assertions")
    )
    require(type(fault) is str and fault in GPIOTE_FAULTS, "invalid GPIOTE fault")
    require(
        isinstance(clock, dict)
        and set(clock) == {"domain", "requested_ms", "completed"}
        and clock["domain"] == "renode_emulation"
        and type(clock["requested_ms"]) is int
        and clock["requested_ms"] == 40
        and type(clock["completed"]) is bool,
        "invalid GPIOTE clock",
    )
    require(assertions is None or isinstance(assertions, dict), "invalid GPIOTE evidence")
    require(not native["ok"] or isinstance(assertions, dict), "passing GPIOTE lacks evidence")
    if assertions is not None:
        require(
            type(assertions.get("nominal_regression_passed")) is bool
            and isinstance(assertions.get("samples"), list)
            and len(assertions["samples"]) <= 32
            and isinstance(assertions.get("model_observations"), list)
            and len(assertions["model_observations"]) <= 18,
            "invalid bounded GPIOTE declarations",
        )
        effect = assertions.get("fault")
        require(
            isinstance(effect, dict)
            and effect.get("id") == fault
            and (effect.get("effect_observed") is None or type(effect["effect_observed"]) is bool),
            "invalid GPIOTE effect",
        )
    return {
        **GPIOTE_LABELS,
        "fault_scenario": fault,
        "fault_request": {"id": fault, "stimulus_index": None if fault == "none" else 4},
        "gpiote_evidence": copy.deepcopy(assertions),
        "native_errors": copy.deepcopy(native.get("errors")),
        "virtual_time": copy.deepcopy(clock),
    }


def egu_evidence(native):
    """Copy inspected bounded EGU declarations without replaying native policy."""
    require(
        native.get("schema_version") == "embedded-sim-runner.egu-report.v1"
        and native.get("profile") == EGU_PROFILE
        and all(type(native.get(k)) is type(v) and native[k] == v for k, v in EGU_LABELS.items()),
        "invalid native EGU identity/qualification",
    )
    fault, clock, assertions = (
        native.get(k) for k in ("fault_scenario", "virtual_time", "assertions")
    )
    require(type(fault) is str and fault in EGU_FAULTS, "invalid EGU fault")
    require(
        isinstance(clock, dict)
        and set(clock) == {"domain", "requested_ms", "completed"}
        and clock["domain"] == "renode_emulation"
        and type(clock["requested_ms"]) is int
        and clock["requested_ms"] == 40
        and type(clock["completed"]) is bool,
        "invalid EGU clock",
    )
    require(assertions is None or isinstance(assertions, dict), "invalid EGU evidence")
    require(not native["ok"] or isinstance(assertions, dict), "passing EGU lacks evidence")
    if assertions is not None:
        require(
            type(assertions.get("nominal_regression_passed")) is bool
            and isinstance(assertions.get("samples"), list)
            and len(assertions["samples"]) <= 32
            and isinstance(assertions.get("model_observations"), list)
            and len(assertions["model_observations"]) <= 18,
            "invalid bounded EGU declarations",
        )
        effect = assertions.get("fault")
        require(
            isinstance(effect, dict)
            and effect.get("id") == fault
            and (effect.get("effect_observed") is None or type(effect["effect_observed"]) is bool),
            "invalid EGU effect",
        )
    return {
        **EGU_LABELS,
        "fault_scenario": fault,
        "fault_request": {"id": fault, "stimulus_index": None if fault == "none" else 4},
        "egu_evidence": copy.deepcopy(assertions),
        "native_errors": copy.deepcopy(native.get("errors")),
        "virtual_time": copy.deepcopy(clock),
    }


def rtc_evidence(native):
    """Copy inspected bounded RTC declarations without replaying native policy."""
    require(
        native.get("schema_version") == "embedded-sim-runner.rtc-report.v1"
        and native.get("profile") == RTC_PROFILE
        and all(type(native.get(k)) is type(v) and native[k] == v for k, v in RTC_LABELS.items()),
        "invalid native RTC identity/qualification",
    )
    fault, clock, assertions = (
        native.get(k) for k in ("fault_scenario", "virtual_time", "assertions")
    )
    require(type(fault) is str and fault in RTC_FAULTS, "invalid RTC fault")
    require(
        isinstance(clock, dict)
        and set(clock) == {"domain", "requested_ms", "completed"}
        and clock["domain"] == "renode_emulation"
        and type(clock["requested_ms"]) is int
        and clock["requested_ms"] == 162
        and type(clock["completed"]) is bool,
        "invalid RTC clock",
    )
    require(assertions is None or isinstance(assertions, dict), "invalid RTC evidence")
    require(not native["ok"] or isinstance(assertions, dict), "passing RTC lacks evidence")
    if assertions is not None:
        require(
            type(assertions.get("nominal_regression_passed")) is bool
            and isinstance(assertions.get("samples"), list)
            and len(assertions["samples"]) <= 64
            and isinstance(assertions.get("model_observations"), list)
            and len(assertions["model_observations"]) <= 4,
            "invalid bounded RTC declarations",
        )
        effect = assertions.get("fault")
        require(
            isinstance(effect, dict)
            and effect.get("id") == fault
            and (effect.get("effect_observed") is None or type(effect["effect_observed"]) is bool),
            "invalid RTC effect",
        )
    return {
        **RTC_LABELS,
        "fault_scenario": fault,
        "fault_request": {"id": fault, "requested_virtual_ms": None if fault == "none" else 42},
        "rtc_evidence": copy.deepcopy(assertions),
        "native_errors": copy.deepcopy(native.get("errors")),
        "virtual_time": copy.deepcopy(clock),
    }


def watchdog_evidence(native):
    """Copy inspected native watchdog evidence; do not rerun firmware policy."""
    require(
        native.get("schema_version") == "embedded-sim-runner.watchdog-report.v1"
        and native.get("profile") == WATCHDOG_PROFILE
        and all(
            type(native.get(k)) is type(v) and native[k] == v for k, v in WATCHDOG_LABELS.items()
        ),
        "invalid native watchdog identity/qualification",
    )
    fault, clock, assertions = (
        native.get(k) for k in ("fault_scenario", "virtual_time", "assertions")
    )
    require(type(fault) is str and fault in WATCHDOG_FAULTS, "invalid watchdog fault")
    require(
        isinstance(clock, dict)
        and set(clock) == {"domain", "requested_ms", "completed"}
        and clock["domain"] == "renode_emulation"
        and type(clock["requested_ms"]) is int
        and clock["requested_ms"] == 82
        and type(clock["completed"]) is bool,
        "invalid watchdog clock",
    )
    require(assertions is None or isinstance(assertions, dict), "invalid watchdog evidence")
    require(not native["ok"] or isinstance(assertions, dict), "passing watchdog lacks evidence")
    if assertions is not None:
        require(
            type(assertions.get("nominal_regression_passed")) is bool
            and isinstance(assertions.get("boots"), list)
            and len(assertions["boots"]) <= 4
            and all(
                isinstance(b, dict) and isinstance(b.get("samples"), list)
                for b in assertions["boots"]
            )
            and sum(len(b["samples"]) for b in assertions["boots"]) <= 64
            and isinstance(assertions.get("model_observations"), list)
            and len(assertions["model_observations"]) <= 4
            and isinstance(assertions.get("reset_observations"), list)
            and len(assertions["reset_observations"]) <= 3,
            "invalid bounded watchdog declarations",
        )
        effect = assertions.get("fault")
        require(
            isinstance(effect, dict)
            and effect.get("id") == fault
            and (effect.get("effect_observed") is None or type(effect["effect_observed"]) is bool),
            "invalid watchdog effect",
        )
    return {
        **WATCHDOG_LABELS,
        "fault_scenario": fault,
        "fault_request": {"id": fault, "requested_virtual_ms": None if fault == "none" else 22},
        "watchdog_evidence": copy.deepcopy(assertions),
        "native_errors": copy.deepcopy(native.get("errors")),
        "virtual_time": copy.deepcopy(clock),
    }


def sensor_evidence(native):
    """Copy bounded native sensor declarations after native inspection, without policy replay."""
    spi = native.get("profile") == SPI_PROFILE
    labels = SPI_LABELS if spi else SENSOR_LABELS
    require(
        native.get("schema_version")
        == (
            "embedded-sim-runner.spi-sensor-report.v1"
            if spi
            else "embedded-sim-runner.sensor-report.v1"
        )
        and native.get("profile") in SENSOR_PROFILES
        and all(type(native.get(k)) is type(v) and native[k] == v for k, v in labels.items()),
        "invalid native sensor identity/qualification",
    )
    fault = native.get("fault_scenario")
    require(
        type(fault) is str and fault in (SPI_FAULTS if spi else SENSOR_FAULTS),
        "invalid sensor fault",
    )
    clock = native.get("virtual_time")
    require(
        isinstance(clock, dict)
        and set(clock) == {"domain", "requested_ms", "completed"}
        and clock["domain"] == "renode_emulation"
        and type(clock["requested_ms"]) is int
        and clock["requested_ms"] == 82
        and type(clock["completed"]) is bool,
        "invalid sensor clock",
    )
    assertions = native.get("assertions")
    require(assertions is None or isinstance(assertions, dict), "invalid sensor evidence")
    require(not native["ok"] or isinstance(assertions, dict), "passing sensor lacks evidence")
    if assertions is not None:
        require(
            type(assertions.get("nominal_regression_passed")) is bool
            and isinstance(assertions.get("samples"), list)
            and len(assertions["samples"]) <= 16
            and isinstance(assertions.get("model_observations"), list)
            and len(assertions["model_observations"]) <= 4,
            "invalid bounded sensor declarations",
        )
        effect = assertions.get("fault")
        require(
            isinstance(effect, dict)
            and effect.get("id") == fault
            and (effect.get("effect_observed") is None or type(effect["effect_observed"]) is bool),
            "invalid sensor fault effect",
        )
    return {
        **labels,
        "fault_scenario": fault,
        "fault_request": {"id": fault, "requested_virtual_ms": None if fault == "none" else 22},
        "sensor_evidence": copy.deepcopy(assertions),
        "native_errors": copy.deepcopy(native.get("errors")),
        "virtual_time": copy.deepcopy(clock),
    }


def s3_evidence(native):
    """Retain native identity/clock/core declarations; do not rerun the CPU policy."""
    require(
        native.get("schema_version") == "embedded-sim-runner.qemu-s3-flash-report.v1"
        and native.get("backend") == "espressif-qemu-xtensa",
        "invalid S3 native identity",
    )
    clock = native.get("virtual_time")
    require(
        isinstance(clock, dict)
        and set(clock) == {"domain", "elapsed_ns", "budget_enforced"}
        and clock["domain"] == "qemu_device_clock_unmeasured"
        and clock["elapsed_ns"] is None
        and clock["budget_enforced"] is False,
        "invalid S3 clock declaration",
    )
    assertions = native.get("assertions")
    require(assertions is None or isinstance(assertions, dict), "invalid S3 assertions")
    require(not native["ok"] or isinstance(assertions, dict), "passing S3 assertions missing")
    cores = None if assertions is None else assertions.get("app_core_markers")
    require(
        assertions is None
        or (
            isinstance(cores, list)
            and len(cores) <= 2
            and all(type(c) is int and c in (0, 1) for c in cores)
        ),
        "invalid S3 application core declarations",
    )
    return {
        "backend": native["backend"],
        "backend_version": native["backend_version"],
        "runtime_archive_sha256": native["runtime_archive_sha256"],
        "virtual_time": dict(clock),
        "app_core_markers": None if cores is None else list(cores),
    }


WASM_COMPONENTS = {
    "component/" + name for name in ("esp_emu.js", "esp_emu_bg.wasm", "package.json", "LICENSE")
}
WASM_FIELDS = (
    "backend",
    "backend_version",
    "runtime_archive_sha256",
    "virtual_time",
    "uart_timestamps_available",
    "uart_representation",
    "raw_uart_bytes_verified",
    "model_coverage_complete",
    "physical_timing_verified",
    "security_features_verified",
    "initial_state",
    "model_limits",
    "runtime_observation",
    "assertions",
)


def native_artifact_name(name):
    # Only the four fixed WASM files may be nested. No arbitrary paths.
    return isinstance(name, str) and (
        re.fullmatch(r"[A-Za-z0-9_.-]+", name) is not None
        and name not in (".", "..")
        or name in WASM_COMPONENTS
    )


def wasm_evidence(native):
    """Copy inspected native declarations; never turn string UART into byte fidelity."""
    require(
        native.get("schema_version") == "embedded-sim-runner.esp-wasm-report.v1"
        and native.get("profile") == WASM_PROFILE
        and native.get("backend") == "espressif-esp-emulator-wasm"
        and native.get("raw_uart_bytes_verified") is False
        and native.get("uart_representation") == "ascii_subset_of_wasm_strings_encoded_utf8"
        and native.get("virtual_time")
        == {
            "domain": "esp_emulator_unmeasured_device_clock",
            "elapsed_ns": None,
            "budget_enforced": False,
        }
        and native["virtual_time"]["budget_enforced"] is False
        and all(
            native.get(k) is False
            for k in (
                "uart_timestamps_available",
                "model_coverage_complete",
                "physical_timing_verified",
                "security_features_verified",
            )
        )
        and native.get("status") != "passed",
        "invalid WASM boundary/qualification",
    )
    return {key: copy.deepcopy(native[key]) for key in WASM_FIELDS}


def inspect_report(path: Path, sha: str) -> dict:
    raw, _ = read(path, 1024 * 1024, sha)
    doc = decode(raw)
    require(doc.get("schema_version") == PREFIX + "report.v1", "unsupported suite report")
    for key, value in FLAGS.items():
        require(type(doc.get(key)) is type(value) and doc[key] == value, "invalid suite boundary")
    require(
        doc.get("status") in (*SUCCESS, "failed") and doc.get("ok") is (doc["status"] in SUCCESS),
        "suite verdict mismatch",
    )
    artifacts = doc.get("artifacts")
    require(
        isinstance(artifacts, dict) and 1 <= len(artifacts) <= 512, "invalid artifact inventory"
    )
    total = 0
    for name, reference in artifacts.items():
        require(
            re.fullmatch(r"[A-Za-z0-9_./-]+", name)
            and all(p not in ("", ".", "..") for p in name.split("/")),
            "unsafe artifact name",
        )
        data, ref = read(path.parent / name, 16 * 1024 * 1024, reference["sha256"])
        require(ref["bytes"] == reference["bytes"], "artifact size differs")
        total += len(data)
        require(total <= 256 * 1024 * 1024, "suite evidence exceeds budget")
    require(
        "plan.json" in artifacts and artifacts["plan.json"]["sha256"] == doc.get("plan_sha256"),
        "suite plan binding differs",
    )
    plan = decode(read(path.parent / "plan.json", 65536)[0])
    require(plan.get("schema_version") == PREFIX + "plan.v1", "invalid saved suite plan")
    for key, value in FLAGS.items():
        require(
            type(plan.get(key)) is type(value) and plan[key] == value, "invalid saved plan boundary"
        )
    cases = doc.get("cases")
    require(
        isinstance(cases, list)
        and 1 <= len(cases) <= 8
        and [c.get("id") for c in cases] == [c["id"] for c in plan["cases"]],
        "suite case inventory differs",
    )
    stopped = False
    limited = False
    for case, planned in zip(cases, plan["cases"], strict=True):
        status = case.get("status")
        require(
            status in (*SUCCESS, "failed", "not_run", "execution_attempted")
            and (not stopped or status == "not_run"),
            "suite did not stop at failure",
        )
        stopped |= status not in SUCCESS
        limited |= status == "passed_with_model_limits"
        if status in (*SUCCESS, "failed"):
            name = "runs/" + case["id"] + "/report.json"
            require(
                name in artifacts and artifacts[name]["sha256"] == case["report"]["sha256"],
                "case report binding differs",
            )
            native = decode(read(path.parent / name, 1024 * 1024)[0])
            require(
                native.get("status") == status and native.get("ok") is (status in SUCCESS),
                "case verdict differs from native report",
            )
            if planned["profile"] in FLASH_PROFILES:
                require(
                    json.dumps({k: case.get(k) for k in model_limits(native)}, sort_keys=True)
                    == json.dumps(model_limits(native), sort_keys=True),
                    "case model limitations differ from native report",
                )
            elif planned["profile"] != WASM_PROFILE:
                require(status != "passed_with_model_limits", "unsupported limited verdict")
            if planned["profile"] == WASM_PROFILE:
                expected = wasm_evidence(native)
                require(
                    json.dumps({k: case.get(k) for k in expected}, sort_keys=True)
                    == json.dumps(expected, sort_keys=True),
                    "WASM case declarations differ from native evidence",
                )
            if planned["profile"] == S3_PROFILE:
                expected = s3_evidence(native)
                require(
                    json.dumps({k: case.get(k) for k in expected}, sort_keys=True)
                    == json.dumps(expected, sort_keys=True),
                    "S3 case identity/clock/core summary differs",
                )
            if planned["profile"] in (GPIO_PROFILE, FAULT_PROFILE):
                expected = gpio_evidence(native)
                require(
                    json.dumps({k: case.get(k) for k in expected}, sort_keys=True)
                    == json.dumps(expected, sort_keys=True),
                    "GPIO case summary differs from native evidence",
                )
            if planned["profile"] in SENSOR_PROFILES:
                expected = sensor_evidence(native)
                require(
                    json.dumps({k: case.get(k) for k in expected}, sort_keys=True)
                    == json.dumps(expected, sort_keys=True),
                    "sensor case declarations differ from native evidence",
                )
            if planned["profile"] in (
                WATCHDOG_PROFILE,
                RTC_PROFILE,
                EGU_PROFILE,
                GPIOTE_PROFILE,
                PPI_PROFILE,
                UARTE_PROFILE,
                ECB_PROFILE,
                CLOCK_PROFILE,
                PDM_PROFILE,
            ):
                expected = (
                    pdm_evidence(native)
                    if planned["profile"] == PDM_PROFILE
                    else clock_evidence(native)
                    if planned["profile"] == CLOCK_PROFILE
                    else ecb_evidence(native)
                    if planned["profile"] == ECB_PROFILE
                    else uarte_evidence(native)
                    if planned["profile"] == UARTE_PROFILE
                    else ppi_evidence(native)
                    if planned["profile"] == PPI_PROFILE
                    else gpiote_evidence(native)
                    if planned["profile"] == GPIOTE_PROFILE
                    else egu_evidence(native)
                    if planned["profile"] == EGU_PROFILE
                    else rtc_evidence(native)
                    if planned["profile"] == RTC_PROFILE
                    else watchdog_evidence(native)
                )
                require(
                    json.dumps({k: case.get(k) for k in expected}, sort_keys=True)
                    == json.dumps(expected, sort_keys=True),
                    "timer case declarations differ from native evidence",
                )
    if doc.get("trace_input") is not None:
        require(
            "trace-input.json" in artifacts
            and artifacts["trace-input.json"]["sha256"] == doc["trace_input"]["sha256"],
            "trace input binding differs",
        )
    if doc["ok"]:
        require(
            doc.get("errors") == []
            and doc.get("emulator_processes_stopped") is True
            and all(
                case.get("status") in SUCCESS and case.get("native_report_inspected") is True
                for case in doc["cases"]
            ),
            "passing suite incomplete",
        )
        require(
            doc["status"] == ("passed_with_model_limits" if limited else "passed"),
            "suite model limitations were changed",
        )
    return {
        "schema_version": PREFIX + "inspection.v1",
        **FLAGS,
        "ok": True,
        "component_processes_started": False,
        "report_status": doc["status"],
        "artifacts_verified": len(artifacts),
        "scope": "saved_simulation_suite_integrity",
    }
