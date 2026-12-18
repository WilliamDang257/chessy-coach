import { beforeAll, describe, expect, it } from 'vitest'
import i18n from '../i18n'
import { lineText, pieceLabel, renderFact } from './explain'

describe('explain facts', () => {
  beforeAll(async () => {
    await i18n.changeLanguage('en')
  })
  const t = i18n.t.bind(i18n)

  it('labels pieces with figurines', () => {
    expect(pieceLabel('N', 'f3')).toBe('♘f3')
    expect(pieceLabel('q', 'd8')).toBe('♛d8')
  })

  it('renders direct facts', () => {
    expect(renderFact(t, { type: 'check', piece: 'N', from: 'b5', to: 'c7' }, true)).toBe('♘c7 gives check.')
    expect(
      renderFact(t, { type: 'attacks', piece: 'N', from: 'b5', to: 'c7', target: { piece: 'r', square: 'a8' } }, true),
    ).toBe('♘c7 attacks ♜a8.')
    expect(renderFact(t, { type: 'capture', piece: 'Q', from: 'e1', to: 'e5', captured: 'p', see: -8 }, true)).toBe(
      '♕e5 takes ♟e5 but the exchange loses about 8 points.',
    )
    expect(
      renderFact(t, { type: 'leaves_hanging', piece: 'Q', from: 'd1', to: 'h5', target: { piece: 'N', square: 'd4' } }, true),
    ).toBe('After this move ♘d4 is left hanging.')
  })

  it('names the side relative to the user', () => {
    const fact = { type: 'king_shield_weakened', side: 'own', before: 3, after: 2 }
    expect(renderFact(t, fact, true)).toBe('The pawn shield of your king drops from 3 to 2.')
    expect(renderFact(t, fact, false)).toBe("The pawn shield of the opponent's king drops from 3 to 2.")
    expect(renderFact(t, { type: 'doubled_pawns_gained', side: 'opponent', squares: ['c6', 'c7'] }, true)).toBe(
      'Opponent: new doubled pawns on c6, c7.',
    )
  })

  it('renders lines with motif names kept in English', () => {
    const line = { type: 'refutation_line', pv_san: ['Qxf7#'], pv_uci: ['h5f7'], motifs: ['mate', 'mateIn1'] }
    expect(lineText(t, line)).toBe('Qxf7# (mate in 1)')
    expect(renderFact(t, line, true)).toBe('The opponent punishes with: Qxf7# (mate in 1)')
  })

  it('skips unknown fact types', () => {
    expect(renderFact(t, { type: 'brand_new_fact' }, true)).toBeNull()
  })

  it('has every fact template in both languages', () => {
    const vi = i18n.getResource('vi', 'translation', 'explain.fact') as Record<string, string>
    const en = i18n.getResource('en', 'translation', 'explain.fact') as Record<string, string>
    expect(Object.keys(vi).sort()).toEqual(Object.keys(en).sort())
  })
})
