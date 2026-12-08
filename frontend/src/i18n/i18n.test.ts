import { describe, expect, it } from 'vitest'
import en from './en.json'
import vi from './vi.json'

function keys(obj: object, prefix = ''): string[] {
  return Object.entries(obj).flatMap(([k, v]) =>
    typeof v === 'object' && v !== null ? keys(v as object, `${prefix}${k}.`) : [`${prefix}${k}`],
  )
}

describe('i18n', () => {
  it('has the same keys in vi and en', () => {
    expect(keys(vi).sort()).toEqual(keys(en).sort())
  })

  it('keeps chess terms in English in both languages', () => {
    for (const lang of [vi, en]) {
      expect(lang.class.blunder).toBe('blunder')
      expect(lang.comment.blunder.startsWith('Blunder')).toBe(true)
    }
  })
})
