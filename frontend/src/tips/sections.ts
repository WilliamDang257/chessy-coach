// Thứ tự nhóm và mục của trang Mẹo & thuật ngữ; nội dung ở i18n (tips.sections, tips.terms).
export const TIP_SECTIONS: { id: string; terms: string[] }[] = [
  { id: 'engine', terms: ['eval', 'winprob', 'wp_drop', 'depth', 'line', 'evalbar'] },
  { id: 'classes', terms: ['best', 'good', 'inaccuracy', 'mistake', 'blunder', 'missed_tactic', 'decided', 'thresholds'] },
  { id: 'games', terms: ['phases', 'eco', 'left_theory', 'time_class', 'counts', 'auto_analysis', 'status'] },
  { id: 'explain', terms: ['layers', 'refutation', 'material_points', 'hanging', 'threat', 'pieces'] },
  { id: 'positional', terms: ['mobility', 'isolated', 'doubled', 'passed', 'islands', 'outpost', 'king_shield', 'open_file', 'bishop_pair', 'castled'] },
  { id: 'motifs', terms: ['m_mate', 'm_backRankMate', 'm_smotheredMate', 'm_doubleCheck', 'm_fork', 'm_pin', 'm_skewer', 'm_discoveredAttack', 'm_capturingDefender', 'm_hangingPiece', 'm_promotion', 'm_source'] },
  { id: 'mindset', terms: ['mindset_about', 'l_no_threat_check', 'l_no_blunder_check', 'l_no_cct', 'l_rushed', 'l_greedy', 'l_no_plan', 'l_let_go', 'l_time_panic', 'l_miscalculation'] },
  { id: 'howto', terms: ['h_navigate', 'h_mistakes', 'h_retry', 'h_live', 'h_sync'] },
]
