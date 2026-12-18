import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { Settings, SettingsUpdate, SyncStatus } from '../api/types'
import { LANGUAGES, type Language } from '../i18n'
import { ClaudeSetup } from './ClaudeSetup'
import { errorText } from '../lib/errors'

export function SettingsPage() {
  const { t, i18n } = useTranslation()
  const [settings, setSettings] = useState<Settings | null>(null)
  const [status, setStatus] = useState<SyncStatus | null>(null)
  const [chesscom, setChesscom] = useState('')
  const [lichess, setLichess] = useState('')
  const [token, setToken] = useState('')
  const [message, setMessage] = useState<string | null>(null)

  useEffect(() => {
    api.settings().then(
      (s) => {
        setSettings(s)
        setChesscom(s.chesscom_username ?? '')
        setLichess(s.lichess_username ?? '')
      },
      (e: unknown) => setMessage(errorText(t, e)),
    )
    api.syncStatus().then(setStatus, () => {})
  }, [t])

  const save = async (update: SettingsUpdate) => {
    try {
      const s = await api.saveSettings(update)
      setSettings(s)
      setMessage(t('common.saved'))
      api.syncStatus().then(setStatus, () => {})
    } catch (e) {
      setMessage(errorText(t, e))
    }
  }

  const changeLanguage = (lng: Language) => {
    void i18n.changeLanguage(lng)
    void save({ language: lng })
  }

  if (!settings) return <p className="muted">{message ?? t('common.loading')}</p>

  return (
    <div className="settings">
      <h2>{t('settings.title')}</h2>
      {message && <p className="notice">{message}</p>}

      <section>
        <h3>{t('settings.accounts')}</h3>
        <label>
          {t('settings.chesscom')}
          <input value={chesscom} onChange={(e) => setChesscom(e.target.value)} />
        </label>
        <label>
          {t('settings.lichess')}
          <input value={lichess} onChange={(e) => setLichess(e.target.value)} />
        </label>
        <button
          className="primary"
          onClick={() => void save({ chesscom_username: chesscom.trim(), lichess_username: lichess.trim() })}
        >
          {t('common.save')}
        </button>
      </section>

      <section>
        <h3>{t('settings.lichessToken')}</h3>
        {settings.has_lichess_token ? (
          <p>
            {t('settings.tokenSaved')}{' '}
            <button onClick={() => void save({ lichess_token: '' })}>{t('settings.tokenRemove')}</button>
          </p>
        ) : (
          <p>
            <input type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} />{' '}
            <button
              disabled={!token.trim()}
              onClick={() => {
                void save({ lichess_token: token.trim() })
                setToken('')
              }}
            >
              {t('common.save')}
            </button>
          </p>
        )}
      </section>

      <section>
        <h3>{t('settings.language')}</h3>
        <select value={settings.language} onChange={(e) => changeLanguage(e.target.value as Language)}>
          {LANGUAGES.map((l) => (
            <option key={l} value={l}>
              {l === 'vi' ? 'Tiếng Việt' : 'English'}
            </option>
          ))}
        </select>
      </section>

      <section>
        <h3>{t('settings.sync')}</h3>
        {status?.platforms.map((p) => (
          <div key={p.platform}>
            <strong>{p.platform}</strong> ({p.username}) · {t('settings.lastSync', { when: p.last_success_at ?? t('common.never') })}
            {p.last_error && <p className="error">{t('settings.lastError', { error: p.last_error })}</p>}
          </div>
        ))}
      </section>

      <ClaudeSetup language={settings.language} />

      <section>
        <h3>{t('settings.thresholds')}</h3>
        <p className="muted">
          inaccuracy ≥ {settings.classification.inaccuracy}% · mistake ≥ {settings.classification.mistake}% · blunder ≥{' '}
          {settings.classification.blunder}%
        </p>
      </section>
    </div>
  )
}
