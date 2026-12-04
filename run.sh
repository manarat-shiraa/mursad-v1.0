#!/usr/bin/env bash
# مرصاد + الظل الرقمي: تشغيل بأمر واحد (macOS / Linux)
#   chmod +x run.sh && ./run.sh
set -e
cd "$(dirname "$0")"
PORT=8000
URL="http://localhost:$PORT"

PY=""
for c in python3.13 python3.12 python3.11 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then PY="$c"; break; fi
done
[ -z "$PY" ] && { echo "❌ يحتاج Python 3.11 أو أحدث: https://www.python.org/downloads/"; exit 1; }
echo "[1/4] Python: $PY"

[ -x backend/.venv/bin/python ] || { echo "[2/4] إنشاء البيئة..."; "$PY" -m venv backend/.venv; }
VPY=backend/.venv/bin/python
if ! cmp -s backend/requirements.txt backend/.venv/installed.txt; then
  echo "[3/4] تثبيت المكتبات (مرة وحدة)..."
  "$VPY" -m pip install --disable-pip-version-check -q -r backend/requirements.txt
  cp backend/requirements.txt backend/.venv/installed.txt
fi
[ -f .env ] || cp .env.example .env
if [ ! -f frontend/dist/index.html ]; then
  command -v npm >/dev/null || { echo "❌ frontend/dist ناقص ويحتاج Node.js 18+"; exit 1; }
  (cd frontend && npm install --no-audit --no-fund && npm run build)
fi

# النموذج المحلي: لو Ollama مثبّت نشغّله تلقائياً، ولو النموذج محمّل نفعّله
MODEL=qwen2.5:3b
if command -v ollama >/dev/null 2>&1; then
  curl -s http://localhost:11434/api/tags >/dev/null 2>&1 || { echo "[i] تشغيل Ollama..."; (ollama serve >/dev/null 2>&1 &); sleep 3; }
  if ollama list 2>/dev/null | grep -q "$MODEL"; then
    grep -q '^LLM_PROVIDER=ollama' .env || sed -i.bak -e "s/^LLM_PROVIDER=.*/LLM_PROVIDER=ollama/" -e "s/^LLM_MODEL=.*/LLM_MODEL=$MODEL/" .env
    echo "[i] الذكاء الاصطناعي جاهز: $MODEL"
  fi
fi

echo "[4/4] التشغيل على $URL  (للإيقاف: Ctrl+C)"
# يفتح المتصفح أول ما يرد الخادم
( for _ in $(seq 1 120); do curl -s "$URL/api/health" >/dev/null 2>&1 && break; sleep 0.7; done
  { open "$URL" || xdg-open "$URL"; } >/dev/null 2>&1 || true ) &
cd backend && exec ".venv/bin/python" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT"
