import type { ReactNode } from 'react'

/**
 * Hiển thị phần Markdown mà AI coach được phép dùng (đoạn văn, tiêu đề, danh sách, **đậm**, *nghiêng*, `mã`) bằng phần tử
 * React, không chèn HTML: nội dung từ model luôn là chữ.
 */
export function Markdown({ text }: { text: string }) {
  const blocks: ReactNode[] = []
  let list: { ordered: boolean; start: number; items: ReactNode[] } | null = null
  let para: string[] = []

  const flush = () => {
    if (para.length) blocks.push(<p key={blocks.length}>{lines(para)}</p>)
    if (list) {
      const items = list.items.map((it, i) => <li key={i}>{it}</li>)
      blocks.push(
        list.ordered ? (
          <ol key={blocks.length} start={list.start}>
            {items}
          </ol>
        ) : (
          <ul key={blocks.length}>{items}</ul>
        ),
      )
    }
    para = []
    list = null
  }

  for (const line of text.split('\n')) {
    const heading = /^#{1,6}\s+(.*)$/.exec(line)
    // "12. Nd4" là nước đi chứ không phải mục danh sách: số thứ tự phải nối tiếp hoặc bắt đầu từ 0/1.
    const item: RegExpExecArray | null = /^\s*(?:([-*•])|(\d{1,2})[.)])\s+(.*)$/.exec(line)
    const number: number | null = item?.[2] ? Number(item[2]) : null
    const next: number = list?.ordered ? list.start + list.items.length : -1
    if (!line.trim()) {
      // Dòng trống giữa các mục không cắt danh sách.
      if (!list) flush()
    } else if (heading) {
      flush()
      blocks.push(
        <p key={blocks.length}>
          <strong>{inline(heading[1])}</strong>
        </p>,
      )
    } else if (item && (number === null || number <= 1 || number === next)) {
      const ordered = number !== null
      if (!list || list.ordered !== ordered) {
        flush()
        list = { ordered, start: number ?? 1, items: [] }
      }
      list.items.push(inline(item[3]))
    } else {
      if (list) flush()
      para.push(line)
    }
  }
  flush()
  return <div className="markdown">{blocks}</div>
}

function lines(rows: string[]): ReactNode[] {
  return rows.flatMap((row, i) => (i ? [<br key={`b${i}`} />, ...inline(row, i)] : inline(row, i)))
}

function inline(text: string, row = 0): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*)/).map((part, i) => {
    const key = `${row}-${i}`
    if (/^\*\*.+\*\*$/.test(part)) return <strong key={key}>{part.slice(2, -2)}</strong>
    if (/^`.+`$/.test(part)) return <code key={key}>{part.slice(1, -1)}</code>
    if (/^\*.+\*$/.test(part)) return <em key={key}>{part.slice(1, -1)}</em>
    return part
  })
}
