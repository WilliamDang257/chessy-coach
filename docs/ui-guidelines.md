# Quy ước giao diện (UI)

Một trang, đủ để thêm màn hình mới mà không phải nghĩ lại về style. Mọi giá trị nằm trong biến CSS ở đầu `frontend/src/index.css`; không viết mã màu hay cỡ chữ trực tiếp trong component.

## Định hướng: "Graphite & Teal"

- **Bàn cờ là nhân vật chính.** Phần còn lại tối, trung tính, ít trang trí, để mắt dồn vào bàn cờ và số liệu.
- **Một màu nhấn duy nhất (teal `--accent`)**, chỉ dùng cho: hành động chính, mục đang chọn, liên kết, tiến độ. Không dùng để trang trí.
- **Màu phân loại nước có nghĩa cố định** (`--blunder`, `--mistake`, `--inaccuracy`, `--missed`, `--ok`): chỉ dùng cho đánh giá nước đi và kết quả, không dùng cho nút hay khung.
- **Bản sắc riêng:** không dùng bảng màu, nút hay bố cục giống Chess.com hoặc Lichess (xem mục Rủi ro trong `Chess_coach_app_description.md`).
- **Gọn:** không thêm thư viện UI. Component dùng chung chỉ có `Dialog`/`ConfirmDialog` (`lib/Dialog.tsx`) và `Icon` (`lib/icons.tsx`); còn lại là class CSS.

## Giao diện sáng

Cài đặt → Giao diện: **Tối** (mặc định) · **Sáng** · **Theo hệ thống**. Lựa chọn lưu ở `settings.theme`; `lib/theme.ts` đặt `data-theme="light|dark"` trên `<html>` (bản đệm trong localStorage để trang mở ra đúng màu ngay).

- Giao diện sáng chỉ đổi **giá trị** token trong khối `:root[data-theme='light']`, không thêm class riêng. Component mới không cần làm gì thêm nếu chỉ dùng biến.
- Giữ nguyên ở cả hai giao diện: màu ô cờ, thanh eval và nền biểu đồ tỷ lệ thắng (nghĩa Trắng/Đen), thang chất lượng `--q-*`.
- Màu phân loại nước (`--blunder`…`--ok`) và teal được làm sẫm hơn trong giao diện sáng để chữ màu đọc được trên nền trắng.
- Màu lỗi/phá hủy đi qua `--error-text`, `--error-text-strong`, `--danger-text`, `--error-soft`, `--error-line`; không viết mã đỏ trực tiếp.

## Token

| Nhóm | Biến | Dùng cho |
|---|---|---|
| Bề mặt | `--bg` → `--surface` → `--surface-2` → `--surface-3` | nền trang → thẻ → điều khiển → hover |
| Viền | `--border`, `--border-strong` | viền thẻ / viền khi hover, hộp thoại |
| Chữ | `--text`, `--text-muted`, `--text-faint` | nội dung / phụ, nhãn / chú thích, số thứ tự |
| Nhấn | `--accent`, `--accent-soft`, `--accent-line`, `--link` | nút chính / nền trạng thái bật / viền trạng thái bật / liên kết |
| Cỡ chữ | `--fs-xs` 12 · `--fs-sm` 13 · `--fs-md` 15 · `--fs-lg` 16 · `--fs-xl` 21 | nhãn bảng · nút, phụ · thân · tiêu đề thẻ · tiêu đề trang |
| Khoảng cách | `--sp-1`…`--sp-5` = 4 · 8 · 12 · 16 · 24 px | mọi margin/padding/gap |

Độ đậm chỉ có 400 (thân), 600 (nhãn, nút, tiêu đề thẻ), 700 (tiêu đề trang). Số liệu dùng `tabular-nums` (mặc định cho `td`).

## Component

**Nút.** Một vùng (trang, thẻ, hộp thoại) có tối đa **một** `.primary`.

| Class | Khi nào |
|---|---|
| (mặc định) | hành động phụ |
| `.primary` | hành động chính của vùng |
| `.ghost` | thao tác trên thanh công cụ, ít quan trọng (Lật bàn cờ, Phân tích lại) |
| `.toggle` + `aria-pressed` | nút bật/tắt (Bật phân tích) |
| `.danger` / `.danger.solid` | hành động phá hủy / nút xác nhận phá hủy trong hộp thoại |
| `.link` | hành động nằm trong câu chữ |
| `.sm`, `.icon-only` | nút nhỏ trong thẻ; nút chỉ có icon (bắt buộc `aria-label`) |
| `.segmented` (nhóm) + `aria-pressed` | chọn một trong vài mức (Ngắn / Vừa / Sâu) |

**Thông báo.** `<p className="notice">` = thông tin hoặc việc cần làm; `<p className="error">` = lỗi; cả hai hiện thành khối có nền nhạt. Dạng `<span>` chỉ đổi màu chữ (dùng cho "Đã lưu" cạnh nút). Lỗi toàn app dùng `.banner` ở đầu nội dung. Trạng thái ngắn trong bảng dùng `.pill` (`status-running`, `status-pending`, `status-failed`).

**Hộp thoại.** Luôn dùng `Dialog` (Esc / bấm nền để đóng, focus vào hộp, trả focus khi đóng). Nút đặt cuối hộp thoại: phụ trước, chính cuối cùng bên phải. Xác nhận dùng `ConfirmDialog`, không dùng `window.confirm`. Tiêu đề hộp thoại xác nhận là câu hỏi, nút xác nhận ghi đúng hành động ("Bỏ mục tiêu", không ghi "OK").

**Form.** Nhãn bọc ô nhập (`<label>Nhãn <input/></label>`): chữ nhãn nhỏ, màu phụ, ô nằm dưới; checkbox tự nằm ngang. Ô nhập ngắn (username, token) không kéo hết chiều rộng thẻ.

**Số liệu đầu trang.** `<div className="stats">` chứa các `Stat` (`lib/Stat.tsx`): số lớn ở trên, nhãn nhỏ ở dưới, tối đa bốn ô. Không lặp lại cùng con số ở câu chữ bên dưới.

**Bộ lọc danh sách.** `.filter-bar`: ô tìm kiếm trước, rồi các nhóm `.segmented` (chọn một) và `.chip-btn` (bật/tắt nhiều mục). Kết quả lọc rỗng phải có nút bỏ lọc.

**Thẻ.** `.card` (hoặc các class thẻ có sẵn): `h3` làm tiêu đề, một hành động chính nếu có. Trạng thái rỗng dùng `.empty`: một câu giải thích + nút đi tiếp.

## Bố cục trang ván

- Bàn cờ tự lấy cỡ lớn nhất vừa khung (chiều cao, chừa ≥ 340px cho cột bên). Vạch giữa bàn và cột bên (`board/BoardResizer.tsx`) thu nhỏ tới 50%, bấm đúp về tự động.
- Dưới bàn chỉ có một hàng cao cố định (nút chuyển nước, biến đang xem). Nội dung khác đặt ở cột bên để bàn cờ không đổi cỡ.
- Cột bên: engine và biểu đồ tỷ lệ thắng ghim ở trên; phần dưới cuộn, tách hai cột khi cột bên ≥ 700px (container query, không theo cỡ cửa sổ).
- Menu thu gọn còn icon khi người dùng bấm, hoặc tự động khi cửa sổ ≤ 1180px. Độ rộng menu đọc từ `--sidebar-w`, không viết số trực tiếp.
- Tùy chọn bố cục lưu ở `settings.ui_prefs` (`lib/uiPrefs.ts`), không dùng localStorage.

## Chữ trong giao diện

- Câu ngắn, nói việc người dùng làm được ("Chưa có ván nào. Nhập username… hoặc nhập file PGN."), không nói lỗi kỹ thuật khi tránh được.
- Nhãn nút là động từ ("Nhập", "Đồng bộ ngay", "Thử lại"), không dùng "OK"/"Có".
- Thuật ngữ cờ giữ tiếng Anh (blunder, fork, repertoire), mọi chuỗi đi qua i18n.

## Khả năng truy cập

Viền focus teal 2px ở mọi điều khiển; nút chỉ có icon có `aria-label`; trạng thái bật/tắt dùng `aria-pressed`; `prefers-reduced-motion` tắt animation.
