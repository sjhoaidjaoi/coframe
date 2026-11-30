# DeltaEdit package

- Design: `docs/algorithms/04-deltaedit-design.md`
- Planned input: immutable timeline versions, explicit edit request, locks, and authorization snapshot.
- Planned output: validated new timeline version, multfield diff, impact evidence, or conflict.
- Dependency boundary: no FastAPI, SQLAlchemy, database, or model provider imports.
- Current Phase 01 status: package boundary only; algorithm is not implemented.
