import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const viewerSource = fs.readFileSync(
  path.join(repoRoot, "evaluation/src/coframe_evaluation/shot_dataset/viewer.py"),
  "utf8",
);
const htmlMatch = viewerSource.match(/HTML = r"""([\s\S]*?)"""/);
if (!htmlMatch) throw new Error("Viewer HTML literal was not found");
const scriptMatch = htmlMatch[1].match(/<script>([\s\S]*?)<\/script>/);
if (!scriptMatch) throw new Error("Viewer inline script was not found");
const viewerScript = scriptMatch[1];

class FakeElement {
  constructor(id = "") {
    this.id = id;
    this.value = "";
    this.textContent = "";
    this.src = "";
    this.href = "";
    this.download = "";
    this.children = [];
    this.attributes = new Map();
    this.listeners = new Map();
    this.onloadedmetadata = null;
    this.onchange = null;
  }

  get valueAsNumber() {
    return Number(this.value);
  }

  appendChild(child) {
    this.children.push(child);
    if (this.id === "asset" && !this.value) this.value = child.value;
    return child;
  }

  addEventListener(name, callback) {
    const callbacks = this.listeners.get(name) || [];
    callbacks.push(callback);
    this.listeners.set(name, callbacks);
  }

  dispatch(name) {
    for (const callback of this.listeners.get(name) || []) callback({ type: name });
  }

  removeAttribute(name) {
    this.attributes.delete(name);
    if (name === "src") this.src = "";
  }

  removeChild(child) {
    this.children = this.children.filter((item) => item !== child);
    return child;
  }

  click() {
    this.clicked = true;
  }

  pause() {
    this.pauseCount = (this.pauseCount || 0) + 1;
  }

  reportValidity() {
    return true;
  }
}

function immediateSetImmediate() {
  return new Promise((resolve) => setImmediate(resolve));
}

async function flush() {
  await immediateSetImmediate();
  await immediateSetImmediate();
  await immediateSetImmediate();
}

function assetFixture(assetId, frameCount, firstPts) {
  return {
    asset_id: assetId,
    source_work_id: `source-${assetId}`,
    title: `Asset ${assetId}`,
    duration_us: frameCount * 100_000,
    time_base_num: 1,
    time_base_den: 90_000,
    first_pts: firstPts,
    first_pts_seconds: firstPts / 90_000,
    frame_rate: "10/1",
    frame_count: frameCount,
    cadence: "CFR",
    source_sha256: assetId === "A" ? "a".repeat(64) : "b".repeat(64),
  };
}

function framePayload(url, assets) {
  const parsed = new URL(url, "http://127.0.0.1");
  const assetId = parsed.searchParams.get("asset_id");
  const asset = assets[assetId];
  if (!asset) throw new Error(`Unknown asset in frame request: ${assetId}`);
  let frameIndex;
  let relativeSeconds;
  if (parsed.pathname === "/api/frame") {
    frameIndex = Number(parsed.searchParams.get("index"));
    relativeSeconds = frameIndex / 10;
  } else {
    relativeSeconds = Number(parsed.searchParams.get("relative_time_seconds"));
    frameIndex = Math.max(
      0,
      Math.min(asset.frame_count - 1, Math.round(relativeSeconds * 10)),
    );
  }
  const pts = Number(asset.first_pts) + frameIndex * 9_000;
  return {
    schema_version: "coframe.frame-navigation/v1",
    frame_identity_version: "coframe.frame-index/v1",
    frame: {
      schema_version: "coframe.frame-index/v1",
      asset_id: assetId,
      source_sha256: asset.source_sha256,
      stream_index: 0,
      frame_index: frameIndex,
      pts,
      best_effort_timestamp: pts,
      time_base_num: 1,
      time_base_den: 90_000,
      presentation_time: `00:00:${String(frameIndex).padStart(2, "0")}.000000`,
      presentation_time_us: frameIndex * 100_000,
      relative_time: `00:00:${String(frameIndex).padStart(2, "0")}.000000`,
      relative_time_us: frameIndex * 100_000,
      duration_pts: 9_000,
      duration_us: 100_000,
      key_frame: frameIndex % 5 === 0,
      picture_type: "P",
      timestamp_provenance: "SOURCE_PTS",
    },
    relative_time_seconds: relativeSeconds,
    decoded_pts: pts,
    image_sha256: `${assetId.toLowerCase()}${String(frameIndex).padStart(2, "0")}`.repeat(32).slice(0, 64),
    image_url: `/frame/${assetId}/${frameIndex}.png`,
    cache_hit: false,
    render_duration_seconds: 0.01,
  };
}

function responseFor(payload) {
  return {
    ok: true,
    status: 200,
    statusText: "OK",
    async json() {
      return payload;
    },
  };
}

async function createHarness({ pilot = null, storage = new Map() } = {}) {
  const elements = new Map();
  for (const id of [
    "video",
    "asset",
    "contact",
    "exactFrame",
    "exactMeta",
    "frameIdentity",
    "startPts",
    "endPts",
    "notes",
    "annotator",
    "boundaryType",
    "currentTime",
    "assetMeta",
    "status",
    "frameJumpAny",
    "annotationStatus",
    "annotatorCertainty",
    "recordList",
    "downloadReceipt",
    "addAnnotation",
    "pilotControls",
    "pilotPass",
    "pilotReviewed",
    "pilotBoundariesChecked",
    "pilotNoBoundary",
    "assetCompletionStatus",
    "pilotProgress",
    "pilotStorage",
    "pilotExport",
  ]) {
    elements.set(id, new FakeElement(id));
  }
  const assets = {
    A: assetFixture("A", 12, 900),
    B: assetFixture("B", 12, 9_000),
  };
  const requests = [];
  const document = {
    getElementById(id) {
      return elements.get(id);
    },
    createElement() {
      return new FakeElement();
    },
    addEventListener() {},
  };
  const window = {
    addEventListener() {},
  };
  const context = vm.createContext({
    AbortController,
    Blob,
    URL,
    alert() {},
    clearTimeout,
    console,
    crypto: {
      randomUUID() {
        const suffix = String(requests.length + 1).padStart(8, "0");
        return `00000000-0000-4000-8000-${suffix}`;
      },
    },
    document,
    localStorage: {
      getItem(key) {
        return storage.has(key) ? storage.get(key) : null;
      },
      setItem(key, value) {
        storage.set(key, String(value));
      },
    },
    fetch(rawUrl, options = {}) {
      const url = String(rawUrl);
      if (url === "/api/assets") return Promise.resolve(responseFor(assets));
      let resolveFetch;
      let rejectFetch;
      const promise = new Promise((resolve, reject) => {
        resolveFetch = resolve;
        rejectFetch = reject;
      });
      const request = {
        url,
        aborted: false,
        resolved: false,
        signal: options.signal,
        complete(payload = framePayload(url, assets)) {
          if (request.resolved) return;
          request.resolved = true;
          resolveFetch(responseFor(payload));
        },
        reject(error) {
          rejectFetch(error);
        },
      };
      if (options.signal) {
        options.signal.addEventListener("abort", () => {
          request.aborted = true;
        });
      }
      requests.push(request);
      return promise;
    },
    setTimeout,
    window,
  });
  const selectedViewerScript = pilot
    ? viewerScript.replace("const pilot=null;", `const pilot=${JSON.stringify(pilot)};`)
    : viewerScript;
  vm.runInContext(selectedViewerScript, context, { filename: "viewer-inline.js" });
  await flush();
  const video = elements.get("video");
  const helper = {
    assets,
    context,
    elements,
    requests,
    storage,
    video,
    async initialize(atFrame = 0) {
      elements.get("asset").value = "A";
      vm.runInContext("switchAsset()", context);
      if (video.onloadedmetadata) video.onloadedmetadata();
      await flush();
      const request = requests.at(-1);
      request.complete(framePayload(`/api/frame?asset_id=A&index=${atFrame}`, assets));
      await flush();
      helper.assertSelected("A", atFrame);
      return request;
    },
    async initializeAtFrame(atFrame) {
      await helper.initialize(0);
      for (let current = 0; current < atFrame; current += 1) {
        vm.runInContext("goToFrame(requestedIndex+1)", context);
        await flush();
        requests.at(-1).complete();
        await flush();
      }
      helper.assertSelected("A", atFrame);
    },
    frameRequests() {
      return requests.filter((item) => item.url.startsWith("/api/frame"));
    },
    state() {
      return vm.runInContext(
        "({selected:selectedFrame?{asset_id:selectedFrame.asset_id,frame_index:selectedFrame.frame_index,pts:selectedFrame.pts}:null,requestedIndex,activeKind:activeFrameRequest?.kind||null,status:$('status').textContent,currentAsset:currentAsset()?.asset_id||null,programmaticSeek,records:records.map(row=>({id:row.annotation_id,type:row.boundary_type,status:row.annotation_status,certainty:row.annotator_certainty,notes:row.evidence_notes,frame_index:row.frame_index}))})",
        context,
      );
    },
    assertSelected(assetId, frameIndex) {
      const state = helper.state();
      if (state.selected?.asset_id !== assetId || state.selected?.frame_index !== frameIndex) {
        throw new Error(
          `Expected selected ${assetId}:${frameIndex}, got ${JSON.stringify(state.selected)}`,
        );
      }
    },
  };
  return helper;
}

const tests = [];

async function scenario(name, callback) {
  try {
    await callback();
    tests.push({ name, status: "PASS", detail: "" });
  } catch (error) {
    tests.push({
      name,
      status: "FAIL",
      detail: error instanceof Error ? error.stack || error.message : String(error),
    });
  }
}

await scenario("playing_next_uses_requested_frame", async () => {
  const harness = await createHarness();
  await harness.initializeAtFrame(2);
  vm.runInContext("step(1)", harness.context);
  harness.video.dispatch("pause");
  await flush();
  harness.requests.at(-1).complete();
  await flush();
  harness.assertSelected("A", 3);
});

await scenario("playing_previous_uses_requested_frame", async () => {
  const harness = await createHarness();
  await harness.initializeAtFrame(5);
  vm.runInContext("step(-1)", harness.context);
  harness.video.dispatch("pause");
  await flush();
  harness.requests.at(-1).complete();
  await flush();
  harness.assertSelected("A", 4);
});

await scenario("rapid_next_five_keeps_each_requested_step", async () => {
  const harness = await createHarness();
  await harness.initializeAtFrame(2);
  for (let index = 0; index < 5; index += 1) vm.runInContext("step(1)", harness.context);
  await flush();
  if (harness.state().requestedIndex !== 7) {
    throw new Error(`Expected requestedIndex 7, got ${harness.state().requestedIndex}`);
  }
  harness.requests.at(-1).complete();
  await flush();
  harness.assertSelected("A", 7);
});

await scenario("rapid_previous_five_keeps_each_requested_step", async () => {
  const harness = await createHarness();
  await harness.initializeAtFrame(7);
  for (let index = 0; index < 5; index += 1) vm.runInContext("step(-1)", harness.context);
  await flush();
  if (harness.state().requestedIndex !== 2) {
    throw new Error(`Expected requestedIndex 2, got ${harness.state().requestedIndex}`);
  }
  harness.requests.at(-1).complete();
  await flush();
  harness.assertSelected("A", 2);
});

await scenario("pause_and_seeked_share_one_debounced_auto_request", async () => {
  const harness = await createHarness();
  await harness.initializeAtFrame(1);
  const before = harness.frameRequests().length;
  harness.video.currentTime = 0.4;
  harness.video.dispatch("pause");
  harness.video.dispatch("seeked");
  await new Promise((resolve) => setTimeout(resolve, 160));
  await flush();
  const created = harness.frameRequests().length - before;
  if (created !== 1) throw new Error(`Expected one auto request, got ${created}`);
  harness.requests.at(-1).complete();
  await flush();
  harness.assertSelected("A", 4);
});

await scenario("auto_events_cannot_override_active_navigation", async () => {
  const harness = await createHarness();
  await harness.initializeAtFrame(1);
  const before = harness.frameRequests().length;
  vm.runInContext("step(1)", harness.context);
  harness.video.currentTime = 0.9;
  harness.video.dispatch("pause");
  harness.video.dispatch("seeked");
  await new Promise((resolve) => setTimeout(resolve, 160));
  await flush();
  const autoCount = harness.frameRequests().slice(before).filter((item) =>
    item.url.includes("/api/frame-at"),
  ).length;
  if (autoCount !== 0) throw new Error(`Expected no auto request, got ${autoCount}`);
  harness.requests.at(-1).complete();
  await flush();
  harness.assertSelected("A", 2);
});

await scenario("late_older_response_cannot_replace_latest_result", async () => {
  const harness = await createHarness();
  await harness.initializeAtFrame(0);
  const before = harness.frameRequests().length;
  vm.runInContext("step(1)", harness.context);
  await flush();
  const first = harness.requests.at(-1);
  vm.runInContext("step(1)", harness.context);
  await flush();
  const second = harness.requests.at(-1);
  second.complete();
  await flush();
  harness.assertSelected("A", 2);
  first.complete();
  await flush();
  harness.assertSelected("A", 2);
  if (!first.aborted) throw new Error("The superseded request was not aborted");
  if (harness.frameRequests().length - before !== 2) {
    throw new Error("Unexpected request count during delayed-response test");
  }
});

await scenario("asset_switch_invalidates_old_response", async () => {
  const harness = await createHarness();
  await harness.initializeAtFrame(1);
  vm.runInContext("step(1)", harness.context);
  await flush();
  const oldRequest = harness.requests.at(-1);
  harness.elements.get("asset").value = "B";
  vm.runInContext("switchAsset()", harness.context);
  harness.video.onloadedmetadata();
  await flush();
  const newRequest = harness.requests.at(-1);
  newRequest.complete();
  await flush();
  harness.assertSelected("B", 0);
  oldRequest.complete(
    framePayload("/api/frame?asset_id=A&index=5", harness.assets),
  );
  await flush();
  harness.assertSelected("B", 0);
  if (!oldRequest.aborted) throw new Error("Old asset request was not aborted");
});

await scenario("programmatic_seek_does_not_create_auto_parse", async () => {
  const harness = await createHarness();
  await harness.initializeAtFrame(1);
  const before = harness.frameRequests().length;
  vm.runInContext("step(1)", harness.context);
  await flush();
  harness.requests.at(-1).complete();
  await flush();
  harness.video.dispatch("seeked");
  await new Promise((resolve) => setTimeout(resolve, 160));
  const created = harness.frameRequests().length - before;
  if (created !== 1) throw new Error(`Expected only navigation request, got ${created}`);
  if (harness.state().programmaticSeek !== null) {
    throw new Error("Programmatic seek target was not consumed");
  }
  harness.assertSelected("A", 2);
});

await scenario("user_seek_still_resolves_real_frame", async () => {
  const harness = await createHarness();
  await harness.initializeAtFrame(3);
  const before = harness.frameRequests().length;
  harness.video.currentTime = 0.65;
  harness.video.dispatch("seeked");
  await new Promise((resolve) => setTimeout(resolve, 160));
  await flush();
  if (harness.frameRequests().length - before !== 1) {
    throw new Error("User seek did not create exactly one auto request");
  }
  harness.requests.at(-1).complete();
  await flush();
  harness.assertSelected("A", 7);
});

await scenario("exact_frame_jump_uses_requested_display_index", async () => {
  const harness = await createHarness();
  await harness.initializeAtFrame(0);
  harness.elements.get("frameJumpAny").value = "7";
  vm.runInContext("jumpToAnyFrame()", harness.context);
  await flush();
  harness.requests.at(-1).complete();
  await flush();
  harness.assertSelected("A", 7);
});

await scenario("record_add_edit_delete_and_undo_are_bounded", async () => {
  const harness = await createHarness();
  await harness.initializeAtFrame(1);
  harness.elements.get("notes").value = "first human observation";
  harness.elements.get("boundaryType").value = "HARD_CUT";
  harness.elements.get("annotationStatus").value = "COMPLETE";
  vm.runInContext("pendingEnd=selectedFrame; addRecord()", harness.context);
  let state = harness.state();
  if (state.records.length !== 1) throw new Error("Record was not added");
  const originalId = state.records[0].id;
  harness.elements.get("recordList").value = "0";
  vm.runInContext("loadSelectedRecord()", harness.context);
  harness.elements.get("notes").value = "revised human observation";
  vm.runInContext("addRecord()", harness.context);
  state = harness.state();
  if (state.records.length !== 1 || state.records[0].id !== originalId) {
    throw new Error("Editing did not preserve one stable record ID");
  }
  if (state.records[0].notes !== "revised human observation") {
    throw new Error("Edited evidence was not saved");
  }
  vm.runInContext("deleteSelectedRecord()", harness.context);
  if (harness.state().records.length !== 0) throw new Error("Delete did not remove record");
  vm.runInContext("undoLastRecordChange()", harness.context);
  state = harness.state();
  if (state.records.length !== 1 || state.records[0].id !== originalId) {
    throw new Error("Undo did not restore the stable record");
  }
});

await scenario("annotation_certainty_is_independent_and_survives_edit_reload", async () => {
  const harness = await createHarness();
  await harness.initializeAtFrame(1);
  harness.elements.get("notes").value = "complete but uncertain observation";
  harness.elements.get("boundaryType").value = "HARD_CUT";
  harness.elements.get("annotationStatus").value = "COMPLETE";
  harness.elements.get("annotatorCertainty").value = "UNCERTAIN";
  vm.runInContext("pendingEnd=selectedFrame; addRecord()", harness.context);
  let state = harness.state();
  if (state.records[0].status !== "COMPLETE" || state.records[0].certainty !== "UNCERTAIN") {
    throw new Error("COMPLETE + UNCERTAIN was not preserved");
  }
  harness.elements.get("recordList").value = "0";
  vm.runInContext("loadSelectedRecord()", harness.context);
  if (harness.elements.get("annotatorCertainty").value !== "UNCERTAIN") {
    throw new Error("Reload changed the original certainty");
  }
  harness.elements.get("annotatorCertainty").value = "CERTAIN";
  vm.runInContext("addRecord()", harness.context);
  state = harness.state();
  if (state.records.length !== 1 || state.records[0].certainty !== "CERTAIN") {
    throw new Error("Edited certainty was not saved with the stable record");
  }
  harness.elements.get("notes").value = "probable draft observation";
  harness.elements.get("annotationStatus").value = "IN_PROGRESS";
  harness.elements.get("annotatorCertainty").value = "PROBABLE";
  vm.runInContext("pendingEnd=selectedFrame; editingIndex=null; addRecord()", harness.context);
  state = harness.state();
  const draft = state.records.find((row) => row.status === "IN_PROGRESS");
  if (!draft || draft.certainty !== "PROBABLE") {
    throw new Error("IN_PROGRESS + PROBABLE was not preserved");
  }
});

await scenario("no_cut_asset_requires_explicit_complete_observation_declaration", async () => {
  const pilot = {
    pilot_id: "fixture",
    workpacket_sha256: "a".repeat(64),
    annotator_id: "ANNOTATOR_A",
    annotation_role: "PRIMARY",
    pass_id: null,
    endpoint_review: false,
    storage_key: "coframe:gt:no-cut",
  };
  const harness = await createHarness({ pilot });
  await harness.initializeAtFrame(1);
  harness.elements.get("pilotReviewed").checked = true;
  harness.elements.get("pilotBoundariesChecked").checked = true;
  harness.elements.get("pilotNoBoundary").checked = true;
  vm.runInContext("saveDraft()", harness.context);
  const state = vm.runInContext("assetCompletionState('A')", harness.context);
  if (state.status !== "COMPLETE" || !state.noBoundary) {
    throw new Error("Explicit no-cut completion was not recognized");
  }
});

await scenario("completion_bundle_binds_packet_annotation_and_asset_digests", async () => {
  const pilot = {
    pilot_id: "fixture",
    workpacket_sha256: "a".repeat(64),
    annotator_id: "ANNOTATOR_A",
    annotation_role: "PRIMARY",
    pass_id: null,
    endpoint_review: false,
    storage_key: "coframe:gt:bundle",
  };
  const harness = await createHarness({ pilot });
  await harness.initializeAtFrame(1);
  harness.elements.get("pilotReviewed").checked = true;
  harness.elements.get("pilotBoundariesChecked").checked = true;
  harness.elements.get("pilotNoBoundary").checked = true;
  vm.runInContext("saveDraft()", harness.context);
  const validation = {
    annotation_sha256: "b".repeat(64),
    asset_digests: Object.values(harness.assets).map((asset) => ({
      asset_id: asset.asset_id,
      source_sha256: asset.source_sha256,
      frame_index_sha256: "c".repeat(64),
    })),
  };
  harness.context.validationFixture = validation;
  const bundle = vm.runInContext("buildCompletionBundle(validationFixture)", harness.context);
  if (bundle.packet_sha256 !== pilot.workpacket_sha256) {
    throw new Error("Completion bundle did not bind the work packet");
  }
  if (bundle.annotation_sha256 !== validation.annotation_sha256) {
    throw new Error("Completion bundle did not bind the annotation JSONL");
  }
  const assetA = bundle.assets.find((item) => item.asset_id === "A");
  if (!assetA || assetA.source_sha256 !== harness.assets.A.source_sha256) {
    throw new Error("Completion bundle did not bind the per-asset source digest");
  }
});

await scenario("pilot_draft_autosaves_and_resumes_without_cross_annotator_key", async () => {
  const storage = new Map();
  const pilot = {
    annotator_id: "ANNOTATOR_A",
    annotation_role: "PRIMARY",
    pass_id: null,
    endpoint_review: false,
    storage_key: "coframe:gt:A",
  };
  const first = await createHarness({ pilot, storage });
  await first.initializeAtFrame(1);
  first.elements.get("notes").value = "autosaved observation";
  first.elements.get("boundaryType").value = "HARD_CUT";
  first.elements.get("annotationStatus").value = "COMPLETE";
  first.elements.get("annotatorCertainty").value = "UNCERTAIN";
  vm.runInContext("pendingEnd=selectedFrame; addRecord()", first.context);
  const saved = JSON.parse(storage.get(pilot.storage_key));
  if (saved.records.length !== 1) throw new Error("Autosave did not persist the record");
  const resumed = await createHarness({ pilot, storage });
  resumed.video.onloadedmetadata();
  await flush();
  resumed.requests.at(-1).complete(
    framePayload("/api/frame?asset_id=A&index=1", resumed.assets),
  );
  await flush();
  resumed.assertSelected("A", 1);
  const state = resumed.state();
  if (state.records.length !== 1 || state.records[0].notes !== "autosaved observation") {
    throw new Error("Resume did not restore the autosaved annotation");
  }
  if (state.records[0].certainty !== "UNCERTAIN") {
    throw new Error("Resume did not preserve the explicit certainty");
  }
  if (storage.has("coframe:gt:B")) throw new Error("Annotator B storage key was touched");
});

const failures = tests.filter((test) => test.status !== "PASS");
const report = {
  schema_version: "coframe.viewer-race-tests/v1",
  execution_mode: "NODE_ASYNC_STATE_MACHINE",
  real_browser_automation: "NOT_RUN",
  browser_dependency_available: false,
  test_count: tests.length,
  passed: tests.length - failures.length,
  failed: failures.length,
  status: failures.length === 0 ? "PASS" : "FAIL",
  tests,
};

process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
if (failures.length) process.exitCode = 1;
