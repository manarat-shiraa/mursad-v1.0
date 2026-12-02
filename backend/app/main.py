"""واجهة برمجة مرصاد + الظل الرقمي (FastAPI).

التشغيل من مجلد backend:
    uvicorn app.main:app --reload --port 8000
والتوثيق التفاعلي على: http://localhost:8000/docs
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config, evaluation, llm_client
from .mursad import Mursad
from .shadow import DigitalShadow
from .workflow import ANALYSTS, STATUS_AR, STATUSES, WorkflowStore

app = FastAPI(title="مرصاد + الظل الرقمي", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_lock = threading.Lock()
shadow = DigitalShadow.from_file(config.NETWORK_FILE)
mursad = Mursad(shadow)
alerts: list[dict] = json.loads(config.ALERTS_FILE.read_text(encoding="utf-8"))
workflow = WorkflowStore(config.STATE_FILE)
# الإصلاحات المحفوظة من تشغيل سابق ترجع للظل الرقمي
shadow.fixed_edges.update(f["edge_id"] for f in workflow.fix_log if f["edge_id"] in shadow.edge_index)


class FixRequest(BaseModel):
    edge_id: str


class WhatIfRequest(BaseModel):
    fixed_edges: list[str]


class WorkflowRequest(BaseModel):
    action: str  # assign | status | note | report_sent
    owner: str | None = None
    status: str | None = None
    note: str | None = None


# ---------- عام ----------
@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "version": app.version,
        "llm_provider": config.LLM_PROVIDER,
        "llm": llm_client.status(),
        "llm_last_call": llm_client.last_call,
        "alerts": len(alerts),
        "assets": len(shadow.assets),
    }


# ---------- الظل الرقمي ----------
@app.get("/api/network")
def network() -> dict:
    """الشبكة كاملة للرسم: الأجهزة والحواف ونقاط الدخول والأصول الحرجة."""
    return {
        "assets": list(shadow.assets.values()),
        "edges": [dict(e, fixed=e["id"] in shadow.fixed_edges) for e in shadow.edge_index.values()],
        "entry_points": shadow.network["entry_points"],
        "crown_jewels": shadow.crown_jewels,
    }


@app.get("/api/shadow/analysis")
def shadow_analysis() -> dict:
    return shadow.analysis()


@app.post("/api/shadow/whatif")
def shadow_whatif(req: WhatIfRequest) -> dict:
    """محاكاة إصلاحات بدون ما تنحفظ."""
    unknown = [e for e in req.fixed_edges if e not in shadow.edge_index]
    if unknown:
        raise HTTPException(404, f"حواف غير معروفة: {unknown}")
    return shadow.analysis(set(req.fixed_edges))


@app.post("/api/shadow/fix")
def shadow_fix(req: FixRequest) -> dict:
    """تطبيق إصلاح على الظل الرقمي (يأثر على تحليل التنبيهات بعدها)."""
    if req.edge_id not in shadow.edge_index:
        raise HTTPException(404, "حافة غير معروفة")
    with _lock:
        if req.edge_id in shadow.fixed_edges:
            return shadow.analysis()
        before = shadow.analysis()
        shadow.fixed_edges.add(req.edge_id)
        after = shadow.analysis()
    workflow.log_fix(
        req.edge_id,
        shadow.edge_index[req.edge_id].get("fix", ""),
        before["risk_current"],
        after["risk_current"],
        before["paths_total"],
        after["paths_total"],
    )
    return after


@app.get("/api/shadow/fixes")
def shadow_fixes() -> list[dict]:
    """سجل الإصلاحات: من طبّق إيش ومتى، والخطر قبل وبعد."""
    return workflow.fix_log


@app.post("/api/shadow/reset")
def shadow_reset() -> dict:
    with _lock:
        shadow.fixed_edges.clear()
    workflow.clear_fixes()
    return shadow.analysis()


# ---------- مرصاد ----------
@app.get("/api/alerts")
def list_alerts() -> list[dict]:
    return mursad.analyze_all(alerts)


@app.get("/api/alerts/{alert_id}")
def get_alert(alert_id: str, llm: bool = True) -> dict:
    """تفاصيل تنبيه واحد مع الشرح (بالنموذج لو مفعّل)."""
    alert = next((a for a in alerts if a["id"] == alert_id), None)
    if alert is None:
        raise HTTPException(404, "تنبيه غير موجود")
    analyzed = {r["alert_id"]: r for r in mursad.analyze_all(alerts)}[alert_id]
    # الشرح يُكتب من الخطورة النهائية (بعد رفع الحادثة) عشان ما يناقض الشارة اللي يشوفها المحلل
    return mursad.explain(analyzed, llm and config.LLM_PROVIDER != "none")


@app.get("/api/incidents")
def list_incidents(llm: bool = False) -> list[dict]:
    return [dict(inc, workflow=workflow.get(inc["id"])) for inc in mursad.incidents(alerts, use_llm=llm)]


def _find_incident(incident_id: str) -> dict:
    inc = next((i for i in mursad.incidents(alerts, use_llm=False) if i["id"] == incident_id), None)
    if inc is None:
        raise HTTPException(404, "حادثة غير موجودة")
    return inc


# ---------- متابعة الاستجابة ----------
@app.get("/api/analysts")
def analysts() -> dict:
    return {"analysts": ANALYSTS, "statuses": [{"id": s, "label": STATUS_AR[s]} for s in STATUSES]}


@app.get("/api/incidents/{incident_id}/workflow")
def get_workflow(incident_id: str) -> dict:
    _find_incident(incident_id)
    return workflow.get(incident_id)


@app.post("/api/incidents/{incident_id}/workflow")
def update_workflow(incident_id: str, req: WorkflowRequest) -> dict:
    """إسناد الحادثة، أو تغيير حالتها، أو إضافة ملاحظة، أو تسجيل رفع التقرير للإدارة."""
    _find_incident(incident_id)
    try:
        if req.action == "assign":
            return workflow.assign(incident_id, req.owner or "")
        if req.action == "status":
            return workflow.set_status(incident_id, req.status or "")
        if req.action == "note":
            return workflow.add_note(incident_id, req.note or "")
        if req.action == "report_sent":
            return workflow.mark_report_sent(incident_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    raise HTTPException(422, "إجراء غير معروف")


# ---------- تقرير الإدارة ----------
@app.get("/api/incidents/{incident_id}/report")
def incident_report(incident_id: str, llm: bool = False) -> dict:
    """تقرير حادثة بالعربي موجّه للإدارة: ملخص تنفيذي، أثر، خط زمني، توصيات، وأثر الإصلاحات على الخطر."""
    inc = _find_incident(incident_id)
    summary, source, guard = mursad.incident_summary_checked(inc, llm and config.LLM_PROVIDER != "none")
    by_id = {r["alert_id"]: r for r in mursad.analyze_all(alerts)}
    members = [by_id[t["alert_id"]] for t in inc["timeline"] if t["alert_id"] in by_id]
    actions: list[str] = []
    for r in members:
        for rec in r.get("recommendations_ar", []):
            if rec not in actions:
                actions.append(rec)
    crown = [h for h in inc["hosts"] if shadow.assets.get(h, {}).get("crown_jewel")]
    label = lambda h: shadow.assets.get(h, {}).get("label", h)  # noqa: E731
    analysis = shadow.analysis()
    return {
        "incident_id": inc["id"],
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "severity": inc["severity"],
        "severity_ar": {"low": "منخفضة", "medium": "متوسطة", "high": "عالية", "critical": "حرجة"}[inc["severity"]],
        "executive_summary": summary,
        "summary_source": source,
        "summary_guard": guard,
        "impact": {
            "alert_count": inc["alert_count"],
            "hosts": [label(h) for h in inc["hosts"]],
            "crown_jewels_reached": [label(h) for h in crown],
            "users": inc["users"],
            "duration_minutes": inc["five_w"]["when"]["duration_minutes"] if inc.get("five_w") else None,
        },
        "five_w": inc.get("five_w"),
        "timeline": inc["timeline"],
        "mitre": [
            {"id": t, "name_ar": mursad.mitre.get(t, {}).get("ar", ""), "name_en": mursad.mitre.get(t, {}).get("en", "")}
            for t in inc["mitre"]
        ],
        "actions": actions[:6],
        "preventive": [
            {"fix": r["fix"], "risk_reduction_pct": r["risk_reduction_pct"], "paths_blocked": r["paths_blocked"]}
            for r in analysis["recommendations"][:3]
        ],
        "risk": {
            "baseline": analysis["risk_baseline"],
            "current": analysis["risk_current"],
            "reduction_pct": analysis["risk_reduction_pct"],
            "paths_total": analysis["paths_total"],
        },
        "fixes_applied": workflow.fix_log,
        "workflow": workflow.get(inc["id"]),
    }


@app.get("/api/incidents/{incident_id}/summary")
def incident_summary(incident_id: str, llm: bool = True) -> dict:
    """ملخص حادثة واحدة: بالنموذج (llm=true) أو بقالب القواعد (llm=false)."""
    inc = _find_incident(incident_id)
    text, source, guard = mursad.incident_summary_checked(inc, llm and config.LLM_PROVIDER != "none")
    return {"incident_id": incident_id, "summary_ar": text, "summary_source": source, "summary_guard": guard}


@app.post("/api/shadow/whatif/compare")
def shadow_whatif_compare(req: WhatIfRequest) -> dict:
    """معاينة إصلاح قبل تطبيقه: الوضع الحالي مقابل الوضع بعد الإصلاحات المقترحة (بدون حفظ)."""
    unknown = [e for e in req.fixed_edges if e not in shadow.edge_index]
    if unknown:
        raise HTTPException(404, f"حواف غير معروفة: {unknown}")
    now = shadow.analysis()
    after = shadow.analysis(set(shadow.fixed_edges) | set(req.fixed_edges))
    blocked = sorted(set(now["edges_on_paths"]) - set(after["edges_on_paths"]))
    return {
        "proposed": req.fixed_edges,
        "fixes": [shadow.edge_index[e].get("fix", "") for e in req.fixed_edges],
        "risk_before": now["risk_current"],
        "risk_after": after["risk_current"],
        "risk_drop_pct": round(100 * (now["risk_current"] - after["risk_current"]) / now["risk_current"], 1)
        if now["risk_current"] else 0.0,
        "paths_before": now["paths_total"],
        "paths_after": after["paths_total"],
        "crown_jewels_safe": [c for c in shadow.crown_jewels if not any(p["target"] == c for p in after["paths"])],
        "edges_no_longer_used": blocked,
        "analysis": after,
    }


MAX_LEN = {"id": 40, "host": 60, "user": 60, "rule_name": 120, "raw_log": 2000}


def _normalize_time(value) -> str | None:
    """يقبل ISO 8601 (مثل 2026-11-15T10:02:00Z) أو وقت Splunk بالثواني (1763200920). يرجّع ISO أو None لو غير صالح."""
    if value in (None, ""):
        return datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        if isinstance(value, (int, float)) or str(value).replace(".", "", 1).isdigit():
            return datetime.fromtimestamp(float(value), timezone.utc).isoformat(timespec="seconds")
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (ValueError, OverflowError, OSError):
        return None


def _check_alert(alert: dict) -> tuple[list[str], list[str]]:
    """قواعد التحقق من وثيقة الفكرة (W04): أخطاء ترفض التنبيه، وتنبيهات تقبله مع ملاحظة."""
    errors, warnings = [], []
    for f in ("host", "rule_name"):
        if not str(alert.get(f) or "").strip():
            errors.append(f"الحقل {f} مطلوب")
    if alert.get("timestamp") is None:
        errors.append("الوقت غير صالح، المطلوب ISO 8601 مثل 2026-11-15T10:02:00Z")
    host = alert.get("host")
    if host and host not in shadow.assets:
        errors.append(f"الجهاز {host} غير موجود في الشبكة (الأجهزة المعروفة: {'، '.join(sorted(shadow.assets))})")
    if any(a["id"] == alert["id"] for a in alerts):
        errors.append(f"رقم التنبيه {alert['id']} مستخدم من قبل")
    for f, n in MAX_LEN.items():
        if len(str(alert.get(f) or "")) > n:
            errors.append(f"الحقل {f} أطول من {n} حرفاً")
    if alert.get("rule_name") and alert["rule_name"] not in mursad.rules["rules"]:
        warnings.append(f"القاعدة «{alert['rule_name']}» غير معروفة، فأخذت الخطورة الافتراضية ({mursad.rules['default']['base_severity']}) وتحتاج مراجعة")
    for f in ("user", "src_ip", "raw_log"):
        if not alert.get(f):
            warnings.append(f"الحقل الاختياري {f} غير موجود")
    return errors, warnings


@app.post("/api/alerts/ingest")
def ingest(payload: dict) -> dict:
    """استقبال تنبيه من Splunk (Webhook Alert Action) أو بصيغتنا مباشرة.

    Splunk يرسل: {"search_name": "...", "result": {"host": "...", "_time": "...", ...}}
    الخطأ (حقل ناقص، وقت غير صالح، جهاز غير موجود في الشبكة) يُرفض برمز 422 ورسالة عربية، ولا يدخل النظام.
    """
    with _lock:
        if "result" in payload and isinstance(payload["result"], dict):
            res = payload["result"]
            alert = {
                "id": f"S-{len(alerts) + 1:03d}",
                "timestamp": _normalize_time(res.get("_time")),
                "source": "splunk",
                "source_type": res.get("source_type", "siem"),
                "host": res.get("host", ""),
                "src_ip": res.get("src_ip") or res.get("src", ""),
                "dest_ip": res.get("dest_ip") or res.get("dest", ""),
                "user": res.get("user", ""),
                "rule_name": payload.get("search_name") or res.get("rule_name", ""),
                "raw_log": res.get("_raw", ""),
            }
        else:
            alert = {
                "id": str(payload.get("id") or f"S-{len(alerts) + 1:03d}"),
                "timestamp": _normalize_time(payload.get("timestamp")),
                "source": payload.get("source", "api"),
                "source_type": payload.get("source_type", "siem"),
                **{k: payload.get(k, "") for k in ("host", "src_ip", "dest_ip", "user", "rule_name", "raw_log")},
            }
            if payload.get("event_count") is not None:
                alert["event_count"] = payload["event_count"]
        errors, warnings = _check_alert(alert)
        if errors:
            raise HTTPException(422, {"message": "رُفض التنبيه ولم يدخل النظام", "errors": errors})
        alerts.append(alert)
    # النتيجة بعد التحليل الكامل: تشمل رفع الأولوية حسب الحادثة التي انضم لها
    result = next(r for r in mursad.analyze_all(alerts) if r["alert_id"] == alert["id"])
    return {**result, "ingest_warnings": warnings}


# ---------- تقييم الذكاء الاصطناعي (الورشة 04) من المتصفح ----------
app.include_router(evaluation.router)


# ---------- الواجهة الجاهزة (تشغيل بمنفذ واحد) ----------
# لو مجلد frontend/dist موجود (مبني مسبقاً)، الباك إند يعرض الواجهة مباشرة على http://localhost:8000
# فما يحتاج المقيّم Node.js ولا نافذة ثانية. يُسجَّل آخر شيء عشان ما يغطي مسارات /api.
if config.FRONTEND_DIST.is_dir() and (config.FRONTEND_DIST / "index.html").exists():
    app.mount("/", StaticFiles(directory=config.FRONTEND_DIST, html=True), name="frontend")
