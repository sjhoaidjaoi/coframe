"""Run one real Phase 07.1 automatic-edit experiment through the Worker service."""

from __future__ import annotations

# ruff: noqa: E501, RUF001
import argparse
import json
import threading
import time
from pathlib import Path
from uuid import UUID, uuid4

from coframe_backend.autoedit.service import AutoEditService
from coframe_backend.config import get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.media.task_service import TaskService
from coframe_contracts.auto_edit import AutoEditTaskInput
from coframe_contracts.task import TaskSubmission

ROOT = Path(__file__).resolve().parents[1]
PREPARATION = ROOT / ".tools/phase-07-1/live/preparation.json"

MODES = {
    "legacy-travel": {
        "assets": ("legacy-travel-a", "legacy-travel-b", "legacy-campus-c"),
        "prompt": "制作约28秒轻快旅行回顾，横屏，保留原声，暖色，使用柔和叠化，重点突出朋友和风景",
        "music": ("music-light-v2",),
    },
    "market-travel": {
        "assets": (
            "hoian-market-arrival",
            "hoian-market-walk",
            "hoian-market-food",
        ),
        "prompt": "制作约28秒轻快旅行回顾，横屏，保留原声，暖色，使用叠化，讲述从市场入口到美食摊位的完整过程",
        "music": ("music-light-v2",),
    },
    "market-fast": {
        "assets": (
            "hoian-market-arrival",
            "hoian-market-walk",
            "hoian-market-food",
        ),
        "prompt": "制作约28秒轻快旅行高光，横屏，保留原声，暖色，硬切为主，突出人物活动和市场美食",
        "music": ("music-light-v2",),
    },
    "market-calm": {
        "assets": (
            "hoian-market-arrival",
            "hoian-market-walk",
            "hoian-market-food",
        ),
        "prompt": "制作约28秒舒缓旅行回顾，横屏，保留原声，冷色，使用柔和叠化，保留完整动作和市场氛围",
        "music": ("music-calm-v2",),
    },
    "campus": {
        "assets": ("apsan-campus", "umgc-commencement"),
        "prompt": "制作约42秒竖屏校园活动回顾，保留现场原声，音乐轻柔，冷色，叠化与硬切结合，加字幕，突出学生互动、颁奖和校园环境",
        "music": ("music-calm-v2",),
    },
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=sorted(MODES), required=True)
    parser.add_argument("--wait-seconds", type=int, default=900)
    parser.add_argument("--retry-run", type=UUID)
    parser.add_argument("--resume-run", type=UUID)
    args = parser.parse_args()
    mode = MODES[args.mode]
    preparation = json.loads(PREPARATION.read_text(encoding="utf-8"))
    asset_ids = preparation["asset_ids"]
    settings = get_settings()
    engine = create_database_engine(settings)
    try:
        TaskService(settings, engine).recover()
        auto = AutoEditService(settings, engine)
        if args.resume_run is not None:
            resumed = auto.get(args.resume_run)
            task_id = UUID(str(resumed["task_id"]))
            run_id = args.resume_run
        elif args.retry_run is not None:
            retried = auto.retry(args.retry_run)
            task_id = UUID(str(retried["task_id"]))
            run_id = args.retry_run
        else:
            submission = TaskSubmission(
                media_scope=settings.resolved_media_scope_code,
                max_retries=1,
                input=AutoEditTaskInput(
                    task_type="AUTO_EDIT",
                    asset_ids=[UUID(asset_ids[name]) for name in mode["assets"]],
                    prompt=mode["prompt"],
                    requested_music_ids=list(mode["music"]),
                ),
            )
            task = auto.submit(submission)
            task_id = task.task_id
            run_id = auto.ensure_run(task.task_id).id
        deadline = time.monotonic() + args.wait_seconds
        while time.monotonic() < deadline:
            status = auto.get(run_id)
            if status["status"] != "RUNNING":
                print(
                    json.dumps(
                        {
                            "mode": args.mode,
                            "task_id": str(task_id),
                            "run_id": str(run_id),
                            "status": status,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                return 0 if status["status"] == "SUCCEEDED" else 1
            service = TaskService(settings, engine)
            service.recover()
            lease = service.queue.claim(f"phase071-{args.mode}-{uuid4().hex}")
            if lease is None:
                time.sleep(0.5)
                continue
            service.execute(lease, threading.Event(), lambda: None)
        print(json.dumps(auto.get(run_id), ensure_ascii=False, indent=2))
        return 2
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
