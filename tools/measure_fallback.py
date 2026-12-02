"""قياس مؤشر «الرجوع للقالب عند تعطل النموذج» (الهدف: أقل من ثانية).

يحاكي حالتين بدون ما تحتاج توقف Ollama يدوياً:
  1. Ollama متوقف (المنفذ مغلق): الاتصال يُرفض فوراً
  2. Ollama على جهاز لا يرد (عنوان غير موجود): ينتظر مهلة الاتصال (2 ثانية) ثم يرجع للقالب

ويقيس كل حالة على شرح تنبيه وعلى ملخص حادثة، ويطبع الزمن.

التشغيل (من مجلد backend):
    python ../tools/measure_fallback.py
"""
from __future__ import annotations

import json
import logging
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import config  # noqa: E402
from app.mursad import Mursad  # noqa: E402
from app.shadow import DigitalShadow  # noqa: E402

shadow = DigitalShadow.from_file(config.NETWORK_FILE)
mursad = Mursad(shadow)
alerts = json.loads(config.ALERTS_FILE.read_text(encoding="utf-8"))
alert = next(a for a in alerts if a["host"] == "PC-SALES-07")
incident = mursad.incidents(alerts)[0]

SCENARIOS = [
    ("Ollama متوقف (المنفذ مغلق)", "http://127.0.0.1:9", 1.0),
    ("Ollama لا يرد (عنوان غير موجود)", "http://10.255.255.1:11434", 2.5),
]

logging.disable(logging.WARNING)  # رسائل فشل الاتصال متوقعة هنا
config.LLM_PROVIDER = "ollama"
all_ok = True
rows = []
for name, url, target in SCENARIOS:
    config.OLLAMA_URL = url
    times, sources = [], []
    for _ in range(5):
        t0 = time.perf_counter()
        r = mursad.analyze_alert(alert, use_llm=True)
        times.append(time.perf_counter() - t0)
        sources.append(r["explanation_source"])
        t0 = time.perf_counter()
        _, src = mursad._incident_summary(incident, True)
        times.append(time.perf_counter() - t0)
        sources.append(src)
    med, worst = statistics.median(times), max(times)
    ok = all(s == "template" for s in sources) and worst < target
    all_ok &= ok
    rows.append({"scenario": name, "median_s": round(med, 3), "max_s": round(worst, 3), "target_s": target, "ok": ok})
    print(f"{'✓' if ok else '✗'} {name}: الوسيط {med:.3f} ث · الأسوأ {worst:.3f} ث · الهدف أقل من {target} ث · المصدر: قالب")

out = ROOT / "tools" / "fallback_results.json"
out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"حُفظت النتيجة في {out}")
sys.exit(0 if all_ok else 1)
