# CoFrame algorithms

Phase 01 establishes four importable, framework-independent Python packages:

- `coalign` — Phase 04;
- `eventgraph` — Phase 05 v0.1 constrained multi-view event graph, baselines and
  explicit unknown/duplicate relations;
- `storyopt` — Phase 06;
- `deltaedit` — Phase 10.

- `cokey` — Phase 03.2 adaptive representative keyframes.
- `coquality` — Phase 03.3 multidimensional technical quality and suspected-invalid intervals.
- `coaudio` — Phase 03.4 exact-time audio features, constellation fingerprints and local matching.

The packages intentionally contain no algorithm implementation, random output, fixed result, or placeholder callable. Their design documents remain the authority for later phases.

`cokey` is the first feature-stage package with a real implementation. It
consumes exact display frames and provisional CoShot intervals, and returns
source-PTS-bound keyframes with budget, coverage, redundancy and provisional
quality evidence.

`coquality` streams every display frame, evaluates available technical
components without inventing missing scores, localizes supported suspected
risk intervals with hysteresis, and publishes formal quality references for
new `coframe.cokey/v0.1.1` keyframes.

`coaudio` consumes independently anchored 16 kHz mono PCM frames, preserves
source-PTS/sample identity, extracts bounded energy/spectral evidence and emits
density-limited deterministic local fingerprints. Its matcher reports local
offset candidates and ambiguity without claiming event identity or global clock
alignment.
