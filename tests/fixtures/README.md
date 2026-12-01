# Test fixtures copied from other AIPE repositories

| Directory | Source | Use |
| --- | --- | --- |
| `core-0.2.0/` | AIPE-Labs/AIPE-Core, tag `v0.2.0` (commit `4aaf4d2`), `examples/dab-10kw/` and `examples/inverter-100kw/` | Component Stress documents and a stress set for the topology-free loss evaluation |
| `workflows-dab-10kw/summary.json` | AIPE-Labs/AIPE-Workflows, commit `436d5dc`, `examples/dab-10kw/results-linux/tasks/circuit-sim-level2/ngspice/summary.json` | The waveform summary that the recorded 10 kW DAB run fed to `dab-screen` |
| `workflows-dab-10kw/screening.json` | same commit, `.../tasks/semiconductor-screening/screening.json` | The screening result AIPE-Workflows recorded with aipe-devices 3.2.0; the reference that must not change |

The files are byte-identical copies. They are simulation outputs and analytical examples,
not device data. The loss files AIPE-Workflows recorded (`losses-primary-S3.json`,
`losses-secondary-S8.json`) are not reproduced here: they were computed from an HDF5
waveform dataset that is not published in that repository.
