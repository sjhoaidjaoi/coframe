"""Run the annotation UI against real public media in Playwright Chromium."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import threading
import traceback
from collections.abc import Awaitable, Callable, Iterator
from importlib.metadata import version
from itertools import pairwise
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.viewer import ViewerServer

ROOT = Path(__file__).resolve().parents[1]
CFR = "pub-bbb-1080p-10s"
VFR = "pub-commons-hdr-pq"
ALT = "pub-nasa-artemis-ii-rollout"
NEXT = 'button[onclick="step(1)"]'
PREVIOUS = 'button[onclick="step(-1)"]'
MEDIA_LOG = """
window.mediaEvents = [];
document.addEventListener('DOMContentLoaded', () => {
  const video = document.querySelector('#video');
  for (const name of ['loadedmetadata','playing','pause','seeking','seeked','error']) {
    video.addEventListener(name, event => window.mediaEvents.push({
      name, trusted: event.isTrusted, time: video.currentTime, src: video.currentSrc
    }));
  }
});
"""


def query(url: str, key: str) -> str:
    return parse_qs(urlparse(url).query).get(key, [""])[0]


def nodes(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield node
    for key in ("children", "shadowRoots"):
        for child in node.get(key, []):
            yield from nodes(child)


async def run(output: Path, report: dict[str, Any]) -> None:
    from playwright.async_api import async_playwright, expect

    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / ".tools/playwright-browsers"))
    async with (
        async_playwright() as playwright,
        await playwright.chromium.launch(channel="chromium") as browser,
    ):
        report["browser"] = {"engine": "chromium", "version": browser.version}
        report["status"] = "FAIL"
        server = ViewerServer(
            ("127.0.0.1", 0), DatasetPaths.from_repo(ROOT), asset_ids={CFR, VFR, ALT}
        )
        server.frame_store.index_root = output / "cache/indexes"
        server.frame_store.preview_root = output / "cache/previews"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            await verify(browser, server, output, report, expect)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


async def verify(
    browser: Any, server: ViewerServer, output: Path, report: dict[str, Any], expect: Any
) -> None:
    base = f"http://127.0.0.1:{server.server_port}"
    report["sources"] = {
        asset_id: {"sha256": asset["source_sha256"], "cadence": asset["cadence"]}
        for asset_id, asset in server.assets.items()
    }
    assert report["sources"][CFR]["cadence"] == "CFR"
    assert report["sources"][VFR]["cadence"] == "VFR"
    # Warm only a few real frames to keep browser event timing independent of first decode.
    vfr_records = await asyncio.to_thread(server.frame_store.frame_records, VFR)
    gaps = [right.pts - left.pts for left, right in pairwise(vfr_records)]
    vfr_start = next(index for index, (left, right) in enumerate(pairwise(gaps)) if left != right)
    for asset_id, indices in ((CFR, range(8)), (ALT, (0,)), (VFR, range(vfr_start, vfr_start + 3))):
        for index in indices:
            await asyncio.to_thread(server.frame_store.preview, asset_id, index)
    context = await browser.new_context(
        viewport={"width": 1400, "height": 1000}, accept_downloads=False
    )
    context.set_default_timeout(12_000)
    page = await context.new_page()
    await page.add_init_script(MEDIA_LOG)
    api: list[str] = []
    failures: list[dict[str, str]] = []
    errors: list[str] = []
    console: list[dict[str, str]] = []
    page.on("request", lambda r: api.append(r.url) if "/api/frame" in r.url else None)
    page.on("requestfailed", lambda r: failures.append({"url": r.url, "failure": r.failure}))
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda msg: console.append({"type": msg.type, "text": msg.text}))

    async def payload(asset: str, index: int) -> dict[str, Any]:
        response = await page.request.get(
            f"{base}/api/frame", params={"asset_id": asset, "index": index}
        )
        assert response.ok, await response.text()
        return await response.json()

    async def assert_frame(asset: str, index: int) -> dict[str, Any]:
        data = await payload(asset, index)
        frame = data["frame"]
        assert frame["asset_id"] == asset and frame["frame_index"] == index
        assert frame["pts"] == data["decoded_pts"]
        await expect(page.locator("#frameIdentity")).to_have_value(
            f"#{index} · PTS {frame['pts']} · {frame['presentation_time']}"
        )
        await expect(page.locator("#exactMeta")).to_contain_text(
            f"frame_index={index} · pts={frame['pts']} · "
            f"time_base={frame['time_base_num']}/{frame['time_base_den']}"
        )
        await expect(page.locator("#exactFrame")).to_have_attribute(
            "src", f"{data['image_url']}?v={data['image_sha256']}"
        )
        await page.wait_for_function("() => exactFrame.complete && exactFrame.naturalWidth > 0")
        return data

    async def select(asset: str) -> None:
        await page.locator("#asset").select_option(asset)
        await page.wait_for_function(
            "asset => video instanceof HTMLVideoElement && "
            "video.currentSrc.endsWith('/media/'+asset) && video.readyState >= 2",
            arg=asset,
        )
        await assert_frame(asset, 0)

    async def start(asset: str = CFR) -> None:
        await page.goto(base, wait_until="domcontentloaded")
        await expect(page.locator("#asset option")).to_have_count(3)
        await select(asset)

    async def step(selector: str = NEXT) -> None:
        await page.locator(selector).click()

    async def normal() -> None:
        await start()
        for control, index in ((NEXT, 1), (NEXT, 2), (PREVIOUS, 1), (PREVIOUS, 0)):
            await step(control)
            await assert_frame(CFR, index)

    async def rapid() -> None:
        await start()
        await page.locator(NEXT).evaluate("(button) => { for (let i=0; i<6; i++) button.click(); }")
        await assert_frame(CFR, 6)
        await page.locator(PREVIOUS).evaluate(
            "(button) => { for (let i=0; i<4; i++) button.click(); }"
        )
        await assert_frame(CFR, 2)

    async def playing() -> None:
        await start()
        await page.evaluate("async () => { video.muted = true; await video.play(); }")
        await page.wait_for_function("() => !video.paused && video.currentTime > 0")
        await step()
        await assert_frame(CFR, 1)
        await page.wait_for_function(
            "() => video.paused && mediaEvents.some(e => e.name==='pause' && e.trusted)"
        )

    async def drag() -> None:
        await start()
        await page.locator("#video").scroll_into_view_if_needed()
        box = await page.locator("#video").bounding_box()
        assert box is not None
        await page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] - 26)
        cdp = await context.new_cdp_session(page)
        tree = await cdp.send("DOM.getDocument", {"depth": -1, "pierce": True})
        timeline_id = next(
            node["nodeId"]
            for node in nodes(tree["root"])
            if "-webkit-media-controls-timeline" in node.get("attributes", [])
        )
        quad = (await cdp.send("DOM.getBoxModel", {"nodeId": timeline_id}))["model"]["content"]
        await cdp.detach()
        x, y = quad[0] + 8, (quad[1] + quad[7]) / 2
        async with page.expect_response(
            lambda response: "/api/frame-at?" in response.url and response.ok,
        ) as resolved:
            await page.mouse.move(x, y)
            await page.mouse.down()
            await page.mouse.move(quad[0] + (quad[2] - quad[0]) * 0.55, y, steps=8)
            await page.mouse.up()
            await page.wait_for_function(
                "() => video.currentTime > 2 && "
                "mediaEvents.some(e => e.name==='seeked' && e.trusted)"
            )
        result = await (await resolved.value).json()
        assert result["frame"]["frame_index"] > 1
        await assert_frame(CFR, result["frame"]["frame_index"])

    async def repeated_events() -> None:
        await start()
        await payload(CFR, 2)
        await payload(CFR, 4)
        first = len(api)
        async with page.expect_response(
            lambda response: "/api/frame-at?" in response.url and response.ok
        ) as resolved:
            await page.evaluate("""async () => {
              video.muted = true;
              const event = name => new Promise(resolve =>
                video.addEventListener(name, resolve, {once:true}));
              for (const position of [0.08, 0.16]) {
                await video.play();
                const paused = event('pause'), seeked = event('seeked');
                video.pause();
                video.currentTime = position;
                await Promise.all([paused, seeked]);
              }
            }""")
            await page.wait_for_function(
                "() => mediaEvents.filter(e => e.name==='seeked' && e.trusted).length >= 2"
            )
        data = await (await resolved.value).json()
        await assert_frame(CFR, data["frame"]["frame_index"])
        await asyncio.sleep(0.25)
        assert sum("/api/frame-at?" in url for url in api[first:]) == 1
        events = await page.evaluate("mediaEvents")
        assert sum(e["name"] == "pause" and e["trusted"] for e in events) >= 2

    async def delayed(*, ignore_abort: bool, switch: bool = False) -> None:
        if ignore_abort:
            await page.evaluate("""() => {
              const original = window.fetch;
              window.fetch = async (url, options) => {
                if (typeof url !== 'string' || !url.startsWith('/api/frame?') ||
                    !url.endsWith('&index=1')) return original(url, options);
                const response = await original(url, {...options, signal: undefined});
                const json = response.json.bind(response);
                response.json = async () => {
                  const data = await json();
                  setTimeout(() => { window.staleFramePayloadRead = true; }, 0);
                  return data;
                };
                return response;
              };
            }""")
        seen = asyncio.Event()
        release = asyncio.Event()
        finished = asyncio.Event()
        outcomes: list[str] = []

        async def route_old(route: Any) -> None:
            if (
                query(route.request.url, "asset_id") != CFR
                or query(route.request.url, "index") != "1"
            ):
                await route.continue_()
                return
            try:
                response = await route.fetch()
                assert response.ok
                seen.set()
                await release.wait()
                await route.fulfill(response=response)
                outcomes.append("fulfilled")
            except Exception as exc:
                outcomes.append(str(exc))
            finally:
                finished.set()

        pattern = re.compile(r"/api/frame\?")
        await page.route(pattern, route_old)
        try:
            await step()
            await asyncio.wait_for(seen.wait(), 12)
            if switch:
                await page.locator("#asset").select_option(VFR)
                await select(ALT)
            else:
                await step()
                await assert_frame(CFR, 2)
            if ignore_abort:
                async with page.expect_response(
                    lambda r: "/api/frame?" in r.url and query(r.url, "index") == "1"
                ) as stale:
                    release.set()
                    await asyncio.wait_for(finished.wait(), 12)
                assert (await stale.value).ok and outcomes == ["fulfilled"]
                await page.wait_for_function("() => window.staleFramePayloadRead === true")
            else:
                release.set()
                await asyncio.wait_for(finished.wait(), 12)
                assert any(
                    query(item["url"], "index") == "1" and "ABORTED" in item["failure"]
                    for item in failures
                )
            await assert_frame(ALT if switch else CFR, 0 if switch else 2)
        finally:
            release.set()
            await page.unroute(pattern, route_old)

    async def reordered() -> None:
        await start()
        await delayed(ignore_abort=True)

    async def switched() -> None:
        await start()
        await delayed(ignore_abort=False, switch=True)

    async def cancelled() -> None:
        await start()
        failures.clear()
        await delayed(ignore_abort=False)

    async def backend_identity() -> None:
        await start()
        for index in range(1, 5):
            await step()
            data = await assert_frame(CFR, index)
            image = await page.request.get(base + data["image_url"])
            assert (
                image.ok and hashlib.sha256(await image.body()).hexdigest() == data["image_sha256"]
            )

    async def vfr_adjacent() -> None:
        await start(VFR)
        await page.evaluate(
            """seconds => { video.currentTime = seconds; }""",
            vfr_records[vfr_start].relative_time_us / 1_000_000,
        )
        first = await assert_frame(VFR, vfr_start)
        await step()
        second = await assert_frame(VFR, vfr_start + 1)
        await step()
        third = await assert_frame(VFR, vfr_start + 2)
        assert (
            second["frame"]["pts"] - first["frame"]["pts"]
            != third["frame"]["pts"] - second["frame"]["pts"]
        )
        assert len({data["image_sha256"] for data in (first, second, third)}) == 3
        report["vfr_adjacent"] = [data["frame"] for data in (first, second, third)]

    cases: list[tuple[str, Callable[[], Awaitable[None]]]] = [
        ("forward-backward", normal),
        ("rapid-steps", rapid),
        ("step-during-playback", playing),
        ("native-timeline-drag", drag),
        ("repeated-pause-seeked", repeated_events),
        ("responses-out-of-order", reordered),
        ("rapid-asset-switch", switched),
        ("aborted-request-recovery", cancelled),
        ("dom-backend-identity", backend_identity),
        ("vfr-adjacent-frames", vfr_adjacent),
    ]
    for name, test in cases:
        api.clear()
        failures.clear()
        errors.clear()
        console.clear()
        record: dict[str, Any] = {"name": name, "status": "FAIL"}
        report["cases"].append(record)
        try:
            await test()
            assert not errors, errors
            record["status"] = "PASS"
        except Exception:
            record["error"] = traceback.format_exc()
        try:
            await page.screenshot(path=output / f"{name}.png", timeout=5000)
            record["screenshot"] = f"{name}.png"
            record["media_events"] = await page.evaluate("window.mediaEvents ?? []")
        except Exception:
            record["evidence_error"] = traceback.format_exc()
            record["status"] = "FAIL"
        record.update(
            api=list(api),
            request_failures=list(failures),
            page_errors=list(errors),
            console=list(console),
        )
        print(f"{name}: {record['status']}", flush=True)
        if record["status"] == "FAIL":
            print(record.get("error", record.get("evidence_error")), flush=True)
    await context.close()
    report["status"] = (
        "PASS" if all(case["status"] == "PASS" for case in report["cases"]) else "FAIL"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=False)
    report: dict[str, Any] = {"status": "NOT_RUN", "browser": None, "cases": []}
    try:
        report["playwright_version"] = version("playwright")
        asyncio.run(run(output, report))
    except Exception:
        report["error"] = traceback.format_exc()
        print(report["error"], flush=True)
    finally:
        (output / "chromium-e2e.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
    return {"PASS": 0, "FAIL": 1, "NOT_RUN": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
