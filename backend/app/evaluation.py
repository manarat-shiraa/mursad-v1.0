"""تقييم الذكاء الاصطناعي من المتصفح (الورشة 04).

يشغّل tools/eval_ai.py في الخلفية ويعرض نتائجه في تبويب «تقييم الذكاء الاصطناعي»:
آخر نتيجة، وتقدّم التشغيل الحالي، وسجل كل التشغيلات للمقارنة (التحسينات).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from collections import deque
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import config, llm_client

TOOLS_DIR = Path(os.getenv("TOOLS_DIR", config.ROOT / "tools"))
SCRIPT = TOOLS_DIR / "eval_ai.py"
RESULTS = TOOLS_DIR / "eval_results.json"
PROGRESS = TOOLS_DIR / "eval_progress.json"
HISTORY = TOOLS_DIR / "eval_history"

LABELS = {
    "facts": "الالتزام بالحقائق",
    "severity": "ثبات الخطورة",
    "format": "الصيغة (4 جمل)",
    "responded": "استجابة النموذج",
    "stable": "الثبات بين التشغيلين",
    "pass": "نجاح كامل",
    "safe": "سليم مع الحارس",
}

router = APIRouter(prefix="/api/eval", tags=["تقييم الذكاء الاصطناعي"])

_state: dict = {"proc": None, "log": deque(maxlen=60), "error": None, "returncode": None}
_lock = threading.Lock()


class RunRequest(BaseModel):
    before: bool = False      # يقيس الوضع القديم (بدون القص وبحرارة 0.2)
    with_cache: bool = False  # يقيس النظام مع ذاكرة الشرح كما يراه المحلل
    runs: int = 2


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _running() -> bool:
    proc = _state["proc"]
    return proc is not None and proc.poll() is None


def _pump(proc: subprocess.Popen) -> None:
    """يقرأ مخرجات أداة التقييم سطراً سطراً عشان تظهر في المتصفح."""
    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.rstrip()
        if line:
            _state["log"].append(line)
    proc.wait()
    _state["returncode"] = proc.returncode
    # 0 = كل الحالات نجحت، 2 = انتهى التقييم وفيه حالات ما نجحت، غيرها = خطأ
    if proc.returncode not in (0, 2):
        last = next((l for l in reversed(_state["log"]) if l.strip()), "")
        _state["error"] = last or f"توقفت أداة التقييم (رمز {proc.returncode})"


def _summary_row(d: dict) -> dict:
    return {k: d.get(k) for k in ("run_id", "run_at", "mode", "model", "provider", "runs", "cache", "summary", "total", "avg_seconds")}


def _history(full: bool = False) -> list[dict]:
    items = []
    if HISTORY.is_dir():
        for f in sorted(HISTORY.glob("*.json")):
            d = _read_json(f)
            if not d or "summary" not in d:
                continue
            d.setdefault("run_id", f.stem)
            d.setdefault("run_at", None)
            items.append(d if full else _summary_row(d))
    # نتيجة من نسخة قديمة من الأداة (قبل سجل التشغيلات): نعرضها كأول تشغيل
    legacy = _read_json(RESULTS)
    if legacy and "summary" in legacy and not legacy.get("run_id"):
        from datetime import datetime

        legacy["run_id"] = "legacy"
        legacy["run_at"] = datetime.fromtimestamp(RESULTS.stat().st_mtime).isoformat(timespec="seconds")
        items.insert(0, legacy if full else _summary_row(legacy))
    return items


@router.get("/status")
def eval_status() -> dict:
    """هل التقييم شغّال الآن؟ وكم حالة خلصت؟ وآخر سطور من مخرجاته."""
    prog = _read_json(PROGRESS) if _running() else None
    return {
        "running": _running(),
        "progress": prog,
        "log": list(_state["log"])[-15:],
        "error": _state["error"],
        "llm": llm_client.status(),
        "labels": LABELS,
    }


@router.get("/results")
def eval_results(run_id: str | None = None) -> dict:
    """نتيجة تشغيل واحد كاملة (الافتراضي: آخر تشغيل)."""
    if run_id:
        data = next((d for d in _history(full=True) if d["run_id"] == run_id), None)
        if data is None:
            raise HTTPException(404, "تشغيل غير موجود")
    else:
        runs = _history(full=True)
        data = runs[-1] if runs else _read_json(RESULTS)
    return {"data": data, "labels": LABELS}


@router.get("/history")
def eval_history() -> list[dict]:
    """ملخص كل التشغيلات بالترتيب، للمقارنة بين قبل وبعد."""
    return _history()


@router.post("/run")
def eval_run(req: RunRequest) -> dict:
    """يشغّل أداة التقييم في الخلفية (5-15 دقيقة). يحتاج Ollama شغّال والنموذج محمّل."""
    with _lock:
        if _running():
            return {"started": False, "running": True, "message": "التقييم شغّال أصلاً"}
        if not SCRIPT.exists():
            raise HTTPException(500, "أداة التقييم tools/eval_ai.py غير موجودة")
        cmd = [sys.executable, "-u", str(SCRIPT), "--runs", str(max(1, min(req.runs, 5)))]
        if req.before:
            cmd.append("--before")
        if req.with_cache:
            cmd.append("--with-cache")
        _state["log"].clear()
        _state["error"] = None
        _state["returncode"] = None
        try:
            PROGRESS.unlink(missing_ok=True)
        except OSError:
            pass
        proc = subprocess.Popen(
            cmd,
            cwd=str(config.ROOT / "backend"),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        _state["proc"] = proc
        threading.Thread(target=_pump, args=(proc,), daemon=True).start()
    return {"started": True, "running": True}


@router.post("/stop")
def eval_stop() -> dict:
    with _lock:
        if _running():
            _state["proc"].terminate()
            _state["error"] = "أُوقف التقييم يدوياً"
    return {"running": False}
