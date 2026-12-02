import { useCallback, useEffect, useState } from 'react'
import { api, dateTimeAr } from '../api.js'
import NetworkMap from './NetworkMap.jsx'

const nameOf = (network, id) => network.assets.find((a) => a.id === id)?.label || id
const countAr = (n) => (n === 1 ? 'نقطة واحدة' : n === 2 ? 'نقطتين' : `${n} نقاط`)
const fixesAr = (n) => (n === 1 ? 'إصلاح واحد' : n === 2 ? 'إصلاحين' : `${n} إصلاحات`)
const pct = (p) => `${Math.round(p * 100)}٪`

// شرح الحساب بأرقام المسار المحدد (ملاحظة المستخدم: «كيف يُحسب احتمال المسار والخطورة؟»)
function HowCalculated({ path, network, analysis }) {
  return (
    <details className="howto">
      <summary>ⓘ كيف نحسب احتمال المسار ومؤشر الخطر؟</summary>
      <ol>
        <li>
          كل خطوة لها <b>صعوبة</b> من 0 إلى 1 (من بيانات الشبكة). <b>احتمال نجاح الخطوة = 1 − الصعوبة</b>.
        </li>
        <li>
          <b>احتمال المسار = حاصل ضرب احتمالات خطواته</b>، فكل خطوة إضافية تقلل الاحتمال.
        </li>
        <li>
          <b>مؤشر الخطر (0 إلى 100)</b> = لكل أصل حرج نأخذ أعلى احتمال وصول له × أهميته، ثم نقسم المجموع على مجموع
          الأهمية × 100.
        </li>
      </ol>
      {path && (
        <div className="calc">
          <b>مثال من المسار المحدد:</b>
          <div className="calc-row">
            {path.steps.map((s, i) => (
              <span key={s.edge_id} title={`${nameOf(network, s.from)} ← ${nameOf(network, s.to)}: ${s.label}`}>
                {i > 0 && <em>×</em>}
                {pct(s.p)}
              </span>
            ))}
            <em>=</em>
            <b className="prob">{pct(path.probability)}</b>
          </div>
          <small className="muted">
            {path.steps.map((s) => `${nameOf(network, s.from)} ← ${nameOf(network, s.to)} (صعوبة ${s.difficulty})`).join(' · ')}
          </small>
        </div>
      )}
      <p className="muted">
        الخطر الأصلي قبل أي إصلاح: <b>{analysis.risk_baseline}</b>، والآن: <b>{analysis.risk_current}</b>.
      </p>
    </details>
  )
}

// بطاقة المعاينة: «ماذا لو طبّقنا الإصلاح؟» قبل الضغط على التطبيق، بدون أي تغيير على الشبكة
function WhatIfCard({ preview, busy, onApply, onCancel, network }) {
  const drop = preview.risk_drop_pct
  return (
    <div className="whatif" role="status">
      <div className="whatif-head">
        <b>🔮 معاينة قبل التطبيق</b>
        <span className="muted">محاكاة في الظل الرقمي، الشبكة ما تغيّرت بعد</span>
      </div>
      <ul className="whatif-fixes">
        {preview.fixes.map((f, i) => (
          <li key={preview.proposed[i]}>
            {f} <span className="muted">({preview.proposed[i]})</span>
          </li>
        ))}
      </ul>
      <div className="whatif-nums">
        <div>
          <span className="muted">مؤشر الخطر</span>
          <p>
            <b className="before">{preview.risk_before}</b> <em>←</em> <b className="after">{preview.risk_after}</b>
          </p>
          {drop > 0 ? <small className="cut">ينخفض {drop}٪</small> : <small className="muted">ما يتغير الخطر (يقطع مسار بديل)</small>}
        </div>
        <div>
          <span className="muted">مسارات الهجوم</span>
          <p>
            <b className="before">{preview.paths_before}</b> <em>←</em> <b className="after">{preview.paths_after}</b>
          </p>
          <small className="muted">يُقطع {preview.paths_before - preview.paths_after} مسار</small>
        </div>
      </div>
      {preview.crown_jewels_safe.length > 0 && (
        <p className="good">🛡 يصبح آمناً تماماً: {preview.crown_jewels_safe.map((c) => nameOf(network, c)).join('، ')}</p>
      )}
      <div className="whatif-actions">
        <button disabled={busy} onClick={onApply}>
          ✓ طبّق {preview.proposed.length > 1 ? fixesAr(preview.proposed.length) : 'الإصلاح'}
        </button>
        <button className="ghost" disabled={busy} onClick={onCancel}>
          إلغاء المعاينة
        </button>
      </div>
    </div>
  )
}

export default function ShadowView({ network, analysis, onChange }) {
  const [selected, setSelected] = useState(0)
  const [busy, setBusy] = useState(false)
  const [edgeInfo, setEdgeInfo] = useState(null)
  const [toast, setToast] = useState(null)
  const [fixLog, setFixLog] = useState([])
  const [preview, setPreview] = useState(null)

  // سجل الإصلاحات يتحدث مع كل تغيير في التحليل، وأي معاينة قديمة تنلغي
  useEffect(() => {
    api.fixes().then(setFixLog).catch(() => setFixLog([]))
    setPreview(null)
  }, [analysis])

  const showToast = (t) => {
    setToast(t)
    setTimeout(() => setToast(null), 4200)
  }

  const path = analysis.paths[selected] || null
  const previewKey = preview?.proposed.join('|')

  const openPreview = async (edges) => {
    if (previewKey === edges.join('|')) return setPreview(null)
    setBusy(true)
    try {
      setPreview(await api.whatIfCompare(edges))
    } catch {
      showToast({ ok: false, title: 'تعذّرت المعاينة', body: 'تأكد أن الباك إند شغّال' })
    } finally {
      setBusy(false)
    }
  }

  const applyFixes = async (edgeIds) => {
    setBusy(true)
    const before = { risk: analysis.risk_current, paths: analysis.paths_total }
    let res = null
    try {
      for (const id of edgeIds) res = await api.fix(id)
    } catch {
      setBusy(false)
      return showToast({ ok: false, title: 'تعذّر تطبيق الإصلاح', body: 'تأكد أن الباك إند شغّال' })
    }
    setSelected(0)
    setEdgeInfo(null)
    setPreview(null)
    await onChange()
    setBusy(false)
    const risk = res?.risk_current ?? before.risk
    const paths = res?.paths_total ?? before.paths
    showToast({
      ok: true,
      title: edgeIds.length > 1 ? `تم تطبيق ${fixesAr(edgeIds.length)}` : `تم تطبيق الإصلاح ${edgeIds[0]}`,
      body: `قُطع ${Math.max(0, before.paths - paths)} مسار · الخطر من ${before.risk} إلى ${risk}`,
    })
  }

  const reset = async () => {
    setBusy(true)
    await api.reset()
    setSelected(0)
    setPreview(null)
    await onChange()
    setBusy(false)
    showToast({ ok: false, title: 'رجعت الشبكة لحالتها الأصلية', body: 'كل الثغرات مفتوحة من جديد' })
  }

  const onSelectEdge = useCallback(
    (id) => setEdgeInfo(network.edges.find((e) => e.id === id) || null),
    [network],
  )

  const mapAnalysis = preview ? preview.analysis : analysis
  const isFixed = (id) => analysis.fixed_edges.includes(id)

  return (
    <div className="shadow-grid">
      {toast && (
        <div className={`toast ${toast.ok ? 'ok' : 'warn'}`} role="status">
          <i className={toast.ok ? 'lamp ok' : 'lamp'} />
          <div>
            <b>{toast.title}</b>
            <p>{toast.body}</p>
          </div>
        </div>
      )}
      <section className={`panel map-panel ${busy ? 'scanning' : ''} ${preview ? 'previewing' : ''}`}>
        <div className="panel-head">
          <h2>خريطة الشبكة {preview && <span className="preview-tag">وضع المعاينة</span>}</h2>
          <span className="muted">
            {preview ? `${preview.paths_after} مسار بعد الإصلاح (الآن ${preview.paths_before})` : `${analysis.paths_total} مسار هجوم محتمل`}
          </span>
        </div>
        <NetworkMap
          network={network}
          analysis={mapAnalysis}
          selectedPath={preview ? null : path}
          proposed={preview?.proposed}
          onSelectEdge={onSelectEdge}
        />
        {edgeInfo && (
          <div className="edge-info">
            <b>
              {nameOf(network, edgeInfo.from)} ← {nameOf(network, edgeInfo.to)}
            </b>
            <p>{edgeInfo.label}</p>
            <p className="muted">
              {edgeInfo.mitre} · الصعوبة {edgeInfo.difficulty} · احتمال نجاح الخطوة {pct(1 - edgeInfo.difficulty)}
            </p>
            {!isFixed(edgeInfo.id) && (
              <div className="row-actions">
                <button className="ghost" disabled={busy} onClick={() => openPreview([edgeInfo.id])}>
                  👁 معاينة
                </button>
                <button disabled={busy} onClick={() => applyFixes([edgeInfo.id])}>
                  إصلاح: {edgeInfo.fix}
                </button>
              </div>
            )}
          </div>
        )}
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>أخطر المسارات</h2>
        </div>
        <HowCalculated path={path} network={network} analysis={analysis} />
        {analysis.paths.length === 0 ? (
          <div className="empty good">ما فيه أي مسار يوصل للأصول الحرجة 🎉</div>
        ) : (
          <ol className="paths" key={analysis.paths_total}>
            {analysis.paths.map((p, i) => (
              <li key={i} className={i === selected ? 'active' : ''} onClick={() => setSelected(i)}>
                <div className="path-top">
                  <span className="prob" title="احتمال نجاح المسار = حاصل ضرب احتمالات خطواته">
                    {pct(p.probability)}
                  </span>
                  <span>{p.entry_vector}</span>
                  <span className="muted">· {p.hops} خطوات</span>
                </div>
                <div className="chain">
                  {p.nodes.map((n, j) => (
                    <span key={n}>
                      {j > 0 && <em>←</em>}
                      {nameOf(network, n)}
                    </span>
                  ))}
                </div>
              </li>
            ))}
          </ol>
        )}
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>أهم الإصلاحات</h2>
          {analysis.fixed_edges.length > 0 && (
            <button className="ghost" disabled={busy} onClick={reset}>
              إرجاع الشبكة
            </button>
          )}
        </div>
        {analysis.min_cut_edges.length > 0 && (
          <div className="hint">
            إصلاح {countAr(analysis.min_cut_edges.length)} فقط يقطع <b>كل</b> المسارات: {analysis.min_cut_edges.join('، ')}
            <button className="link-btn" disabled={busy} onClick={() => openPreview(analysis.min_cut_edges)}>
              👁 عاين أثرها مجتمعة
            </button>
          </div>
        )}
        {preview && (
          <WhatIfCard
            preview={preview}
            busy={busy}
            network={network}
            onApply={() => applyFixes(preview.proposed)}
            onCancel={() => setPreview(null)}
          />
        )}
        <ul className="recs" key={analysis.fixed_edges.join('-') || 'none'}>
          {analysis.recommendations.map((r) => (
            <li key={r.edge_id} className={previewKey === r.edge_id ? 'previewed' : ''}>
              <div className="rec-head">
                <b>{r.fix}</b>
                {r.risk_reduction_pct > 0 ? (
                  <span className="cut">−{r.risk_reduction_pct}٪</span>
                ) : (
                  <span className="muted">يقطع مسار بديل</span>
                )}
              </div>
              <p className="muted">
                {nameOf(network, r.from)} ← {nameOf(network, r.to)}: {r.issue}
              </p>
              <p className="risk-delta">
                الخطر <b>{analysis.risk_current}</b> ← <b className="good">{r.risk_after}</b>
              </p>
              <div className="rec-foot">
                <span className="muted">يقطع {r.paths_blocked} مسار · {r.mitre}</span>
                <div className="row-actions">
                  <button className="ghost" disabled={busy} onClick={() => openPreview([r.edge_id])}>
                    {previewKey === r.edge_id ? 'إخفاء المعاينة' : '👁 معاينة'}
                  </button>
                  <button disabled={busy} onClick={() => applyFixes([r.edge_id])}>
                    طبّق
                  </button>
                </div>
              </div>
            </li>
          ))}
        </ul>
        {fixLog.length > 0 && (
          <div className="fix-log">
            <h3>سجل الإصلاحات</h3>
            <ul>
              {[...fixLog].reverse().map((f) => (
                <li key={f.edge_id + f.at}>
                  <b>{f.fix || f.edge_id}</b>
                  <span className="muted">
                    {dateTimeAr(f.at)} · الخطر {f.risk_before} ← <b className="good">{f.risk_after}</b> · المسارات {f.paths_before} ← {f.paths_after}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>
    </div>
  )
}
