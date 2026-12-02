import { useEffect, useState } from 'react'
import { api, dateTimeAr } from '../api.js'

let META = null // المحللون والحالات تتحمّل مرة وحدة

// متابعة الاستجابة: من المسؤول عن الحادثة، وين وصلت، وسجل كل إجراء
export default function ResponsePanel({ inc, onChange }) {
  const [meta, setMeta] = useState(META)
  const [wf, setWf] = useState(inc.workflow)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  useEffect(() => setWf(inc.workflow), [inc.workflow])
  useEffect(() => {
    if (!META) api.analysts().then((m) => setMeta((META = m))).catch(() => {})
  }, [])

  const act = async (body) => {
    setBusy(true)
    setErr('')
    try {
      setWf(await api.workflow(inc.id, body))
      onChange?.()
    } catch (e) {
      setErr('تعذّر حفظ الإجراء.')
    } finally {
      setBusy(false)
    }
  }

  if (!wf) return null
  const statusIdx = meta ? meta.statuses.findIndex((s) => s.id === wf.status) : 0

  return (
    <div className="response">
      <div className="resp-row">
        <h3>متابعة الاستجابة</h3>
        <span className={`status-pill st-${wf.status}`}>{wf.status_ar}</span>
      </div>

      <div className="resp-grid">
        <div>
          <label className="muted">المسؤول</label>
          <div className="owners">
            {meta?.analysts.map((a) => (
              <button
                key={a.id}
                className={`chip-btn ${wf.owner === a.id ? 'active' : ''}`}
                disabled={busy || wf.owner === a.id}
                onClick={() => act({ action: 'assign', owner: a.id })}
                title={a.role}
              >
                {a.name} <small>· {a.role}</small>
              </button>
            ))}
          </div>
        </div>
        <div>
          <label className="muted">الحالة</label>
          <ol className="stepper">
            {meta?.statuses.map((s, i) => (
              <li key={s.id} className={i < statusIdx ? 'done' : i === statusIdx ? 'now' : ''}>
                <button disabled={busy || i === statusIdx} onClick={() => act({ action: 'status', status: s.id })}>
                  {s.label}
                </button>
              </li>
            ))}
          </ol>
        </div>
      </div>

      <form
        className="note-form"
        onSubmit={(e) => {
          e.preventDefault()
          if (!note.trim()) return setErr('اكتب الملاحظة أول.')
          act({ action: 'note', note }).then(() => setNote(''))
        }}
      >
        <input value={note} onChange={(e) => { setNote(e.target.value); setErr('') }} placeholder="أضف ملاحظة للفريق… مثل: عُزل الجهاز عن الشبكة" />
        <button disabled={busy}>إضافة</button>
      </form>
      {err && <small className="bad">{err}</small>}

      {wf.history.length > 0 && (
        <ul className="history">
          {[...wf.history].reverse().map((h, i) => (
            <li key={i}><span className="muted">{dateTimeAr(h.at)}</span> {h.text}</li>
          ))}
        </ul>
      )}
    </div>
  )
}
