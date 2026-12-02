"""الاختبارات تكتب حالة المتابعة في ملف مؤقت، عشان ما تلمس بيانات التشغيل الحقيقية."""
import os
import tempfile

os.environ.setdefault("STATE_FILE", os.path.join(tempfile.mkdtemp(), "incident_state.json"))

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_llm_cache():
    """ذاكرة الشرح تتصفّر بين الاختبارات عشان ما يأثر اختبار على ثاني."""
    from app import llm_client

    llm_client.clear_cache()
    yield
    llm_client.clear_cache()
