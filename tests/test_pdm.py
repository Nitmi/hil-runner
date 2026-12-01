import json
from pathlib import Path

import jsonschema
import pytest

from hil_runner import simulation as sim
from hil_runner.common import HilError, digest

from .test_simulation import flash_inputs
from .test_simulation import inputs as inputs


@pytest.mark.parametrize(
    "wheel,producer", [("0.17.0", "0.18.0"), ("0.18.0", "0.17.0"), ("0.18.0", "0.18.0")]
)
def test_pdm_plan_requires_exact_sim_release(inputs, wheel, producer, monkeypatch):
    monkeypatch.setattr("subprocess.Popen", lambda *args, **kwargs: pytest.fail("offline spawned"))
    flash_inputs(inputs, version=wheel, gpio=True)
    spec = json.loads(inputs.read_bytes())
    path = Path(spec["cases"][0]["plan"]["path"])
    native = json.loads(path.read_bytes())
    native.update(
        schema_version="embedded-sim-runner.pdm-plan.v1",
        profile=sim.PDM_PROFILE,
        runner_version=producer,
    )
    path.write_text(json.dumps(native))
    for row in spec["cases"]:
        row["plan"]["sha256"] = digest(path.read_bytes())
    inputs.write_text(json.dumps(spec))
    if wheel == producer == "0.18.0":
        result = sim.compile_plan(inputs)
        assert len(result["package_files"]) == 46
        assert not result["component_processes_started"]
        schema = Path(__file__).parents[1] / "schemas/simulation-plan.schema.json"
        jsonschema.validate(result, json.loads(schema.read_bytes()))
    else:
        with pytest.raises(HilError, match="PDM plans require"):
            sim.compile_plan(inputs)


def test_pdm_failed_evidence_preserves_effect_without_changing_verdict():
    fault = "pdm-short-maxcnt"
    evidence = dict(
        **sim.PDM_LABELS,
        nominal_regression_passed=False,
        fault_scenario=fault,
        fault=dict(id=fault, effect_observed=True, status="observed"),
        samples=[{"irq_vector": 45}],
        model_observations=[],
    )
    report = dict(
        **sim.PDM_LABELS,
        schema_version="embedded-sim-runner.pdm-report.v1",
        profile=sim.PDM_PROFILE,
        fault_scenario=fault,
        ok=False,
        assertions=evidence,
        virtual_time=dict(domain="renode_emulation", requested_ms=2, completed=True),
        errors=[{"code": "ASSERTION_FAILED", "message": "native failure"}],
    )
    result = sim.pdm_evidence(report)
    assert result["pdm_evidence"] == evidence
    assert result["native_errors"] == report["errors"]
    assert result["fault_request"]["phase"] == "pre_start"
    report["ok"] = True
    with pytest.raises(HilError, match="invalid PDM effect"):
        sim.pdm_evidence(report)
    report["ok"] = False
    evidence["fault"]["status"] = "not_observed"
    with pytest.raises(HilError, match="invalid PDM effect"):
        sim.pdm_evidence(report)
    assert result["pdm_evidence"]["fault"]["status"] == "observed"


def test_missing_pdm_irq_preserves_unknown_effect():
    fault = "pdm-channel-swap"
    report = dict(
        **sim.PDM_LABELS,
        schema_version="embedded-sim-runner.pdm-report.v1",
        profile=sim.PDM_PROFILE,
        fault_scenario=fault,
        ok=False,
        virtual_time=dict(domain="renode_emulation", requested_ms=2, completed=True),
        assertions=dict(
            **sim.PDM_LABELS,
            fault_scenario=fault,
            nominal_regression_passed=False,
            samples=[],
            model_observations=[{}, {}, {}],
            fault=dict(id=fault, effect_observed=None, status="not_evaluated"),
        ),
        errors=[dict(code="ASSERTION_FAILED", message="PDM requires one complete END IRQ sample")],
    )
    result = sim.pdm_evidence(report)
    assert result["pdm_evidence"]["fault"]["effect_observed"] is None
