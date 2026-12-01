# nRF52840 PDM suites

Use the existing [simulation suite workflow](simulation.md) with the exact
46-file Sim Runner 0.18.0 wheel and native PDM plans. Normal cases can
continue to the next case. A short-MAXCNT or swapped-channel case retains
the native failure and leaves remaining cases in the suite as not run.

The suite report carries the native IRQ sample, paused model observations,
fault effect and errors in the case record. A missing guest IRQ or mismatched
BUILD leaves the effect unknown. For saved native evidence, use Embedded Trace
0.23.0 to inspect the PCM references and raw capture spans.
