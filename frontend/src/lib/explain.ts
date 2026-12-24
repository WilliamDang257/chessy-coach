import type { TFunction } from 'i18next'
import type { ExplainLine, Explanation, Fact, PieceRef } from '../api/types'

// Ký hiệu quân dạng hình (không phụ thuộc ngôn ngữ): chữ hoa = Trắng, chữ thường = Đen.
const FIGURINE: Record<string, string> = {
  K: '♔', Q: '♕', R: '♖', B: '♗', N: '♘', P: '♙',
  k: '♚', q: '♛', r: '♜', b: '♝', n: '♞', p: '♟',
}

export function pieceLabel(piece: string, square: string): string {
  return `${FIGURINE[piece] ?? piece}${square}`
}

function ref(value: unknown): string {
  const r = value as PieceRef | undefined
  return r ? pieceLabel(r.piece, r.square) : '?'
}

/** Sự kiện thuộc về người dùng? ``own`` là bên đi nước đang được giải thích. */
function isUser(side: unknown, isUserMove: boolean): boolean {
  return (side === 'own') === isUserMove
}

/** Tên các motif của một biến (bỏ "mate" thừa khi đã có "mateInN"). */
export function lineMotifNames(t: TFunction, fact: Fact): string[] {
  const all = (fact.motifs as string[] | undefined) ?? []
  return all.filter((m) => !(m === 'mate' && all.some((x) => x.startsWith('mateIn')))).map((m) => t(`motif.${m}`))
}

export function lineText(t: TFunction, fact: Fact): string {
  const san = ((fact.pv_san ?? fact.san) as string[] | undefined) ?? []
  const names = lineMotifNames(t, fact)
  return names.length ? `${san.join(' ')} (${names.join(', ')})` : san.join(' ')
}

/** Một sự kiện → câu theo mẫu i18n. Sự kiện lạ (backend mới hơn UI) trả null để bỏ qua. */
export function renderFact(t: TFunction, fact: Fact, isUserMove: boolean): string | null {
  const piece = typeof fact.piece === 'string' ? pieceLabel(fact.piece, String(fact.to ?? '')) : ''
  let key = `explain.fact.${fact.type}`
  const params: Record<string, string | number> = { piece }
  switch (fact.type) {
    case 'capture': {
      const n = Number(fact.see ?? 0)
      key = n > 0 ? 'explain.fact.capture_gain' : n < 0 ? 'explain.fact.capture_loss' : 'explain.fact.capture_even'
      if (n < 0 && fact.by) key = 'explain.fact.capture_loss_by'
      params.n = Math.abs(n)
      params.captured = pieceLabel(String(fact.captured), String(fact.to))
      params.by = ref(fact.by)
      break
    }
    case 'moves_into_attack':
      params.n = Math.abs(Number(fact.see ?? 0))
      if (fact.by) key = 'explain.fact.moves_into_attack_by'
      params.by = ref(fact.by)
      break
    case 'passed_pawn_advanced':
      params.from = String(fact.from)
      params.to = String(fact.to)
      params.n = Number(fact.to_promotion ?? 0)
      params.who = isUser(fact.side, isUserMove) ? t('explain.you') : t('explain.opponent')
      break
    case 'unstoppable_pawn':
    case 'unstoppable_pawn_lost':
      params.square = String(fact.square)
      params.n = Number(fact.promotes_in ?? 0)
      key = `explain.fact.${fact.type}_${isUser(fact.side, isUserMove) ? 'you' : 'opponent'}`
      break
    case 'attacks':
    case 'leaves_hanging':
    case 'defends':
      params.target = ref(fact.target)
      break
    case 'refutation_line':
    case 'best_line':
      params.line = lineText(t, fact)
      break
    case 'file_opened':
      params.files = ((fact.files as string[]) ?? []).join(', ')
      break
    default: {
      const mine = isUser(fact.side, isUserMove)
      params.who = mine ? t('explain.you') : t('explain.opponent')
      params.whom = mine ? t('explain.youLower') : t('explain.opponentLower')
      params.whose = mine ? t('explain.yours') : t('explain.opponents')
      params.squares = ((fact.squares as string[] | undefined) ?? []).join(', ')
      params.before = Number(fact.before ?? 0)
      params.after = Number(fact.after ?? 0)
    }
  }
  const text = t(key, params)
  return text === key ? null : text
}

/** Một mục kế hoạch: nước quân ("♙e3 → e2") hoặc ý tưởng theo mã. */
export function planText(t: TFunction, item: { piece?: string; target?: string; capture?: boolean; idea?: string; files?: string[]; squares?: string[] }, userIsWhite: boolean): string | null {
  if (item.piece && item.target) {
    // Mã quân luôn viết hoa (ví dụ "Pe3"); đổi sang hình theo màu của người dùng.
    const letter = item.piece[0]
    const symbol = userIsWhite ? letter : letter.toLowerCase()
    return `${pieceLabel(symbol, item.piece.slice(1))} ${item.capture ? '×' : '→'} ${item.target}`
  }
  if (item.idea) {
    const key = `explain.idea.${item.idea}`
    const text = t(key, { files: (item.files ?? []).join(', '), squares: (item.squares ?? []).join(', ') })
    return text === key ? null : text
  }
  return null
}

export function asFact(line: ExplainLine): Fact {
  return { type: 'line', ...line }
}

// Sự kiện trực tiếp/thế cờ đáng đưa lên câu tóm tắt của một nước sai, theo thứ tự ưu tiên.
const KEY_FACTS = ['moves_into_attack', 'leaves_hanging', 'capture', 'unstoppable_pawn_lost', 'king_shield_weakened']

/** Mục 1 của mẫu giải thích: một câu quan trọng nhất, ghép từ dữ liệu đã có (không viết lời chung chung). */
/** `fmtLine`: cách chèn một biến vào câu (mặc định: chữ thường; ExplainPanel chèn mã chỗ để thay bằng nút). */
export function explainSummary(
  t: TFunction,
  data: Explanation,
  isUser: boolean,
  fmtLine: (line: ExplainLine, kind: 'missed' | 'refutation') => string = (l) => lineText(t, asFact(l)),
): string | null {
  const variant = data.presentation.variant
  if (variant === 'theory') {
    return data.opening ? t('explain.summary.theory', { name: data.opening.name, eco: data.opening.eco }) : null
  }
  if (variant === 'good') return t('explain.summary.good', { move: data.move.san })
  if (variant === 'mistake' || variant === 'missed_tactic') {
    const facts = [...(data.layers.direct ?? []), ...(data.layers.positional?.deltas ?? [])]
    for (const type of KEY_FACTS) {
      const f = facts.find((x) => x.type === type && (type !== 'capture' || Number(x.see ?? 0) < 0))
      const text = f && renderFact(t, f, isUser)
      if (text) return text
    }
    const tac = data.layers.tactical
    if (variant === 'missed_tactic' && tac?.missed) {
      return t('explain.summary.missed', { line: fmtLine(tac.missed, 'missed') })
    }
    if (tac?.refutation) return t('explain.summary.refuted', { line: fmtLine(tac.refutation, 'refutation') })
  }
  return null
}
