import { useEffect, useState } from 'react'
import { api, dateTimeAr, timeAr } from '../api.js'

// تقرير الحادثة للإدارة: صفحة جاهزة للطباعة أو الحفظ PDF من المتصفح، ثم تسجيل رفعها للإدارة
export default function ReportModal({ incidentId, onClose, onSent }) {
  const [rep, setRep] = useState(null)
  const [error, setError] = useState('')
  const [sending, setSending] = useState(false)

  useEffect(() => {
    api.report(incidentId).then(setRep).catch(() => setError('تعذّر تجهيز التقرير.'))
  }, [incidentId])

  useEffect(() => {
    const esc = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [onClose])

  // الطباعة في نافذة مستقلة فيها التقرير وحده بخلفية بيضاء، عشان يطلع PDF نظيف
  const print = () => {
    const sheet = document.querySelector('.report-sheet')
    if (!sheet) return
    const styles = [...document.querySelectorAll('style, link[rel="stylesheet"]')].map((n) => n.outerHTML).join('')
    const w = window.open('', '_blank', 'width=900,height=1000')
    if (!w) return window.print()
    w.document.write(
      `<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><title>تقرير ${incidentId}</title>${styles}` +
        `<style>html,body{background:#fff!important;margin:0}.report-sheet{border-radius:0;padding:0}@page{size:A4;margin:14mm}` +
        `.rep-kpis{grid-template-columns:repeat(4,1fr)!important}.rep-5w th{width:120px;white-space:nowrap;background:#F1F4F9!important;color:#0E1726!important}.rep-cols{grid-template-columns:1fr 1fr!important}` +
        `.rep-table th{-webkit-print-color-adjust:exact;print-color-adjust:exact}.rep-kpis div,.rep-sev{-webkit-print-color-adjust:exact;print-color-adjust:exact}` +
        `tr,li{break-inside:avoid}</style></head><body>${sheet.outerHTML}</body></html>`,
    )
    w.document.close()
    w.onload = () => {
      w.focus()
      w.print()
    }
  }

  const send = async () => {
    setSending(true)
    try {
      const wf = await api.workflow(incidentId, { action: 'report_sent' })
      setRep((r) => ({ ...r, workflow: wf }))
      onSent?.()
    } finally {
      setSending(false)
    }
  }

  const sentAt = rep?.workflow?.report_sent_at

  return (
    <div className="modal-back" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="تقرير الحادثة للإدارة">
        <div className="modal-bar no-print">
          <b>تقرير الحادثة للإدارة</b>
          <div className="head-actions">
            {sentAt ? (
              <span className="sent-ok">✓ رُفع للإدارة · {dateTimeAr(sentAt)}</span>
            ) : (
              <button className="send-btn" disabled={!rep || sending} onClick={send}>
                {sending ? 'جارٍ الرفع…' : '📤 رفع للإدارة'}
              </button>
            )}
            <button disabled={!rep} onClick={print}>🖨 طباعة / حفظ PDF</button>
            <button className="ghost" onClick={onClose}>إغلاق</button>
          </div>
        </div>
        {error && <div className="error">{error}</div>}
        {!rep && !error && <div className="skeleton" style={{ height: 420 }} />}
        {rep && <ReportSheet rep={rep} />}
      </div>
    </div>
  )
}

function ReportSheet({ rep }) {
  const w = rep.five_w
  const wf = rep.workflow
  return (
    <article className="report-sheet">
      <header className="rep-head">
        <div>
          <small>مركز العمليات الأمنية · تقرير حادثة سري للاستخدام الداخلي</small>
          <h1>تقرير الحادثة {rep.incident_id}</h1>
          <small>أُعدّ في {dateTimeAr(rep.generated_at)} · مرصاد + الظل الرقمي</small>
        </div>
        <div className={`rep-sev sev-${rep.severity}`}>
          الخطورة
          <b>{rep.severity_ar}</b>
        </div>
      </header>

      <section>
        <h2>الملخص التنفيذي</h2>
        <p className="rep-lead">{rep.executive_summary}</p>
      </section>

      <section className="rep-kpis">
        <div><b>{rep.impact.alert_count}</b><span>تنبيه مترابط</span></div>
        <div><b>{rep.impact.hosts.length}</b><span>أجهزة متأثرة</span></div>
        <div><b>{rep.impact.duration_minutes ?? '—'}</b><span>دقيقة مدة الهجوم</span></div>
        <div><b>{rep.risk.current}</b><span>مؤشر الخطر الآن (من {rep.risk.baseline})</span></div>
      </section>

      <section>
        <h2>الأثر</h2>
        <ul>
          <li><b>الأجهزة:</b> {rep.impact.hosts.join('، ')}</li>
          {rep.impact.crown_jewels_reached.length > 0 && (
            <li className="bad"><b>أصول حرجة وصلها المهاجم:</b> {rep.impact.crown_jewels_reached.join('، ')}</li>
          )}
          {rep.impact.users.length > 0 && <li><b>الحسابات المستخدمة:</b> {rep.impact.users.join('، ')}</li>}
          {w?.who?.suspicious_ips?.length > 0 && <li><b>عناوين مشبوهة:</b> {w.who.suspicious_ips.join('، ')}</li>}
        </ul>
      </section>

      {w && (
        <section className="rep-5w">
          <h2>الأسئلة الخمسة</h2>
          <table className="rep-table">
            <tbody>
              <tr>
                <th>من؟</th>
                <td>
                  {w.who.users.length > 0 && <>الحسابات: {w.who.users.join('، ')} · </>}
                  الأجهزة: {w.who.hosts.join('، ')}
                  {w.who.suspicious_ips.length > 0 && <> · عناوين مشبوهة: <span dir="ltr">{w.who.suspicious_ips.join('، ')}</span></>}
                </td>
              </tr>
              <tr>
                <th>متى؟</th>
                <td>
                  من {timeAr(w.when.start)} إلى {timeAr(w.when.end)} (UTC) · المدة {w.when.duration_minutes} دقيقة
                </td>
              </tr>
              <tr>
                <th>كيف؟</th>
                <td>
                  {w.how.entry_vector && <>البداية: {w.how.entry_vector} · </>}
                  المراحل: {w.how.phases.join(' ← ')}
                </td>
              </tr>
              <tr>
                <th>لماذا هي خطيرة؟</th>
                <td>{w.why.length ? w.why.join(' ') : 'غير متوفر'}</td>
              </tr>
              <tr>
                <th>ماذا فعل المهاجم؟</th>
                <td>
                  {w.what.join(' ← ')}
                  {w.next_step && <div className="bad">الخطوة المتوقعة التالية: {w.next_step}</div>}
                </td>
              </tr>
            </tbody>
          </table>
        </section>
      )}

      <section>
        <h2>الخط الزمني</h2>
        <table className="rep-table">
          <thead><tr><th>الوقت</th><th>الجهاز</th><th>الحدث</th><th>المرحلة</th></tr></thead>
          <tbody>
            {rep.timeline.map((t) => (
              <tr key={t.alert_id}>
                <td>{timeAr(t.time)}</td>
                <td>{t.host_label}</td>
                <td>{t.title_ar}</td>
                <td>{t.phase_ar || t.category}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <div className="rep-cols">
        <section>
          <h2>إجراءات الاستجابة المطلوبة</h2>
          <ol>{rep.actions.map((a, i) => <li key={i}>{a}</li>)}</ol>
        </section>
        <section>
          <h2>إجراءات وقائية (الظل الرقمي)</h2>
          <ol>
            {rep.preventive.map((p, i) => (
              <li key={i}>{p.fix} <span className="muted">(يخفض الخطر {p.risk_reduction_pct}٪ · يقطع {p.paths_blocked} مسار)</span></li>
            ))}
          </ol>
          {rep.fixes_applied.length > 0 && (
            <p className="good">
              طُبّق {rep.fixes_applied.length} إصلاح، فانخفض مؤشر الخطر من {rep.risk.baseline} إلى {rep.risk.current} ({rep.risk.reduction_pct}٪).
            </p>
          )}
        </section>
      </div>

      <section>
        <h2>تقنيات MITRE ATT&amp;CK</h2>
        <p className="rep-mitre">
          {rep.mitre.map((m) => (
            <span key={m.id}><b dir="ltr">{m.id}</b> {m.name_ar}</span>
          ))}
        </p>
      </section>

      <footer className="rep-foot">
        <span>المسؤول: {wf.owner_name || 'لم تُسند بعد'}</span>
        <span>الحالة: {wf.status_ar}</span>
        <span>مصدر الملخص: {rep.summary_source === 'template' ? 'قوالب القواعد' : `نموذج ذكاء اصطناعي (${rep.summary_source})`}{rep.summary_guard?.length > 0 && ' · رفضه حارس الحقائق'}</span>
      </footer>
    </article>
  )
}
