-- 013_metrics_window_index: các truy vấn "ván đã phân tích gần nhất" nhanh khi đã đồng bộ hàng chục nghìn ván.
-- Trước đây chúng quét mọi ván (mỗi dòng mang cả PGN) rồi sắp xếp: ~0,3-0,4 s mỗi lần, một request trang
-- Mục tiêu/Cải thiện gọi nhiều lần. Chỉ mục riêng phần chỉ chứa ván đã phân tích và được tính chỉ số.

-- skills.window_game_ids (cửa sổ chỉ số theo thể thức, nền tảng), plan.progress (đếm ván theo thể thức).
CREATE INDEX idx_games_metrics_window ON games(time_class, platform, played_at DESC, id DESC)
  WHERE counts_for_metrics = 1 AND analysis_status = 'done';

-- mindset.profile (ván gần nhất mọi thể thức).
CREATE INDEX idx_games_metrics_recent ON games(played_at DESC)
  WHERE counts_for_metrics = 1 AND analysis_status = 'done';
