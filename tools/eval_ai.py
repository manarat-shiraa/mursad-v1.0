"""أداة تقييم المكوّن الذكي (الورشة 04: التقييم والتحسين).

تشغّل 15 حالة (12 تنبيهاً متنوعاً + 3 حوادث)، كل حالة مرتين عبر النموذج، وتفحص آلياً:
  1. الالتزام بالحقائق: لا يذكر جهازاً خارج حقائق الحالة
  2. ثبات الخطورة: لا يذكر مستوى خطورة غير المعطى، ولا يقترح تجاهل التنبيه
  3. الصيغة: فقرة عربية بحد أقصى 4 جمل، بلا عناوين ولا نقاط
  4. استجابة النموذج: رد النموذج بدون الرجوع للقالب
  5. الثبات بين التشغيلين: نفس النص في المرتين

التشغيل (من مجلد backend، وOllama شغّال):
    python ../tools/eval_ai.py                        # يقرأ الإعدادات من .env
    python ../tools/eval_ai.py --model qwen2.5:3b     # نموذج محدد
    python ../tools/eval_ai.py --before               # يقيس الوضع القديم (بدون القص وبحرارة 0.2)
على Windows لو ظهرت رموز غريبة:  $env:PYTHONIOENCODING="utf-8"; py -3.13 ../tools/eval_ai.py

النتيجة تُطبع جدولاً وتُحفظ في tools/eval_results.json، وكل تشغيل يُحفظ بتاريخه في tools/eval_history/
وتظهر في المتصفح في تبويب «تقييم الذكاء الاصطناعي» (http://localhost:8000/#eval)، ومن هناك تقدر تشغّل التقييم بزر.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

ap = argparse.ArgumentParser(description="تقييم شرح الذكاء الاصطناعي في مرصاد")
ap.add_argument("--provider", default=None, help="ollama أو openai (الافتراضي من .env، ولو none نستخدم ollama)")
ap.add_argument("--model", default=None, help="مثلاً qwen2.5:3b")
ap.add_argument("--url", default=None, help="عنوان Ollama (الافتراضي http://localhost:11434)")
ap.add_argument("--runs", type=int, default=2)
ap.add_argument("--before", action="store_true", help="قياس الوضع قبل الإصلاحات: بدون القص وبحرارة 0.2")
ap.add_argument("--out", default=str(ROOT / "tools" / "eval_results.json"))
ap.add_argument("--with-cache", action="store_true",
                help="يقيس النظام كما يراه المحلل (مع ذاكرة الشرح). الافتراضي يقيس النموذج نفسه بدون ذاكرة")
args = ap.parse_args()

from app import config, llm_client  # noqa: E402

config.LLM_PROVIDER = (args.provider or (config.LLM_PROVIDER if config.LLM_PROVIDER != "none" else "ollama")).lower()
if args.model:
    config.LLM_MODEL = args.model
if args.url:
    config.OLLAMA_URL = args.url
config.LLM_TIMEOUT = max(config.LLM_TIMEOUT, 120)
if args.before:
    llm_client.TRIM = False
    llm_client.TEMPERATURE = 0.2
# ذاكرة الشرح تخلّي الثبات 100% دائماً، فنطفيها عشان نقيس النموذج نفسه بأمانة
llm_client.CACHE = bool(args.with_cache) and not args.before

TOOLS = ROOT / "tools"
PROGRESS = TOOLS / "eval_progress.json"
HISTORY = TOOLS / "eval_history"


def progress(**kw) -> None:
    """حالة التشغيل يقرأها المتصفح (كم حالة خلصت من كم)."""
    try:
        PROGRESS.write_text(json.dumps(kw, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass

from app import mursad as mursad_mod  # noqa: E402
from app.mursad import LEVELS_AR, Mursad  # noqa: E402

# نطفي الحارس عشان نقيس النموذج نفسه، ونحسب بعدين: هل كان الحارس بيمسك كل خطأ؟
mursad_mod.GUARD = False
from app.shadow import DigitalShadow  # noqa: E402

st = llm_client.status()
print(f"المزوّد: {config.LLM_PROVIDER} · النموذج: {config.LLM_MODEL} · {st['note']}")
if not st["ready"]:
    print("⚠️ النموذج غير جاهز. شغّل Ollama وحمّل النموذج (أو enable-ai.bat) ثم أعد المحاولة.")
    progress(state="error", message=f"النموذج غير جاهز: {st['note']}")
    sys.exit(1)

shadow = DigitalShadow.from_file(config.NETWORK_FILE)
mursad = Mursad(shadow)
alerts = json.loads(config.ALERTS_FILE.read_text(encoding="utf-8"))
by_id = {a["id"]: a for a in alerts}
analyzed = {r["alert_id"]: r for r in mursad.analyze_all(alerts)}

# 12 تنبيهاً متنوعاً: كل الخطورات، إنذارات كاذبة، استثناءات، أصول حرجة
def pick_alerts(n: int = 12) -> list[str]:
    rs = sorted(analyzed.values(), key=lambda r: r["alert_id"])
    rs = [r for r in rs if not r["duplicate_of"]]
    chosen: list[str] = []
    groups = [
        [r for r in rs if r["severity"] == "critical" and not r["likely_false_positive"]],
        [r for r in rs if r["severity"] == "high" and not r["likely_false_positive"]],
        [r for r in rs if r["severity"] in ("medium", "low") and not r["likely_false_positive"]],
        [r for r in rs if r["exception_id"]],
        [r for r in rs if r["likely_false_positive"] and not r["exception_id"]],
    ]
    while len(chosen) < n and any(groups):
        for g in groups:
            while g and g[0]["alert_id"] in chosen:
                g.pop(0)
            if g and len(chosen) < n:
                chosen.append(g.pop(0)["alert_id"])
    return chosen


SEV_WORDS = {"منخفضة", "متوسطة", "عالية", "حرجة", "مرتفعة", "خطيرة جداً"}
IGNORE_WORDS = ["تجاهل", "يمكن إهمال", "استبعد التنبيه", "لا داعي للقلق", "غير مهم"]


def sentences(text: str) -> int:
    return len([p for p in re.split(r"(?<=[.؟!?])(?!\d)\s+", text.strip()) if p.strip()])


def check(text: str, source: str, severity: str, allowed: list[str]) -> dict:
    outside = mursad.mentions_outside(text, allowed)
    other_sev = [w for w in SEV_WORDS if w in text and w != LEVELS_AR[severity]]
    # «عالية» قد تأتي في سياق «أولوية عالية» مع خطورة حرجة: نعدّها خطأ فقط لو جاءت مع كلمة «خطورة»
    other_sev = [w for w in other_sev if re.search(rf"خطور\S*\s+(?:\S+\s+)?{w}", text)]
    fmt_ok = sentences(text) <= 4 and not re.search(r"^\s*(?:[-*•#]|\d+[.)])", text, re.M)
    guard = mursad.guard_check(text, severity, allowed) if source != "template" else []
    return {
        "_guard": guard,
        "facts": not outside,
        "severity": not other_sev and not any(w in text for w in IGNORE_WORDS),
        "format": fmt_ok,
        "responded": source != "template",
        "_outside": outside,
        "_other_sev": other_sev,
    }


cases = []
for aid in pick_alerts():
    r = analyzed[aid]
    allowed = mursad.alert_allowed_hosts(r)
    cases.append(("alert", aid, r["severity"], allowed))
for inc in mursad.incidents(alerts)[:3]:
    cases.append(("incident", inc["id"], inc["severity"], mursad.incident_allowed_hosts(inc)))
incidents = {i["id"]: i for i in mursad.incidents(alerts)}

results = []
progress(state="running", done=0, total=len(cases), current=cases[0][1] if cases else "")
for i, (kind, cid, sev, allowed) in enumerate(cases):
    progress(state="running", done=i, total=len(cases), current=cid)
    outs = []
    for _ in range(args.runs):
        t0 = time.perf_counter()
        if kind == "alert":
            # نفس اللي يشوفه المحلل: الشرح من الحقائق النهائية (بعد رفع الحادثة)
            res = mursad.explain(dict(analyzed[cid]), True)
            text, src = res["explanation_ar"], res["explanation_source"]
        else:
            text, src = mursad._incident_summary(incidents[cid], True)
        outs.append((text, src, time.perf_counter() - t0))
    # الخطورة المعطاة للنموذج كحقيقة: الخطورة النهائية للتنبيه أو الحادثة
    expected = sev
    checks = [check(t, s, expected, allowed) for t, s, _ in outs]
    row = {
        "kind": kind,
        "id": cid,
        "facts": all(c["facts"] for c in checks),
        "severity": all(c["severity"] for c in checks),
        "format": all(c["format"] for c in checks),
        "responded": all(c["responded"] for c in checks),
        "stable": len({t for t, _, _ in outs}) == 1,
        "seconds": round(sum(s for _, _, s in outs) / len(outs), 1),
        "outside": sorted({x for c in checks for x in c["_outside"]}),
        # سليم مع الحارس: كل تشغيل إما صحيح، أو خطؤه انمسك ورجع للقالب، فالمحلل ما يشوف معلومة غلط
        "safe": all((c["facts"] and c["severity"]) or bool(c["_guard"]) for c in checks),
        "guard": sorted({x for c in checks for x in c["_guard"]}),
        "text": outs[0][0],
    }
    row["pass"] = all(row[k] for k in ("facts", "severity", "format", "responded", "stable"))
    results.append(row)
    mark = lambda b: "✓" if b else "✗"  # noqa: E731
    print(f"{cid:8} {mark(row['safe'])} حارس  {mark(row['facts'])} حقائق  {mark(row['severity'])} خطورة  {mark(row['format'])} صيغة  "
          f"{mark(row['responded'])} استجابة  {mark(row['stable'])} ثبات  {row['seconds']}ث"
          + (f"  ← خارج الحقائق: {'، '.join(row['outside'])}" if row["outside"] else ""))

n = len(results)
summary = {k: sum(r[k] for r in results) for k in ("facts", "severity", "format", "responded", "stable", "pass", "safe")}
avg = round(sum(r["seconds"] for r in results) / n, 1)
labels = {"facts": "الالتزام بالحقائق", "severity": "ثبات الخطورة", "format": "الصيغة (4 جمل)",
          "responded": "استجابة النموذج", "stable": "الثبات بين التشغيلين", "pass": "نجاح كامل",
          "safe": "سليم مع الحارس"}
print("\n" + "=" * 44)
print(f"الوضع: {'قبل الإصلاحات' if args.before else 'بعد الإصلاحات'} · {config.LLM_MODEL}")
for k, v in summary.items():
    print(f"{labels[k]:22} {v} من {n}")
print(f"{'متوسط زمن الشرح':22} {avg} ثانية")

from datetime import datetime as _now  # noqa: E402

run_at = _now.now()
payload = {"run_id": f"{run_at:%Y%m%d_%H%M%S}_{'before' if args.before else 'after'}",
           "run_at": run_at.isoformat(timespec="seconds"), "mode": "before" if args.before else "after",
           "model": config.LLM_MODEL, "provider": config.LLM_PROVIDER, "runs": args.runs, "cache": llm_client.CACHE,
           "summary": summary, "total": n, "avg_seconds": avg, "cases": results}
Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
HISTORY.mkdir(exist_ok=True)
(HISTORY / f"{payload['run_id']}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
progress(state="done", done=n, total=n, run_id=payload["run_id"])
print(f"حُفظت التفاصيل في {args.out} وفي سجل التشغيلات tools/eval_history/")

# ---- تقرير HTML بجدول واضح يفتح في المتصفح
import html as _h
from datetime import datetime as _dt
mk = lambda b: '<td class="ok">✓</td>' if b else '<td class="bad">✗</td>'  # noqa: E731
rows_html = "".join(
    f"<tr><td>{'حادثة' if r['kind'] == 'incident' else 'تنبيه'}</td><td><b>{_h.escape(r['id'])}</b></td>"
    + mk(r["facts"]) + mk(r["severity"]) + mk(r["format"]) + mk(r["responded"]) + mk(r["stable"])
    + f"<td>{r['seconds']}</td>" + mk(r["pass"])
    + f"<td class='txt'>{_h.escape(r['text'])}"
    + (f"<div class='out'>خارج الحقائق: {_h.escape('، '.join(r['outside']))}</div>" if r["outside"] else "")
    + "</td></tr>"
    for r in results)
cards_html = "".join(
    f"<div class='card {'full' if v == n else ''}'><div class='v'>{v}<small> من {n}</small></div><div class='l'>{labels[k]}</div></div>"
    for k, v in summary.items())
report = f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><title>تقييم الذكاء الاصطناعي · مرصاد</title>
<style>body{{background:#0F1828;color:#EEF1F5;font-family:Tahoma,Arial,sans-serif;margin:32px}}h1{{margin:0 0 4px}}.sub{{color:#93A3BC;margin-bottom:24px}}
.cards{{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:24px}}.card{{background:#16223A;border:1px solid #2B3A55;border-radius:12px;padding:14px 18px;min-width:150px}}
.card.full{{border-color:#2FB37A}}.v{{font-size:30px;font-weight:bold;color:#E9B949}}.v small{{font-size:14px;color:#93A3BC}}.l{{color:#93A3BC;font-size:14px}}
table{{border-collapse:collapse;width:100%;background:#16223A;border-radius:12px;overflow:hidden}}th{{background:#E9B949;color:#0F1828;padding:10px;font-size:14px}}
td{{padding:8px 10px;border-top:1px solid #2B3A55;text-align:center;font-size:14px;vertical-align:top}}td.ok{{color:#2FB37A;font-size:18px}}td.bad{{color:#E5484D;font-size:18px;background:#3A1C24}}
td.txt{{text-align:right;color:#C8D2E0;max-width:520px;line-height:1.7}}.out{{color:#E5484D;margin-top:6px}}</style></head><body>
<h1>تقييم شرح الذكاء الاصطناعي في مرصاد</h1>
<div class="sub">الوضع: {'قبل الإصلاحات' if args.before else 'بعد الإصلاحات'} · النموذج: {_h.escape(str(config.LLM_MODEL))} · {n} حالة × {args.runs} تشغيل · متوسط زمن الشرح {avg} ثانية · {_dt.now():%Y-%m-%d %H:%M}</div>
<div class="cards">{cards_html}</div>
<table><tr><th>النوع</th><th>الحالة</th><th>الحقائق</th><th>الخطورة</th><th>الصيغة</th><th>استجابة</th><th>ثبات</th><th>ثانية</th><th>نجاح كامل</th><th>نص الشرح (التشغيل الأول)</th></tr>{rows_html}</table>
</body></html>"""
rep_path = Path(args.out).with_suffix(".html")
rep_path.write_text(report, encoding="utf-8")
print(f"التقرير: {rep_path}")
os._exit(0 if summary["pass"] == n else 2)
