"""UARTE inventory gate and faithful native declarations, without policy replay."""

import copy
import json
from pathlib import Path

import jsonschema
import pytest

from hil_runner import simulation as sim
from hil_runner.common import HilError, digest

from .test_simulation import flash_inputs
from .test_simulation import inputs as inputs


@pytest.mark.parametrize("version", sim.INVENTORIES)
def test_uarte_requires_exact_0150_inventory(inputs, version, monkeypatch):
    monkeypatch.setattr("subprocess.Popen", lambda *a, **k: pytest.fail("offline spawned"))
    flash_inputs(inputs, version=version, gpio=True)
    spec = json.loads(inputs.read_bytes())
    path = Path(spec["cases"][0]["plan"]["path"])
    native = json.loads(path.read_bytes())
    native.update(schema_version="embedded-sim-runner.uarte-dma-plan.v1", profile=sim.UARTE_PROFILE)
    path.write_text(json.dumps(native))
    for row in spec["cases"]:
        row["plan"]["sha256"] = digest(path.read_bytes())
    inputs.write_text(json.dumps(spec))
    if version not in ("0.15.0", "0.16.0", "0.17.0", "0.18.0"):
        with pytest.raises(HilError, match="UARTE plans require"):
            sim.compile_plan(inputs)
    else:
        result = sim.compile_plan(inputs)
        assert len(result["package_files"]) == len(sim.INVENTORIES[version])
        assert not result["component_processes_started"]
        jsonschema.validate(
            result,
            json.loads(
                (Path(__file__).parents[1] / "schemas/simulation-plan.schema.json").read_bytes()
            ),
        )


@pytest.mark.parametrize("fault", sim.UARTE_FAULTS)
@pytest.mark.parametrize("unknown", [False, True])
def test_uarte_preserves_native_effect_samples_unknowns_and_errors(fault, unknown):
    native = dict(
        schema_version="embedded-sim-runner.uarte-dma-report.v1",
        profile=sim.UARTE_PROFILE,
        ok=fault == "none" and not unknown,
        fault_scenario=fault,
        **sim.UARTE_LABELS,
        virtual_time=dict(domain="renode_emulation", requested_ms=40, completed=not unknown),
        errors=[dict(code="TIMEOUT", message="recorded failure")] if unknown else [],
        assertions=None
        if unknown
        else dict(
            nominal_regression_passed=fault == "none",
            samples=[dict(word=3)],
            model_observations=[],
            fault=dict(id=fault, effect_observed=None, status="not_evaluated"),
        ),
    )
    result = sim.uarte_evidence(native)
    assert result["uarte_evidence"] == native["assertions"]
    assert result["native_errors"] == native["errors"]
    assert result["fault_request"] == dict(id=fault, stimulus_index=None if fault == "none" else 4)
    assert result["physical_timing_verified"] is result["dma_hardware_verified"] is False
    if not unknown:
        native["assertions"]["samples"][0]["word"] = 99
        assert result["uarte_evidence"]["samples"][0]["word"] == 3
    for key, value in (
        ("physical_timing_verified", True),
        ("event_time_alignment_verified", True),
        ("dma_hardware_verified", True),
        ("uart_electrical_behavior_verified", True),
        ("fault_scenario", "timer-stop"),
        ("schema_version", "embedded-sim-runner.watchdog-report.v1"),
        ("observation_semantics", "physical_clock"),
    ):
        changed = copy.deepcopy(native)
        changed[key] = value
        with pytest.raises(HilError):
            sim.uarte_evidence(changed)
