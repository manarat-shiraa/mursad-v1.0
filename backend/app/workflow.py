"""متابعة الاستجابة: إسناد الحادثة لمحلل، وتتبع حالتها حتى الإغلاق، وسجل الإجراءات.

الحالة تنحفظ في ملف JSON محلي (data/incident_state.json) عشان ما تضيع لو أعدنا تشغيل الباك إند.
الملف مستثنى من Git لأنه بيانات تشغيل، مو جزء من المشروع.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

STATUSES = ["new", "investigating", "contained", "closed"]
STATUS_AR = {"new": "جديدة", "investigating": "قيد التحقيق", "contained": "محتواة", "closed": "مغلقة"}

# محللون تجريبيون (أسماء وهمية للعرض)
ANALYSTS = [
    {"id": "sara", "name": "سارة", "role": "محللة المستوى الأول"},
    {"id": "fahad", "name": "فهد", "role": "محلل المستوى الثاني"},
    {"id": "noura", "name": "نورة", "role": "قائدة الاستجابة للحوادث"},
]
ANALYST_NAME = {a["id"]: a["name"] for a in ANALYSTS}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class WorkflowStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.state: dict[str, dict] = {}
        self.fix_log: list[dict] = []
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                self.state = raw.get("incidents", {})
                self.fix_log = raw.get("fix_log", [])
            except (json.JSONDecodeError, OSError):
                self.state, self.fix_log = {}, []

    # ---------- حفظ ----------
    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps({"incidents": self.state, "fix_log": self.fix_log}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass  # الحفظ اختياري، النظام يكمل من الذاكرة

    # ---------- الحوادث ----------
    def get(self, incident_id: str) -> dict:
        wf = self.state.get(incident_id)
        if wf is None:
            wf = {"status": "new", "owner": None, "history": [], "report_sent_at": None}
        return {
            **wf,
            "status_ar": STATUS_AR[wf["status"]],
            "owner_name": ANALYST_NAME.get(wf["owner"]) if wf.get("owner") else None,
        }

    def _entry(self, incident_id: str) -> dict:
        return self.state.setdefault(
            incident_id, {"status": "new", "owner": None, "history": [], "report_sent_at": None}
        )

    def assign(self, incident_id: str, owner: str) -> dict:
        if owner not in ANALYST_NAME:
            raise ValueError("محلل غير معروف")
        with self._lock:
            wf = self._entry(incident_id)
            wf["owner"] = owner
            if wf["status"] == "new":
                wf["status"] = "investigating"
            wf["history"].append({"at": _now(), "text": f"أُسندت الحادثة إلى {ANALYST_NAME[owner]}"})
            self._save()
        return self.get(incident_id)

    def set_status(self, incident_id: str, status: str) -> dict:
        if status not in STATUSES:
            raise ValueError("حالة غير معروفة")
        with self._lock:
            wf = self._entry(incident_id)
            if wf["status"] != status:
                wf["status"] = status
                wf["history"].append({"at": _now(), "text": f"تغيّرت الحالة إلى «{STATUS_AR[status]}»"})
                self._save()
        return self.get(incident_id)

    def add_note(self, incident_id: str, note: str) -> dict:
        note = note.strip()
        if not note:
            raise ValueError("الملاحظة فاضية")
        with self._lock:
            wf = self._entry(incident_id)
            wf["history"].append({"at": _now(), "text": f"ملاحظة: {note[:300]}"})
            self._save()
        return self.get(incident_id)

    def mark_report_sent(self, incident_id: str) -> dict:
        with self._lock:
            wf = self._entry(incident_id)
            wf["report_sent_at"] = _now()
            wf["history"].append({"at": wf["report_sent_at"], "text": "رُفع تقرير الحادثة إلى الإدارة"})
            self._save()
        return self.get(incident_id)

    def reset(self) -> None:
        with self._lock:
            self.state, self.fix_log = {}, []
            self._save()

    # ---------- سجل الإصلاحات ----------
    def log_fix(self, edge_id: str, fix: str, risk_before: float, risk_after: float, paths_before: int, paths_after: int) -> None:
        with self._lock:
            self.fix_log.append(
                {
                    "at": _now(),
                    "edge_id": edge_id,
                    "fix": fix,
                    "risk_before": risk_before,
                    "risk_after": risk_after,
                    "paths_before": paths_before,
                    "paths_after": paths_after,
                }
            )
            self._save()

    def clear_fixes(self) -> None:
        with self._lock:
            self.fix_log = []
            self._save()
