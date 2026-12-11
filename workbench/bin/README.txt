CoFrame R00.2 edit command layer — developer entry

Read-only:
  node workbench/bin/coframe-edit.mjs state    --workspace <dir> --project <id>
  node workbench/bin/coframe-edit.mjs timeline --workspace <dir> --project <id>
  node workbench/bin/coframe-edit.mjs oplog    --workspace <dir> --project <id> [--limit 20]
  node workbench/bin/coframe-edit.mjs recover  --workspace <dir> --project <id>
  node workbench/bin/coframe-edit.mjs migrate  --workspace <dir> --project <id>

Write (drives the fixed FreeCut workbench action layer):
  node workbench/bin/coframe-edit.mjs apply --workspace <dir> --command <cmd.json> [--build]
  node workbench/bin/coframe-edit.mjs run   --workspace <dir> --commands <list.json> [--build]

Options:
  --freecut-root <dir>  defaults to <repo>/.tools/freecut-upstream
  --build               build the FreeCut harness first if dist/ is missing

Exit codes:
  0  applied, idempotent replay, recovery, or read-only success
  2  command rejected (project unchanged)
  1  usage or environment failure

Command envelope (coframe.edit-command/v1):
{
  "schemaVersion": "coframe.edit-command/v1",
  "commandId": "cmd-0001",
  "projectId": "r002-command-demo",
  "expectedRevision": 0,
  "operationType": "addClip",
  "params": { "mediaId": "hoian-arrival", "startFrame": 0, "sourceInFrame": 15, "sourceOutFrame": 105 },
  "source": { "kind": "human", "actor": "developer", "tool": "coframe-edit-cli" },
  "idempotencyKey": "idem-0001"
}

See workbench/README.md for the operation table and the full execution chain.
