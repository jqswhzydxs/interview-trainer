"""Single-job background scan, asynchronous preview recomputation, publish and rollback.

Human decisions are saved in a short write transaction and answered with
``202 Accepted``; the expensive plan() runs on the existing note-sync executor
outside any SQLite write transaction, so learning, review and check-in writes are
never blocked. A decision/preview revision pair rejects stale results and lets
fast successive submissions coalesce into one recomputation.
"""

import os
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, defer

from backend.catalog.models import BankVersion
from backend.db import writing
from backend.sync.config import SyncError, SyncSettings, sha
from backend.sync.models import (
    CatalogEvent,
    CatalogSnapshot,
    NoteDocument,
    SyncAnomaly,
    SyncChange,
    SyncMutex,
    SyncPreview,
    SyncResolution,
    SyncRun,
)
from backend.sync.parser import parse
from backend.sync.payload import rebuild, statistics, validate
from backend.sync.planner import capture_manifest, plan as default_plan
from backend.sync.repository import (
    apply_catalog,
    current_version,
    ensure_baseline,
    now,
    public_manifest,
    registered_manifest,
    sqlite_backup,
    with_aliases,
)
from backend.sync.staging import (
    ANOMALY_FIELDS,
    CHANGE_FIELDS,
    decode_payload,
    encode_payload,
    sync_records,
)

RUN_FIELDS = (
    "id",
    "operation",
    "status",
    "phase",
    "progress",
    "message",
    "created_at",
    "completed_at",
    "base_version",
    "target_version",
    "files",
    "summary",
    "backup_path",
    "error",
    "decision_revision",
    "preview_revision",
)
RUNNING = {"scanning", "parsing", "publishing", "resolving", "rolling_back"}
STABLE_FAILURE = "failed"
ALLOWED = {
    "title_matching": {"same", "new", "deleted", "defer"},
    "identity_conflict": {"same", "new", "defer"},
    "multiple_locations": {"same", "new", "deleted", "defer"},
    "source_missing": {"keep_snapshot", "deleted", "defer"},
    "answer_removed": {"accept", "defer"},
    "file_split": {"accept", "defer"},
    "file_merged": {"accept", "defer"},
    "resume_conflict": {"same", "defer"},
}


BULK_ACTIONS = {"keep_snapshot", "deleted", "defer", "accept"}


class SyncConflict(SyncError):
    pass


def selection_uid(details):
    old = (details or {}).get("old_question") or {}
    if old.get("question_uid"):
        return old["question_uid"]
    olds = (details or {}).get("old_questions") or []
    return olds[0].get("question_uid") if len(olds) == 1 else None


def expand_selection(anomalies, batches):
    """Turn conditional selections into concrete decisions on the server.

    The browser only sends the filter plus the keys it explicitly unchecked, so
    "select all 137" stays a few hundred bytes instead of 137 rows.
    """
    if not batches:
        return []
    expanded = []
    for batch in batches:
        action = batch.get("decision")
        if action not in BULK_ACTIONS:
            raise SyncError("批量操作只支持保留旧快照、标记原题已删除、确认变化或暂不处理")
        selection = batch.get("selection") or {}
        mode = selection.get("mode") or "explicit"
        excluded = set(selection.get("excluded_keys") or [])
        if mode == "all_matching":
            reason = selection.get("reason_code")
            status = selection.get("status") or "unresolved"
            rows = []
            for row in anomalies.values():
                if row.key in excluded:
                    continue
                if reason and ((row.details or {}).get("reason_code") or row.kind) != reason:
                    continue
                if status == "unresolved" and row.resolved:
                    continue
                if status == "resolved" and not row.resolved:
                    continue
                rows.append(row)
        else:
            keys = selection.get("keys") or []
            rows = [anomalies[key] for key in keys if key in anomalies and key not in excluded]
            missing = [key for key in keys if key not in anomalies]
            if missing:
                raise SyncError("部分异常已被重新计算，请刷新列表后重试")
        if not rows:
            raise SyncError("当前筛选条件下没有可处理的异常")
        for row in rows:
            if action not in ALLOWED.get(row.kind, set()):
                raise SyncError(
                    f"“{row.kind}”异常不支持此批量操作，请逐条处理"
                )
            uid = batch.get("question_uid") or selection_uid(row.details)
            if action in ("deleted", "same", "new") and not uid:
                raise SyncError("该决定需要明确的旧题身份，请打开详情逐条处理")
            item = {"anomaly_key": row.key, "action": action}
            if uid:
                item["question_uid"] = uid
            expanded.append(item)
    return expanded


def run_data(run):
    return {key: getattr(run, key) for key in RUN_FIELDS}


def alive(pid):
    if not pid:
        return False
    if pid == os.getpid():
        return True
    if os.name == "nt":
        # Do not use os.kill(pid, 0) on Windows (TerminateProcess semantics).
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(wintypes.DWORD),
        ]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return ctypes.get_last_error() == 5
        try:
            code = wintypes.DWORD()
            return (
                bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code)))
                and code.value == 259
            )
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


class SyncService:
    def __init__(self, engine, settings=None):
        self.engine = engine
        self.settings = settings or SyncSettings.default()
        self.executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="note-sync"
        )
        self.future = None
        self.fault = (
            None  # integration tests inject failures inside the publish transaction
        )
        # Replaced by a blocking fake in tests to prove the API returns before the
        # background recomputation finishes.
        self.planner = default_plan
        self._lock = threading.Lock()
        self._resolving = {}  # run_id -> a newer decision set arrived while running
        self._events = {}
        self.seen_plans = Counter()
        self._notes_cache = None

    def close(self):
        self.executor.shutdown(wait=True, cancel_futures=False)

    # ---------------------------------------------------------------- mutex
    def _mutex(self, session, run_id, operation):
        lock = session.get(SyncMutex, 1)
        if not lock:
            lock = SyncMutex(id=1, operation="", run_id=None, owner_pid=None)
            session.add(lock)
            session.flush()
        if lock.run_id:
            prior = session.get(SyncRun, lock.run_id)
            if prior and prior.status in RUNNING and alive(lock.owner_pid):
                if operation == "scan" and prior.operation == "scan":
                    return prior
                raise SyncConflict("已有扫描或发布任务正在运行")
            if prior and prior.status in RUNNING:
                prior.status = "failed"
                prior.phase = "failed"
                prior.error = "上次任务进程已退出，正式题库保留"
                prior.completed_at = now()
        lock.run_id = run_id
        lock.owner_pid = os.getpid()
        lock.operation = operation
        return None

    def _release(self, session, run_id):
        lock = session.get(SyncMutex, 1)
        if lock and lock.run_id == run_id:
            lock.run_id = None
            lock.owner_pid = None
            lock.operation = ""

    # ---------------------------------------------------------------- scan
    def start_scan(self):
        run_id = "sync-" + uuid.uuid4().hex
        self._notes_cache = None
        with writing(self.engine) as session:
            active = self._mutex(session, run_id, "scan")
            if active:
                return dict(run_id=active.id, reused=True)
            version = current_version(session)
            session.add(
                SyncRun(
                    id=run_id,
                    operation="scan",
                    status="scanning",
                    phase="scanning",
                    progress=0,
                    message="正在读取配置登记的笔记",
                    created_at=now(),
                    base_version=version,
                    files=[],
                    summary={},
                    staged={},
                    config_hash="",
                    decision_revision=0,
                    preview_revision=0,
                )
            )
        self.future = self.executor.submit(self._scan, run_id)
        return dict(run_id=run_id, reused=False)

    def _progress(self, run_id, phase, progress, message):
        with writing(self.engine) as session:
            run = session.get(SyncRun, run_id)
            run.status = phase
            run.phase = phase
            run.progress = progress
            run.message = message

    def _write_preview(self, session, run, result, revision, blob):
        """Short transaction: write the computed preview, never the scan staging."""
        preview = session.get(SyncPreview, run.id)
        if not preview:
            preview = SyncPreview(
                run_id=run.id, revision=-1, payload=b"", report={}, computed_at=""
            )
            session.add(preview)
        preview.revision = revision
        preview.payload = blob
        preview.report = result["report"]
        preview.computed_at = now()
        run.summary = result["summary"]
        run.target_version = result["version"]
        run.status = "ready" if result["summary"]["canPublish"] else "blocked"
        run.phase = "preview"
        run.progress = 100
        run.completed_at = now()
        run.message = "等待确认发布" if run.status == "ready" else "有异常需要处理"
        run.error = None
        run.preview_revision = revision
        sync_records(
            session, SyncChange, run.id, result["changes"], CHANGE_FIELDS
        )
        sync_records(
            session, SyncAnomaly, run.id, result["anomalies"], ANOMALY_FIELDS
        )

    def _fail(self, run_id, error):
        with writing(self.engine) as session:
            run = session.get(SyncRun, run_id)
            if run:
                run.status = "failed"
                run.phase = "failed"
                run.progress = 100
                run.completed_at = now()
                run.error = str(error)
                run.message = "同步失败，当前正式题库和学习记录保留"
                session.add(
                    SyncAnomaly(
                        run_id=run_id,
                        key="failure:" + uuid.uuid4().hex,
                        kind="parser_error",
                        blocking=True,
                        resolved=False,
                        details=dict(message=str(error)),
                    )
                )
            self._release(session, run_id)

    def _scan(self, run_id):
        try:
            config_hash = self.settings.fingerprint()
            captured = self.settings.read_manifest(
                lambda n, total, path: self._progress(
                    run_id, "scanning", int(n / total * 35), "正在扫描：" + path
                )
            )
            if self.settings.fingerprint() != config_hash:
                raise SyncConflict("扫描配置在读取期间改变，请重新扫描")
            with writing(self.engine) as session:
                ensure_baseline(session, self.settings, captured)
                run = session.get(SyncRun, run_id)
                base_snapshot = session.get(CatalogSnapshot, run.base_version)
                base = with_aliases(session, base_snapshot.payload)
                previous = deepcopy(base_snapshot.manifest)
                manifest = capture_manifest(
                    captured, previous, registered_manifest(session)
                )
                run.files = public_manifest(manifest, False)
                run.config_hash = config_hash
            # Hashes, not mtime, are authoritative. No content/config change means
            # no parser/version churn, even if a filesystem timestamp changed.
            config_keys = (
                "key",
                "path",
                "role",
                "module",
                "frequency_file",
                "required",
            )
            before_config = [
                {k: f.get(k) for k in config_keys}
                for f in previous
                if f.get("configured", True)
            ]
            after_config = [{k: f.get(k) for k in config_keys} for f in captured]
            if (
                all(f["change"] == "unchanged" for f in manifest)
                and before_config == after_config
            ):
                report = statistics(rebuild(base))
                gaps = dict(
                    zeroTopics=len(report["zeroTopics"]),
                    partialTopics=len(report["partialTopics"]),
                    missingAnswers=report["missingAnswers"],
                    unlocated=report["unlocatedCount"],
                    linkOnly=report["linkOnly"],
                    questions=report["allQuestions"],
                )
                with writing(self.engine) as session:
                    run = session.get(SyncRun, run_id)
                    run.status = "no_changes"
                    run.phase = "complete"
                    run.progress = 100
                    run.completed_at = now()
                    run.message = "当前题库已是最新版本"
                    run.summary = dict(
                        scannedFiles=len(captured),
                        changedFiles=0,
                        newQuestions=0,
                        modifiedQuestions=0,
                        answersAdded=0,
                        answersChanged=0,
                        answersRemoved=0,
                        sourcesMoved=0,
                        unlocated=report["unlocatedCount"],
                        ambiguities=0,
                        resumeChanges=0,
                        before=gaps,
                        after=gaps,
                        canPublish=False,
                        safeUpdates=0,
                        confirmations=0,
                        warnings=len(report["unlocated"]),
                    )
                    session.execute(
                        delete(SyncAnomaly).where(SyncAnomaly.run_id == run_id)
                    )
                    session.add_all(
                        SyncAnomaly(
                            run_id=run_id,
                            key="unlocated:" + str(i),
                            kind="source_missing",
                            blocking=False,
                            resolved=False,
                            details=a,
                        )
                        for i, a in enumerate(report["unlocated"])
                    )
                    self._release(session, run_id)
                return
            self._progress(run_id, "parsing", 40, "正在解析候选题目与答案边界")
            parsed = parse(manifest, base, previous)
            self._progress(run_id, "parsing", 75, "正在核对题目身份、差异和简历关联")
            result = self.planner(base, parsed, manifest)
            blob = encode_payload(result["payload"])
            with writing(self.engine) as session:
                run = session.get(SyncRun, run_id)
                run.staged = dict(manifest=manifest, parsed=parsed)
                self._write_preview(session, run, result, 0, blob)
                self._release(session, run_id)
        except Exception as error:
            self._fail(run_id, error)

    # ------------------------------------------------------------ decisions
    def _queue_resolve(self, run_id):
        with self._lock:
            if run_id in self._resolving:
                self._resolving[run_id] = True
                return False
            self._resolving[run_id] = False
            self._events.setdefault(run_id, threading.Event())
        self.future = self.executor.submit(self._resolve_loop, run_id)
        return True

    def wait_resolve(self, run_id, timeout=60.0):
        """Wait until no background recomputation is queued for this run."""
        event = None
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self._lock:
                if run_id not in self._resolving:
                    return True
                event = self._events.get(run_id)
            if event is not None:
                event.wait(0.02)
            else:
                time.sleep(0.02)
        return False

    def _resolve_inputs(self, run_id):
        with Session(self.engine) as session:
            session.connection().exec_driver_sql("BEGIN")
            run = session.get(SyncRun, run_id)
            if not run:
                raise SyncError("同步任务不存在")
            if run.status != "resolving":
                return None
            staged = run.staged or {}
            if not staged.get("parsed") or not staged.get("manifest"):
                raise SyncConflict("预览数据已释放，请重新扫描")
            target = run.decision_revision
            snapshot = session.get(CatalogSnapshot, run.base_version)
            if not snapshot:
                raise SyncError("缺少基线题库快照，请重新扫描")
            decisions = {
                row.anomaly_key: row.decision
                for row in session.scalars(
                    select(SyncResolution).where(
                        SyncResolution.run_id == run_id
                    )
                )
            }
            base = with_aliases(session, snapshot.payload)
            return dict(
                target=target,
                parsed=staged["parsed"],
                manifest=staged["manifest"],
                decisions=decisions,
                base=base,
            )

    def _resolve_loop(self, run_id):
        try:
            while True:
                with self._lock:
                    self._resolving[run_id] = False
                prepared = self._resolve_inputs(run_id)
                if prepared is None:
                    # The run moved out of "resolving" without a commit here
                    # (for example an operator recovery); never keep the mutex.
                    with writing(self.engine) as session:
                        self._release(session, run_id)
                    break
                result = self.planner(
                    prepared["base"],
                    prepared["parsed"],
                    prepared["manifest"],
                    prepared["decisions"],
                )
                self.seen_plans[run_id] += 1
                blob = encode_payload(result["payload"])
                stale = self._commit_resolution(
                    run_id, prepared["target"], result, blob
                )
                if stale:
                    # A newer decision set arrived; recompute once for the union.
                    continue
                with self._lock:
                    again = self._resolving.get(run_id, False)
                if not again:
                    break
        except Exception as error:
            self._fail_resolution(run_id, error)
        finally:
            with self._lock:
                self._resolving.pop(run_id, None)
                event = self._events.pop(run_id, None)
            if event is not None:
                event.set()

    def _commit_resolution(self, run_id, target, result, blob):
        with writing(self.engine) as session:
            run = session.get(SyncRun, run_id)
            if not run or run.status != "resolving":
                return True
            if run.decision_revision != target:
                return True
            run.staged = {
                key: value
                for key, value in (run.staged or {}).items()
                if key in ("manifest", "parsed")
            }
            self._write_preview(session, run, result, target, blob)
            self._release(session, run_id)
            return False

    def _fail_resolution(self, run_id, error):
        with writing(self.engine) as session:
            run = session.get(SyncRun, run_id)
            if run and run.status == "resolving":
                run.status = "failed"
                run.phase = "failed"
                run.progress = 100
                run.completed_at = now()
                run.error = str(error)
                run.message = "预览生成失败，已保存的决定仍保留，可重试"
                session.add(
                    SyncAnomaly(
                        run_id=run_id,
                        key="failure:" + uuid.uuid4().hex,
                        kind="parser_error",
                        blocking=True,
                        resolved=False,
                        details=dict(message=str(error)),
                    )
                )
            self._release(session, run_id)

    def recover(self):
        """Requeue or fail runs left in an active state by a stopped process."""
        pending = []
        with writing(self.engine) as session:
            runs = list(
                session.scalars(
                    select(SyncRun)
                    .options(defer(SyncRun.staged))
                    .where(SyncRun.status.in_(RUNNING))
                )
            )
            if not runs:
                return []
            lock = session.get(SyncMutex, 1)
            owner = lock.owner_pid if lock else None
            if owner and owner != os.getpid() and alive(owner):
                return []
            for run in runs:
                if run.status == "resolving":
                    run.message = "服务重启，正在恢复预览计算"
                    pending.append(run.id)
                    if lock:
                        lock.run_id = run.id
                        lock.owner_pid = os.getpid()
                        lock.operation = "resolution"
                else:
                    run.status = "failed"
                    run.phase = "failed"
                    run.progress = 100
                    run.completed_at = now()
                    run.error = "上次任务进程已退出，正式题库保留"
                    run.message = "同步中断，当前正式题库和学习记录保留"
            if not pending and lock:
                lock.run_id = None
                lock.owner_pid = None
                lock.operation = ""
        for run_id in pending:
            self._queue_resolve(run_id)
        return pending

    def resolutions(self, run_id, decisions, batches=None):
        accepted = 0
        with writing(self.engine) as session:
            # staged holds the full parsed scan (several MB); only read it when
            # a failed run might be missing it. Successful runs always have it.
            run = session.get(SyncRun, run_id, options=[defer(SyncRun.staged)])
            if not run:
                raise SyncError("同步任务不存在")
            if run.status not in ("ready", "blocked", "resolving", "failed"):
                raise SyncConflict("当前任务不接受人工决定")
            if run.status == "failed":
                staged = run.staged or {}
                if not staged.get("parsed") or not staged.get("manifest"):
                    raise SyncConflict("当前任务还没有可重算的预览，请重新扫描")
            if run.status == "resolving":
                lock = session.get(SyncMutex, 1)
                if lock and lock.run_id not in (None, run_id):
                    raise SyncConflict("已有其他同步任务正在运行")
            else:
                self._mutex(session, run_id, "resolution")
            anomalies = {
                row.key: row
                for row in session.scalars(
                    select(SyncAnomaly).where(SyncAnomaly.run_id == run_id)
                )
            }
            existing = {
                row.anomaly_key: row
                for row in session.scalars(
                    select(SyncResolution).where(SyncResolution.run_id == run_id)
                )
            }
            # Conditional ("all filtered") selections are resolved against the
            # rows in this same transaction so the browser never needs the keys.
            merged = {item["anomaly_key"]: item for item in decisions}
            for item in expand_selection(anomalies, batches or []):
                merged[item["anomaly_key"]] = item
            decisions = list(merged.values())
            stamp = now()
            for decision in decisions:
                key = decision["anomaly_key"]
                anomaly = anomalies.get(key)
                if not anomaly or decision["action"] not in ALLOWED.get(
                    anomaly.kind, set()
                ):
                    raise SyncError("该异常不接受此操作，请修正笔记或选择有效决定")
                payload = {
                    field: value
                    for field, value in decision.items()
                    if field != "anomaly_key"
                }
                row = existing.get(key)
                if row and row.decision == payload:
                    continue  # idempotent: identical repeat never bumps a revision
                if not row:
                    row = SyncResolution(
                        run_id=run_id, anomaly_key=key, created_at=stamp
                    )
                    session.add(row)
                    existing[key] = row
                row.decision = payload
                row.created_at = stamp
                accepted += 1
            stored = session.scalar(
                select(func.count())
                .select_from(SyncResolution)
                .where(SyncResolution.run_id == run_id)
            )
            # A previously failed recomputation can be retried by submitting the
            # same decisions again; identical repeats stay idempotent otherwise.
            retry = bool(not accepted and run.status == "failed" and stored)
            if accepted or retry:
                run.decision_revision += 1
                run.status = "resolving"
                run.phase = "resolving"
                run.progress = 5
                run.message = "决定已保存，正在重新生成预览"
                run.completed_at = None
                run.error = None
            session.flush()
            data = run_data(run)
        if accepted or retry:
            self._queue_resolve(run_id)
        return dict(data, queued=bool(accepted or retry), accepted=accepted, retry=retry)

    def impact(self, run_id, decisions, batches=None):
        """Cheap impact estimate for a batch of not-yet-saved decisions."""
        with Session(self.engine) as session:
            session.connection().exec_driver_sql("BEGIN")
            run = session.get(SyncRun, run_id)
            if not run:
                raise SyncError("同步任务不存在")
            rows = {
                row.key: row
                for row in session.scalars(
                    select(SyncAnomaly).where(SyncAnomaly.run_id == run_id)
                )
            }
            merged = {item["anomaly_key"]: item for item in decisions}
            for item in expand_selection(rows, batches or []):
                merged[item["anomaly_key"]] = item
            decisions = list(merged.values())
            sources = 0
            without = {}
            with_other = {}
            ignored = 0
            for decision in decisions:
                anomaly = rows.get(decision.get("anomaly_key"))
                if not anomaly:
                    ignored += 1
                    continue
                details = anomaly.details or {}
                if anomaly.kind == "source_missing" and decision.get("action") in (
                    "keep_snapshot",
                    "deleted",
                ):
                    sources += 1
                    old = details.get("old_question") or {}
                    uid = old.get("question_uid")
                    document = (details.get("source") or {}).get("document_uid")
                    current = [
                        s
                        for s in old.get("sources", [])
                        if s.get("verification") != "snapshot_only"
                    ]
                    remaining = [
                        s for s in current if s.get("document_uid") != document
                    ]
                    if remaining:
                        with_other[uid] = old.get("title") or uid
                    else:
                        without[uid] = old.get("title") or uid
            return dict(
                count=len(decisions) - ignored,
                ignored=ignored,
                sources=sources,
                questions_without_source=len(without),
                questions_with_other_sources=len(with_other),
                samples=[title for _, title in list(without.items())[:20]],
                only_preview=True,
            )

    # ---------------------------------------------------------------- reads
    def get_run(self, run_id):
        with Session(self.engine) as session:
            run = session.scalar(
                select(SyncRun)
                .options(defer(SyncRun.staged))
                .where(SyncRun.id == run_id)
            )
            if not run:
                raise SyncError("同步任务不存在")
            return run_data(run)

    def preview_payload(self, session, run):
        row = session.get(SyncPreview, run.id)
        if row is not None:
            return decode_payload(row.payload), row.report
        legacy = (run.staged or {}).get("payload")
        if legacy:
            return legacy, (run.staged or {}).get("report", {})
        raise SyncConflict("预览数据已释放，请重新扫描")

    # -------------------------------------------------------------- publish
    def publish(self, run_id):
        with writing(self.engine) as session:
            run = session.get(SyncRun, run_id)
            if not run:
                raise SyncError("同步任务不存在")
            if run.status == "published":
                return dict(run_data(run), reused=True)
            if run.status != "ready" or not run.summary.get("canPublish"):
                raise SyncConflict("存在未处理歧义或当前任务不可发布")
            if run.preview_revision != run.decision_revision:
                raise SyncConflict("预览尚未重新生成完成，请等待处理后再发布")
            if current_version(session) != run.base_version:
                raise SyncConflict("正式题库版本已改变，请重新扫描")
            self._mutex(session, run_id, "publish")
            run.status = "publishing"
            run.phase = "publishing"
            run.progress = 0
            run.message = "正在备份并发布新题库"
            staged = deepcopy(run.staged or {})
            payload, report = self.preview_payload(session, run)
            config_hash = run.config_hash
        try:
            current = self.settings.read_manifest()
            expected = [
                (f["key"], f["path"], f["sha256"], f["exists"])
                for f in staged["manifest"]
                if f.get("configured", True)
            ]
            actual = [(f["key"], f["path"], f["sha256"], f["exists"]) for f in current]
            if expected != actual or self.settings.fingerprint() != config_hash:
                raise SyncConflict("笔记或扫描配置在预览后发生变化，请重新扫描")
            validate(payload, staged["manifest"])
            backup = sqlite_backup(self.engine, run_id)
            with writing(self.engine) as session:
                run = session.get(SyncRun, run_id)
                if run.preview_revision != run.decision_revision:
                    raise SyncConflict("预览尚未重新生成完成，请等待处理后再发布")
                if current_version(session) != run.base_version:
                    raise SyncConflict("正式题库版本已改变，请重新扫描")
                if session.scalar(
                    select(func.count())
                    .select_from(SyncAnomaly)
                    .where(
                        SyncAnomaly.run_id == run_id,
                        SyncAnomaly.blocking,
                        ~SyncAnomaly.resolved,
                    )
                ):
                    raise SyncConflict("仍有未解决的匹配歧义")
                apply_catalog(
                    session,
                    payload,
                    staged["manifest"],
                    run.target_version,
                    report,
                    fault=self.fault,
                )
                run.status = "published"
                run.phase = "complete"
                run.progress = 100
                run.completed_at = now()
                run.backup_path = backup
                run.message = "题库已更新，AI 索引待重建。"
                # Immutable catalog/question snapshots and change records now own
                # the history; discard duplicate parser staging after commit.
                run.staged = {}
                session.execute(
                    delete(SyncPreview).where(SyncPreview.run_id == run_id)
                )
                self._release(session, run_id)
                return run_data(run)
        except Exception as error:
            self._fail(run_id, error)
            raise

    def rollback(self, version_id):
        run_id = "rollback-" + uuid.uuid4().hex
        with writing(self.engine) as session:
            snapshot = session.get(CatalogSnapshot, version_id)
            if not snapshot:
                raise SyncError("该版本没有可回滚的完整快照")
            base = current_version(session)
            if base == version_id:
                return dict(
                    status="published",
                    target_version=version_id,
                    reused=True,
                    message="当前已是该版本",
                )
            self._mutex(session, run_id, "rollback")
            staged = deepcopy(snapshot.payload)
            manifest = deepcopy(snapshot.manifest)
            report = deepcopy(session.get(BankVersion, version_id).report)
            session.add(
                SyncRun(
                    id=run_id,
                    operation="rollback",
                    status="rolling_back",
                    phase="rolling_back",
                    progress=0,
                    message="正在备份并回滚题库内容",
                    created_at=now(),
                    base_version=base,
                    target_version=version_id,
                    config_hash="",
                    files=[],
                    summary={},
                    staged={},
                    decision_revision=0,
                    preview_revision=0,
                )
            )
        try:
            backup = sqlite_backup(self.engine, run_id)
            with writing(self.engine) as session:
                if current_version(session) != base:
                    raise SyncConflict("正式题库已改变，请重新选择回滚版本")
                apply_catalog(
                    session,
                    staged,
                    manifest,
                    version_id,
                    report,
                    operation="rollback",
                    fault=self.fault,
                )
                run = session.get(SyncRun, run_id)
                run.status = "published"
                run.phase = "complete"
                run.progress = 100
                run.completed_at = now()
                run.backup_path = backup
                run.message = (
                    "已回滚题库内容，学习、打卡和复习记录保留。AI 索引待重建。"
                )
                self._release(session, run_id)
                return run_data(run)
        except Exception as error:
            self._fail(run_id, error)
            raise

    def history(self, offset=0, limit=20):
        with Session(self.engine) as session:
            session.connection().exec_driver_sql("BEGIN")
            runs = list(
                session.scalars(
                    select(SyncRun)
                    .options(defer(SyncRun.staged))
                    .order_by(SyncRun.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
            )
            available = set(session.scalars(select(CatalogSnapshot.version_id)))
            versions = [
                dict(
                    id=v.id,
                    created_at=v.created_at,
                    report=v.report,
                    rollback_available=v.id in available,
                )
                for v in session.scalars(
                    select(BankVersion).order_by(BankVersion.created_at.desc())
                )
            ]
            return dict(
                runs=[run_data(r) for r in runs],
                versions=versions,
                current_version=current_version(session),
                total=session.scalar(select(func.count()).select_from(SyncRun)),
                offset=offset,
                limit=limit,
            )

    def version_report(self, version_id):
        with Session(self.engine) as session:
            session.connection().exec_driver_sql("BEGIN")
            version = session.get(BankVersion, version_id)
            if not version:
                raise SyncError("题库版本不存在")
            return dict(version=version.id, report=version.report)

    def _expected_manifest(self, session, version):
        """Slim per-file manifest of the published snapshot, cached per version.

        The full snapshot manifest repeats the Markdown text, so polling must
        never reload it; only the fields needed for a stat comparison are kept.
        """
        cache = getattr(self, "_manifest_cache", None)
        if cache and cache[0] == version:
            return cache[1]
        manifest = session.scalar(
            select(CatalogSnapshot.manifest).where(
                CatalogSnapshot.version_id == version
            )
        )
        rows = None
        if manifest:
            rows = [
                {
                    "key": f.get("key"),
                    "path": f.get("path"),
                    "exists": f.get("exists"),
                    "mtime_ns": f.get("mtime_ns"),
                    "size": f.get("size"),
                    "sha256": f.get("sha256"),
                    "configured": f.get("configured", True),
                }
                for f in manifest
            ]
        self._manifest_cache = (version, rows)
        return rows

    def notes_changed(self, documents=None, expected=None):
        """Cheap staleness probe: stat every registered file, hash only the ones
        whose mtime or size moved. No full Markdown re-read on status polling.

        ``expected`` is the manifest of the currently published catalog snapshot,
        so a rollback to an older version also reports "changed" without hashing
        every file again. Results are memoised per (file stats, snapshot)
        signature, so repeated polling never re-hashes unchanged notes.
        """
        try:
            entries = self.settings.entries()
        except Exception:
            return True
        probe = []
        for entry in entries:
            path_text = str(entry["path"]).replace("\\", "/")
            try:
                stat = self.settings.safe_path(entry["path"]).stat()
                probe.append((entry["key"], path_text, stat.st_mtime_ns, stat.st_size))
            except (OSError, SyncError):
                probe.append((entry["key"], path_text, None, None))
        if expected:
            documents = []
            fingerprint = tuple(
                sorted(
                    (f["key"], f.get("mtime_ns"), f.get("size"), f.get("sha256"))
                    for f in expected
                )
            )
        else:
            if documents is None:
                # Only the cheap columns: NoteDocument.content_snapshot holds a
                # full Markdown copy and must never be loaded by status polling.
                with Session(self.engine) as session:
                    documents = list(
                        session.execute(
                            select(
                                NoteDocument.config_key,
                                NoteDocument.path,
                                NoteDocument.mtime_ns,
                                NoteDocument.size,
                                NoteDocument.sha256,
                                NoteDocument.state,
                            )
                        )
                    )
            fingerprint = tuple(
                sorted(
                    (d.config_key, d.path, d.mtime_ns, d.size, d.sha256, d.state)
                    for d in documents
                )
            )
        signature = (tuple(probe), fingerprint)
        cached = self._notes_cache
        if cached and cached[0] == signature:
            return cached[1]
        result = self._notes_changed(entries, documents, expected)
        self._notes_cache = (signature, result)
        return result

    def _notes_changed(self, entries, documents, expected):
        configured = {entry["key"]: entry for entry in entries}
        if expected:
            wanted = [f for f in expected if f.get("configured", True)]
            if {f["key"] for f in wanted} != set(configured):
                return True  # the note configuration itself changed
            for f in wanted:
                entry = configured[f["key"]]
                if str(entry["path"]).replace("\\", "/") != str(f["path"]).replace(
                    "\\", "/"
                ):
                    return True  # moved or renamed since the last scan
                try:
                    path = self.settings.safe_path(entry["path"])
                    stat = path.stat()
                except (OSError, SyncError):
                    if f.get("exists"):
                        return True
                    continue
                if not f.get("exists"):
                    return True  # a previously missing note is back
                if (
                    str(stat.st_mtime_ns) == str(f.get("mtime_ns"))
                    and stat.st_size == f.get("size")
                ):
                    continue
                try:
                    if sha(path.read_bytes()) != f.get("sha256"):
                        return True
                except OSError:
                    return True
            return False
        by_key = {d.config_key: d for d in documents}
        if not by_key:
            return True
        for entry in entries:
            doc = by_key.get(entry["key"])
            if doc is None:
                return True
            wanted = str(entry["path"]).replace("\\", "/")
            recorded = (doc.path or "").replace("\\", "/")
            if wanted != recorded:
                return True  # moved or renamed since the last scan
            try:
                path = self.settings.safe_path(entry["path"])
                stat = path.stat()
            except (OSError, SyncError):
                if doc.state != "missing":
                    return True
                continue
            if str(stat.st_mtime_ns) == str(doc.mtime_ns) and stat.st_size == doc.size:
                continue
            try:
                if sha(path.read_bytes()) != doc.sha256:
                    return True
            except OSError:
                return True
        configured = {entry["key"] for entry in entries}
        return any(
            d.config_key not in configured and not d.config_key.startswith("ai-upload:")
            and d.state != "missing" for d in documents
        )

    def version(self):
        with Session(self.engine) as session:
            session.connection().exec_driver_sql("BEGIN")
            version = current_version(session)
            latest = session.scalar(
                select(SyncRun)
                .options(defer(SyncRun.staged))
                .order_by(SyncRun.created_at.desc())
                .limit(1)
            )
            active = session.get(SyncMutex, 1)
            last = session.scalar(
                select(SyncRun.completed_at)
                .where(SyncRun.status.in_(["published", "no_changes"]))
                .order_by(SyncRun.completed_at.desc())
                .limit(1)
            )
            rag = session.scalar(
                select(CatalogEvent.id)
                .where(
                    CatalogEvent.catalog_version == version,
                    CatalogEvent.status.in_(["pending", "failed"]),
                )
                .limit(1)
            )
            status = latest.status if latest else "latest"
            run_id = latest.id if latest else None
            revisions = (
                (latest.decision_revision, latest.preview_revision)
                if latest
                else (0, 0)
            )
            documents = None
            expected = self._expected_manifest(session, version)
        if status not in RUNNING and status not in ("ready", "blocked", "failed"):
            try:
                status = (
                    "changed"
                    if self.notes_changed(documents, expected)
                    else "latest"
                )
            except Exception:
                status = "failed"
        return dict(
            version=version,
            status=status,
            run_id=run_id,
            last_sync_at=last,
            rag_index_status="pending" if rag else "not_indexed",
            busy=bool(active and active.run_id),
            decision_revision=revisions[0],
            preview_revision=revisions[1],
        )
