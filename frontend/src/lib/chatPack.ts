import type { TFunction } from 'i18next'
import type { ChatPack, ChatPackMove, Fact } from '../api/types'
import { asFact, explainSummary, lineText, planText, renderFact } from './explain'
import { moveNumberLabel } from './game'

/**
 * Dựng gói dữ liệu ván (GET /games/{id}/chat-pack) thành markdown để dán vào chat AI bất kỳ, không cần MCP hay
 * API key. Mọi con số lấy nguyên từ backend (Stockfish); văn bản theo ngôn ngữ của giao diện, dùng chung bộ
 * diễn đạt sự kiện với bảng Giải thích để hai nơi nói giống nhau.
 */
export function renderChatPack(t: TFunction, pack: ChatPack): string {
  const g = pack.game
  const userIsWhite = g.color === 'white'
  const out: string[] = []
  out.push(`# ${t(pack.scope === 'move' ? 'chatPack.titleMove' : 'chatPack.title', { id: pack.game_id, move: moveTitle(pack.moves[0]) })}`)
  out.push('', `## ${t('chatPack.instructions')}`, '', pack.instructions, '', t('chatPack.voice'))

  out.push('', `## ${t('chatPack.info')}`, '')
  const tc = g.time_control ? ` (${g.time_control})` : ''
  out.push(`- ${t('chatPack.played', { platform: g.platform, date: g.played_at.slice(0, 10), timeClass: g.time_class + tc })}`)
  out.push(
    `- ${t('chatPack.players', {
      color: t(`import.${g.color}`),
      user: player(g.players.user),
      opponent: player(g.players.opponent),
    })}`,
  )
  out.push(`- ${t('chatPack.result', { result: t(`result.${g.result}`), termination: g.termination ?? '?' })}`)
  if (g.opening.name || g.opening.eco) {
    const left = g.opening.left_theory_at_ply
    out.push(
      `- ${t('chatPack.opening', { eco: g.opening.eco ?? '', name: g.opening.name ?? '' })}` +
        (left ? ` · ${t('game.leftTheory', { move: moveNumberLabel(left) })}` : ''),
    )
  }
  if (g.analysis_status !== 'done') {
    out.push(`- ${t('chatPack.notAnalyzed')}`)
  } else if (pack.scope === 'game') {
    const loss = g.user_wp_loss_by_phase
    if (loss && g.weakest_phase) {
      const phases = (['opening', 'middlegame', 'endgame'] as const)
        .map((p) => `${t(`game.phase.${p}`)} ${loss[p]}`)
        .join(', ')
      out.push(`- ${t('chatPack.weakest', { phase: t(`game.phase.${g.weakest_phase}`), phases })}`)
    }
    if (g.user_best_position) {
      out.push(`- ${t('chatPack.bestPosition', { move: g.user_best_position.number, wp: g.user_best_position.user_win_pct })}`)
    }
  }

  out.push('', '## PGN', '', '```', pack.pgn.trim(), '```')

  if (pack.scope === 'game' && g.eval_curve?.length) {
    const curve = g.eval_curve.map(([ply, cp]) => `${moveNumberLabel(ply)} ${pawns(cp)}`).join(' · ')
    out.push('', `## ${t('chatPack.evalCurve')}`, '', curve)
  }

  if (pack.scope === 'game' && g.turning_points?.length) {
    out.push('', `## ${t('chatPack.turningPoints')}`, '')
    out.push(`| ${t('chatPack.colMove')} | ${t('chatPack.colBy')} | ${t('chatPack.colPlayed')} | ${t('chatPack.colBest')} | ${t('chatPack.colClass')} | ${t('chatPack.colDrop')} |`)
    out.push('|---|---|---|---|---|---|')
    for (const tp of g.turning_points) {
      const motif = tp.motif ? ` (${t(`motif.${tp.motif}`, tp.motif)})` : ''
      out.push(
        `| ${tp.number} | ${t(tp.by === 'user' ? 'explain.byUser' : 'explain.byOpponent')} | ${tp.san} | ${tp.best_san} | ${t(`class.${tp.class}`)}${motif} | ${tp.wp_drop} |`,
      )
    }
  }

  if (pack.moves.length) {
    out.push('', `## ${t(pack.scope === 'move' ? 'chatPack.movesOne' : 'chatPack.moves')}`)
    for (const m of pack.moves) out.push('', ...renderMove(t, m, userIsWhite))
  } else if (pack.scope === 'game' && g.analysis_status === 'done') {
    out.push('', `## ${t('chatPack.moves')}`, '', t('chatPack.noMistakes'))
  }

  if (pack.suggested_questions?.length) {
    out.push('', `## ${t('chatPack.questions')}`, '')
    pack.suggested_questions.forEach((q, i) => out.push(`${i + 1}. ${q.text}`))
  }
  return out.join('\n') + '\n'
}

function moveTitle(m: ChatPackMove | undefined): string {
  return m ? `${m.move.number} ${m.move.san}` : ''
}

function player(p: { name: string | null; elo: number | null }): string {
  return `${p.name ?? '?'}${p.elo ? ` (${p.elo})` : ''}`
}

/** Centipawn → tốt, có dấu: 150 → "+1.5". */
function pawns(cp: number): string {
  const v = (cp / 100).toFixed(1)
  return cp > 0 ? `+${v}` : v
}

function clock(ms: number): string {
  const s = Math.floor(ms / 1000)
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** Một mục: một dòng nếu chỉ có một ý, danh sách con nếu nhiều ý; không có ý nào thì bỏ hẳn. */
function section(title: string, items: string[]): string[] {
  if (!items.length) return []
  if (items.length === 1) return [`- **${title}:** ${items[0]}`]
  return [`- **${title}:**`, ...items.map((i) => `  - ${i}`)]
}

/** Một nước theo mẫu move_explanation_v1: chỉ các mục backend đã chọn trong ``presentation.sections``. */
function renderMove(t: TFunction, m: ChatPackMove, userIsWhite: boolean): string[] {
  const isUser = m.by === 'user'
  const shown = new Set(m.presentation.sections)
  const facts = (list: Fact[] | undefined, mine: boolean) =>
    (list ?? []).map((f) => renderFact(t, f, mine)).filter((s): s is string => !!s)
  const tac = m.layers.tactical

  const head = [
    `${m.move.number} ${m.move.san}`,
    t(isUser ? 'explain.byUser' : 'explain.byOpponent'),
    m.class ? t(`class.${m.presentation.variant === 'missed_tactic' ? 'missed_tactic' : m.class}`) : null,
    t(`game.phase.${m.phase}`),
  ].filter(Boolean)
  const out = [`### ${head.join(' · ')}`, '']
  if (m.wp_before != null && m.wp_after != null) {
    out.push(`- ${t('explain.wp', { before: m.wp_before, after: m.wp_after })}`)
  }
  out.push(`- ${t('chatPack.fen')}: \`${m.fen_before}\``)
  if (m.clock_ms != null) out.push(`- ${t('chatPack.clock', { time: clock(m.clock_ms) })}`)
  if (!m.analyzed) out.push(`- ${t('explain.notAnalyzed')}`)

  const sum = shown.has(1) ? explainSummary(t, m, isUser) : null
  if (sum) out.push(...section(t('chatPack.summary'), [sum]))
  if (shown.has(2)) out.push(...section(t('explain.section.direct'), facts(m.layers.direct, isUser)))
  if (shown.has(3) && tac) {
    const lines = (['refutation', 'missed', 'proof'] as const).flatMap((k) => {
      const line = tac[k]
      const name = k === 'refutation' && !isUser ? 'refutationReply' : k
      return line ? [t(`explain.line.${name}`, { line: lineText(t, asFact(line)) })] : []
    })
    out.push(...section(t(`explain.section.${m.presentation.variant === 'missed_tactic' ? 'missed' : 'tactical'}`), lines))
  }
  if (shown.has(4) && m.best_lines) {
    const lines = m.best_lines.map((l) => l.san.join(' ') + (l.wp != null ? ` (${t('explain.wpOne', { wp: l.wp })})` : ''))
    out.push(...section(t(isUser ? 'explain.section.best' : 'explain.section.bestReply'), lines))
  }
  if (shown.has(5) && m.layers.comparison) {
    const c = m.layers.comparison
    out.push(...section(t('explain.section.comparison'), facts([...c.best_direct, ...c.best_positional], true)))
  }
  if (shown.has(6)) out.push(...section(t('explain.section.positional'), facts(m.layers.positional?.deltas, isUser)))
  if (shown.has(7)) {
    const plan = (m.layers.plan ?? []).map((p) => planText(t, p, userIsWhite)).filter((s): s is string => !!s)
    out.push(...section(t('chatPack.plan'), plan))
  }
  if (shown.has(8)) {
    out.push(...section(t('explain.section.principle'), (m.layers.principle ?? []).map((p) => t(`explain.principle.${p.id}`))))
  }
  if (m.user_note?.text || m.user_note?.intent) {
    const n = m.user_note
    const meta = [n.intent && t(`notes.intent.${n.intent}`, n.intent), n.confidence && t(`notes.confidence.${n.confidence}`, n.confidence)]
      .filter(Boolean)
      .join(', ')
    out.push(...section(t('chatPack.userNote'), [`${meta ? `(${meta}) ` : ''}${n.text ? `“${n.text}”` : ''}`.trim()]))
  }
  if (shown.has(9) && m.mindset) {
    const ms = m.mindset
    const items = [
      ms.phrasing && t('chatPack.hypothesis', { text: ms.phrasing, confidence: ms.confidence ?? '?' }),
      ms.question && t('explain.question', { text: ms.question }),
      ms.habit && t('explain.habit', { text: ms.habit }),
    ].filter((s): s is string => !!s)
    out.push(...section(t(isUser ? 'explain.section.mindset' : 'explain.section.askNow'), items))
  }
  if (shown.has(10) && m.training) {
    const items = [
      m.training.retry_ply != null && t('chatPack.retry', { move: moveNumberLabel(m.training.retry_ply) }),
      m.training.puzzle_themes.length > 0 &&
        t('explain.puzzles', { themes: m.training.puzzle_themes.map((x) => t(`motif.${x}`, x)).join(', ') }),
    ].filter((s): s is string => !!s)
    out.push(...section(t('explain.section.training'), items))
  }
  if (shown.has(11) && m.source) {
    out.push(
      `- ${t(m.source.lines_depth ? 'explain.sourceLines' : 'explain.source', {
        engine: m.source.engine,
        depth: m.source.depth,
        lines: m.source.lines_depth,
      })}`,
    )
  }
  return out
}
