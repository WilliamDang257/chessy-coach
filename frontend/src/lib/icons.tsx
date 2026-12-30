/** Biểu tượng nét mảnh (24×24, theo màu chữ) cho thanh điều hướng và nút. */
const PATHS: Record<string, string[]> = {
  games: ['M4 4h16v16H4z', 'M4 12h16', 'M12 4v16', 'M4 8h4M12 8h4M8 16h4M16 16h4'],
  profile: ['M12 4a4 4 0 1 0 0 8a4 4 0 1 0 0-8z', 'M4 21c0-4 3.6-7 8-7s8 3 8 7'],
  goals: ['M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18z', 'M12 7a5 5 0 1 0 0 10a5 5 0 1 0 0-10z', 'M12 11a1 1 0 1 0 0 2a1 1 0 1 0 0-2z'],
  improve: ['M3 17l6-6l4 4l8-8', 'M15 7h6v6'],
  benchmarks: ['M3 21h18', 'M6 21V13', 'M10 21V9', 'M14 21V11', 'M18 21V5'],
  puzzles: ['M13 2L4 14h7l-1 8l9-12h-7z'],
  study: ['M12 6c-2-1.6-5-2-9-2v14c4 0 7 .4 9 2c2-1.6 5-2 9-2V4c-4 0-7 .4-9 2z', 'M12 6v14'],
  review: ['M3 12a9 9 0 1 0 3-6.7L3 8', 'M3 3v5h5'],
  tips: ['M9 18h6', 'M10 21h4', 'M12 3a6 6 0 0 0-3.5 10.9V16h7v-2.1A6 6 0 0 0 12 3z'],
  settings: ['M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3', 'M1 14h6M9 8h6M17 16h6'],
  quiz: ['M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18z', 'M9.2 9.3a2.9 2.9 0 1 1 4.2 2.6c-.9.5-1.4 1-1.4 2', 'M12 17h.01'],
  target: ['M12 5a7 7 0 1 0 0 14a7 7 0 1 0 0-14z', 'M12 2v5M12 17v5M2 12h5M17 12h5'],
  back: ['M15 18l-6-6l6-6'],
  collapse: ['M4 4h16v16H4z', 'M9 4v16', 'M16 9l-3 3l3 3'],
  expand: ['M4 4h16v16H4z', 'M9 4v16', 'M13 9l3 3l-3 3'],
  flip: ['M7 4v16', 'M3 8l4-4l4 4', 'M17 20V4', 'M13 16l4 4l4-4'],
  engine: ['M4 19h16', 'M4 15l4-5l4 3l5-7l3 4'],
  refresh: ['M20 11a8 8 0 1 0-2.3 5.7', 'M20 4v7h-7'],
  star: ['M12 3l2.8 5.7l6.2.9l-4.5 4.4l1.1 6.2L12 17.3l-5.6 2.9l1.1-6.2L3 9.6l6.2-.9z'],
}

export function Icon({ name, size = 20 }: { name: keyof typeof PATHS; size?: number }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" width={size} height={size} aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      {PATHS[name].map((d) => (
        <path key={d} d={d} />
      ))}
    </svg>
  )
}
