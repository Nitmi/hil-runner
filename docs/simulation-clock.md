# nRF52840 CLOCK suites

Select the Sim Runner 0.17.0 wheel and bind its SHA-256 in a
[simulation suite](simulation.md). The wheel has 44 runtime files.
Prepare native `nrf52840-clock-v1` plans for `none`,
`clock-lf-event-missing` or `clock-lf-irq-mask`.

HIL validates all selected plans before starting any case. It records
native IRQ samples and paused snapshots in `clock_evidence` and
exports completed reports through `trace-input.json`. A case with a
verified fault effect still fails the nominal regression and stops the
suite. Cases following a failure remain unstarted. Use separate suites
when collecting both fault cases.
