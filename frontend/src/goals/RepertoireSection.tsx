import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { RepertoireSummary, StudyLessonSummary, WeakRepertoireNode } from '../api/types'
import { errorText } from '../lib/errors'
import { moveNumberLabel, numberedLine } from '../lib/game'
import { Stat } from '../lib/Stat'
import { MiniBoard, type MiniArrow } from '../study/MiniBoard'
import { local } from '../study/text'

const FIRST = 4

/** Bài Study dạy đúng khai cuộc này, cùng màu quân. */
function lessonFor(node: WeakRepertoireNode, lessons: StudyLessonSummary[]): StudyLessonSummary | undefined {
  return lessons.find((l) =>
    l.openings.some((o) => o.color === node.color && o.families.some((f) => node.opening?.startsWith(f))),
  )
}

function WeakMove({ node, lessons, onChanged }: { node: WeakRepertoireNode; lessons: StudyLessonSummary[]; onChanged: () => void }) {
  const { t, i18n } = useTranslation()
  const [error, setError] = useState<string | null>(null)
  const lesson = lessonFor(node, lessons)
  const pinned = node.user_status === 'pinned'
  const arrows: MiniArrow[] = [{ uci: node.move_uci, tone: 'bad' }]
  if (node.best_uci) arrows.push({ uci: node.best_uci, tone: 'good' })
  const set = (status: 'pinned' | 'removed' | null) => {
    api.setRepertoireStatus(node.id, status).then(onChanged, (e: unknown) => setError(errorText(t, e)))
  }
  const number = moveNumberLabel(node.ply)
  return (
    <li className="rep-card">
      <MiniBoard fen={node.fen} orientation={node.color} arrows={arrows} />
      <div>
        <p className="rep-title">
          <strong>{node.opening ?? t('improve.rep.unknown')}</strong>{' '}
          <span className="pill"><span className={`piece-${node.color}`} />{t(`improve.color.${node.color}`)}</span>
          {pinned && <span className="pill status-pending">{t('improve.pinned')}</span>}
        </p>
        {node.line.length > 0 && <p className="muted small">{numberedLine(node.line)}</p>}
        <dl className="rep-moves">
          <div className="rep-bad">
            <dt>{t('improve.rep.yours')}</dt>
            <dd>{number} {node.move_san}</dd>
            <dd className="muted small">{t('improve.rep.habit', { times: node.times, pct: Math.round(node.share * 100) })}</dd>
          </div>
          <div className="rep-good">
            <dt>{t('improve.rep.engine')}</dt>
            <dd>{node.best_san ? `${number} ${node.best_san}` : '?'}</dd>
            {node.wp_drop !== null && <dd className="muted small">{t('improve.rep.gain', { pct: Math.round(node.wp_drop) })}</dd>}
          </div>
        </dl>
        {node.score !== null && <p className="small">{t('improve.rep.score', { pct: Math.round(node.score * 100) })}</p>}
        {node.examples.length > 0 && (
          <p className="small">
            {t('improve.rep.examples')}{' '}
            {node.examples.map((e, i) => (
              <span key={e.game_id}>
                {i > 0 && ' · '}
                <a href={`#/games/${e.game_id}?ply=${e.ply}`}>
                  {t('improve.rep.example', { opponent: e.opponent ?? '?', date: e.played_at.slice(0, 10) })}
                </a>
              </span>
            ))}
          </p>
        )}
        <div className="study-actions">
          {lesson && (
            <a className="button sm" href={`#/study/${lesson.id}`}>
              {t('study.improveLesson', { title: local(lesson.title, i18n.language) })}
            </a>
          )}
          <button className="sm" title={t('improve.rep.pinHint')} onClick={() => set(pinned ? null : 'pinned')}>
            {t(pinned ? 'improve.unpin' : 'improve.pin')}
          </button>
          <button className="sm" title={t('improve.rep.removeHint')} onClick={() => set('removed')}>{t('improve.removeNode')}</button>
        </div>
        {error && <p className="error">{error}</p>}
      </div>
    </li>
  )
}

/** Repertoire: giải thích nó là gì, tổng quan theo màu quân, rồi từng nước quen dùng đang mất điểm. */
export function RepertoireSection({
  weak,
  summary: s,
  lessons,
  onChanged,
}: {
  weak: WeakRepertoireNode[]
  summary: RepertoireSummary
  lessons: StudyLessonSummary[]
  onChanged: () => void
}) {
  const { t } = useTranslation()
  const [all, setAll] = useState(false)
  const total = s.white + s.black
  return (
    <section>
      <h3>{t('improve.repTitle')}</h3>
      <p className="muted">{t('improve.rep.what', { times: s.min_times, pct: Math.round(s.min_share * 100), move: s.max_move })}</p>
      {total === 0 ? (
        <p>{t('improve.rep.none')}</p>
      ) : (
        <>
          <div className="stats">
            <Stat value={`${s.white} / ${s.black}`} label={t('improve.rep.sides')} />
            <Stat value={s.ok} label={t('improve.rep.ok')} />
            <Stat value={s.weak} label={t('improve.rep.weak')} />
            {s.unchecked > 0 && <Stat value={s.unchecked} label={t('improve.rep.unchecked')} />}
          </div>
          {weak.length === 0 ? (
            <p className="muted">{t('improve.repNone')}</p>
          ) : (
            <>
              <p className="small">{t('improve.rep.how')}</p>
              <ul className="rep-cards">
                {(all ? weak : weak.slice(0, FIRST)).map((n) => (
                  <WeakMove key={n.id} node={n} lessons={lessons} onChanged={onChanged} />
                ))}
              </ul>
              {weak.length > FIRST && (
                <button className="sm" onClick={() => setAll(!all)}>
                  {all ? t('improve.rep.less') : t('improve.rep.more', { n: weak.length - FIRST })}
                </button>
              )}
              <p className="muted small">{t('improve.rep.legend')}</p>
            </>
          )}
        </>
      )}
    </section>
  )
}
