"""طبقة الذكاء الاصطناعي الموحّدة.

القرار (الخطورة والأولوية) يطلع من القواعد والظل الرقمي، والنموذج دوره يشرح ويكتب التقرير.
لو النموذج مو متاح أو تأخر، نرجع للنص الجاهز (fallback) فالنظام ما يوقف أبداً.

LLM_PROVIDER في ملف .env:
- none   : بدون نموذج، شرح جاهز من القوالب (الافتراضي، مناسب للتطوير والديمو بدون نت)
- ollama : نموذج محلي عبر Ollama (البيانات ما تطلع من الجهاز)
- openai : أي خدمة متوافقة مع OpenAI Chat Completions (بيانات وهمية فقط)

تحسينات الورشة 04 (التقييم والتحسين):
1. _trim(): يقص الشرح آلياً إلى 4 جمل كحد أقصى، ويشيل النقاط والعناوين (الصيغة: 5 من 15 ← 15 من 15).
2. temperature=0 مع seed ثابت وtop_k=1، عشان يقرب الإخراج بين تشغيلين (ما يضمنه في Ollama، شوف البند 4).
3. مهلة اتصال قصيرة (2 ثانية): لو Ollama واقف يرجع القالب فوراً بدل ما ينتظر المهلة كاملة.
4. ذاكرة الشرح (CACHE): نفس الحقائق = نفس الشرح. Ollama ما يضمن نفس النص بين تشغيلين حتى بحرارة 0
   (أداة التقييم قاست الثبات 3 من 15)، فنحفظ أول شرح ناجح لكل طلب ونرجعه للمحلل فوراً.
   أداة التقييم تطفي الذاكرة عشان تقيس النموذج نفسه بأمانة.
"""
from __future__ import annotations

import hashlib
import logging
import re
import time
from collections import OrderedDict

import httpx

from . import config

log = logging.getLogger(__name__)

MAX_SENTENCES = 4
SEED = 7
TEMPERATURE = 0.0  # كان 0.2 قبل الورشة 04
TRIM = True        # أداة التقييم تقدر تطفيه (--before) عشان تقيس الوضع القديم
CONNECT_TIMEOUT = 2.0
CACHE = True       # أداة التقييم تطفيها عشان تقيس ثبات النموذج نفسه
CACHE_MAX = 500
_cache: OrderedDict[str, str] = OrderedDict()

SYSTEM_PROMPT = (
    "أنت مساعد لمحلل مركز عمليات أمنية (SOC). اكتب بالعربية الفصحى المبسطة، بجمل قصيرة ودقيقة. "
    "اعتمد فقط على الحقائق المعطاة لك، ولا تخترع عناوين أو أرقام أو أحداث غير موجودة. "
    "لا تغيّر مستوى الخطورة المعطى لك، مهمتك الشرح فقط. "
    "اكتب فقرة واحدة من 4 جمل كحد أقصى، بلا عناوين ولا نقاط."
)

# آخر نتيجة لفحص النموذج (تُعرض في /api/health)
last_call: dict = {"source": None, "seconds": None, "error": None}


def _trim(text: str, max_sentences: int = MAX_SENTENCES) -> str:
    """ينظّف إخراج النموذج: يشيل العناوين والنقاط والتنسيق، ويقصّه إلى max_sentences جمل."""
    lines = []
    for line in text.splitlines():
        line = re.sub(r"\*\*|__|`", "", line).strip()
        if not line or re.fullmatch(r"#+.*|[-=_*]{3,}", line):
            continue  # عنوان Markdown أو فاصل
        line = re.sub(r"^\s*(?:[-*•▪◦]|\d+[.)\-]|[٠-٩]+[.)\-])\s*", "", line)  # نقطة أو ترقيم
        line = re.sub(r"^[^.:؟!]{1,25}:\s*$", "", line)  # سطر عنوان مثل «الملخص:»
        if line:
            lines.append(line)
    flat = " ".join(lines)
    flat = re.sub(r"\s+", " ", flat).strip()
    if not flat:
        return ""
    # تقسيم الجمل على . ؟ ! (مع تجاهل النقطة داخل الأرقام والعناوين مثل 10.0.2.40 أو T1566.001)
    parts = re.split(r"(?<=[.؟!?])(?!\d)\s+", flat)
    sentences = [p.strip() for p in parts if p.strip()]
    out = " ".join(sentences[:max_sentences])
    if out and out[-1] not in ".؟!?»":
        out += "."
    return out


def _clean(text: str) -> str:
    return _trim(text) if TRIM else text.strip()


def _timeout() -> httpx.Timeout:
    return httpx.Timeout(config.LLM_TIMEOUT, connect=min(CONNECT_TIMEOUT, config.LLM_TIMEOUT))


def _messages(prompt: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}]


def _cache_key(prompt: str, max_tokens: int) -> str:
    raw = "|".join(map(str, (config.LLM_PROVIDER, config.LLM_MODEL, TEMPERATURE, TRIM, max_tokens, SYSTEM_PROMPT, prompt)))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def clear_cache() -> None:
    _cache.clear()


def generate(prompt: str, fallback: str, max_tokens: int = 400) -> tuple[str, str]:
    """يرجّع (النص، مصدره). المصدر: اسم المزوّد أو template."""
    provider = config.LLM_PROVIDER
    if provider == "none":
        return fallback, "template"
    key = _cache_key(prompt, max_tokens)
    if CACHE and key in _cache:
        _cache.move_to_end(key)
        return _cache[key], provider
    t0 = time.perf_counter()
    try:
        if provider == "ollama":
            r = httpx.post(
                f"{config.OLLAMA_URL.rstrip('/')}/api/chat",
                json={
                    "model": config.LLM_MODEL,
                    "stream": False,
                    "options": {"temperature": TEMPERATURE, "seed": SEED, "top_k": 1 if TEMPERATURE == 0 else 40,
                                "num_predict": max_tokens},
                    "messages": _messages(prompt),
                },
                timeout=_timeout(),
            )
            r.raise_for_status()
            text = _clean(r.json()["message"]["content"])
        elif provider == "openai":
            r = httpx.post(
                f"{config.OPENAI_BASE_URL.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
                json={
                    "model": config.LLM_MODEL,
                    "temperature": TEMPERATURE,
                    "seed": SEED,
                    "max_tokens": max_tokens,
                    "messages": _messages(prompt),
                },
                timeout=_timeout(),
            )
            r.raise_for_status()
            text = _clean(r.json()["choices"][0]["message"]["content"])
        else:
            raise ValueError(f"مزوّد غير معروف: {provider}")
        last_call.update(source=provider, seconds=round(time.perf_counter() - t0, 2), error=None)
        if text:
            if CACHE:
                _cache[key] = text
                if len(_cache) > CACHE_MAX:
                    _cache.popitem(last=False)
            return text, provider
    except Exception as exc:  # أي خطأ = نرجع للقالب ونكمل
        log.warning("LLM call failed (%s), using template: %s", provider, exc)
        last_call.update(source="template", seconds=round(time.perf_counter() - t0, 3), error=type(exc).__name__)
    return fallback, "template"


def status() -> dict:
    """هل النموذج جاهز؟ فحص سريع (أقل من ثانيتين) يُعرض في الواجهة."""
    provider = config.LLM_PROVIDER
    info = {"provider": provider, "model": config.LLM_MODEL, "ready": False, "note": ""}
    if provider == "none":
        info["note"] = "بدون نموذج: الشرح من القوالب الجاهزة"
        return info
    if provider == "ollama":
        try:
            r = httpx.get(f"{config.OLLAMA_URL.rstrip('/')}/api/tags", timeout=CONNECT_TIMEOUT)
            r.raise_for_status()
            names = [m.get("name", "") for m in r.json().get("models", [])]
            base = config.LLM_MODEL.split(":")[0]
            if config.LLM_MODEL in names or any(n.split(":")[0] == base and config.LLM_MODEL.endswith(":latest") for n in names):
                info.update(ready=True, note="Ollama متصل والنموذج محمّل")
            else:
                info["note"] = f"Ollama شغّال لكن النموذج {config.LLM_MODEL} غير محمّل (ollama pull {config.LLM_MODEL})"
        except Exception:
            info["note"] = "Ollama غير متاح، والشرح يرجع للقوالب تلقائياً"
        return info
    info.update(ready=bool(config.OPENAI_API_KEY), note="خدمة متوافقة مع OpenAI" if config.OPENAI_API_KEY else "مفتاح OPENAI_API_KEY ناقص")
    return info
