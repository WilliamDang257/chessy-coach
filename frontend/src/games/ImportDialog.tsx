import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { ImportResult } from '../api/types'
import { errorText } from '../lib/errors'

export function ImportDialog({ onClose, onImported }: { onClose: () => void; onImported: () => void }) {
  const { t } = useTranslation()
  const [pgn, setPgn] = useState('')
  const [color, setColor] = useState<'' | 'white' | 'black'>('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<ImportResult | null>(null)
  const [error, setError] = useState<string | null>(null)

  const readFile = async (file: File | undefined) => {
    if (file) setPgn(await file.text())
  }

  const submit = async () => {
    setBusy(true)
    setError(null)
    try {
      const r = await api.importPgn(pgn, color || undefined)
      setResult(r)
      if (r.added.length) onImported()
    } catch (e) {
      setError(errorText(t, e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="dialog-backdrop">
      <div
        className="dialog"
        role="dialog"
        aria-label={t('import.title')}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault()
          void readFile(e.dataTransfer.files[0])
        }}
      >
        <h2>{t('import.title')}</h2>
        <p className="muted">{t('import.hint')}</p>
        <label>
          {t('import.file')} <input type="file" accept=".pgn,text/plain" onChange={(e) => void readFile(e.target.files?.[0])} />
        </label>
        <label>
          {t('import.paste')}
          <textarea rows={8} value={pgn} onChange={(e) => setPgn(e.target.value)} />
        </label>
        <label>
          {t('import.color')}{' '}
          <select value={color} onChange={(e) => setColor(e.target.value as '' | 'white' | 'black')}>
            <option value="">{t('import.colorAuto')}</option>
            <option value="white">{t('import.white')}</option>
            <option value="black">{t('import.black')}</option>
          </select>
        </label>
        {error && <p className="error">{error}</p>}
        {result && (
          <div>
            <p>{t('import.summary', { added: result.added.length, duplicates: result.duplicates.length })}</p>
            <ul className="error">
              {result.errors.map((er) => {
                const key = `errors.${er.code}`
                const msg = t(key) !== key ? t(key) : er.message
                return <li key={er.index}>{t('import.errorLine', { index: er.index + 1, message: msg })}</li>
              })}
            </ul>
          </div>
        )}
        <div className="dialog-actions">
          <button className="primary" disabled={busy || !pgn.trim()} onClick={() => void submit()}>
            {t('import.submit')}
          </button>
          <button onClick={onClose}>{t('common.close')}</button>
        </div>
      </div>
    </div>
  )
}
