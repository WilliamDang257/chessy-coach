import { useTranslation } from 'react-i18next'
import { formatScore } from '../lib/evaluation'
import type { LiveState } from './useLiveAnalysis'

export function AnalysisPanel({ state }: { state: LiveState }) {
  const { t } = useTranslation()
  if (state.status === 'idle') return null
  return (
    <section className="analysis-panel" aria-label={t('analysis.title')}>
      {state.status === 'connecting' && <p className="muted">{t('analysis.connecting')}</p>}
      {state.status === 'error' && <p className="error">{t('analysis.engineError', { message: state.message })}</p>}
      {state.status === 'game_over' && <p>{t('analysis.gameOver', { result: state.result })}</p>}
      {state.status === 'lines' && (
        <>
          <p className="muted">{t('analysis.depth', { depth: state.depth })}</p>
          <ol className="lines">
            {state.lines.map((l) => (
              <li key={l.rank}>
                <strong className="score">{formatScore({ cp: l.cp, mate: l.mate })}</strong>{' '}
                <span className="pv">{l.pv_san.slice(0, 8).join(' ')}</span>
              </li>
            ))}
          </ol>
        </>
      )}
    </section>
  )
}
