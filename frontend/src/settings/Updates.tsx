import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { UpdateInfo } from '../api/types'
import { errorText } from '../lib/errors'

type InstallState = 'idle' | 'installing' | 'started'

/** Tải và chạy trình cài bản mới (bản cài đặt), hoặc chỉ đưa link tải (chạy từ mã nguồn). */
function useInstall() {
  const { t } = useTranslation()
  const [state, setState] = useState<InstallState>('idle')
  const [error, setError] = useState<string | null>(null)
  const install = async () => {
    setState('installing')
    setError(null)
    try {
      await api.installUpdate()
      setState('started')
    } catch (e) {
      setState('idle')
      setError(errorText(t, e))
    }
  }
  return { state, error, install }
}

function InstallControls({ info }: { info: UpdateInfo }) {
  const { t } = useTranslation()
  const { state, error, install } = useInstall()
  if (state === 'started') return <span>{t('update.started')}</span>
  return (
    <>
      {info.can_install ? (
        <button className="primary" disabled={state === 'installing'} onClick={() => void install()}>
          {state === 'installing' ? t('update.installing') : t('update.install')}
        </button>
      ) : (
        info.page_url && (
          <a href={info.page_url} target="_blank" rel="noreferrer">
            {t('update.download')}
          </a>
        )
      )}
      {error && <span className="error"> {error}</span>}
    </>
  )
}

/** Banner đầu trang khi có bản mới (kiểm tra một lần mỗi phiên ở backend). */
export function UpdateBanner() {
  const { t } = useTranslation()
  const [info, setInfo] = useState<UpdateInfo | null>(null)
  const [hidden, setHidden] = useState(false)

  useEffect(() => {
    api.updates().then(setInfo, () => {})
  }, [])

  if (!info?.available || hidden) return null
  return (
    <div className="notice banner update-banner" role="status">
      {t('update.available', { latest: info.latest, current: info.current })}{' '}
      <InstallControls info={info} />{' '}
      <button onClick={() => setHidden(true)}>{t('update.later')}</button>
    </div>
  )
}

/** Mục "Giới thiệu" trong Cài đặt: phiên bản, kiểm tra cập nhật, giấy phép (GPL mục 5d). */
export function AboutSection() {
  const { t } = useTranslation()
  const [info, setInfo] = useState<UpdateInfo | null>(null)
  const [checking, setChecking] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.updates().then(setInfo, () => {})
  }, [])

  const check = async () => {
    setChecking(true)
    setError(null)
    try {
      setInfo(await api.updates(true))
    } catch (e) {
      setError(errorText(t, e))
    } finally {
      setChecking(false)
    }
  }

  const repo = info?.repo_url
  const status = (() => {
    if (!info) return null
    if (info.available) return t('update.available', { latest: info.latest, current: info.current })
    if (info.error === 'no_release') return t('update.noRelease')
    if (info.error && info.error !== 'disabled') return t('update.failed', { error: info.error })
    return info.error ? null : t('update.upToDate')
  })()

  return (
    <section className="about">
      <h3>{t('about.title')}</h3>
      <p>
        <strong>{t('about.version', { version: info?.current ?? '' })}</strong>{' '}
        <button disabled={checking} onClick={() => void check()}>
          {checking ? t('update.checking') : t('update.check')}
        </button>
      </p>
      {(status || error) && (
        <p className="muted small">
          {error ?? status} {info?.available && <InstallControls info={info} />}
        </p>
      )}
      {info?.available && info.notes && (
        <details>
          <summary>{t('update.notes')}</summary>
          <pre className="release-notes">{info.notes}</pre>
        </details>
      )}
      <p className="small">{t('about.copyright')}</p>
      <p className="small">{t('about.license')}</p>
      <p className="muted small">{t('about.affiliation')}</p>
      <p className="muted small">{t('about.privacy')}</p>
      <p className="small">
        {repo && (
          <>
            <a href={`${repo}/blob/main/LICENSE`} target="_blank" rel="noreferrer">{t('about.licenseLink')}</a>
            {' · '}
            <a href={info?.current ? `${repo}/tree/v${info.current}` : repo} target="_blank" rel="noreferrer">
              {t('about.sourceLink')}
            </a>
            {' · '}
          </>
        )}
        <a href="/THIRD_PARTY_NOTICES.txt" target="_blank" rel="noreferrer">{t('about.noticesLink')}</a>
      </p>
    </section>
  )
}
