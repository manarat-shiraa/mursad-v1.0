"""اختبارات تبويب «تقييم الذكاء الاصطناعي» وذاكرة الشرح."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from app import config, evaluation, llm_client
from app.main import app

client = TestClient(app)

FAKE_SCRIPT = r'''
import json, sys
from pathlib import Path
tools = Path(__file__).parent
summary = {"facts": 15, "severity": 12, "format": 15, "responded": 15, "stable": 3, "pass": 2}
case = {"kind": "alert", "id": "A-001", "facts": True, "severity": True, "format": True, "responded": True,
        "stable": False, "pass": False, "seconds": 9.0, "outside": [], "text": "شرح تجريبي."}
payload = {"run_id": "20261203_100000_after", "run_at": "2026-12-03T10:00:00", "mode": "after", "model": "qwen2.5:3b",
           "provider": "ollama", "runs": 2, "cache": False, "summary": summary, "total": 15, "avg_seconds": 9.0,
           "cases": [case]}
(tools / "eval_history").mkdir(exist_ok=True)
(tools / "eval_history" / "20261203_100000_after.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
(tools / "eval_results.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
print("A-001 ✓ حقائق")
sys.exit(2)
'''


@pytest.fixture
def tools(tmp_path, monkeypatch):
    (tmp_path / "eval_ai.py").write_text(FAKE_SCRIPT, encoding="utf-8")
    monkeypatch.setattr(evaluation, "SCRIPT", tmp_path / "eval_ai.py")
    monkeypatch.setattr(evaluation, "RESULTS", tmp_path / "eval_results.json")
    monkeypatch.setattr(evaluation, "PROGRESS", tmp_path / "eval_progress.json")
    monkeypatch.setattr(evaluation, "HISTORY", tmp_path / "eval_history")
    return tmp_path


def test_empty_history(tools):
    assert client.get("/api/eval/history").json() == []
    assert client.get("/api/eval/results").json()["data"] is None
    st = client.get("/api/eval/status").json()
    assert st["running"] is False and "pass" in st["labels"]


def test_run_from_browser_saves_history(tools):
    assert client.post("/api/eval/run", json={}).json()["started"] is True
    for _ in range(100):
        if not client.get("/api/eval/status").json()["running"]:
            break
        time.sleep(0.1)
    st = client.get("/api/eval/status").json()
    assert st["error"] is None  # رمز 2 = انتهى وفيه حالات ما نجحت، مو خطأ
    hist = client.get("/api/eval/history").json()
    assert len(hist) == 1 and hist[0]["summary"]["stable"] == 3
    data = client.get("/api/eval/results", params={"run_id": hist[0]["run_id"]}).json()["data"]
    assert data["cases"][0]["id"] == "A-001"


def test_legacy_results_shown(tools):
    old = {"mode": "after", "model": "qwen2.5:3b", "summary": {"pass": 2}, "total": 15, "avg_seconds": 9.0, "cases": []}
    (tools / "eval_results.json").write_text(json.dumps(old), encoding="utf-8")
    hist = client.get("/api/eval/history").json()
    assert hist[0]["run_id"] == "legacy"


def test_unknown_run_404(tools):
    assert client.get("/api/eval/results", params={"run_id": "nope"}).status_code == 404


def test_explanation_cache_keeps_text_stable(monkeypatch):
    calls = []

    class Resp:
        def __init__(self, text):
            self.text = text

        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": self.text}}

    def fake_post(*a, **k):
        calls.append(1)
        return Resp(f"شرح رقم {len(calls)}.")

    monkeypatch.setattr(config, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(llm_client.httpx, "post", fake_post)
    llm_client.clear_cache()
    first = llm_client.generate("نفس الحقائق", "قالب")
    second = llm_client.generate("نفس الحقائق", "قالب")
    assert first == second and len(calls) == 1
    monkeypatch.setattr(llm_client, "CACHE", False)
    third = llm_client.generate("نفس الحقائق", "قالب")
    assert third != first and len(calls) == 2
    llm_client.clear_cache()
