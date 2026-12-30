-- 020_drop_threat_label: bỏ nhãn tư duy no_threat_check. Sai lầm mang nhãn này chuyển sang nhãn kế tiếp đã khớp
-- (mindset_matched xếp theo thứ tự ưu tiên), không còn nhãn nào thì để trống.

-- Phản hồi của người dùng gắn với nhãn bị bỏ không còn ý nghĩa; ghi chú (mindset_user_note) giữ nguyên.
UPDATE mistakes SET mindset_feedback = NULL, mindset_user_label = NULL
  WHERE mindset_user_label = 'no_threat_check'
     OR (mindset = 'no_threat_check' AND mindset_feedback IN ('confirm', 'reject'));

UPDATE mistakes SET mindset_matched = json_remove(mindset_matched, '$.no_threat_check')
  WHERE json_extract(mindset_matched, '$.no_threat_check') IS NOT NULL;
UPDATE mistakes SET mindset_matched = NULL WHERE mindset_matched = '{}';

UPDATE mistakes SET
    mindset = (SELECT key FROM json_each(mindset_matched) ORDER BY id LIMIT 1),
    mindset_confidence = CASE
      WHEN mindset_matched IS NULL THEN NULL
      WHEN (SELECT COUNT(*) FROM json_each(mindset_matched)) = 1
        THEN (SELECT value FROM json_each(mindset_matched))
      ELSE 'medium' END
  WHERE mindset = 'no_threat_check';
