import { Chess } from 'chess.js'
import { useState } from 'react'
import { Chessboard } from 'react-chessboard'
import { BOARD_THEME } from '../board/theme'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { CardAnswer, DrillResult, ReviewCard } from '../api/types'
import { errorText } from '../lib/errors'
import { uciSquares } from '../lib/game'

type Step = 'threat' | 'candidates' | 'move' | 'safety' | 'result'
type Arrow = { startSquare: string; endSquare: string; color: string }

const MAX_CANDIDATES = 3

/** Nước hợp lệ từ ô đi → ô đến (phong cấp mặc định hậu); null nếu không hợp lệ. */
function legalUci(fen: string, from: string, to: string): { uci: string; san: string } | null {
  const chess = new Chess(fen)
  try {
    const m = chess.move({ from, to, promotion: 'q' })
    return { uci: `${m.from}${m.to}${m.promotion ?? ''}`, san: m.san }
  } catch {
    return null
  }
}

function afterMove(fen: string, uci: string): string {
  const chess = new Chess(fen)
  const { from, to } = uciSquares(uci)
  chess.move({ from, to, promotion: uci[4] ?? 'q' })
  return chess.fen()
}

function Mark({ ok }: { ok: boolean | null }) {
  const { t } = useTranslation()
  if (ok === null) return <span className="muted">{t('drill.notGraded')}</span>
  return ok ? <span className="ok">✓</span> : <span className="bad">✗</span>
}

/**
 * Chế độ luyện tư duy cho thẻ sai lầm: (1) đối thủ đe dọa gì (vẽ mũi tên bằng hai lần bấm ô), (2) 1–3 nước
 * ứng viên, (3) chọn nước, (4) sau nước đó đối thủ có đòn gì. Backend chấm từng bước bằng phân tích đã lưu.
 */
export function DrillBoard({ card, onDone }: { card: ReviewCard; onDone: (answer: CardAnswer) => void }) {
  const { t } = useTranslation()
  const [step, setStep] = useState<Step>('threat')
  const [from, setFrom] = useState<string | null>(null)
  const [threat, setThreat] = useState<string | null>(null)
  const [candidates, setCandidates] = useState<{ uci: string; san: string }[]>([])
  const [move, setMove] = useState<{ uci: string; san: string } | null>(null)
  const [safety, setSafety] = useState<string | null>(null)
  const [result, setResult] = useState<DrillResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [started] = useState(() => Date.now())

  const fen = step === 'safety' && move ? afterMove(card.fen, move.uci) : card.fen

  const onSquareClick = ({ square }: { square: string }) => {
    if (step === 'result') return
    if (!from) {
      setFrom(square)
      return
    }
    const to = square
    setFrom(null)
    if (to === from) return
    const raw = `${from}${to}`
    if (step === 'threat') setThreat(raw)
    else if (step === 'safety') setSafety(raw)
    else {
      const legal = legalUci(card.fen, from, to)
      if (!legal) return
      if (step === 'candidates') {
        if (candidates.length < MAX_CANDIDATES && !candidates.some((c) => c.uci === legal.uci)) {
          setCandidates([...candidates, legal])
        }
      } else setMove(legal)
    }
  }

  const submit = async (safetyAnswer: string | null) => {
    if (!move) return
    try {
      const seconds = Math.round((Date.now() - started) / 100) / 10
      const out = await api.drill(card.id, {
        threat,
        candidates: candidates.map((c) => c.uci),
        move: move.uci,
        safety: safetyAnswer,
        seconds,
      })
      setResult(out)
      setStep('result')
    } catch (e) {
      setError(errorText(t, e))
    }
  }

  const arrows: Arrow[] = []
  const pending = (uci: string | null, color: string) => {
    if (uci) {
      const { from: a, to: b } = uciSquares(uci)
      arrows.push({ startSquare: a, endSquare: b, color })
    }
  }
  if (step === 'threat') pending(threat, 'rgba(200,0,0,0.8)')
  if (step === 'candidates') candidates.forEach((c) => pending(c.uci, 'rgba(0,90,200,0.7)'))
  if (step === 'move') pending(move?.uci ?? null, 'rgba(0,128,0,0.9)')
  if (step === 'safety') pending(safety, 'rgba(200,0,0,0.8)')
  if (step === 'result' && result) {
    pending(result.steps.move.best, 'rgba(0,128,0,0.9)')
    pending(result.steps.threat.expected, 'rgba(200,0,0,0.6)')
  }
  const squareStyles = from ? { [from]: { background: 'rgba(255,215,0,0.6)' } } : {}

  return (
    <div className="review">
      <div className="board-col">
        <div className="board">
          <Chessboard
            options={{
              ...BOARD_THEME,
              id: 'drill-card',
              position: fen,
              boardOrientation: card.to_move,
              arrows,
              squareStyles,
              allowDragging: false,
              onSquareClick,
            }}
          />
        </div>
      </div>
      <div className="side-col"><section className="card drill">
        <p>
          <strong>{t(`puzzles.toMove.${card.to_move}`)}</strong> · {t('drill.title')}
        </p>
        <ol className="drill-steps">
          <li className={step === 'threat' ? 'current' : ''}>{t('drill.step.threat')}</li>
          <li className={step === 'candidates' ? 'current' : ''}>{t('drill.step.candidates')}</li>
          <li className={step === 'move' ? 'current' : ''}>{t('drill.step.move')}</li>
          <li className={step === 'safety' ? 'current' : ''}>{t('drill.step.safety')}</li>
        </ol>
        {step === 'threat' && (
          <>
            <p className="muted">{t('drill.help.threat')}</p>
            <button disabled={!threat} onClick={() => setStep('candidates')}>{t('drill.next')}</button>{' '}
            <button
              onClick={() => {
                setThreat(null)
                setStep('candidates')
              }}
            >
              {t('drill.noThreat')}
            </button>
          </>
        )}
        {step === 'candidates' && (
          <>
            <p className="muted">{t('drill.help.candidates', { n: MAX_CANDIDATES })}</p>
            <p>{candidates.map((c) => c.san).join(', ') || '—'}</p>
            <button disabled={candidates.length === 0} onClick={() => setStep('move')}>{t('drill.next')}</button>{' '}
            <button className="link" onClick={() => setCandidates([])}>{t('drill.clear')}</button>
          </>
        )}
        {step === 'move' && (
          <>
            <p className="muted">{t('drill.help.move')}</p>
            <p>{move?.san ?? '—'}</p>
            <button disabled={!move} onClick={() => setStep('safety')}>{t('drill.next')}</button>
          </>
        )}
        {step === 'safety' && (
          <>
            <p className="muted">{t('drill.help.safety', { move: move?.san })}</p>
            <button disabled={!safety} onClick={() => void submit(safety)}>{t('drill.check')}</button>{' '}
            <button onClick={() => void submit(null)}>{t('drill.safe')}</button>
          </>
        )}
        {step === 'result' && result && (
          <>
            <ul className="drill-result">
              <li>
                <Mark ok={result.steps.threat.ok} /> {t('drill.step.threat')}{' '}
                <span className="muted">
                  {result.steps.threat.expected_san ? t('drill.threatWas', { san: result.steps.threat.expected_san }) : t('drill.noThreatWas')}
                </span>
              </li>
              <li>
                <Mark ok={result.steps.candidates.ok} /> {t('drill.step.candidates')}{' '}
                <span className="muted">{t('drill.goodMoves', { list: result.steps.candidates.good_san.join(', ') })}</span>
              </li>
              <li>
                <Mark ok={result.steps.move.ok} /> {t('drill.step.move')}{' '}
                <span className="muted">{t('drill.best', { san: result.steps.move.best_san })}</span>
              </li>
              <li>
                <Mark ok={result.steps.safety.ok} /> {t('drill.step.safety')}{' '}
                {result.steps.safety.expected_san && (
                  <span className="muted">{t('drill.replyWas', { san: result.steps.safety.expected_san })}</span>
                )}
              </li>
            </ul>
            <button className="primary" onClick={() => onDone(result.card)}>{t('review.next')}</button>
          </>
        )}
        {error && <p className="error">{error}</p>}
      </section></div>
    </div>
  )
}
