// Thứ tự nhóm và mục của trang Mẹo & thuật ngữ; nội dung ở i18n (tips.sections, tips.terms).
export interface TipSection {
  id: string
  icon: 'review' | 'engine' | 'target' | 'games' | 'improve' | 'study' | 'benchmarks' | 'puzzles' | 'quiz' | 'tips' | 'goals'
  /** Trang của app liên quan nhất tới nhóm này. */
  page?: 'games' | 'improve' | 'study' | 'puzzles' | 'review' | 'profile'
  terms: string[]
}

export const TIP_SECTIONS: TipSection[] = [
  { id: 'start', icon: 'tips', terms: ['s_first', 's_daily', 's_afterloss'] },
  { id: 'howto', icon: 'games', page: 'games', terms: ['h_navigate', 'h_mistakes', 'h_retry', 'h_live', 'h_sync', 'h_filter', 'h_quiz', 'h_ai'] },
  { id: 'training', icon: 'improve', page: 'improve', terms: ['t_benchmark', 't_gap', 't_plan', 't_repertoire', 't_card', 't_fsrs', 't_puzzle_elo', 't_study', 't_drill'] },
  { id: 'engine', icon: 'engine', terms: ['eval', 'winprob', 'wp_drop', 'depth', 'line', 'evalbar'] },
  { id: 'classes', icon: 'target', terms: ['best', 'good', 'inaccuracy', 'mistake', 'blunder', 'missed_tactic', 'decided', 'thresholds'] },
  { id: 'games', icon: 'review', page: 'games', terms: ['phases', 'eco', 'left_theory', 'time_class', 'counts', 'auto_analysis', 'status'] },
  { id: 'explain', icon: 'quiz', terms: ['layers', 'refutation', 'material_points', 'hanging', 'threat', 'pieces'] },
  { id: 'mindset', icon: 'goals', page: 'review', terms: ['mindset_about', 'l_no_blunder_check', 'l_no_cct', 'l_rushed', 'l_greedy', 'l_no_plan', 'l_let_go', 'l_time_panic', 'l_miscalculation'] },
  { id: 'openings', icon: 'study', page: 'study', terms: ['o_open', 'o_gambit', 'o_fianchetto', 'o_transposition', 'o_tempo'] },
  { id: 'strategy', icon: 'benchmarks', page: 'study', terms: ['p_initiative', 'p_break', 'p_minority', 'p_space', 'p_exchange', 'p_prophylaxis'] },
  { id: 'positional', icon: 'benchmarks', terms: ['mobility', 'isolated', 'p_iqp', 'doubled', 'p_backward', 'passed', 'islands', 'outpost', 'king_shield', 'open_file', 'bishop_pair', 'castled'] },
  { id: 'motifs', icon: 'puzzles', page: 'puzzles', terms: ['m_mate', 'm_backRankMate', 'm_smotheredMate', 'm_doubleCheck', 'm_fork', 'm_pin', 'm_skewer', 'm_discoveredAttack', 'm_capturingDefender', 'm_deflection', 'm_attraction', 'm_intermezzo', 'm_hangingPiece', 'm_trappedPiece', 'm_sacrifice', 'm_quietMove', 'm_promotion', 'm_source'] },
  { id: 'endgame', icon: 'study', page: 'study', terms: ['e_opposition', 'e_zugzwang', 'e_square', 'e_lucena', 'e_philidor', 'e_behind', 'e_tablebase'] },
]
