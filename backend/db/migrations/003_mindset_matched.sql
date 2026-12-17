-- 003_mindset_matched: mọi quy tắc nhãn tư duy đã khớp ở một nước sai, không chỉ nhãn chính.
-- JSON {nhãn: "high"|"medium"} theo thứ tự ưu tiên; NULL khi không quy tắc nào khớp.

ALTER TABLE mistakes ADD COLUMN mindset_matched TEXT;
