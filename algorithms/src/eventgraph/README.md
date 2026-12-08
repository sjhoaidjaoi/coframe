# EventGraph package

Phase 05 autonomous multi-view semantic event graph implementation.

- Version: `coframe.eventgraph/v0.1`
- Input: exact source-time shots, trusted multimodal evidence and user constraints.
- Output: immutable event candidates, constrained events, duplicate groups,
  evidence-bearing relationships, unknown assessments and importance features.
- Boundary: no FastAPI, SQLAlchemy, database or model-provider imports.
- Timing rule: mapped time is compared only inside the same CoAlign component.
- Clustering rule: soft merges require direct cross-view evidence density and
  cannot inherit same-event status through a single bridge.
