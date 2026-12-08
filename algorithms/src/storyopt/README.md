# StoryOpt package

- Version: `coframe.storyopt/v0.1`
- Input: authorized EventGraph/v2 candidates, event importance, structured intent,
  optional authorized subtitles and licensed local music.
- Output: validated structural timeline with clips, transitions, audio/music,
  subtitles, filters, objective contributions, reasons and unmet constraints.
- Selection: deterministic event Beam Search plus target-directed constrained fill.
- Boundary: no FastAPI, SQLAlchemy, database, network model or media-file imports.
- Rendering: `render_preview.to_hard_cut_preview_plan` exposes only current Phase 02
  hard-cut/source-audio preview capability.

Phase 06 implementation:

- [Research](../../../docs/algorithms/phase-06/research.md)
- [Algorithm design](../../../docs/algorithms/phase-06/algorithm-design.md)
- [Implementation](../../../docs/algorithms/phase-06/implementation.md)
- [Evaluation protocol](../../../docs/algorithms/phase-06/evaluation-protocol.md)
