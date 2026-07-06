# Numerical Robustness

Generated reproduction code should make numerical choices explicit enough that another agent can rerun and inspect the experiment.

## Requirements

- Set random seeds when stochastic simulation is used.
- Record units, axes, scaling, and normalization choices in config or summary output.
- Use concrete CSV columns named after the metric, not generic `metric_value` when the task schema expects specific outputs.
- Preserve baseline identities and ordering from `paper_thesis.json`.
- Prefer stable library functions from the allowlist for FFT, filtering, linear algebra, finite fields, and coding primitives when they match the paper.
- Do not silently degrade to a simpler model when a dependency or paper parameter is missing. Put the assumption in `repro_tasks.json`, `runtime_result.json`, `task_agent_result.md`, or `risk_report.json`.

## Comparison Discipline

When local results differ from paper evidence, check these before reporting `explained_gap`:

- axis scale and logarithmic/linear conversion
- SNR, power, rate, or time units
- normalization by antennas, users, symbols, bandwidth, or trials
- baseline implementation and parameter parity
- seed and Monte Carlo sample count
- outage/BER/SER denominator
- task-specific figure crop or locator correctness
