import type { TFunction } from 'i18next'
import type { Fact, PieceRef } from '../api/types'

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

/** "Bạn"/"Đối thủ" theo bên của sự kiện; ``own`` là bên đi nước đang được giải thích. */
function who(t: TFunction, side: unknown, isUserMove: boolean): string {
  const own = side === 'own'
  if (isUserMove) return own ? t('explain.you') : t('explain.opponent')
  return own ? t('explain.opponent') : t('explain.you')
}

export function lineText(t: TFunction, fact: Fact): string {
  const san = (fact.pv_san as string[] | undefined) ?? []
  const all = (fact.motifs as string[] | undefined) ?? []
  // "mate" thừa khi đã có "mateInN"
  const motifs = all.filter((m) => !(m === 'mate' && all.some((x) => x.startsWith('mateIn'))))
  const names = motifs.map((m) => t(`motif.${m}`))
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
      params.n = Math.abs(n)
      params.captured = pieceLabel(String(fact.captured), String(fact.to))
      break
    }
    case 'moves_into_attack':
      params.n = Math.abs(Number(fact.see ?? 0))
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
    default:
      params.who = who(t, fact.side, isUserMove)
      params.squares = ((fact.squares as string[] | undefined) ?? []).join(', ')
      params.before = Number(fact.before ?? 0)
      params.after = Number(fact.after ?? 0)
  }
  const text = t(key, params)
  return text === key ? null : text
}
