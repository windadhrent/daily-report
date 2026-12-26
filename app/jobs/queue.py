"""共用非同步 job 機制。

/report/refresh、/research/reports 這類分鐘級流程都靠這個：建立 job 後立刻回
job_id，實際工作丟到背景執行緒跑，前端用輪詢的方式查進度。單一行程內的
記憶體佇列即可，不需要引入 Celery/Redis 這種重量級方案——這是個人單機工具。
"""
from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="job-worker")
_jobs: dict[str, dict] = {}
_lock = threading.Lock()


def create_job(prefix: str, fn: Callable[[Callable[[str], None], str], dict]) -> str:
    """建立一個 job 並丟到背景執行緒跑。

    fn 簽名為 fn(progress, job_id) -> result_dict，progress 是可以呼叫的 callback
    （對應舊程式裡 generate_stock_report.py 的 progress=print 慣例）。job_id 給需要
    用自己 ID 存檔的流程用（例如 research 模組要把結果存成 {job_id}.json）。
    """
    job_id = f"{prefix}-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}"
    with _lock:
        _jobs[job_id] = {
            "job_id": job_id,
            "status": "queued",
            "progress_message": None,
            "result": None,
            "error": None,
            "started_at": None,
            "finished_at": None,
        }

    def _run() -> None:
        with _lock:
            _jobs[job_id]["status"] = "running"
            _jobs[job_id]["started_at"] = time.time()

        def progress(msg: str) -> None:
            with _lock:
                if job_id in _jobs:
                    _jobs[job_id]["progress_message"] = msg

        try:
            result = fn(progress, job_id)
            with _lock:
                _jobs[job_id]["status"] = "done"
                _jobs[job_id]["result"] = result
        except Exception as exc:  # noqa: BLE001 — job 失敗要回報給前端，不能整支炸掉
            with _lock:
                _jobs[job_id]["status"] = "failed"
                _jobs[job_id]["error"] = str(exc)
        finally:
            with _lock:
                _jobs[job_id]["finished_at"] = time.time()

    _executor.submit(_run)
    return job_id


def get_job(job_id: str) -> dict | None:
    with _lock:
        job = _jobs.get(job_id)
        return dict(job) if job is not None else None
