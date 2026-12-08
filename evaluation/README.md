# Evaluation

Phase 03.1.0 adds `coframe_evaluation.shot_dataset` for lawful source discovery,
resumable public acquisition, FFprobe/full-decode/PTS audit, synthetic
known-boundary generation, exact displayed-frame PTS indexes, annotation work
packets, source-grouped splits, and the frozen evaluation contract.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/shot_dataset.ps1 --help
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_phase0310.ps1
```

Media and annotation outputs remain under the Git-ignored
`.tools/phase-03-1-0-dataset/`. The formal CoShot detector is not implemented
in this subphase.

Phase 03.1.1.5 adds the independent real/synthetic supplemental validation set
and B4 evidence fusion:

```powershell
$env:PYTHONPATH = "contracts/src;algorithms/src;evaluation/src"
.\.tools\shot-baseline-venv\Scripts\python.exe -m coframe_evaluation.shot_baselines.run_supplemental `
  --partition supplemental_validation --run-id <run-id>
.\.tools\shot-baseline-venv\Scripts\python.exe scripts\run_b4_experiment.py
.\.tools\shot-baseline-venv\Scripts\python.exe scripts\score_phase03115_validation.py
```

The supplemental corpus is stored under
`datasets/shot_detection/supplemental_validation/`. Original validation remains
separate; synthetic and AI-assisted provisional labels are never merged into a
single headline metric.

Phase 03.2 adds the CoKey engineering driver and independent output verifier:

```powershell
$env:PYTHONPATH = "$PWD;$PWD/algorithms/src;$PWD/contracts/src;$PWD/evaluation/src"
.\.venv\Scripts\python.exe -B scripts\run_phase032_cokey.py `
  .tools\phase-03-2-cokey\run-r3
.\.venv\Scripts\python.exe -B scripts\verify_phase032_cokey.py `
  .tools\phase-03-2-cokey\run-r3 `
  --output .tools\phase-03-2-cokey\run-r3\verification.json
```

Natural-video outputs remain engineering evidence. Human content-unit
coverage, redundancy and quality judgments are deferred to Phase 13 and are
not inferred from CoKey's own optimization objective.

Phase 03.3 adds controlled CoQuality experiments and the 17-source engineering
runner:

```powershell
$env:PYTHONPATH = "$PWD;$PWD/algorithms/src;$PWD/contracts/src;$PWD/evaluation/src"
.\.venv\Scripts\python.exe -B scripts\run_phase033_controlled.py `
  .tools\phase-03-3-coquality\controlled-final-r8
.\.venv\Scripts\python.exe -B scripts\run_phase033_coquality.py `
  .tools\phase-03-3-coquality\run-natural-final-r3
.\.venv\Scripts\python.exe -B scripts\verify_phase033_coquality.py `
  .tools\phase-03-3-coquality\run-natural-final-r3 `
  --controlled .tools\phase-03-3-coquality\controlled-final-r8 `
  --output .tools\phase-03-3-coquality\verification.json
```

Controlled degradation is not natural ground truth. Missing quality
components stay `UNKNOWN`; suspected intervals never authorize deleting an
original asset.
