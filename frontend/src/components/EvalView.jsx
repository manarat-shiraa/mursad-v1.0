import { Fragment, useCallback, useEffect, useMemo, useState } from 'react'
import { api, dateTimeAr } from '../api.js'

// تقييم شرح الذكاء الاصطناعي (الورشة 04): تشغيل من المتصفح، النتائج، والمقارنة بين التشغيلات
const METRICS = ['safe', 'facts', 'severity', 'format', 'responded', 'stable', 'pass']
const CHECKS = ['facts', 'severity', 'format', 'responded', 'stable']
const SHORT = { facts: 'الحقائق', severity: 'الخطورة', format: 'الصيغة', responded: 'استجابة', stable: 'ثبات', pass: 'نجاح كامل', safe: 'الحارس' }

// وش نسوي لو المقياس ناقص: هذا قسم «التحسينات»
const HINTS = {
  safe: 'فيه خطأ من النموذج ما مسكه الحارس، فوصل للمحلل. افتح الحالة وأضف للحارس (guard_check في mursad.py) الفحص الناقص.',
  facts: 'النموذج ذكر أجهزة خارج حقائق الحالة. الحارس يرفض هذا الشرح ويعرض القالب، لكن الأفضل نقلله من البرومبت: «اذكر فقط الأجهزة المعطاة».',
  severity: 'النموذج ذكر مستوى خطورة غير المعطى أو اقترح التجاهل. الحارس يرفضه ويعرض القالب، ولتقليله أعطِ النموذج الخطورة بكلمتها العربية وامنعه من وصفها بكلمات ثانية.',
  format: 'الشرح أطول من 4 جمل أو فيه نقاط وعناوين. تأكد أن القص (_trim) مفعّل.',
  responded: 'النموذج ما رد في الوقت فرجع للقالب. زِد LLM_TIMEOUT في ملف .env، أو جرّب نموذجاً أصغر، وتأكد أن Ollama شغّال.',
  stable: 'Ollama ما يضمن نفس النص بين تشغيلين حتى بحرارة 0. التطبيق يثبّت ما يراه المحلل بذاكرة الشرح (نفس الحقائق = نفس الشرح)، وهذا الرقم يقيس النموذج نفسه بدونها.',
}

const modeAr = (m) => (m === 'before' ? 'قبل الإصلاحات' : 'بعد الإصلاحات')
const runLabel = (r) =>
  `${r.run_at ? dateTimeAr(r.run_at) : r.run_id} · ${modeAr(r.mode)} · ${r.model || ''}${r.cache ? ' · مع الذاكرة' : ''}`

function Delta({ now, prev, lowerIsBetter = false, unit = '' }) {
  if (prev === undefined || prev === null || now === prev) return prev === undefined || prev === null ? null : <span className="delta same">بدون تغيير</span>
  const diff = Math.round((now - prev) * 10) / 10
  const good = lowerIsBetter ? diff < 0 : diff > 0
  return (
    <span className={`delta ${good ? 'up' : 'down'}`}>
      {diff > 0 ? '▲' : '▼'} {diff > 0 ? '+' : ''}{diff}{unit}
    </span>
  )
}

const Mark = ({ ok }) => <td className={ok ? 'ev-ok' : 'ev-bad'}>{ok ? '✓' : '✗'}</td>

export default function EvalView() {
  const [status, setStatus] = useState(null)
  const [history, setHistory] = useState([])
  const [runId, setRunId] = useState('')
  const [compareId, setCompareId] = useState('')
  const [data, setData] = useState(null)
  const [prevData, setPrevData] = useState(null)
  const [onlyFailed, setOnlyFailed] = useState(false)
  const [openRow, setOpenRow] = useState(null)
  const [msg, setMsg] = useState('')

  const loadHistory = useCallback(async () => {
    const h = await api.evalHistory().catch(() => [])
    setHistory(h)
    const last = h[h.length - 1]
    setRunId(last ? last.run_id : '')
    setCompareId(h.length > 1 ? h[h.length - 2].run_id : '')
  }, [])

  useEffect(() => {
    loadHistory()
    api.evalStatus().then(setStatus).catch(() => setStatus(null))
  }, [loadHistory])

  // أثناء التشغيل نسأل الخادم كل 3 ثواني، ولما يخلص نحدّث النتائج
  useEffect(() => {
    if (!status?.running) return
    const t = setInterval(async () => {
      const s = await api.evalStatus().catch(() => null)
      if (!s) return
      setStatus(s)
      if (!s.running) loadHistory()
    }, 3000)
    return () => clearInterval(t)
  }, [status?.running, loadHistory])

  useEffect(() => {
    if (!runId) return setData(null)
    api.evalResults(runId).then((r) => setData(r.data)).catch(() => setData(null))
  }, [runId])

  useEffect(() => {
    if (!compareId) return setPrevData(null)
    api.evalResults(compareId).then((r) => setPrevData(r.data)).catch(() => setPrevData(null))
  }, [compareId])

  const start = async (opts) => {
    setMsg('')
    try {
      await api.evalRun(opts)
      setStatus(await api.evalStatus())
    } catch (e) {
      setMsg('تعذّر تشغيل التقييم: ' + e.message)
    }
  }

  const stop = async () => {
    await api.evalStop().catch(() => null)
    setStatus(await api.evalStatus().catch(() => null))
  }

  const prevCases = useMemo(() => Object.fromEntries((prevData?.cases || []).map((c) => [c.id, c])), [prevData])
  const cases = (data?.cases || []).filter((c) => (onlyFailed ? !c.pass : true))
  const n = data?.total || 0
  const hasSafe = data?.summary?.safe !== undefined
  const ready = status?.llm?.ready
  const running = status?.running
  const prog = status?.progress
  const pct = prog?.total ? Math.round((100 * (prog.done || 0)) / prog.total) : 0

  const failing = data
    ? ['safe', ...CHECKS].filter((k) => data.summary[k] !== undefined && data.summary[k] < n).map((k) => ({ key: k, ids: data.cases.filter((c) => !c[k]).map((c) => c.id) }))
    : []

  return (
    <div className="eval">
      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>تقييم شرح الذكاء الاصطناعي</h2>
            <p className="muted ev-sub">
              15 حالة (12 تنبيه + 3 حوادث)، كل حالة تشتغل مرتين، ونفحص آلياً: الحقائق، الخطورة، الصيغة، الاستجابة، والثبات.
            </p>
          </div>
          <div className="ev-actions">
            {running ? (
              <button className="ghost" onClick={stop}>إيقاف</button>
            ) : (
              <>
                <button className="ghost" disabled={!ready} onClick={() => start({ before: true })} title="بدون القص وبحرارة 0.2، للمقارنة">
                  قِس الوضع القديم
                </button>
                <button disabled={!ready} onClick={() => start({})}>▶ شغّل التقييم</button>
              </>
            )}
          </div>
        </div>

        {status && !ready && !running && (
          <div className="ev-note warn">
            النموذج غير جاهز ({status.llm?.note}). شغّل <b>enable-ai.bat</b> ثم أعد تشغيل <b>run.bat</b>، وبعدها اضغط «شغّل التقييم».
          </div>
        )}
        {msg && <div className="ev-note warn">{msg}</div>}
        {status?.error && !running && <div className="ev-note warn">آخر تشغيل ما اكتمل: {status.error}</div>}

        {running && (
          <div className="ev-progress">
            <div className="ev-progress-head">
              <span><i className="lamp ok" /> التقييم شغّال، يأخذ 5-15 دقيقة. تقدر تتنقل بين التبويبات وهو يكمل.</span>
              <b>{prog?.total ? `${prog.done} من ${prog.total}` : 'يبدأ...'}{prog?.current ? ` · ${prog.current}` : ''}</b>
            </div>
            <div className="ev-bar"><div style={{ width: `${pct}%` }} /></div>
            {status.log?.length > 0 && (
              <pre className="ev-log" dir="auto">{status.log.slice(-6).join('\n')}</pre>
            )}
          </div>
        )}
      </section>

      {!data && !running && (
        <section className="panel ev-empty">
          <h2>ما فيه نتائج تقييم بعد</h2>
          <p className="muted">فعّل النموذج المحلي ثم اضغط «شغّل التقييم». كل تشغيل ينحفظ في tools/eval_history وتقدر تقارن بينها هنا.</p>
        </section>
      )}

      {data && (
        <>
          <section className="panel">
            <div className="panel-head ev-pick">
              <label>
                التشغيل
                <select value={runId} onChange={(e) => setRunId(e.target.value)}>
                  {[...history].reverse().map((r) => <option key={r.run_id} value={r.run_id}>{runLabel(r)}</option>)}
                </select>
              </label>
              <label>
                مقارنة بـ
                <select value={compareId} onChange={(e) => setCompareId(e.target.value)}>
                  <option value="">بدون مقارنة</option>
                  {[...history].reverse().filter((r) => r.run_id !== runId).map((r) => <option key={r.run_id} value={r.run_id}>{runLabel(r)}</option>)}
                </select>
              </label>
            </div>

            <div className="ev-cards">
              {METRICS.filter((k) => data.summary[k] !== undefined).map((k) => {
                const v = data.summary[k]
                return (
                  <div key={k} className={`ev-card ${v === n ? 'full' : v / n < 0.5 ? 'weak' : ''}`}>
                    <div className="ev-v">{v}<small> من {n}</small></div>
                    <div className="ev-l">{status?.labels?.[k] || SHORT[k]}</div>
                    <div className="ev-bar small"><div style={{ width: `${(100 * v) / n}%` }} /></div>
                    <Delta now={v} prev={prevData?.summary?.[k]} />
                  </div>
                )
              })}
              <div className="ev-card">
                <div className="ev-v">{data.avg_seconds}<small> ثانية</small></div>
                <div className="ev-l">متوسط زمن الشرح</div>
                <Delta now={data.avg_seconds} prev={prevData?.avg_seconds} lowerIsBetter unit="ث" />
              </div>
            </div>
            <p className="muted ev-sub">
              {modeAr(data.mode)} · النموذج {data.model} · {n} حالة × {data.runs || 2} تشغيل
              {data.cache ? ' · مع ذاكرة الشرح' : ' · بدون ذاكرة الشرح (يقيس النموذج نفسه)'}
            </p>
            {hasSafe && (
              <p className="muted ev-sub">
                🛡 «سليم مع الحارس» = الحالات اللي ما يوصل فيها للمحلل أي جهاز أو خطورة غلط: إما النموذج صح، أو الحارس مسك الخطأ ورجع للقالب.
                باقي المقاييس تقيس النموذج نفسه بدون الحارس.
              </p>
            )}
          </section>

          {failing.length > 0 && (
            <section className="panel">
              <h2>وين نحسّن؟</h2>
              <ul className="ev-hints">
                {failing.map((f) => (
                  <li key={f.key}>
                    <b>{status?.labels?.[f.key] || SHORT[f.key]}: {data.summary[f.key]} من {n}</b>
                    <span className="muted"> · الحالات: {f.ids.join('، ')}</span>
                    <p>{HINTS[f.key]}</p>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="panel">
            <div className="panel-head">
              <h2>الحالات</h2>
              <label className="toggle">
                <input type="checkbox" checked={onlyFailed} onChange={(e) => setOnlyFailed(e.target.checked)} />
                الحالات اللي ما نجحت فقط
              </label>
            </div>
            <div className="ev-table-wrap">
              <table className="ev-table">
                <thead>
                  <tr>
                    <th>النوع</th><th>الحالة</th>
                    {hasSafe && <th>الحارس</th>}
                    {CHECKS.map((k) => <th key={k}>{SHORT[k]}</th>)}
                    <th>ثانية</th><th>نجاح كامل</th>{prevData && <th>مقارنة</th>}
                  </tr>
                </thead>
                <tbody>
                  {cases.map((c) => {
                    const p = prevCases[c.id]
                    return (
                      <Fragment key={c.id}>
                        <tr className="ev-row" onClick={() => setOpenRow(openRow === c.id ? null : c.id)}>
                          <td>{c.kind === 'incident' ? 'حادثة' : 'تنبيه'}</td>
                          <td><b>{c.id}</b></td>
                          {hasSafe && <Mark ok={c.safe} />}
                          {CHECKS.map((k) => <Mark key={k} ok={c[k]} />)}
                          <td>{c.seconds}</td>
                          <Mark ok={c.pass} />
                          {prevData && (
                            <td>
                              {!p ? '—' : p.pass === c.pass ? <span className="delta same">=</span> : c.pass
                                ? <span className="delta up">صارت تنجح</span>
                                : <span className="delta down">صارت تفشل</span>}
                            </td>
                          )}
                        </tr>
                        {openRow === c.id && (
                          <tr className="ev-text-row">
                            <td colSpan={(prevData ? 10 : 9) + (hasSafe ? 1 : 0)}>
                              <p>{c.text}</p>
                              {c.guard?.length > 0 && <p className="ev-guard">🛡 الحارس رفض هذا الشرح وعرض القالب بدله: {c.guard.join(' · ')}</p>}
                              {c.outside?.length > 0 && <p className="ev-outside">خارج الحقائق: {c.outside.join('، ')}</p>}
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    )
                  })}
                </tbody>
              </table>
            </div>
            <p className="muted ev-sub">اضغط على أي حالة يطلع لك نص الشرح.</p>
          </section>

          {history.length > 1 && (
            <section className="panel">
              <h2>سجل التشغيلات</h2>
              <div className="ev-table-wrap">
                <table className="ev-table">
                  <thead>
                    <tr><th>الوقت</th><th>الوضع</th><th>النموذج</th>{METRICS.map((k) => <th key={k}>{SHORT[k]}</th>)}<th>متوسط الزمن</th></tr>
                  </thead>
                  <tbody>
                    {[...history].reverse().map((r) => (
                      <tr key={r.run_id} className={`ev-row ${r.run_id === runId ? 'sel' : ''}`} onClick={() => setRunId(r.run_id)}>
                        <td>{r.run_at ? dateTimeAr(r.run_at) : r.run_id}</td>
                        <td>{modeAr(r.mode)}{r.cache ? ' + ذاكرة' : ''}</td>
                        <td>{r.model}</td>
                        {METRICS.map((k) => <td key={k}>{r.summary[k] === undefined ? '—' : `${r.summary[k]}/${r.total}`}</td>)}
                        <td>{r.avg_seconds}ث</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </>
      )}
    </div>
  )
}
