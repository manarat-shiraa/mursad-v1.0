"""اختبارات تحسينات النسخة 0.2: تقرير الإدارة، متابعة الاستجابة، سجل الإصلاحات."""
from fastapi.testclient import TestClient

from app.main import app, workflow

client = TestClient(app)


def critical_incident():
    incs = client.get("/api/incidents").json()
    return next(i for i in incs if i["severity"] == "critical")


def setup_function():
    client.post("/api/shadow/reset")
    workflow.reset()


def test_incidents_carry_workflow():
    inc = critical_incident()
    assert inc["workflow"]["status"] == "new"
    assert inc["workflow"]["status_ar"] == "جديدة"


def test_assign_moves_to_investigating_and_logs():
    inc = critical_incident()
    wf = client.post(f"/api/incidents/{inc['id']}/workflow", json={"action": "assign", "owner": "fahad"}).json()
    assert wf["owner_name"] == "فهد"
    assert wf["status"] == "investigating"
    assert "فهد" in wf["history"][-1]["text"]


def test_status_and_note_and_close():
    inc = critical_incident()
    url = f"/api/incidents/{inc['id']}/workflow"
    client.post(url, json={"action": "status", "status": "contained"})
    client.post(url, json={"action": "note", "note": "عُزل جهاز المبيعات 07"})
    wf = client.post(url, json={"action": "status", "status": "closed"}).json()
    assert wf["status_ar"] == "مغلقة"
    texts = [h["text"] for h in wf["history"]]
    assert any("عُزل" in t for t in texts)
    assert len(texts) == 3


def test_workflow_rejects_bad_input():
    inc = critical_incident()
    url = f"/api/incidents/{inc['id']}/workflow"
    assert client.post(url, json={"action": "assign", "owner": "nobody"}).status_code == 422
    assert client.post(url, json={"action": "status", "status": "done"}).status_code == 422
    assert client.post(url, json={"action": "note", "note": "  "}).status_code == 422
    assert client.post("/api/incidents/NOPE/workflow", json={"action": "note", "note": "x"}).status_code == 404


def test_management_report_contents():
    inc = critical_incident()
    rep = client.get(f"/api/incidents/{inc['id']}/report").json()
    assert rep["severity_ar"] == "حرجة"
    assert rep["executive_summary"]
    assert rep["impact"]["alert_count"] == inc["alert_count"]
    assert rep["impact"]["crown_jewels_reached"]
    assert rep["actions"]
    assert rep["mitre"] and rep["mitre"][0]["id"].startswith("T")
    assert rep["risk"]["current"] == rep["risk"]["baseline"]


def test_report_sent_is_logged():
    inc = critical_incident()
    wf = client.post(f"/api/incidents/{inc['id']}/workflow", json={"action": "report_sent"}).json()
    assert wf["report_sent_at"]
    assert "الإدارة" in wf["history"][-1]["text"]


def test_fix_log_and_report_risk_after_fix():
    analysis = client.get("/api/shadow/analysis").json()
    edge = analysis["min_cut_edges"][0]
    after = client.post("/api/shadow/fix", json={"edge_id": edge}).json()
    log = client.get("/api/shadow/fixes").json()
    assert len(log) == 1 and log[0]["edge_id"] == edge
    assert log[0]["risk_after"] == after["risk_current"] < log[0]["risk_before"]
    # تكرار نفس الإصلاح ما يكرر السجل
    client.post("/api/shadow/fix", json={"edge_id": edge})
    assert len(client.get("/api/shadow/fixes").json()) == 1
    inc = critical_incident()
    rep = client.get(f"/api/incidents/{inc['id']}/report").json()
    assert rep["risk"]["current"] < rep["risk"]["baseline"]
    assert rep["fixes_applied"][0]["edge_id"] == edge
    client.post("/api/shadow/reset")
    assert client.get("/api/shadow/fixes").json() == []
