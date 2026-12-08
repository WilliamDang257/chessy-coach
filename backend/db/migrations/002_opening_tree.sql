-- 002_opening_tree: cây khai cuộc gồm cả các thế cờ trung gian của mỗi biến có tên.
-- named = 1: thế cờ có tên trong chess-openings; 0: thế cờ trung gian (mang tên biến gần nhất phía trước).

ALTER TABLE opening_nodes ADD COLUMN named INTEGER NOT NULL DEFAULT 1;
