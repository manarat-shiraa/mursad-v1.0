"""اختبارات النسخة 1.0: قص الشرح، حارس حقائق الحادثة، معاينة الإصلاح (What-If)، حالة النموذج، الواجهة بمنفذ واحد."""
import time

import pytest
from fastapi.testclient import TestClient

from app import config, llm_client
from app.main import alerts, app, mursad, shadow

client = TestClient(app)


def setup_function():
    client.post("/api/shadow/reset")


# ---------- قص الشرح إلى 4 جمل (الورشة 04) ----------
def test_trim_removes_bullets_and_headings_and_caps_sentences():
    raw = "## الملخص:\n- الجملة الأولى.\n- الجملة الثانية.\n2) الجملة الثالثة.\n**الجملة الرابعة.**\n- الخامسة.\n- السادسة."
    out = llm_client._trim(raw)
    assert out == "الجملة الأولى. الجملة الثانية. الجملة الثالثة. الجملة الرابعة."
    assert "#" not in out and "-" not in out and "*" not in out


def test_trim_keeps_ips_and_technique_ids_intact():
    out = llm_client._trim("اتصل الجهاز بالعنوان 10.0.2.40 باستخدام T1566.001. هذه جملة ثانية.")
    assert "10.0.2.40" in out and "T1566.001" in out
    assert out.endswith("هذه جملة ثانية.")
    assert llm_client._trim("أ. ب. ج. د. هـ. و.") == "أ. ب. ج. د."


def test_trim_adds_final_period():
    assert llm_client._trim("جملة بدون نقطة") == "جملة بدون نقطة."


# ---------- حارس حقائق الحادثة ----------
def _crit():
    return next(i for i in mursad.incidents(alerts) if i["severity"] == "critical")


def test_incident_facts_have_no_outside_hosts():
    inc = _crit()
    allowed = mursad.incident_allowed_hosts(inc)
    facts_text = str(mursad.incident_facts(inc))
    assert mursad.mentions_outside(facts_text, allowed) == []


@pytest.fixture
def fake_llm(monkeypatch):
    def use(text):
        monkeypatch.setattr(config, "LLM_PROVIDER", "ollama")
        monkeypatch.setattr(llm_client, "generate", lambda prompt, fallback, max_tokens=400: (text, "ollama"))
    return use


def test_incident_summary_guard_rejects_outside_host(fake_llm):
    inc = _crit()
    outside = next(a for a in shadow.assets.values() if a["id"] not in mursad.incident_allowed_hosts(inc))
    fake_llm(f"تحرك المهاجم إلى {outside['label']} ثم توقف.")
    text, source = mursad._incident_summary(inc, True)
    assert source == "template"
    assert outside["label"] not in text


def test_incident_summary_guard_accepts_inside_hosts(fake_llm):
    inc = _crit()
    inside = shadow.assets[inc["hosts"][0]]["label"]
    fake_llm(f"بدأت الحادثة على {inside}.")
    text, source = mursad._incident_summary(inc, True)
    assert source == "ollama" and inside in text


# ---------- الرجوع للقالب بسرعة ----------
def test_fallback_is_fast_when_ollama_down(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(config, "OLLAMA_URL", "http://127.0.0.1:9")
    t0 = time.perf_counter()
    text, source = llm_client.generate("اشرح", "قالب جاهز")
    assert source == "template" and text == "قالب جاهز"
    assert time.perf_counter() - t0 < 1.0


# ---------- معاينة الإصلاح (What-If) ----------
def test_whatif_compare_previews_without_changing_network():
    before = client.get("/api/shadow/analysis").json()
    edge = before["recommendations"][0]["edge_id"]
    res = client.post("/api/shadow/whatif/compare", json={"fixed_edges": [edge]}).json()
    assert res["risk_before"] == before["risk_current"]
    assert res["risk_after"] < res["risk_before"]
    assert res["paths_after"] < res["paths_before"]
    assert res["fixes"][0]
    # المعاينة ما تغيّر الشبكة
    assert client.get("/api/shadow/analysis").json()["fixed_edges"] == []


def test_whatif_min_cut_blocks_everything():
    a = client.get("/api/shadow/analysis").json()
    res = client.post("/api/shadow/whatif/compare", json={"fixed_edges": a["min_cut_edges"]}).json()
    assert res["paths_after"] == 0 and res["risk_after"] == 0
    assert set(res["crown_jewels_safe"]) == set(shadow.crown_jewels)


def test_whatif_compare_matches_real_fix():
    edge = client.get("/api/shadow/analysis").json()["recommendations"][0]["edge_id"]
    preview = client.post("/api/shadow/whatif/compare", json={"fixed_edges": [edge]}).json()
    applied = client.post("/api/shadow/fix", json={"edge_id": edge}).json()
    assert preview["risk_after"] == applied["risk_current"]
    assert preview["paths_after"] == applied["paths_total"]


def test_whatif_compare_unknown_edge():
    assert client.post("/api/shadow/whatif/compare", json={"fixed_edges": ["NOPE"]}).status_code == 404


def test_path_steps_carry_probabilities():
    p = client.get("/api/shadow/analysis").json()["paths"][0]
    prod = 1.0
    for s in p["steps"]:
        assert s["p"] == round(1 - s["difficulty"], 2)
        prod *= 1 - s["difficulty"]
    assert abs(prod - p["probability"]) < 1e-3


# ---------- حالة النموذج والواجهة ----------
def test_health_reports_llm_status():
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and "llm" in h and "ready" in h["llm"]


def test_report_has_five_questions():
    inc = _crit()
    rep = client.get(f"/api/incidents/{inc['id']}/report").json()
    assert set(rep["five_w"]) >= {"who", "when", "how", "why", "what"}


@pytest.mark.skipif(not (config.FRONTEND_DIST / "index.html").exists(), reason="الواجهة غير مبنية")
def test_frontend_served_on_same_port():
    r = client.get("/")
    assert r.status_code == 200 and "<div id=\"root\">" in r.text
    assert client.get("/api/health").json()["status"] == "ok"  # الـ API ما تغطّى


# ---------- التحقق عند استقبال التنبيهات (من وثيقة W04) ----------
@pytest.fixture
def restore_alerts():
    saved = list(alerts)
    yield
    alerts[:] = saved


def _ingest(body):
    return client.post("/api/alerts/ingest", json=body)


@pytest.mark.parametrize("body, word", [
    ({"host": "PC-SALES-03", "rule_name": "Port Scan Detected", "timestamp": "yesterday"}, "الوقت"),
    ({"host": "NO-SUCH-HOST", "rule_name": "Port Scan Detected", "timestamp": "2026-11-16T09:00:00Z"}, "غير موجود في الشبكة"),
    ({"host": "PC-SALES-03", "timestamp": "2026-11-16T09:00:00Z"}, "rule_name"),
    ({"id": "A-001", "host": "PC-SALES-03", "rule_name": "Port Scan Detected"}, "مستخدم من قبل"),
    ({"host": "PC-SALES-03", "rule_name": "Port Scan Detected", "raw_log": "x" * 3000}, "raw_log"),
])
def test_ingest_rejects_bad_alerts_with_422(restore_alerts, body, word):
    n = len(alerts)
    r = _ingest(body)
    assert r.status_code == 422
    assert any(word in e for e in r.json()["detail"]["errors"])
    assert len(alerts) == n  # المرفوض ما يدخل النظام
    assert client.get("/api/alerts").status_code == 200  # والنظام يكمل شغله


def test_ingest_accepts_splunk_epoch_time_and_unknown_rule_with_warning(restore_alerts):
    r = client.post("/api/alerts/ingest", json={"search_name": "Brand New Rule", "result": {"host": "PC-SALES-03", "_time": "1763200920", "user": "x", "src_ip": "10.0.1.23", "_raw": "t"}})
    assert r.status_code == 200
    body = r.json()
    assert body["timestamp"].startswith("2025-11-15T")
    assert body["severity"] in ("medium", "high") and any("غير معروفة" in w for w in body["ingest_warnings"])


def test_ingested_alert_is_escalated_by_attack_path(restore_alerts):
    r = _ingest({"host": "FILE-SRV", "rule_name": "LSASS Memory Access", "timestamp": "2026-11-16T09:00:00Z",
                 "user": "omar", "src_ip": "10.0.2.10", "raw_log": "procdump.exe -ma lsass.exe"})
    body = r.json()
    assert r.status_code == 200 and body["base_severity"] == "high" and body["severity"] == "critical"
    assert body["on_attack_path"] and not body["likely_false_positive"]


def test_authorized_activity_is_not_merged_with_attack_as_duplicate(restore_alerts):
    """نفس القاعدة على نفس الجهاز خلال 10 دقائق: المصرّح (استثناء) يبقى منفصلاً ولا يأخذ خطورة الهجوم."""
    base = {"host": "FILE-SRV", "rule_name": "LSASS Memory Access", "src_ip": "10.0.2.10"}
    _ingest({**base, "id": "T-ATK", "timestamp": "2026-11-16T09:00:00Z", "user": "omar", "raw_log": "procdump64.exe lsass"})
    ok = _ingest({**base, "id": "T-AV", "timestamp": "2026-11-16T09:05:00Z", "user": "SYSTEM", "raw_log": "CSFalconService.exe lsass"}).json()
    assert ok["exception_id"] == "EX-05" and ok["likely_false_positive"]
    assert ok["duplicate_of"] is None and ok["severity"] == "high" and not ok.get("incident_id")


# ---------- حارس الحقائق على شرح التنبيهات (الخطورة والتجاهل والأجهزة) ----------
def _alert_by_sev(sev):
    a = next(r for r in mursad.analyze_all(alerts) if r["severity"] == sev and not r["duplicate_of"])
    return next(x for x in alerts if x["id"] == a["alert_id"])


def test_guard_rejects_wrong_severity_in_alert(fake_llm):
    fake_llm("هذا التنبيه خطورته منخفضة ولا يحتاج متابعة سريعة.")
    res = mursad.analyze_alert(_alert_by_sev("critical"), use_llm=True)
    assert res["explanation_source"] == "template"
    assert any("خطورة" in g for g in res["explanation_guard"])


def test_guard_rejects_ignore_advice(fake_llm):
    fake_llm("يمكن تجاهل هذا النشاط.")
    res = mursad.analyze_alert(_alert_by_sev("high"), use_llm=True)
    assert res["explanation_source"] == "template" and res["explanation_guard"]


def test_guard_rejects_outside_host_in_alert(fake_llm):
    alert = _alert_by_sev("critical")
    res0 = mursad.analyze_alert(alert)
    outside = next(a for h, a in shadow.assets.items() if h not in mursad.alert_allowed_hosts(res0))
    fake_llm(f"انتقل النشاط إلى {outside['label']}.")
    res = mursad.analyze_alert(alert, use_llm=True)
    assert res["explanation_source"] == "template"
    assert outside["label"] not in res["explanation_ar"]


def test_guard_accepts_clean_alert_text(fake_llm):
    alert = _alert_by_sev("critical")
    base = mursad.analyze_alert(alert)  # الخطورة المعطاة للنموذج
    host = shadow.assets[base["host"]]["label"]
    sev = {"low": "منخفضة", "medium": "متوسطة", "high": "عالية", "critical": "حرجة"}[base["severity"]]
    fake_llm(f"نشاط مشبوه على {host} بخطورة {sev} ويحتاج فحصاً فورياً.")
    res = mursad.analyze_alert(alert, use_llm=True)
    assert res["explanation_source"] == "ollama" and res["explanation_guard"] == []


def test_guard_rejects_wrong_severity_in_incident(fake_llm):
    inc = _crit()
    fake_llm("حادثة خطورتها متوسطة على الشبكة.")
    text, source, guard = mursad.incident_summary_checked(inc, True)
    assert source == "template" and guard
