# Kiến trúc hệ thống – Huấn luyện viên cờ vua cá nhân (local, Windows)

Dec 8, 2026 · @Willy

## Tổng quan và mục tiêu

Ứng dụng là một huấn luyện viên cờ vua cá nhân chạy trên laptop Windows, **không phát sinh chi phí API**: phần hỏi đáp dùng gói Claude Pro sẵn có thông qua Claude Desktop và giao thức MCP (Model Context Protocol).

**Giá trị cốt lõi:** đặt mục tiêu và luyện tập để đạt mục tiêu. App đo trình độ bằng các chỉ số kỹ năng lấy từ chính ván của người dùng, so với mức chuẩn của người chơi ở Elo mục tiêu, rồi chỉ ra điểm yếu, trọng tâm cần cải thiện và bộ puzzle tương ứng (module M11, xem phần “Mục tiêu và lộ trình luyện tập”). Mọi tính năng khác phục vụ vòng lặp này.

**Chế độ hỏi đáp:** mặc định qua Claude Desktop và MCP (gói Pro, không tốn thêm); người không có Claude Pro dùng chat trong app với API key riêng (Gemini, Claude hoặc OpenAI) hoặc tắt LLM hoàn toàn. Xem phần “Chế độ hỏi đáp và chia sẻ cho người dùng khác”.

**Nguyên tắc thiết kế:** engine và dữ liệu nắm sự thật, Claude chỉ giảng giải. App tự làm mọi việc không cần ngôn ngữ (phân tích, gợi ý nước, chỉ số, puzzle, ôn tập) và cung cấp các công cụ đó cho Claude qua một MCP server chạy trên máy. Claude Desktop gọi công cụ để lấy số liệu rồi giảng bằng ngôn ngữ người dùng chọn (tiếng Việt hoặc tiếng Anh, thuật ngữ cờ giữ tiếng Anh khi cần); Claude không tự tính nước đi.

**App làm được sáu việc:**

- Đồng bộ và phân tích lại các ván đã chơi trên Chess.com và Lichess (hoặc file PGN nhập tay): nhận xét ngay tại từng nước sai, tên đòn bị dính, khai cuộc liên quan.
- Bảng phân tích top 3 nước kèm chuỗi nước và thanh đánh giá, như bảng phân tích của Lichess, khi xem lại ván hoặc bất kỳ thế cờ nào.
- Đặt mục tiêu Elo và đo khoảng cách theo từng kỹ năng và từng giai đoạn ván so với mức chuẩn (giá trị cốt lõi).
- Trang “Cải thiện” trả lời ba câu: tôi kém phần nào, nên cải thiện gì trước, luyện puzzle nào; kèm thẻ ôn lặp lại giãn cách cho các thế cờ từng sai.
- Ghi chú nước đi: trên trang ván, người dùng ghi lại mục đích (tấn công, phòng thủ, kế hoạch…), mức tự tin và suy nghĩ khi đi một nước. App đối chiếu ghi chú với đánh giá của Stockfish để chỉ ra lối chơi (thiên về loại nước nào), loại ý định hay dẫn tới sai lầm, và chênh lệch giữa mức tự tin với kết quả; Claude đọc ghi chú để chẩn đoán tư duy sát hơn.
- Trang “Hồ sơ” (Profile) tổng hợp thông số của người chơi trên các ván đã phân tích gần nhất (mặc định 100 ván): Elo, độ chính xác, tỷ lệ blunder, chất lượng nước đi theo giai đoạn, các chỉ số kỹ năng so với mức chuẩn, xu hướng, kết quả theo màu quân và khai cuộc. App không phân tích bù ván cũ cho trang này: số liệu đến từ ván đã phân tích và các ván mới.
- Phiên hỏi đáp riêng cho mỗi ván trong Claude Desktop; Claude biết người dùng đang xem ván nào, nước thứ mấy, và ghi bài học ngược vào app.
- Giao diện tiếng Việt và tiếng Anh; thuật ngữ cờ giữ nguyên tiếng Anh khi cần.

**Ngoài phạm vi:** app không phải nền tảng thi đấu và không có chế độ đánh với bot. Người dùng thi đấu trên Chess.com hoặc Lichess (kể cả đánh với bot ở đó); app tập trung vào phân tích, cải thiện và luyện tập. Mục tiêu do từng người dùng tự thiết lập trong app.

**Khác biệt so với sản phẩm có sẵn:** Chess.com Game Review/Insights giải thích nước và thống kê nhưng chỉ trên ván Chess.com, không cho hỏi lại và không có lộ trình theo mục tiêu; Aimchess có bài luyện theo điểm yếu nhưng người dùng gần như không tùy chỉnh được cách đo và không hỏi được “vì sao”; các AI coach dùng LLM (Chessiro, ChessGPT, Arrakis Engine) giải thích bằng lời nhưng không có mục tiêu, mức chuẩn hay chẩn đoán tư duy. App này kết hợp: mục tiêu Elo đo bằng mức chuẩn theo kỹ năng và giai đoạn; giải thích năm tầng kèm chẩn đoán tư duy; so sánh khai cuộc bằng số liệu; mọi thứ tùy chỉnh được và giải thích được; chạy trên máy, không tốn thêm phí, tiếng Việt.

**Phạm vi:** mỗi bản cài phục vụ một người dùng trên một máy, không có máy chủ; bộ cài có thể chia sẻ để bạn bè tự cài và dùng độc lập. Dữ liệu cờ nằm trên máy; chỉ nội dung các phiên hỏi đáp đi qua Claude theo gói Pro của người dùng.

**Chi tiết kỹ thuật** (cấu trúc mã nguồn, tiến trình, schema, hợp đồng API, test): `docs/technical-design.md`. Bộ quy tắc AI coach: `docs/coach-rules.md`. Khi các tài liệu khác nhau: schema, tên chỉ số, API và quy ước tính toán theo `technical-design.md`; phạm vi và lộ trình theo tài liệu này; hành vi AI coach theo `coach-rules.md`.

## Sơ đồ kiến trúc

&#91;embedded content: Kiến trúc tổng thể · 12 module, Claude Desktop qua MCP, chat trong app tùy chọn\]

App (M1–M12) và Claude Desktop cùng chạy trên laptop; các dịch vụ nền xám nằm ngoài máy. M12 (khung nét đứt) là chế độ chat trong app tùy chọn, gọi LLM API bằng key riêng của người dùng. Giao diện và MCP server đều đi qua M2, nên bàn cờ và Claude luôn dùng chung một nguồn số liệu và cùng biết thế cờ đang xem. Ô tô màu là M11, lõi giá trị của app: nó đọc dữ liệu do các công cụ ghi lại để tính chỉ số và sinh kế hoạch. M3 là cầu nối tới Claude Desktop; ở chế độ mặc định app không tự gọi LLM.

## Mục tiêu và lộ trình luyện tập (giá trị cốt lõi)

M11 Goals & Plan biến một mục tiêu Elo thành các chỉ số kỹ năng đo được, so chúng với mức chuẩn lấy từ ván thật của người chơi ở Elo mục tiêu, rồi chọn trọng tâm luyện tập hằng tuần kèm bộ puzzle tương ứng. Claude đóng vai huấn luyện viên: giải thích khoảng cách, đề xuất và điều chỉnh kế hoạch trong phiên đánh giá hằng tuần. Mọi con số do app tính; Claude không tự ước lượng trình độ.

### Vì sao đo bằng dữ liệu thay vì bảng tiêu chuẩn có sẵn

Không có tiêu chuẩn chính thức nào quy định “Elo X phải biết gì”: Elo chỉ đo kết quả thi đấu. Các giáo trình có cấu trúc như [Steps Method](https://lichess.org/@/HanSchut/blog/the-steps-method-for-learning-and-teaching-chess/L74I4Ihq) (giáo trình chính thức của Liên đoàn Cờ vua Hoàng gia Hà Lan, 6 bậc) hay [ChessDojo Training Program](https://www.chess.com/blog/ChessDojo/launching-the-dojo-training-program-0-2400) (giáo án theo dải 0–2400 FIDE) cho biết **nên học gì** ở từng giai đoạn, nhưng không đo được **bạn đã đạt chưa**. Vì vậy M11 dùng hai lớp:

- **Mức chuẩn (benchmark):** tính từ ván thật của người chơi ở từng dải Elo, để biết “người 1500 trung bình mắc bao nhiêu lỗi mỗi ván”.
- **Bản đồ nội dung (curriculum map):** gắn mỗi chủ đề puzzle, bài tàn cuộc, khái niệm chiến lược với dải Elo phù hợp, theo tinh thần các giáo trình trên, để kế hoạch chọn đúng nội dung.

### Bộ chỉ số kỹ năng

Chỉ số chỉ tính trên ván thi đấu thật trên Chess.com, Lichess hoặc PGN nhập tay (loại bullet và cờ thư Daily), cửa sổ trượt 100 ván gần nhất cùng thể thức mục tiêu (mặc định rapid), hiển thị kèm khoảng dao động. Mọi chỉ số về nước đi được tách theo **giai đoạn ván** (khai cuộc / trung cuộc / tàn cuộc) để biết yếu ở giai đoạn nào. Nước đi được phân loại theo **mức giảm xác suất thắng**, dùng chung một bộ ngưỡng cho nhận xét trong ván, chỉ số và mức chuẩn. Định nghĩa chi tiết (công thức, ngưỡng, cách chia giai đoạn, độ sâu đo) nằm ở `docs/technical-design.md`, mục “Quy ước tính chỉ số” (mã chỉ số chuẩn ở mục “Danh mục chỉ số”).

| Kỹ năng | Chỉ số | Định nghĩa | Nguồn |
| --- | --- | --- | --- |
| Chiến thuật | Blunder / ván (theo giai đoạn) | Số nước làm giảm xác suất thắng từ ngưỡng blunder trở lên | M4, `move_analysis` |
| Chiến thuật | Tỷ lệ bỏ lỡ đòn | Engine có nước tăng xác suất thắng từ 30 điểm % trở lên so với nước tốt thứ hai, nhưng người dùng không đi; chia cho số cơ hội như vậy | M4, M6 |
| Chiến thuật | Elo puzzle theo chủ đề | Glicko-2 riêng cho từng nhóm chủ đề (chĩa đôi, ghim, chiếu hết…), khởi đầu bằng Elo puzzle chung | M6, M9 |
| Khai cuộc | Độ sâu lý thuyết | Số nước trung bình còn nằm trong cây khai cuộc `chess-openings` (cùng cách tính cho người dùng và mức chuẩn; việc rời repertoire được xét riêng) | M5 |
| Khai cuộc | Xác suất thắng khi hết khai cuộc | Xác suất thắng từ góc nhìn người dùng tại nước cuối của giai đoạn khai cuộc | M4 |
| Khai cuộc | Độ nhớ repertoire | % thẻ ôn khai cuộc trả lời đúng | M5, M9 |
| Mọi giai đoạn | Mức giảm xác suất thắng trung bình mỗi nước | Tính riêng cho khai cuộc, trung cuộc, tàn cuộc (thay cho ACPL thuần centipawn) | M4 |
| Tàn cuộc | Tỷ lệ chuyển hóa | % ván từng đạt xác suất thắng từ 80% trở lên mà thắng được | M4 |
| Tàn cuộc | Elo puzzle tàn cuộc | Elo theo các chủ đề tàn cuộc của Lichess (tàn cuộc tốt, xe, tượng, mã, hậu…) | M6, M9 |
| Thời gian | Thua do thời gian | % ván thua vì hết giờ; tỷ lệ blunder khi còn dưới 10% thời gian | PGN Chess.com và Lichess (`%clk`) |
| Kết quả | Elo | Elo rapid/blitz trên Chess.com và Lichess | M8 |

### Mức chuẩn theo Elo (benchmark)

Bảng mức chuẩn cho biết người chơi ở mỗi dải Elo thường chơi “tốt cỡ nào”, đo bằng chính các chỉ số mà app dùng để đo người dùng. Nó trả lời những câu hỏi như “người 1500 trung bình mắc bao nhiêu lỗi nghiêm trọng mỗi ván?”. Ví dụ cách đọc (số liệu chỉ minh họa, không phải số thật):

| Dải Elo | Blunder / ván | Tỷ lệ chuyển hóa (từng đạt xác suất thắng ≥ 80%) | Độ sâu lý thuyết khai cuộc |
| --- | --- | --- | --- |
| 1200–1300 | 2,1 | 55% | 5 nước |
| 1500–1600 | 1,3 | 68% | 7 nước |
| 1800–1900 | 0,8 | 80% | 9 nước |

App dùng bảng này để: biết người dùng đang ở đâu theo từng kỹ năng (có thể chiến thuật ngang 1600 nhưng tàn cuộc chỉ ngang 1200); biến mục tiêu Elo thành mục tiêu cụ thể (“lên 1600” thành “giảm blunder xuống khoảng mức của dải 1600”); chọn kỹ năng cần luyện trước; và đo tiến bộ hằng tuần mà không chỉ nhìn Elo vốn dao động nhiều.

Mức chuẩn được dựng một lần từ [kho ván cờ mở của Lichess](https://database.lichess.org/) (giấy phép CC0) bằng công cụ `benchmark-builder` chạy phía nhà phát triển (không nằm trong app); bảng kết quả vài trăm KB được đóng gói sẵn và cập nhật 6–12 tháng một lần.

1. Tải một tháng ván rated, chỉ giữ ván blitz, rapid và classical.
2. Chia dải 100 Elo từ 800 đến 2200 (blitz chỉ từ 1500, vì ván blitz ở trình thấp ít phản ánh kỹ năng); mỗi dải và mỗi thể thức lấy mẫu 300–500 ván mà cả hai người chơi đều nằm trong dải.
3. Phân tích mọi ván mẫu bằng đúng phiên bản Stockfish và cấu hình đo chỉ số dùng cho người dùng (cùng độ sâu), không dùng điểm engine có sẵn trong file; nếu khác cấu hình, mức giảm xác suất thắng và số blunder của người dùng sẽ không so sánh được với mức chuẩn. Ước tính mất vài giờ đến 1–2 ngày trên laptop 4 nhân, tùy số ván phải tự phân tích.
4. Tính trung vị, phân vị 25 và 75 của từng chỉ số (theo giai đoạn nếu có) cho mỗi dải, lưu vào bảng `benchmarks` trong file `benchmarks.sqlite`, kèm `engine_version`, `depth`, `metrics_version`. Bản dựng sẵn có thể đóng gói kèm app để không phải chạy lại.
5. Quy đổi Elo Chess.com ↔ Lichess bằng bảng gần đúng người dùng chỉnh được. Quy đổi giữa các nền tảng vốn không chính xác, nhưng vì kế hoạch bám theo chỉ số kỹ năng nên sai lệch quy đổi ít ảnh hưởng.

Lưu ý: một số chỉ số (độ phủ repertoire, bài kiểm tra tàn cuộc, Elo puzzle theo chủ đề) không đo được từ ván của người khác; với các chỉ số này, mục tiêu lấy từ bản đồ nội dung (ví dụ dải 1400–1600 cần đạt các bài tàn cuộc vua–tốt cơ bản).

### Vòng lặp mục tiêu → kế hoạch → luyện tập → đánh giá

&#91;embedded content: Vòng lặp mục tiêu · 6 bước, lặp lại hằng tuần\]

Claude chỉ tham gia ba bước cần trò chuyện; phần luyện tập và đo lường do app tự chạy, nên vòng lặp vẫn hoạt động khi hết hạn mức Pro hoặc không có mạng.

1. **Đặt mục tiêu** (trong app hoặc qua `set_goal` trong Claude Desktop): Elo đích, nền tảng và thể thức, thời hạn, số phút luyện mỗi tuần. App ghi lại ảnh chụp chỉ số ban đầu.
2. **Phân tích khoảng cách** (`get_gap_analysis`): so từng chỉ số với trung vị của dải mục tiêu; khoảng cách chuẩn hóa bằng độ rộng phân vị 25–75 của dải, có tính chiều tốt của chỉ số; độ ưu tiên = khoảng cách chuẩn hóa × trọng số kỹ năng ở dải đó (cấu hình được). Trả về 2–3 điểm yếu ưu tiên kèm giai đoạn ván và chủ đề nên luyện.
3. **Chọn trọng tâm tuần** (`save_plan`): 1–3 điểm yếu cần tập trung, mỗi điểm gắn chủ đề puzzle tương ứng và số bài gợi ý cho cả tuần, vừa với quỹ thời gian. Claude đề xuất trong phiên đánh giá; không dùng Claude thì bộ chọn trọng tâm theo quy tắc của M11 tự đề xuất. App không chia bài theo từng ngày.
4. **Luyện tập trên trang “Cải thiện”:** hiển thị “bạn kém phần nào” (điểm yếu theo kỹ năng và giai đoạn), “nên cải thiện gì” (trọng tâm tuần), “luyện puzzle nào” (bộ puzzle theo chủ đề trọng tâm, lọc theo Elo) và các thẻ ôn đến hạn. Người dùng luyện lúc nào cũng được, app theo dõi tiến độ so với số bài gợi ý của tuần.
5. **Đo lại:** sau mỗi ván được đồng bộ và phân tích, và sau mỗi buổi luyện puzzle, M11 cập nhật `skill_snapshots`. Trang “Mục tiêu” hiển thị từng chỉ số: hiện tại, mức chuẩn dải mục tiêu, xu hướng.
6. **Đánh giá tuần** (mẫu câu lệnh “Đánh giá tuần”): Claude gọi `get_progress`, nhận xét chỉ số đã cải thiện và chỉ số chững lại, đề xuất trọng tâm mới rồi `save_plan`. Quay lại bước 4.

**Nguyên tắc:** mục tiêu vận hành là chỉ số kỹ năng (ví dụ “blunder dưới 1 mỗi ván”), Elo chỉ là đích cuối vì Elo dao động mạnh theo từng đợt. Khi tốc độ cải thiện thực tế không theo kịp thời hạn, app hiển thị dự báo để người dùng cùng Claude dời hạn hoặc tăng thời gian luyện, thay vì giữ mục tiêu không khả thi.

### Tích hợp của M11 với các module khác

| Module | M11 dùng để | Hướng |
| --- | --- | --- |
| M8 Game Sync | Nhận ván mới → kích hoạt tính lại chỉ số | M8 → M4 → M11 (sự kiện game\_analyzed do M4 phát sau khi phân tích xong) |
| M4 Engine | Chỉ số từ phân tích ván, tách theo giai đoạn | M11 ↔ M4 |
| M5 Opening | Độ sâu lý thuyết, độ phủ repertoire; chọn biến cần ôn | M11 → M5 |
| M6 Tactics | Elo puzzle theo chủ đề; lấy puzzle cho trọng tâm tuần | M11 ↔ M6 |
| M9 Profile & SRS | Thẻ ôn, kết quả ôn; ghi chú phiên để Claude dẫn lại khi đánh giá | M11 ↔ M9 |
| M7 Knowledge | Gợi ý tài liệu đọc theo điểm yếu và dải Elo | M11 → M7 |
| M1 Giao diện | Trang “Mục tiêu”, trang “Cải thiện”, biểu đồ tiến độ, thông báo Windows nhắc phiên đánh giá tuần | M11 → M1 (qua M2) |
| M3 MCP Server | Công cụ `set_goal`, `get_gap_analysis`, `save_plan`, `get_progress`; mẫu “Đặt mục tiêu”, “Đánh giá tuần” | Claude ↔ M11 (qua M3, tool registry trong M2) |

### Tùy biến theo người dùng

Mọi đề xuất của app đều hiện số liệu đằng sau và đều chỉnh được. Các tùy chọn nằm trong Cài đặt, được lưu trong bảng `settings` và truyền cho Claude qua kết quả `get_player_profile` (trường `coach_prefs`):

| Nhóm | Người dùng chỉnh được |
| --- | --- |
| Mục tiêu | Elo đích, nền tảng, thể thức, thời hạn, số giờ mỗi tuần; xem đang so với mức chuẩn của dải nào |
| Cách đo | Ngưỡng phân loại nước, trọng số kỹ năng, phạm vi ván được tính (thể thức, nền tảng, khoảng thời gian) |
| Trọng tâm tuần | Đổi, bỏ, thêm trọng tâm; khóa một trọng tâm qua nhiều tuần |
| Puzzle | Chủ đề, độ khó, giai đoạn ván, độ phổ biến tối thiểu |
| Repertoire | Ghim hoặc bỏ từng nước; thêm khai cuộc muốn học từ trang Khai cuộc |
| Giải thích | Độ sâu mặc định (ngắn / vừa / sâu); bật hoặc tắt mục “Tư duy cần có” |
| Phong cách luyện | **Ít mà sâu** (ít puzzle hơn, mỗi sai lầm được giảng kỹ và luyện theo chế độ tư duy) hoặc **nhiều và nhanh** (nhiều puzzle, giải thích ngắn); ảnh hưởng số bài gợi ý của bộ chọn trọng tâm |
| Giọng huấn luyện | **Thẳng thắn** (nêu lỗi trực tiếp, không rào đón) hoặc **động viên** (ghi nhận điểm tốt trước khi nêu lỗi) |
| Câu hỏi gợi ý | Thêm, sửa, tắt từng câu mẫu |
| Ngôn ngữ | Tiếng Việt hoặc tiếng Anh; thuật ngữ cờ giữ tiếng Anh |

Mỗi bản cài có cấu hình riêng, nên bạn bè dùng chung bộ cài vẫn có trải nghiệm khác nhau.

## Hỏi đáp qua Claude: dữ liệu vào và ra

Claude không tự biết gì về ván cờ của người dùng và không tự tính nước. Mỗi câu hỏi, Claude gọi công cụ MCP và nhận về JSON gọn do app tính sẵn từ nhiều nguồn; Claude chỉ giải thích *vì sao* dựa trên số liệu đó.

### Nguồn của từng loại thông tin

Stockfish chỉ cung cấp đánh giá và nước đi. Tên khai cuộc, tỷ lệ thắng thua, tên đòn và ý tưởng chiến lược đến từ các nguồn khác; app tra cứu, tính toán và gộp lại trước khi gửi.

| Thông tin | Nguồn | App làm gì |
| --- | --- | --- |
| Điểm thế cờ, nước tốt nhất, top 3 biến | Stockfish (M4) | Chạy engine, đổi nước sang SAN, tính mức tụt điểm, phân loại nước |
| Tên khai cuộc, mã ECO, tên biến | Cơ sở dữ liệu khai cuộc `chess-openings` và repertoire (M5, trên máy) | So khớp thế cờ với các thế đã đặt tên; tìm nước người dùng rời lý thuyết |
| Nước phổ biến, tỷ lệ thắng/hòa/thua | Lichess Opening Explorer (ván cao thủ hoặc theo dải Elo, có cache) và ván của chính người dùng | Tra theo FEN; tính thêm tỷ lệ cá nhân ở thế cờ đó. Đây là thống kê thực tế, không phải đánh giá engine |
| Tên đòn chiến thuật (chĩa đôi, ghim…) | Code nhận diện motif (M6, `python-chess`) | Đọc biến engine, kiểm tra quan hệ tấn công giữa các quân để gọi tên đòn |
| Ý tưởng, kế hoạch, mục đích | Sách, ghi chú, PGN có chú thích (M7, trên máy) | Tìm 2–3 đoạn liên quan, lọc theo ECO, cấu trúc tốt, dải Elo |
| Kết quả tàn cuộc ít quân | Lichess Tablebase (M10, có cache) | Chỉ tra khi thế cờ ≤ 7 quân |
| Lỗi lặp lại, điểm yếu, tiến độ, Elo | Ván và lịch sử Elo trên Chess.com và Lichess (M8, M9, M11) | Tổng hợp qua nhiều ván, so với mức chuẩn |

**Quy tắc một nguồn sự thật cho đánh giá:** ván Lichess có thể kèm điểm engine, ván Chess.com có thể kèm độ chính xác; các số này tính bằng engine và độ sâu khác nhau nên chỉ dùng để tham khảo và ưu tiên ván cần phân tích. Mọi chỉ số kỹ năng và mọi con số Claude nêu đều tính bằng Stockfish của app (cùng phiên bản, cùng độ sâu, ghi trong `engine_version`, `depth`).

### Câu hỏi → công cụ → đầu ra

| Câu hỏi | Claude gọi | App trả về | Claude trả lời |
| --- | --- | --- | --- |
| “Nước này sao lại sai/đúng?” | `get_current_view`, `get_engine_lines`, `detect_motifs` | FEN, nước đã đi, top 3 biến kèm điểm, mức tụt điểm, motif | Sai vì đâu, nước tốt hơn, ý tưởng, biến minh họa |
| “Thế cờ này thuộc khai cuộc nào, biến nào?” | `lookup_knowledge` (phần khai cuộc) | Tên, ECO, biến, nước rời lý thuyết | Tên khai cuộc/biến, chỗ lệch lý thuyết |
| “Tỷ lệ thắng thua thế nào?” | `lookup_knowledge` (phần thống kê) | Nước phổ biến, tỷ lệ thắng/hòa/thua, tỷ lệ cá nhân | So sánh lựa chọn, nước hợp trình |
| “Mục đích của nước/khai cuộc này?” | `lookup_knowledge` (phần sách) + `get_engine_lines` | 2–3 đoạn sách kèm nguồn, biến engine | Kế hoạch điển hình, cấu trúc tốt, có trích nguồn |
| “Ván này tôi thua vì đâu?” | `get_game` (bản tóm tắt), `list_mistakes` | Diễn biến điểm, 3–5 sai lầm lớn kèm motif | Bước ngoặt, 2–3 bài học |
| “Tôi có hay mắc lỗi này không?” | `compare_with_past` | Ván trước cùng khai cuộc/cùng loại lỗi, số lần lặp | Mẫu lỗi và bài tập đề xuất |
| “Tuần này tôi tiến bộ ra sao?” | `get_progress`, `get_gap_analysis` | Xu hướng chỉ số, tỷ lệ hoàn thành, khoảng cách còn lại | Nhận xét, đề xuất trọng tâm tuần mới |

Cuối phiên, Claude gọi `save_session_note` để ghi bài học và tạo thẻ ôn vào app.

### Giải thích nhiều tầng và tư duy đúng

Mục tiêu: không chỉ nói “nước này sai, nước kia đúng”, mà giải thích được nước cờ ở nhiều tầng nghĩa và chỉ ra **cách nghĩ** lẽ ra dẫn tới nước đúng. Stockfish chỉ cho điểm số và biến, không cho lý do; vì vậy app tự rút ra các **sự kiện** của thế cờ (bằng `python-chess` và engine), rồi Claude ghép các sự kiện đó thành lời giảng. Claude không được nêu sự kiện nào không có trong kết quả công cụ.

Công cụ mới **`explain_move`** (game\_id + ply, hoặc fen + move) trả về năm tầng, mỗi tầng là danh sách sự kiện có cấu trúc:

| Tầng | Trả lời câu hỏi | Sự kiện app tính sẵn | Nguồn |
| --- | --- | --- | --- |
| 1. Trực tiếp | Nước này làm gì ngay? | Quân bị tấn công/được bảo vệ mới, quân treo, trao đổi lợi/thiệt (SEE), ô kiểm soát thêm | python-chess |
| 2. Chiến thuật | Đối thủ trừng phạt thế nào? Đòn nào bị bỏ lỡ? | Biến phạt nước đã đi (3–6 nước), biến của nước tốt nhất, motif của cả hai biến | Stockfish + M6 |
| 3. Thế cờ | Nước này thay đổi gì lâu dài? | Thay đổi trước/sau: cấu trúc tốt (cô lập, chồng, thông, đảo tốt), an toàn vua (lá chắn tốt, cột mở gần vua), hoạt động quân (số nước đi, tiền đồn, quân xấu), cặp tượng, cột mở, ô yếu | python-chess (bộ trích đặc trưng) |
| 4. Kế hoạch | Nên làm gì tiếp theo? | Ý đồ rút từ 4–6 nước đầu của biến tốt nhất (đích tới của quân, đột phá tốt, đổi quân), kế hoạch điển hình của khai cuộc nếu còn trong lý thuyết | Stockfish + M5, M7 |
| 5. Nguyên tắc | Bài học khái quát là gì? | 1–2 nguyên tắc ánh xạ từ motif và đặc trưng (ví dụ “không mở cột trước vua mình khi chưa nhập thành”), kèm chủ đề puzzle liên quan | Bảng nguyên tắc của app |

Người dùng chọn độ sâu: **ngắn** (tầng 1–2), **vừa** (1–4), **sâu** (cả 5 tầng và so sánh với nước của mình). Ở chế độ không dùng LLM, app hiển thị các sự kiện này dưới dạng thẻ theo tầng, dùng câu mẫu.

#### Chẩn đoán tư duy (mindset)

Mỗi sai lầm được gắn một **nhãn tư duy**: bước nào trong quy trình suy nghĩ đã bị bỏ qua. App suy ra nhãn từ dữ liệu, không đoán:

| Nhãn | Dấu hiệu trong dữ liệu | Tư duy cần có |
| --- | --- | --- |
| Không hỏi “đối thủ muốn gì?” | Nước trước của đối thủ tạo đe dọa (nếu bỏ lượt thì mất nhiều xác suất thắng) và nước của mình không xử lý đe dọa đó | Sau mỗi nước của đối thủ, tìm chiếu, ăn quân, đe dọa của họ trước |
| Không kiểm tra an toàn trước khi đi | Nước đi để đối thủ có đòn ngay trong 1–3 nước, hoặc để treo quân | Trước khi đi: “sau nước này, đối thủ có chiếu, ăn, đe dọa gì?” |
| Không quét đòn cho mình | Có `missed_tactic`, nước tốt nhất là chiếu hoặc ăn quân | Ở mỗi nước, liệt kê chiếu, ăn, đe dọa của mình trước khi nghĩ kế hoạch |
| Đi vội ở thế then chốt | Thế cờ chỉ có một nước tốt (chênh lệch với nước thứ hai lớn) nhưng thời gian nghĩ ngắn hơn nhiều so với trung bình của người dùng | Nhận ra thời điểm then chốt (căng thẳng, nhiều trao đổi) và dành thời gian ở đó |
| Tham quân | Nước ăn quân dẫn tới blunder | Trước khi ăn, tự hỏi “vì sao đối thủ để quân này?” |
| Đi không có kế hoạch | Chuỗi từ 3 inaccuracy liên tiếp ở trung cuộc, không có đòn chiến thuật | Chọn một kế hoạch (quân kém nhất, ô yếu, đột phá tốt) rồi đi theo |
| Buông khi đang thắng | Đã có xác suất thắng ≥ 80% rồi để đối thủ phản công | Khi thắng: chặn phản công trước, đổi quân, đơn giản hóa |
| Hoảng khi thiếu giờ | Blunder khi còn dưới 10% thời gian | Giữ thời gian dự phòng; ở thế khó, chọn nước an toàn |

Nhãn tư duy được thống kê qua nhiều ván. Trang “Cải thiện” hiển thị **hồ sơ tư duy**, ví dụ “45% sai lầm của bạn đến từ việc không hỏi đối thủ muốn gì”, và gợi ý luyện tương ứng: puzzle chủ đề `defensiveMove` cho nhãn thứ nhất, puzzle thường cho nhãn thứ ba.

**Chế độ luyện tư duy:** với thẻ ôn từ sai lầm của chính người dùng, app không hỏi ngay “nước nào đúng” mà đi qua từng bước: (1) đối thủ đang đe dọa gì? (người dùng vẽ mũi tên), (2) liệt kê 2–3 nước ứng viên, (3) chọn nước, (4) kiểm tra an toàn. App chấm từng bước dựa trên sự kiện đã tính, nên người dùng tập đúng quy trình chứ không chỉ nhớ đáp án.

**Cơ sở và độ tin cậy của nhãn tư duy.** Khung nhãn dựa trên các quy trình suy nghĩ được dạy rộng rãi: nước ứng viên (Kotov, *Think Like a Grandmaster*), “real chess” và kiểm tra an toàn trước khi đi (Dan Heisman), quét chiếu, ăn quân, đe dọa (CCT), hỏi “đối thủ muốn gì?”. Nhãn do quy tắc trong `mindset.py` gắn từ dữ liệu engine; Claude không tự gắn nhãn. Tuy vậy, dữ liệu chỉ cho biết người dùng đã bỏ lỡ điều gì, không cho biết họ đã nghĩ gì (ví dụ đã thấy đe dọa nhưng tính sai cách chống). Vì vậy:

1. **Nhãn là giả thuyết:** mỗi nhãn có mức tin cậy `high` (mọi điều kiện của quy tắc đều rõ) hoặc `medium` (điều kiện chỉ vừa đạt, hoặc có nhiều nhãn cùng khớp). App và Claude dùng cách nói “có thể bạn đã bỏ qua…”, không khẳng định. Thêm nhãn `miscalculation` (tính sai) cho trường hợp nước đã phản ứng với đe dọa nhưng chống sai cách.
2. **Claude hỏi trước khi kết luận:** với mistake và blunder, Claude hỏi “lúc đó bạn đã tính gì?” trước, rồi chẩn đoán dựa trên câu trả lời cộng dữ liệu; nếu câu trả lời mâu thuẫn với nhãn, Claude ghi nhãn đúng hơn qua `save_session_note`.
3. **Người dùng sửa được nhãn:** tại mỗi nước sai có nút “Đúng” / “Không đúng, thực ra tôi đã nghĩ…” (chọn nhãn khác hoặc ghi chú). Phản hồi được lưu, nhãn do người dùng xác nhận được ưu tiên khi thống kê, và tỷ lệ “không đúng” của từng quy tắc được hiển thị trong trang Trạng thái để chỉnh quy tắc.
4. **Chỉ kết luận từ xu hướng:** hồ sơ tư duy chỉ nêu một thói quen khi nhãn đó xuất hiện ở ít nhất 10 sai lầm (không tính nhãn bị người dùng bác bỏ); dưới ngưỡng đó chỉ hiển thị “chưa đủ dữ liệu”.
5. **Bằng chứng từ chế độ luyện tư duy:** kết quả từng bước (thấy đe dọa, liệt kê ứng viên, kiểm tra an toàn) được ghi lại và có trọng số cao hơn suy luận từ ván đấu, vì đó là quan sát trực tiếp cách người dùng suy nghĩ.

Trước khi dùng thật, bộ quy tắc được kiểm tra trên khoảng 50 sai lầm có nhãn do người gắn tay; quy tắc nào đúng dưới 70% thì tắt hoặc hạ xuống `medium`.

### Hỏi đáp và so sánh khai cuộc

Người dùng hỏi được những câu như “So sánh Caro-Kann và French cho người 1500 thích tấn công”, “Vì sao tôi thua nhiều trong Sicilian Alapin?”, “London khác Colle ở ý tưởng nào?”. Câu trả lời dựa trên bốn nguồn:

| Nguồn | Cung cấp | Nằm ở đâu |
| --- | --- | --- |
| chess-openings | Tên, ECO, nước đi của các biến | Có sẵn trong bộ cài |
| Hồ sơ khai cuộc (mới) | Thống kê ý tưởng cho từng họ khai cuộc (bảng dưới) | Dựng một lần phía nhà phát triển, có sẵn trong bộ cài |
| Lichess Explorer | Nước phổ biến và tỷ lệ thắng/hòa/thua theo dải Elo | Gọi mạng, có cache |
| Dữ liệu của người dùng | Số ván, điểm số, nơi rời lý thuyết, nước yếu trong repertoire | SQLite trên máy |
| Sách của người dùng (M7, tùy chọn) | Đoạn giảng ý tưởng | Kho vector trên máy |

**Hồ sơ khai cuộc** được `tools/benchmark_builder` dựng cùng lúc với bảng mức chuẩn, từ cùng mẫu ván của kho ván mở Lichess, cho khoảng 150 họ khai cuộc phổ biến (gộp theo tên khai cuộc, không tách từng biến nhỏ):

| Thành phần | Cách tính |
| --- | --- |
| Cấu trúc tốt phổ biến | Chụp vị trí tốt ở nước 12, gom nhóm, lấy 3 cấu trúc hay gặp nhất kèm tỷ lệ và kết quả |
| Nhập thành | Tỷ lệ hai bên nhập thành cánh vua, cánh hậu, khác phía, không nhập thành |
| Nước phá tốt điển hình | Các nước tốt đánh vào tốt đối phương hay gặp nhất trong 25 nước đầu (ví dụ …c5, f4) kèm tần suất |
| Nhịp ván | Độ dài ván trung bình, tỷ lệ ván kết thúc trước nước 30, tỷ lệ vào tàn cuộc |
| Kết quả theo Elo | Thắng/hòa/thua theo từng dải Elo của bảng mức chuẩn |
| Độ nặng lý thuyết | Số nhánh chiếm từ 5% số ván trong 10 nước đầu, tính theo từng màu quân |
| Đánh giá engine | Điểm Stockfish (độ sâu 20) ở cuối biến chính |

Ngoài ra app tự tính **chủ đề chiến thuật hay gặp** của mỗi khai cuộc ngay trên máy, từ kho puzzle đã nạp: puzzle Lichess có nhãn `OpeningTags`, nên app đếm được chủ đề theo khai cuộc và theo dải rating puzzle, ví dụ “trong Caro-Kann ở dải 1400–1600, đòn hay gặp là ghim và chĩa đôi”.

**Hai công cụ mới:**

- **`compare_openings`**: nhận 2–3 khai cuộc (tên, ECO hoặc chuỗi nước) và dải Elo, trả về bảng đặt cạnh nhau: kết quả theo dải, kết quả của chính người dùng, cấu trúc tốt và nước phá tốt điển hình, kiểu nhập thành, nhịp ván, chủ đề chiến thuật, độ nặng lý thuyết, đánh giá engine. Khoảng 600–1.000 token.
- **`verify_line`**: nhận một chuỗi nước (SAN) từ thế ban đầu hoặc từ một FEN, trả về từng nước có hợp lệ không, tên khai cuộc tại đó, độ phổ biến (từ Explorer), đánh giá engine ở cuối chuỗi và nước đầu tiên bị engine coi là sai. Dùng để Claude tự kiểm tra trước khi nêu một biến.

**Quy tắc cho Claude:** ý tưởng chung của khai cuộc (vì sao chơi, kiểu thế cờ, kế hoạch) Claude được giảng từ hiểu biết của mình, nhưng phải nói rõ phần nào là nhận định chung và phần nào là số liệu từ app. Mọi nước đi hoặc biến cụ thể phải qua `verify_line` hoặc có trong kết quả công cụ khác; nhận định mâu thuẫn với số liệu thì theo số liệu.

**Trong app:** trang “Khai cuộc” cho chọn 2–3 khai cuộc và xem bảng so sánh không cần Claude; nút “Hỏi về so sánh này” chép câu hỏi kèm danh sách khai cuộc để dán vào Claude Desktop. Từ bảng so sánh, người dùng có thể thêm một khai cuộc vào repertoire muốn học, app tạo thẻ ôn cho biến chính.

### Kho kiến thức nằm ở đâu

- **Trên máy (offline):** cây khai cuộc và ECO, repertoire, sách và ghi chú (vector store), kho puzzle, mức chuẩn Elo, toàn bộ ván và kết quả phân tích, Stockfish.
- **Gọi ra ngoài, có cache:** Lichess Opening Explorer và Tablebase; mỗi thế cờ chỉ gọi một lần.
- **Gửi lên Claude:** chỉ đoạn JSON công cụ trả về trong lúc hỏi (ví dụ 3 đoạn sách ngắn). Sách và dữ liệu không bao giờ được tải lên nguyên vẹn.

## Các module

Hệ thống gồm 12 module trong app và một ứng dụng bên ngoài là Claude Desktop. App không gọi LLM: M3 là MCP server, cầu nối để Claude Desktop gọi các công cụ M4–M10. Stockfish và MCP server chạy thành tiến trình riêng; các module còn lại nằm trong tiến trình backend.

| # | Module | Tầng | Trách nhiệm | Công nghệ | Đầu vào → đầu ra |
| --- | --- | --- | --- | --- | --- |
| M1 | Giao diện (UI) | Trình bày | Bàn cờ; bảng phân tích top 3 nước; nhận xét theo mẫu; trang ván kèm ghi chú phiên và nút “Hỏi về ván này”; trang “Mục tiêu” và “Cải thiện”; giao diện vi/en; nạp kiến thức | React + TypeScript, `react-chessboard`, `chess.js` | Thao tác người dùng → REST/WebSocket tới M2 |
| M2 | Backend API | Ứng dụng | Cổng REST/WebSocket cho UI và MCP server; tool registry dùng chung (ngân sách token, ghi `tool_log`); giữ trạng thái đang xem; hàng đợi phân tích nền; sự kiện nội bộ (`game_analyzed`, `task_done`) | Python 3.15, FastAPI, Uvicorn | Yêu cầu HTTP → gọi M4–M11 |
| M3 | MCP Server | Tích hợp | Proxy mỏng: công bố 17 công cụ và các mẫu câu lệnh lấy từ tool registry của M2, chuyển lời gọi tới `POST /tools/{name}`. Không giữ dữ liệu, không tự cắt kết quả | Python MCP SDK, stdio | Lời gọi công cụ → JSON gọn từ M2 |
| M4 | Engine Service | Công cụ | Nguồn đánh giá duy nhất: phân tích liên tục top 3 nước, phân tích nền mọi ván (ghi `engine_version`, `depth`); gắn giai đoạn ván; tạo game digest | Stockfish 19 qua UCI, `python-chess` | FEN (+ nước) → điểm, biến chính dạng SAN |
| M5 | Opening Knowledge (có cấu trúc) | Công cụ | Cây khai cuộc theo FEN: tên, ECO, biến, repertoire, opening book; thống kê nước từ Lichess Explorer và từ ván của người dùng | SQLite; `chess-openings`; PGN repertoire; Polyglot `.bin`; Lichess Explorer (cache) | FEN → tên, biến, nước rời lý thuyết, thống kê |
| M6 | Tactics Service | Công cụ | Gọi tên đòn; nhận xét theo mẫu; chọn puzzle theo chủ đề và độ khó; Elo puzzle theo chủ đề | `python-chess`, kho puzzle Lichess | FEN + biến → motif; chủ đề + Elo → bài tập |
| M7 | Text Knowledge (RAG) | Công cụ | Sách, ghi chú, chú thích PGN; tìm kiếm có lọc theo ECO, cấu trúc tốt, chủ đề, dải Elo | Embedding đa ngôn ngữ local, `sqlite-vec` hoặc Chroma | Câu hỏi + bộ lọc → đoạn tài liệu kèm nguồn |
| — | Cổng kiến thức `lookup_knowledge` | Công cụ | Gộp M5, M7, M10: tra cây biến theo FEN trước, rồi thống kê, rồi sách; xếp hạng và cắt theo ngân sách token | Python | FEN + câu hỏi → một kết quả đã gộp |
| M8 | Game Sync (đa nguồn) | Dữ liệu | Lớp `GameSource` với hai adapter: Chess.com và Lichess; kéo ván mới và lịch sử Elo; chống trùng ván; đưa vào hàng đợi phân tích | `httpx`, Chess.com Published-Data API, Lichess API | Username từng nền tảng → PGN, metadata, Elo |
| M9 | Player Profile, SRS & Sessions | Dữ liệu | Hồ sơ điểm yếu; thẻ ôn FSRS; ghi chú phiên hỏi đáp | SQLite, `py-fsrs` | Kết quả phân tích, ghi chú → thẻ ôn, thống kê |
| M10 | Endgame (tùy chọn) | Công cụ | Kết quả chính xác cho tàn cuộc ít quân; không cài tablebase trên máy, chỉ gọi API khi cần thông qua lookup\_knowledge | Lichess Tablebase API (cache) | FEN ≤ 7 quân → thắng/hòa/thua |
| **M11** | **Goals & Plan (cốt lõi)** | Ứng dụng | Chỉ số kỹ năng từ ván cả hai nền tảng; mức chuẩn theo Elo; quy đổi Elo hiệu chỉnh theo dữ liệu cá nhân; phân tích khoảng cách theo kỹ năng và giai đoạn; trọng tâm tuần và bộ puzzle gợi ý; dự báo | Python, SQLite, `benchmark-builder` | Ván đã phân tích, kết quả tập → chỉ số, khoảng cách, kế hoạch |
| — | Claude Desktop (ngoài app) | Giao tiếp | Hỏi đáp theo ván; đặt mục tiêu, điều chỉnh kế hoạch; giảng bằng tiếng Việt | Ứng dụng Claude cho Windows, gói Pro | Câu hỏi → lời giảng dựa trên kết quả công cụ |
| M12 | In-app Coach (tùy chọn) | Giao tiếp | Chat trong app cho người không dùng Claude Desktop: vòng lặp gọi công cụ với cùng tool registry như M3; giới hạn lượt gọi và chi phí tháng; lưu lịch sử chat theo ván | Lớp LLMProvider với adapter Anthropic, OpenAI, Gemini | Câu hỏi + API key của người dùng → lời giảng |

**Quy tắc phối hợp:** M4–M10 luôn trả về dữ liệu có cấu trúc (JSON) và không phụ thuộc LLM. Cùng một bộ công cụ phục vụ cả UI (qua M2) lẫn Claude (qua M3), nên số liệu Claude nói luôn khớp với số liệu trên bàn cờ. Chat trong app (M12) dùng lại đúng bộ công cụ này qua tool registry chung.

**Cấu hình Stockfish đề xuất:**

- Bảng phân tích trực tiếp (Stockfish A): một tiến trình riêng, `MultiPV=3`, phân tích không giới hạn thời gian cho tới khi thế cờ đổi, gửi cập nhật tối đa 4 lần/giây; dừng khi ẩn bảng.
- Đo chỉ số (Stockfish B, chạy nền): độ sâu cố định 16 và MultiPV=2 cho mọi nước, dùng chung cho người dùng và bảng mức chuẩn; số luồng = số nhân CPU − 2, `Hash` 256–1024 MB.
- Biến hiển thị cho nước sai: phân tích lại ở độ sâu 18–22, MultiPV=3, chỉ để hiển thị và giảng, không dùng tính chỉ số.

## API và giao thức tích hợp

Không có API nào tính phí. Hệ thống dùng 5 nguồn miễn phí bên ngoài, một kết nối MCP local tới Claude Desktop, và REST API nội bộ giữa giao diện, MCP server với backend.

### API bên ngoài

| API | Endpoint chính | Xác thực | Dùng bởi | Chi phí | Lưu ý |
| --- | --- | --- | --- | --- | --- |
| [Chess.com Published-Data API](https://www.chess.com/news/view/published-data-api) | `GET api.chess.com/pub/player/{user}/games/archives` rồi `GET .../games/{YYYY}/{MM}`; `GET .../player/{user}/stats` (Elo) | Không cần key | M8 | Miễn phí | Gửi `User-Agent` có tên app và cách liên hệ; gọi tuần tự; dữ liệu Game Review và Insights của Premium không có trong API |
| [Lichess API: ván và Elo của người dùng](https://lichess.org/api) | `GET lichess.org/api/games/user/{user}?since=...&clocks=true&evals=true` (PGN hoặc ndjson); `GET lichess.org/api/user/{user}/rating-history` | Không bắt buộc; dùng token cá nhân để tải nhanh hơn | M8 | Miễn phí | Kết quả dạng stream, đọc từ từng dòng; chỉ tải ván từ lần đồng bộ trước |
| [Lichess Opening Explorer](https://lichess.org/api#tag/Opening-Explorer) | `GET explorer.lichess.ovh/masters?fen=...` và `/lichess?fen=...&ratings=...` | Bắt buộc token OAuth cá nhân | M5 | Miễn phí | Cache theo FEN; khi không phản hồi thì dùng dữ liệu offline |
| [Lichess Tablebase](https://lichess.org/api#tag/Tablebase) | `GET tablebase.lichess.ovh/standard?fen=...` | Kiểm tra lại khi triển khai | M10 (tùy chọn) | Miễn phí | Chỉ gọi khi thế cờ ≤ 7 quân |
| [Kho dữ liệu mở Lichess](https://database.lichess.org/) | File puzzle (người dùng tải một lần); kho ván theo tháng chỉ dùng phía nhà phát triển | Không cần | M6, M11 | Miễn phí (CC0) | Người dùng chỉ tải file puzzle ở lần chạy đầu; bảng mức chuẩn dựng sẵn phía nhà phát triển |

### Kết nối Claude Desktop qua MCP

Claude Desktop tự khởi chạy MCP server (M3) dưới dạng tiến trình con, giao tiếp qua stdio; không cần API key, không mở cổng mạng. Luợt dùng tính vào hạn mức của gói Claude Pro. Cài theo một trong hai cách:

- **Desktop extension (khuyến nghị):** app tạo file `ChessCoach.mcpb` trỏ tới MCP server của bản đang cài và mở bằng Claude Desktop; người dùng bấm Install (Cài đặt → “Cài vào Claude Desktop”).
- **Cấu hình tay:** thêm mục sau vào `%APPDATA%\Claude\claude_desktop_config.json` rồi khởi động lại Claude Desktop. Bộ cài của app có thể tự ghi mục này.

```json
{
  "mcpServers": {
    "chess-coach": {
      "command": "C:\\Users\\<user>\\AppData\\Local\\Programs\\ChessCoach\\chesscoach-mcp.exe"
    }
  }
}
```

M3 gọi backend tại `http://127.0.0.1:<port>` (cổng đọc từ file `%LOCALAPPDATA%\ChessCoach\runtime.json` do app ghi khi khởi động, kèm một token ngẫu nhiên để chỉ M3 gọi được). Nếu app chưa mở, M3 trả về thông báo “Hãy mở ChessCoach” để Claude chuyển lại cho người dùng.

### Công cụ MCP

17 công cụ, mỗi công cụ khai báo bằng JSON Schema với mô tả ngắn và trả về JSON đã cắt theo ngân sách token. Claude chỉ biết hệ thống qua đúng danh sách này.

| Công cụ | Nhóm | Tham số | Kết quả trả về (đã cắt theo ngân sách) |
| --- | --- | --- | --- |
| `set_goal` | Mục tiêu | `target_elo`, `platform`, `time_class`, `deadline`, `minutes_per_week` | Mã mục tiêu, chỉ số ban đầu, dải chuẩn được dùng |
| `get_gap_analysis` | Mục tiêu | `goal_id` | Từng chỉ số: hiện tại, trung vị và phân vị dải mục tiêu, độ ưu tiên; top 3 điểm yếu kèm chủ đề nên học (từ bản đồ nội dung) |
| `save_plan` | Mục tiêu | `goal_id`, `week_start`, `focus[]` | Mã kế hoạch hoặc lỗi ràng buộc (vượt quỹ thời gian, nội dung lệch dải) |
| `get_progress` | Mục tiêu | `goal_id`, `period` | Xu hướng chỉ số, Elo trên từng nền tảng, số bài đã làm so với gợi ý của tuần, dự báo so với thời hạn |
| `get_current_view` | Phiên | (không) | Ván và nước đang xem trong app: `game_id`, `ply`, FEN, nước đã đi, điểm |
| `get_game` | Phiên | `game_id`, `full?` | Game digest (mặc định) hoặc PGN đầy đủ khi `full=true`; kèm `platform`, Elo hai bên |
| `list_mistakes` | Phiên | `game_id`, `limit?` (mặc định 5) | Sai lầm lớn nhất: nước, mức tụt điểm, nước tốt nhất, motif; ghi chú của người dùng tại nước đó nếu có |
| `save_session_note` | Phiên | `game_id`, `summary`, `lessons[]`, `review_plies[]?`, `asked_questions[]?`, `mindset_updates[]?` (ply, nhãn, xác nhận/sửa) | Mã ghi chú; tạo thẻ ôn cho các nước được chọn; cập nhật nhãn tư duy |
| `get_engine_lines` | Phân tích | `fen` hoặc `game_id` + `ply`; `move?`; `n` (1–5) | Top n biến (≤ 8 nước) kèm điểm; nếu có `move` thì kèm đánh giá nước đó và mức tụt điểm |
| `explain_move` | Phân tích | game\_id + ply, hoặc fen + move; depth (short / medium / deep) | Sự kiện theo 5 tầng (trực tiếp, chiến thuật, thế cờ, kế hoạch, nguyên tắc) và nhãn tư duy nếu là nước sai; khoảng 500–900 token |
| `compare_openings` | Kiến thức | openings\[\] (2–3: tên, ECO hoặc chuỗi nước); elo\_band? | Bảng so sánh: kết quả theo dải và của người dùng, cấu trúc tốt, phá tốt, nhập thành, nhịp ván, chủ đề chiến thuật, độ nặng lý thuyết, đánh giá engine |
| `verify_line` | Kiến thức | moves (SAN); fen? (mặc định thế ban đầu) | Từng nước: hợp lệ, tên khai cuộc, độ phổ biến; đánh giá engine cuối chuỗi; nước đầu tiên bị coi là sai |
| `detect_motifs` | Phân tích | `fen`, `line` | Motif kèm ô và quân liên quan |
| `lookup_knowledge` | Kiến thức | `fen?`, `question?`, `parts[]` (opening, stats, books, tablebase), `elo_band?` | Kết quả đã gộp: tên khai cuộc/biến/ECO, nước rời lý thuyết, thống kê nước và tỷ lệ thắng, ≤ 3 đoạn sách kèm nguồn, kết quả tablebase |
| `get_player_profile` | Cá nhân | `platform?` | Điểm yếu chính, khai cuộc hay thua, lịch sử Elo rút gọn trên từng nền tảng; tóm tắt ghi chú nước đi (lối chơi, nhận định); `coach_prefs`, `rules_version` |
| `compare_with_past` | Cá nhân | `game_id` | Ván trước cùng khai cuộc hoặc cùng loại sai lầm, số lần lặp lại |
| `get_puzzles` | Cá nhân | `themes[]`, `rating_min`, `rating_max`, `count` | Bài tập: FEN, lời giải, độ khó, chủ đề |

**Mẫu câu lệnh MCP (prompts):** M3 công bố sẵn các mẫu như “Phân tích ván”, “Ôn khai cuộc của ván này”, “Tìm 3 bài học”, “Kết thúc phiên”, “Đặt mục tiêu”, “Đánh giá tuần” (mẫu cuối phiên nhắc Claude gọi `save_session_note`). Nếu Claude Desktop hiển thị chúng trong menu, mỗi phiên bắt đầu bằng một cú bấm; nếu không, dùng câu mở đầu mà app chép vào clipboard.

### REST API của backend (UI và M3 ↔ M2)

| Phương thức | Đường dẫn | Mục đích |
| --- | --- | --- |
| `POST` | `/goals` | Tạo mục tiêu |
| `GET` | `/goals/{id}/gap` | Phân tích khoảng cách so với mức chuẩn |
| `GET/PUT` | `/goals/{id}/plan` | Đọc / lưu trọng tâm tuần (có kiểm tra ràng buộc) |
| `GET` | `/goals/{id}/progress` | Xu hướng chỉ số, số bài đã làm so với gợi ý, dự báo |
| `GET` | `/improve` | Trang Cải thiện: điểm yếu xếp hạng, trọng tâm tuần, bộ puzzle gợi ý, thẻ ôn đến hạn |
| `POST` | `/repertoire` | Repertoire suy ra từ ván; ghim hoặc bỏ một nước |
| `GET` | `/benchmarks?band=` | Mức chuẩn của một dải Elo |
| `POST` | `/sync?platform=chesscom\|lichess` | Đồng bộ ván và Elo từ một hoặc cả hai nền tảng |
| `GET` | `/ratings?platform=&time_class=` | Lịch sử Elo |
| `GET` | `/games?limit=&offset=&platform=&exclude_time_class=&bookmarked=` | Danh sách ván, mới nhất trước; `exclude_time_class` (lặp được) ẩn thể thức khỏi danh sách, ván vẫn ở DB; `bookmarked=true` chỉ lấy ván đã đánh dấu; trả `total`, `hidden` (số ván bị ẩn), `items` (mỗi ván có `bookmark`) |
| `PUT/DELETE` | `/games/{id}/bookmark` | Đánh dấu ván để xem lại hoặc phân tích sâu sau (kèm ghi chú ngắn) / bỏ đánh dấu |
| `POST` | `/games/import` | Nhập một hoặc nhiều ván từ file PGN (chống trùng như đồng bộ) |
| `WS` | `/analysis/stream` | Top 3 biến cập nhật liên tục |
| `GET` | `/moves/explain?game_id=&ply=&depth=` hoặc `?fen=&move=&depth=` | Giải thích 5 tầng và nhãn tư duy (nguồn cho explain\_move) |
| `POST` | `/mistakes/{id}/mindset-feedback` | Người dùng xác nhận, bác bỏ hoặc chọn lại nhãn tư duy, kèm ghi chú |
| `GET` | `/openings/compare?ids=&band=` | So sánh 2–3 khai cuộc (nguồn cho compare\_openings) |
| `POST` | `/openings/verify-line` | Kiểm tra một chuỗi nước (nguồn cho verify\_line) |
| `GET` | `/coach/rules?lang=&format=full\|project` | Bộ quy tắc AI coach và rules\_version; dùng cho nút “Chép hướng dẫn Project” và system prompt của M12 |
| `GET` / `POST` | `/tools` · `/tools/{name}` | Schema 17 công cụ và mẫu câu lệnh; chạy một công cụ qua tool registry (chỉ M3 gọi, cần token) |
| `GET/PUT` | `/view/current` | Thế cờ đang xem |
| `GET` | `/games/{id}` · `/games/{id}/digest` · `/games/{id}/mistakes` | Dữ liệu ván, bản tóm tắt, sai lầm |
| `GET/POST` | `/games/{id}/notes` | Ghi chú phiên hỏi đáp |
| `GET` | `/knowledge/lookup` | Cổng kiến thức (dùng cho `lookup_knowledge`) |
| `POST` | `/knowledge/import` | Nạp PGN, sách PDF/EPUB, ghi chú, opening book |
| `GET` | `/training/due` | Thẻ ôn đến hạn (kèm ngữ cảnh ván hoặc puzzle) |
| `POST` | `/training/{card_id}/answer` | Ghi kết quả ôn tập FSRS |
| `POST/DELETE` | `/training/cards` · `/training/{card_id}` | Thêm thẻ từ một nước của ván; tạm ẩn thẻ |
| `GET/POST` | `/puzzles/status` · `/puzzles/import` | Trạng thái kho puzzle; nạp file puzzle Lichess (chạy nền, có tiến độ) |
| `GET` | `/puzzles?themes=&exclude=&rating_min=&rating_max=&count=` | Bộ puzzle theo bộ lọc (nguồn cho get\_puzzles) |
| `POST` | `/puzzles/{id}/attempt` · `GET` `/puzzles/ratings` | Ghi lượt giải, cập nhật Elo puzzle theo nhóm chủ đề |
| `GET/PUT/DELETE` | `/games/{id}/move-notes` · `/games/{id}/move-notes/{ply}` | Ghi chú nước đi của người dùng (mục đích, mức tự tin, suy nghĩ) |
| `GET` | `/move-notes/summary?platform=&time_class=&games=` | Tổng hợp ghi chú: lối chơi, ý định hay sai, tự tin so với kết quả, đề xuất |
| `GET` | `/profile?platform=&time_class=&games=` | Hồ sơ người chơi (trang “Hồ sơ”): Elo, độ chính xác, chất lượng nước đi, chỉ số kỹ năng so với mức chuẩn, xu hướng, kết quả, khai cuộc |
| `GET/PUT` | `/settings` | Username Chess.com và Lichess, token, ngôn ngữ (vi/en), ngưỡng phân loại nước, trọng số kỹ năng, coach\_prefs (độ sâu giải thích, phong cách luyện, giọng), bộ lọc puzzle |
| `GET` | `/tips/params` | Các ngưỡng đang dùng (độ sâu, ngưỡng phân loại, giai đoạn, nhãn tư duy…) để trang “Mẹo & thuật ngữ” giải thích bằng số thật |

## Dữ liệu và lưu trữ

Toàn bộ dữ liệu nằm trong thư mục `%LOCALAPPDATA%\ChessCoach\`, gồm một file SQLite chính và một kho vector. Bộ dữ liệu được giữ tối giản cho mục tiêu huấn luyện cá nhân: nguồn quan trọng nhất là ván của chính người dùng. Tổng dung lượng khoảng 1,5–2 GB, phần lớn là kho puzzle đầy đủ (ước tính).

### Bộ dữ liệu đi kèm (tối giản)

| Dữ liệu | Nguồn | Quy mô | Dùng bởi | Giấy phép | Cách có |
| --- | --- | --- | --- | --- | --- |
| Ván của người dùng | Chess.com và Lichess (API) | Tùy người dùng | M8, M4, M9, M11 | Dữ liệu của chính người dùng | Đồng bộ tự động |
| Tên khai cuộc và ECO | [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings) | 3.507 khai cuộc, vài trăm KB | M5 | CC0 | Đóng gói sẵn |
| Kho puzzle đầy đủ | [database.lichess.org](https://database.lichess.org/) | 6.057.356 bài (bản 29/07/2026); file nén khoảng 250–300 MB, sau khi nạp khoảng 2,4 GB (`puzzles.sqlite`, tách khỏi dữ liệu cá nhân) | M6, M11 | CC0 | Tải và nạp ở lần chạy đầu (vài phút) |
| Bảng mức chuẩn Elo | Tính từ một mẫu ván của kho Lichess | Vài trăm KB | M11 | CC0 (dữ liệu gốc) | Dựng một lần phía nhà phát triển, đóng gói sẵn |
| Stockfish 19 | [stockfishchess.org](https://stockfishchess.org/) | Một file `.exe` kèm mạng NNUE | M4 | GPLv3 | Đóng gói sẵn |
| Sách, ghi chú | Người dùng tự nạp | Bắt đầu trống; nên bắt đầu với 1–2 cuốn về khai cuộc đang chơi | M7 | Chỉ dùng cá nhân | `/knowledge/import` |

**Đã cân nhắc nhưng không dùng:** Lichess Evaluation Database (Stockfish trên máy tự tính đủ nhanh, cache theo FEN là đủ); kho ván theo tháng và Lichess Elite Database (chỉ cần lúc dựng bảng mức chuẩn; thống kê nước đi dùng Lichess Opening Explorer có cache hoặc ván của chính người dùng); Syzygy tablebase cài local (ở trình dưới 2000 Stockfish xử lý tàn cuộc đủ chính xác, khi cần thì gọi API Lichess Tablebase); TWIC, Lumbra's Gigabase, Caissabase (phục vụ chuẩn bị khai cuộc chuyên sâu, ít giúp cải thiện ở trình phong trào, giấy phép không rõ).

### Kho puzzle: nạp đầy đủ, lọc khi dùng

App nạp toàn bộ kho puzzle một lần, nhưng chỉ lưu các cột cần dùng (`PuzzleId`, `FEN`, `Moves`, `Rating`, `RatingDeviation`, `Popularity`, `NbPlays`, `Themes`, `OpeningTags`), tạo chỉ mục theo `Rating`, `Popularity` và bảng nối `puzzle_theme`. Truy vấn theo bộ lọc chỉ mất vài mili giây; khi người dùng lên trình không cần nạp lại.

Bộ lọc puzzle trong Cài đặt (áp dụng lúc lấy bài, không xóa dữ liệu):

| Bộ lọc | Mặc định | Ghi chú |
| --- | --- | --- |
| Khoảng Elo | Elo puzzle của nhóm chủ đề ± 150, tự dịch theo Elo | Cho phép đổi độ rộng hoặc cố định khoảng thủ công |
| Chủ đề | Theo trọng tâm tuần của M11 | Chọn thêm hoặc loại trừ chủ đề (ví dụ bỏ `mateIn1`) |
| Độ phổ biến tối thiểu | 80 (thang -100 đến 100) | Loại bài bị đánh giá kém |
| Số lượt đã giải tối thiểu | 1.000 | Bài có Elo ổn định hơn |
| Khai cuộc | Tắt | Bật để chỉ lấy bài thuộc các khai cuộc trong repertoire (dùng `OpeningTags`) |
| Giai đoạn | Tất cả | Khai cuộc / trung cuộc / tàn cuộc (theo nhãn chủ đề của Lichess) |
| Đã giải đúng | Ẩn trong 30 ngày | Bài giải sai vào lịch ôn FSRS thay vì lặp ngẫu nhiên |

Các giá trị mặc định trên là điểm khởi đầu, chỉnh lại theo trải nghiệm thực tế.

### Các bảng SQLite chính

Bảng dưới là tóm tắt; DDL trong `docs/technical-design.md` là chuẩn.

| Bảng | Nội dung | Cột chính |
| --- | --- | --- |
| `goals` | Mục tiêu | `id`, `target_elo`, `platform`, `time_class`, `deadline`, `minutes_per_week`, `baseline_at`, `status`, `created_via` |
| `plans`, `plan_focus` | Trọng tâm tuần (1–3, không chia theo ngày), mỗi trọng tâm gắn chủ đề puzzle và số bài gợi ý cho cả tuần | `id`, `goal_id`, `week_start`, `author`; `rank`, `metric`, `phase`, `puzzle_themes`, `suggested_count`, `done_count` |
| `repertoire` | Repertoire suy ra từ ván: tại thế cờ người dùng phải đi, nước được chơi từ 3 lần và chiếm từ 60% số lần gặp, theo màu quân; người dùng ghim, bỏ hoặc thêm được | `id`, `color`, `epd`, `move_uci`, `times`, `share`, `score`, `engine_ok`, `origin`, `user_status` |
| `skill_snapshots` | Chỉ số kỹ năng theo thời gian | `taken_at`, `platform` (hoặc `all`), `metric`, `phase`, `value`, `low`, `high`, `sample_games` |
| `benchmarks` (trong `benchmarks.sqlite`) | Mức chuẩn theo dải Elo | `source`, `band`, `time_class`, `metric`, `phase`, `p25`, `median`, `p75`, `n_games`, `engine_version`, `depth`, `metrics_version` |
| `curriculum` | Bản đồ nội dung theo dải | `band`, `skill`, `topic`, `kind`, `knowledge_ref` |
| `rating_map` | Quy đổi Elo giữa nền tảng | `from_platform`, `to_platform`, `time_class`, `from_elo`, `to_elo`, `source` (mặc định / hiệu chỉnh theo dữ liệu cá nhân) |
| `rating_history` | Elo theo ngày trên từng nền tảng | `platform`, `time_class`, `date`, `rating` |
| `games` | Ván từ Chess.com, Lichess hoặc file PGN nhập tay | `id`, `platform` (`chesscom`/`lichess`/`local`), `platform_game_id` (duy nhất theo nền tảng), `fingerprint` (ván nhập không có ID), `source` (`sync`/`import`), `pgn`, `played_at`, `time_class`, `color`, `result`, `termination`, `eco`, `user_elo`, `opp_elo`, `platform_eval` (tham khảo), `counts_for_metrics`, `left_theory_ply`, `analysis_status` |
| `move_analysis` | Kết quả Stockfish của app cho từng nước | `game_id`, `ply`, `is_user_move`, `phase`, `epd_before`, `move_uci`, `best_uci`, `cp_*`/`mate_*` (tốt nhất, tốt thứ hai, đã đi), `wp_best`, `wp_second`, `wp_played`, `wp_drop`, `class`, `missed_tactic`, `motifs`, `top_lines`, `clock_ms`, `engine_version`, `depth` |
| `game_digests` | Bản tóm tắt ván tính sẵn cho Claude | `game_id`, `json` (khai cuộc, nước rời lý thuyết, diễn biến điểm, bước ngoặt, sai lầm, kiến thức liên quan), `built_at` |
| `mistakes` | Sai lầm đã gắn nhãn | `id`, `game_id`, `ply`, `phase`, `eco`, `motif`, `kind` (inaccuracy/mistake/blunder/missed\_tactic), `mindset`, `mindset_confidence`, `mindset_feedback`, `mindset_user_label`, `mindset_user_note`, `comment` |
| `game_bookmarks` | Ván người dùng đánh dấu để xem lại hoặc phân tích sâu sau | `game_id`, `note`, `created_at`, `updated_at` |
| `session_notes` | Bài học từ phiên hỏi đáp | `id`, `game_id`, `created_at`, `summary`, `lessons`, `review_plies`, `asked_questions`, `chat_url` |
| `current_view` | Thế cờ đang xem | kind (game / puzzle / analysis), ref\_id, ply, fen, updated\_at |
| `review_cards` | Thẻ ôn tập FSRS | `id`, `epd`, `answer_moves`, `kind` (mistake/opening/puzzle), `source` (app/claude/coach), `mistake_id`, `repertoire_id`, `due`, `stability`, `difficulty`, `reps`, `lapses` |
| `puzzles`, `puzzle_theme`, `puzzle_attempts`, `theme_ratings` | Kho puzzle, lịch sử giải, Elo puzzle Glicko-2 theo nhóm chủ đề | `id`, `fen`, `moves`, `rating`, `popularity`, `nb_plays`, `opening_tags`; `theme`; `attempted_at`, `solved`, `seconds`; `theme_group`, `rating`, `rd`, `volatility` |
| `opening_nodes` | Cây khai cuộc theo thế cờ | `epd`, `eco`, `name`, `variation`, `source` (chess-openings / PGN / Polyglot) |
| `knowledge_items` | Mục kiến thức văn bản (bản gốc của vector store) | `id`, `source`, `chapter`, `page`, `text`, `fen?`, `eco?`, `structure?`, `theme?`, `elo_band` |
| `explorer_cache`, `tablebase_cache` | Cache Lichess Explorer và Tablebase | `fen`, `source`, `json`, `fetched_at` |
| `tool_log` | Log lời gọi công cụ MCP | `ts`, `tool`, `est_tokens`, `ms` |
| `settings` | Cấu hình (token lưu trong Credential Manager) | `key`, `value` |
| chat\_messages | Lịch sử chat trong app (chế độ 2), theo ván | session\_id, game\_id, role, content, tool\_calls, verified, provider, model, ts |
| llm\_usage | Token và chi phí API theo lần gọi (chế độ 2) | ts, provider, model, input\_tokens, cached\_tokens, cache\_write\_tokens, output\_tokens, cost\_usd |
| jobs | Hàng đợi việc nền (`sync`, `analyze`, `metrics`, `digest`, `repertoire`, `puzzle_import`, `weekly_reminder`) | id, kind, payload, dedupe\_key, priority, status, attempts, run\_after, last\_error |
| `sync_state`, `sync_archive` | Mốc đồng bộ theo nền tảng; ETag theo tháng của Chess.com | `platform`, `username`, `last_end_time`, `last_success_at`; `month`, `etag` |

### Kho kiến thức và pipeline nạp

Kiến thức chia làm hai loại, lưu khác nhau nhưng tra qua một cổng chung `lookup_knowledge`:

- **Có cấu trúc (M5):** cây khai cuộc theo FEN, ghép từ `chess-openings`, PGN repertoire của người dùng và opening book Polyglot. Tra chính xác theo thế cờ.
- **Văn bản (M7):** sách, ghi chú, chú thích trong PGN. Mỗi đoạn gồm nội dung, FEN đi kèm (nếu có), nguồn (sách, chương, trang) và nhãn `eco`, `structure`, `theme`, `elo_band`. Tìm hai bước: lọc theo nhãn, rồi xếp hạng theo vector kết hợp từ khóa (BM25).

Pipeline nạp (`/knowledge/import`):

| Đầu vào | Xử lý | Vào đâu |
| --- | --- | --- |
| PGN có chú thích (ví dụ Lichess Study tự soạn, file repertoire) | Nước đi → cây biến; chú thích → đoạn văn bản gắn FEN | M5 + M7 |
| Sách PDF/EPUB | Chia đoạn theo ý; sơ đồ bàn cờ → FEN bằng công cụ nhận dạng ảnh, kiểm tra bằng `python-chess`; biến trong sách kiểm tra lại bằng Stockfish | M7 |
| Opening book Polyglot (`.bin`) | Đọc trọng số nước theo thế cờ | M5 |
| Ghi chú cá nhân | Gắn nhãn khai cuộc, chủ đề | M7 |

**Mô hình embedding** là mô hình nhỏ biến một đoạn văn thành một vector số; hai đoạn cùng ý nghĩa cho ra hai vector gần nhau, nhờ vậy M7 tìm được đoạn sách liên quan đến câu hỏi dù không trùng từ khóa. Đề xuất: **`multilingual-e5-small`** (khoảng 118 triệu tham số, hiểu cả tiếng Việt và tiếng Anh, chạy CPU nhanh, bản ONNX lượng tử hóa khoảng 120 MB) qua thư viện `fastembed` hoặc `sentence-transformers`. Phương án mạnh hơn nếu máy khỏe: `bge-m3` (khoảng 2 GB). Mô hình chỉ được tải khi người dùng bật kho sách (M7 thuộc giai đoạn sau), không tốn phí. Nhãn `elo_band` giúp M11 chỉ đề xuất nội dung vừa trình độ.

## Luồng nghiệp vụ chính

Năm luồng chính dùng chung các công cụ M4–M11. Luồng 5 (mục tiêu) là luồng bao trùm: nó quyết định người dùng luyện gì ở trang “Cải thiện”. Luồng 3 và 5 có thể dùng Claude Desktop; các luồng khác chạy hoàn toàn trong app.

### Luồng 1: Nhập và nhận xét ván đã chơi

1. Ván đến từ đồng bộ Chess.com/Lichess (M8) hoặc người dùng kéo thả file PGN (`POST /games/import`), ví dụ ván vừa đánh với bot trên Chess.com rồi tải PGN về.
2. M4 phân tích nền từng nước ở độ sâu đo chỉ số (mặc định 16) để chấm điểm, và ở độ sâu 18–22 cho các nước sai để lưu top 3 biến hiển thị; M5 gắn khai cuộc, đánh dấu nước rời lý thuyết; mỗi nước được gắn giai đoạn ván.
3. Nước có mức giảm xác suất thắng vượt ngưỡng được phân loại inaccuracy / mistake / blunder; M6 chạy `detect_motifs` và sinh nhận xét theo mẫu, ví dụ “Blunder: để lọt đòn chĩa đôi ở e6. Nước tốt hơn: Nd4 (+1.2)”; cơ hội đòn bị bỏ lỡ được ghi là “missed tactic”. M9 lưu sai lầm và tạo thẻ ôn.
4. Khi xem lại ván, nhận xét hiện **ngay tại nước sai**: bàn cờ dừng ở nước đó, hiện nhãn, câu nhận xét, mũi tên nước tốt hơn và nút “Thử lại” để người dùng tự tìm nước đúng trước khi xem đáp án.

### Luồng 2: Bảng phân tích top 3 nước

1. Khi bảng phân tích mở, UI gửi FEN hiện tại qua `/analysis/stream`.
2. M4 chạy Stockfish với `MultiPV=3`, đẩy cập nhật khi độ sâu tăng: điểm từng biến, chuỗi nước đã đổi sang SAN.
3. UI hiển thị thanh đánh giá, 3 dòng dạng `+0.8  Nf3 d5 c4 e6 Nc3…`, và 3 mũi tên trên bàn cờ đậm nhạt theo thứ hạng. Rê chuột vào một nước trong chuỗi hiện bàn cờ nhỏ tại nước đó; bấm vào thì đi thử biến đó.
4. Khi thế cờ đổi, M4 dừng phân tích cũ và bắt đầu phân tích mới; khi ẩn bảng, M4 dừng hẳn để tiết kiệm CPU.

### Luồng 3: Phân tích ván và phiên hỏi đáp riêng cho từng ván

1. Ván đã qua Luồng 1 (phân tích, gắn nhãn, nhận xét); M4 tạo sẵn game digest.
2. Người dùng mở trang ván trong app và bấm **“Hỏi về ván này”**. App chép vào clipboard câu mở đầu, ví dụ “Phiên hỏi đáp ván #142”.
3. Trong Claude Desktop, người dùng mở **một cuộc chat mới trong Project “Huấn luyện cờ”** và dán câu đó (hoặc chọn mẫu “Phân tích ván”). Claude gọi `get_game` (game digest) và `list_mistakes`, tóm tắt ván và 3–5 sai lầm chính.
4. Người dùng bấm qua lại các nước trong app (UI cập nhật `/view/current`) và hỏi “Nước này sao?”. Claude gọi `get_current_view`, `get_engine_lines`, `detect_motifs`, khi cần thêm `lookup_knowledge`, `compare_with_past`, rồi giảng.
5. Khi kết thúc (mẫu “Kết thúc phiên”), Claude gọi `save_session_note` kèm danh sách nước cần tạo thẻ ôn. App hiển thị bài học trên trang ván, cập nhật hồ sơ và lịch ôn.

Mỗi ván một cuộc chat giúp ngữ cảnh gọn và đỡ tốn hạn mức Pro hơn một cuộc chat dài cho nhiều ván. Lịch sử chat nằm trong Claude; phần quan trọng (bài học, thẻ ôn) nằm trong app nhờ `save_session_note`.

#### Câu hỏi gợi ý trong mỗi phiên phân tích ván

App giữ một **ngân hàng câu hỏi mẫu** (file `question_bank.vi.json` / `.en.json`), mỗi mẫu có điều kiện áp dụng và chỗ trống được điền từ game digest (nước, motif, tên khai cuộc). Với mỗi ván, app chọn 4–6 câu khớp nhất: luôn có 1 câu tổng quan, các câu còn lại ưu tiên sai lầm lớn nhất, giai đoạn yếu nhất và điểm yếu đang là trọng tâm tuần.

| Nhóm | Điều kiện | Câu hỏi mẫu | Công cụ Claude sẽ gọi |
| --- | --- | --- | --- |
| Tổng quan | Luôn có | “Ván này tôi thua/thắng vì điểm bước ngoặt nào?” | `get_game`, `list_mistakes` |
| Sai lầm | Có blunder hoặc mistake | “Vì sao {nước} ở nước {số} là sai, và {nước tốt nhất} tốt hơn thế nào?” | `get_engine_lines`, `detect_motifs` |
| Bỏ lỡ đòn | Có missed tactic | “Tôi đã bỏ lỡ đòn gì ở nước {số}? Dấu hiệu nào lẽ ra phải nhận ra?” | `get_engine_lines`, `detect_motifs` |
| Khai cuộc | Rời lý thuyết trước nước 10 hoặc lệch repertoire | “Trong {tên khai cuộc}, nước {số} người ta thường đi gì và ý tưởng là gì?” | `lookup_knowledge` (opening, stats) |
| Trung cuộc | Giai đoạn mất nhiều xác suất thắng nhất | “Kế hoạch đúng ở trung cuộc ván này là gì, tôi đã đi lệch từ đâu?” | `get_engine_lines`, `get_game` |
| Tàn cuộc | Từng có xác suất thắng ≥ 80% mà không thắng | “Làm sao chuyển hóa thế hơn ở nước {số}?” | `get_engine_lines`, `lookup_knowledge` (tablebase) |
| Thời gian | Blunder khi còn dưới 10% giờ, hoặc thua do hết giờ | “Tôi nên phân bổ thời gian thế nào trong ván này?” | `get_game` (kèm `%clk`) |
| Lặp lại | Motif sai đã gặp trong ván cũ | “Lỗi {motif} này tôi có hay mắc không?” | `compare_with_past` |
| Luyện tập | Luôn có (cuối danh sách) | “Tôi nên luyện puzzle gì từ ván này?” | `get_puzzles`, `get_gap_analysis` |

**Cách hiển thị:**

- **Trong app:** trang ván có khung “Câu hỏi gợi ý”. Bấm một câu thì app nhảy tới nước liên quan (cập nhật `/view/current`) và chép câu hỏi vào clipboard để dán vào Claude Desktop; với M12 thì gửi thẳng vào khung chat. Khi người dùng đứng ở một nước sai, khung này đổi sang 2–3 câu cho riêng nước đó.
- **Trong Claude Desktop:** `get_game` trả về thêm trường `suggested_questions`. Theo Project instructions, sau phần tóm tắt đầu phiên Claude liệt kê các câu này dạng danh sách đánh số, người dùng chỉ cần gõ “2”. Sau mỗi câu trả lời, Claude gợi ý 1–2 câu tiếp theo còn lại trong danh sách.
- Câu đã hỏi được đánh dấu qua `save_session_note` (trường `asked_questions`) để lần mở lại ván không gợi ý lại. Người dùng có thể thêm, sửa, tắt câu mẫu trong Cài đặt.

### Luồng 4: Luyện tập trên trang “Cải thiện”

1. Trang mở đầu bằng **“Bạn kém phần nào”**: 3–5 điểm yếu xếp theo độ ưu tiên từ gap analysis, mỗi điểm ghi rõ kỹ năng, giai đoạn ván, số liệu hiện tại so với mức chuẩn, và 1–2 ván minh họa.
2. **“Nên cải thiện gì”**: trọng tâm tuần hiện tại (từ `save_plan` hoặc bộ chọn quy tắc), tiến độ số bài đã làm so với gợi ý.
3. **“Luyện puzzle nào”**: mỗi trọng tâm có nút mở bộ puzzle theo chủ đề tương ứng (ví dụ trọng tâm “bỏ lỡ đòn chĩa đôi ở trung cuộc” → chủ đề `fork`, `middlegame`), độ khó quanh Elo puzzle chủ đề đó; người dùng chỉnh được bộ lọc.
4. Thẻ ôn đến hạn (FSRS): thế cờ từng sai, biến khai cuộc trong repertoire, thẻ do Claude tạo. Người dùng giải từng bài; M9 ghi kết quả, cập nhật lịch ôn và Elo puzzle theo chủ đề.
5. Giải sai một bài khó hiểu: hỏi trong Claude Desktop “Giải thích bài đang mở”; Claude gọi `get_current_view` và các công cụ liên quan.

### Luồng 5: Đặt mục tiêu và đánh giá hằng tuần

1. **Lần đầu:** người dùng đặt mục tiêu ngay trong app (trang “Mục tiêu”: Elo đích, nền tảng, thể thức, thời hạn, số giờ mỗi tuần), hoặc nói với Claude, ví dụ “1500 rapid Chess.com trong 6 tháng, mỗi tuần 5 giờ” để Claude gọi `set_goal`. App chạy gap analysis và hiển thị 2–3 điểm yếu ưu tiên.
2. App đề xuất trọng tâm tuần đầu bằng quy tắc; nếu dùng Claude, Claude giải thích số liệu, thống nhất trọng tâm với người dùng rồi gọi `save_plan`. Nếu tổng số bài gợi ý vượt quỹ thời gian, `save_plan` từ chối và Claude cắt bớt.
3. **Trong tuần:** người dùng luyện trên trang “Cải thiện” lúc nào cũng được (không cần Claude). Mỗi bài xong và mỗi ván mới được phân tích đều cập nhật `skill_snapshots`.
4. **Cuối tuần:** app gửi thông báo Windows nhắc phiên đánh giá. Người dùng mở chat mới, chọn mẫu “Đánh giá tuần”. Claude gọi `get_progress` và `get_gap_analysis`, nhận xét tiến bộ, chỉ ra chỉ số chững lại, đề xuất điều chỉnh (đổi chủ đề, đổi tỉ lệ thời gian, dời hạn nếu dự báo không kịp) và gọi `save_plan` cho tuần mới.
5. **Khi đạt mốc:** khi một chỉ số vượt trung vị dải mục tiêu và giữ được 2 tuần, app đánh dấu “đạt” và trọng tâm tuần sau chuyển sang điểm yếu kế tiếp. Khi đạt Elo đích, app gợi ý người dùng đặt mục tiêu mới.

## Chế độ hỏi đáp và chia sẻ cho người dùng khác

Mỗi người dùng chọn một trong ba chế độ hỏi đáp trong phần Cài đặt. Chế độ chính là Claude Desktop qua MCP local; người không có Claude Pro dùng chat trong app với API key riêng, hoặc tắt hẳn LLM. Mọi tính năng luyện tập và vòng lặp mục tiêu chạy giống nhau ở cả ba chế độ.

| Chế độ | Dành cho | Cách hoạt động | Chi phí với người dùng |
| --- | --- | --- | --- |
| **1. Claude Desktop + MCP (khuyến nghị)** | Người có Claude Pro | Claude Desktop gọi M3 qua stdio trên máy; dùng đủ công cụ đọc và ghi | 0 (dùng hạn mức gói Pro) |
| **2. Chat trong app (M12) với API key riêng** | Người không có Claude Pro, hoặc muốn dùng model khác | Khung chat trong app; M12 gọi API của Gemini, Claude hoặc OpenAI với cùng bộ công cụ | Gemini 3.1 Flash-Lite: 0 (gói free) đến \~1–4 USD; Claude Haiku 5.5: \~0,4–1,4 USD; GPT-6.1 Terra: \~3,6–13,5 USD (ước tính, xem phần Chi phí) |
| **3. Không dùng LLM** | Mọi người | Phân tích ván, bảng top 3 nước, chỉ số, mục tiêu, trang Cải thiện, puzzle, ôn tập đầy đủ; nhận xét theo mẫu; trọng tâm tuần do bộ chọn theo quy tắc tạo | 0 |

**Chép dữ liệu cho chat AI bất kỳ (dùng được ở cả ba chế độ):** trang ván có nút “Chép phân tích cho AI” và “Tải file .md”. App gom vào một văn bản markdown: hướng dẫn huấn luyện viên rút gọn, thông tin ván, PGN, diễn biến điểm, bước ngoặt, giải thích đủ 5 tầng (kèm FEN, đồng hồ, biến phạt, biến tốt nhất, giả thuyết tư duy) cho các nước sai nặng nhất, và câu hỏi gợi ý. Người dùng dán vào claude.ai, ChatGPT, Gemini (kể cả gói miễn phí) hoặc tải file lên phần Files của một Project. Nút “Hỏi trên claude.ai” ở mục Claude chép câu mở đầu rồi mở claude.ai thành khung chat ghép bên phải bàn cờ (cửa sổ riêng bám theo cửa sổ app, vì claude.ai không cho nhúng) và giữ đăng nhập giữa các lần mở; khi máy đã kết nối thiết bị với claude.ai, Claude gọi công cụ của app như với Claude Desktop (dùng gói claude.ai của người dùng, không cần API key). Muốn hỏi một nước không có trong gói, đứng ở nước đó và bấm “Chép nước này cho AI”. Mọi số liệu vẫn do Stockfish tính; khác với MCP, AI không gọi thêm công cụ được, nên hướng dẫn trong gói yêu cầu AI chỉ dùng số liệu có sẵn và đề nghị người dùng chép thêm khi thiếu. Kết quả phiên (bài học, thẻ ôn) người dùng tự lưu trong app.

Lưu ý: các gói trả phí dành cho người dùng (Claude Pro, ChatGPT Pro, Google AI Pro) **không bao gồm API**; chế độ 2 cần tạo key riêng trên trang dành cho nhà phát triển của từng hãng. Gói free của Gemini API có giới hạn lượt gọi và dữ liệu gửi qua gói này được dùng để cải thiện sản phẩm.

**Không khuyến nghị:** nối ChatGPT (web, Developer mode) qua tunnel. ChatGPT chỉ nhận MCP server từ xa, nên phải đưa dữ liệu ra Internet, thêm OAuth, và có thể bị giới hạn công cụ ghi trên gói cá nhân.

### M12 In-app Coach và tool registry dùng chung

- **Tool registry:** 17 công cụ được khai báo một lần (tên, JSON Schema, hàm xử lý, ngân sách token). M3 công bố registry qua MCP cho Claude Desktop; M12 chuyển cùng registry sang định dạng tool calling của từng API. Hai chế độ luôn nhận cùng dữ liệu, cùng giới hạn kết quả.
- **M12:** vòng lặp gọi công cụ qua lớp `LLMProvider` với ba adapter (Anthropic, OpenAI, Gemini). Dùng chung hướng dẫn huấn luyện viên như Project của Claude; giới hạn số lượt gọi công cụ mỗi câu hỏi; cộng dồn chi phí vào `llm_usage` và tắt khi vượt ngưỡng tháng (mặc định 5 USD). Phiên chat theo ván và lịch sử chat lưu ngay trong app.
- **Bộ sinh kế hoạch theo quy tắc (trong M11):** lấy 2 điểm yếu ưu tiên từ phân tích khoảng cách, trừ thời gian ôn thẻ đến hạn ước tính khỏi quỹ tuần, phần còn lại đổi thành số puzzle gợi ý cho từng trọng tâm (số phút mỗi puzzle cấu hình được; phong cách “ít mà sâu” giảm số bài). Chế độ 3 dùng trực tiếp; chế độ 1 và 2 dùng làm bản nháp để Claude hoặc model tinh chỉnh.
- **Không phụ thuộc công cụ ghi:** mọi thao tác ghi qua công cụ (đặt mục tiêu, lưu kế hoạch, lưu bài học, tạo thẻ ôn) đều có nút tương ứng trong app.

### Chính sách và giấy phép khi chia sẻ

| Vấn đề | Quy tắc |
| --- | --- |
| Tài khoản và API key AI | Mỗi người dùng tài khoản và key của chính mình. [Điều khoản của Anthropic](https://www.anthropic.com/legal/consumer-terms) cấm chia sẻ thông tin đăng nhập, API key hoặc để người khác dùng tài khoản của mình. Không dựng máy chủ dùng key của một người cho cả nhóm. |
| Tài khoản cờ | Mỗi người dùng username Chess.com, Lichess và token Lichess của riêng mình. |
| Stockfish, `python-chess` (GPLv3) | Gửi bộ cài cho người khác là phân phối: kèm file giấy phép và link mã nguồn (ví dụ repo GitHub của app). |
| Sách cờ có bản quyền | Không gửi kho kiến thức đã nạp sách; mỗi người tự nạp sách mình đã mua. Bộ cài chỉ kèm dữ liệu mở (puzzle, khai cuộc của Lichess, CC0) và bảng mức chuẩn do app tính. |
| Dữ liệu cá nhân | Mỗi bản cài độc lập trên máy của người dùng; không có máy chủ chung, không chia sẻ dữ liệu giữa người dùng. |

## Đóng gói và triển khai trên Windows

Ứng dụng được phát hành dưới dạng một bộ cài `ChessCoach-Setup.exe`, chứa cả app và MCP server. Người dùng cần cài thêm Claude Desktop (miễn phí tải, đăng nhập bằng tài khoản Claude Pro); không cần cài Python, Node.js hay trình duyệt riêng.

**Cách đóng gói đề xuất:**

1. **Frontend:** build React thành file tĩnh (`vite build`), đặt trong thư mục `ui/` của backend.
2. **Cửa sổ desktop:** `pywebview` mở cửa sổ dùng Microsoft Edge WebView2, trỏ vào FastAPI tại `127.0.0.1` với cổng ngẫu nhiên. Backend chỉ lắng nghe trên localhost và yêu cầu token cho các lời gọi từ MCP server.
3. **Backend và MCP server:** đóng gói bằng PyInstaller (`--onedir`) thành hai file chạy: `ChessCoach.exe` (app) và `chesscoach-mcp.exe` (M3, nhẹ, chỉ gọi API local).
4. **Stockfish:** kèm sẵn `stockfish.exe` (bản `avx2` và bản tương thích rộng; app tự chọn theo CPU). App chạy tối đa hai tiến trình Stockfish: một cho bảng phân tích trực tiếp và câu hỏi từ Claude, một cho phân tích nền.
5. **Bộ cài:** Inno Setup cài vào `%LOCALAPPDATA%\Programs\ChessCoach` (không cần quyền Administrator), tạo shortcut Start Menu, và hỏi có tự thêm mục `chess-coach` vào cấu hình Claude Desktop hay không (sao lưu file cấu hình cũ trước khi ghi).
6. **Dữ liệu lớn:** kho puzzle và mô hình embedding được tải và nạp ở lần chạy đầu.

**Lần chạy đầu tiên (wizard thiết lập):**

1. Nhập username Chess.com và Lichess, thêm token Lichess (bắt buộc cho Opening Explorer) (lưu trong Windows Credential Manager qua `keyring`).
2. Tải và nạp kho puzzle đầy đủ (vài phút); mô hình embedding chỉ tải khi bật kho sách; tên khai cuộc và bảng mức chuẩn đã có sẵn trong bộ cài.
3. Đồng bộ ván và lịch sử Elo từ Chess.com và Lichess, phân tích nền tối đa 30 ván gần nhất trong 90 ngày, mỗi bên từ 3 phút (cửa sổ chỉ số 100 ván đầy dần theo thời gian) để dựng hồ sơ ban đầu; ván cũ hơn được phân tích khi người dùng mở.
4. **Chọn chế độ hỏi đáp:** Claude Desktop, chat trong app (nhập API key và giới hạn chi phí tháng) hoặc không dùng LLM. Với Claude Desktop, wizard kiểm tra Claude Desktop đã cài chưa, ghi cấu hình MCP (hoặc mở file extension), rồi nhắc người dùng khởi động lại Claude Desktop và kiểm tra `chess-coach` xuất hiện trong mục Connectors.
5. **Tạo Project “Huấn luyện cờ” trong Claude:** wizard hiện sẵn đoạn hướng dẫn dưới đây để người dùng chép vào phần instructions của Project.

Nội dung Instructions của Project (bản rút gọn) và bộ quy tắc đầy đủ cho Claude và M12 nằm ở `docs/coach-rules.md`, mục 11.

**Chế độ offline:** khi không có mạng, app vẫn phân tích ván đã có, nhập PGN, gợi ý top 3 nước, làm puzzle và ôn tập. Chỉ mất phiên hỏi đáp với Claude, thống kê Opening Explorer, chat trong app (M12) và đồng bộ ván từ Chess.com, Lichess.

**Lưu ý khi cài:** file `.exe` tự build không có chữ ký số nên Windows SmartScreen sẽ cảnh báo; với app dùng cá nhân, chọn “Run anyway”. Khi MCP server lỗi, xem log của Claude Desktop tại `%APPDATA%\Claude\logs` (file `mcp-server-chess-coach.log`). Sao lưu dữ liệu chỉ cần chép thư mục `%LOCALAPPDATA%\ChessCoach\`.

### Cập nhật ứng dụng

Một bản cập nhật có thể gồm các phần sau; mỗi phần có số phiên bản riêng trong `assets/manifest.json` để app biết cần làm gì:

| Thành phần | Tần suất | Ghi chú |
| --- | --- | --- |
| Mã app (backend, giao diện, MCP server) | Khi có tính năng hoặc sửa lỗi | Kèm migration SQLite nếu đổi schema; app sao lưu DB trước khi migrate |
| Stockfish | Khi có bản lớn (khoảng 1–2 lần/năm) | Đổi bản đo chỉ số kéo theo phải dựng lại bảng mức chuẩn và phân tích lại ván cũ ở chế độ nền, nên chỉ làm khi đáng |
| Bảng mức chuẩn | Khi đổi Stockfish hoặc cách tính chỉ số | File nhỏ, đi kèm bộ cài |
| Kho puzzle, tên khai cuộc | Tùy chọn, vài tháng một lần | Tải lại từ nguồn gốc; không cần thiết để app chạy đúng |

**Cách phát hành:** bản build đặt trên GitHub Releases (miễn phí). Khi mở, app gọi API GitHub Releases xem có bản mới không và hiện thông báo kèm nút “Cập nhật ngay”: app tải bộ cài, kiểm SHA-256, cài không hiện cửa sổ rồi tự mở lại và báo kết quả; dữ liệu trong `%LOCALAPPDATA%` giữ nguyên. Chi phí tùy chọn duy nhất là chứng chỉ ký mã (code signing) trả phí theo năm, giúp bộ cài không bị Windows SmartScreen cảnh báo; với 1–3 người dùng có thể bỏ qua và hướng dẫn bạn bè bấm “Run anyway”.

### Bản macOS

Ngoài Windows, app có bản macOS 12+ cho Apple Silicon: `ChessCoach.app` trong file `.dmg`, cùng mã nguồn, cửa sổ dùng WebKit có sẵn của macOS, Stockfish bản universal, token lưu trong Keychain, dữ liệu ở `~/Library/Application Support/ChessCoach`. Bản này do GitHub Actions build trên máy Mac khi có Release mới (xem `docs/packaging-guide.md`, mục A6 và B10). App chỉ ký ad-hoc, chưa notarize, nên lần mở đầu phải chọn “Open Anyway”. Cập nhật trên macOS chỉ báo bản mới kèm link tải, không tự cài đè. Bản Mac Intel chưa làm.

## Yêu cầu phần cứng

Một laptop văn phòng 4 nhân, 8 GB RAM là đủ dùng; không cần GPU vì Claude chạy trên đám mây qua gói Pro. Claude Desktop chạy song song cần thêm khoảng 0,5–1 GB RAM, nên 16 GB sẽ thoải mái khi vừa mở bảng phân tích vừa hỏi đáp. Các con số dưới đây là ước tính, cần đo lại khi chạy thử. Màn hình từ 14 inch trở lên giúp đặt app và Claude Desktop cạnh nhau.

| Thành phần | Tối thiểu | Khuyến nghị | Ghi chú |
| --- | --- | --- | --- |
| Hệ điều hành | Windows 10 64-bit (bản 22H2) | Windows 11 64-bit | Cần Microsoft Edge WebView2 Runtime (Windows 11 có sẵn) |
| Hệ điều hành (Mac) | macOS 12, Apple Silicon (M1) | macOS mới nhất, M2 trở lên | Không cần cài thêm; Mac Intel chưa hỗ trợ |
| CPU | 4 nhân x86-64, hỗ trợ AVX2 (Intel thế hệ 4 / AMD Ryzen trở lên) | 6–8 nhân trở lên | Stockfish dùng CPU; nhiều nhân giúp phân tích nền nhanh hơn. Máy ARM (Snapdragon) cần bản Stockfish ARM riêng |
| RAM | 8 GB | 16 GB | Backend + embedding khoảng 1–1,5 GB, Hash Stockfish 256–1024 MB |
| Ổ cứng | 5 GB trống, SSD | 10 GB trống, SSD | App \~300 MB; kho puzzle sau khi nạp \~1–1,5 GB; mô hình embedding \~0,1–0,5 GB (chỉ khi bật kho sách); sách và ván cờ thêm tùy lượng |
| GPU | Không cần | Không cần | Claude chạy trên đám mây nên không cần GPU |
| Mạng | Kết nối bình thường | — | Mỗi lần hỏi LLM chỉ gửi vài KB; lần đầu tải dữ liệu mở vài trăm MB |

**Thời gian phân tích ván cũ (ước tính):** với CPU 4 nhân, độ sâu đo 16 cho mọi nước cộng phân tích lại ở độ sâu 18–22 cho các nước sai, một ván 40 nước mất khoảng 1–4 phút (đo trên laptop i5 di động: 3–4 phút, gồm cả phân tích thêm cho nhãn tư duy). Phân tích ban đầu 30 ván chạy nền khoảng 1–2 giờ, app hiển thị tiến độ từng ván; sau đó mỗi ngày chỉ phân tích vài ván mới.

**Tải CPU khi dùng bảng phân tích:** Stockfish phân tích liên tục sẽ dùng hết các luồng được cấp. Nên giới hạn 2–4 luồng cho bảng phân tích, và tạm dừng phân tích nền khi bảng đang mở hoặc máy chạy pin.

## Hiệu suất và ngân sách token

Kích thước kho kiến thức không làm tăng token: Claude chỉ nhận những gì công cụ trả về, còn tìm kiếm và xếp hạng chạy trên máy. Token tăng theo **độ dài cuộc chat** và **độ dài kết quả công cụ**. Với gói Pro không tốn tiền, nhưng ít token hơn nghĩa là hỏi được nhiều hơn trước khi chạm hạn mức và Claude trả lời nhanh hơn.

| Thành phần | Tốn khi nào | Cách kiểm soát |
| --- | --- | --- |
| Định nghĩa công cụ MCP | Mỗi lượt hỏi | Giữ 17 công cụ, mô tả ngắn |
| Kết quả công cụ | Mỗi lần gọi | Ngân sách token cho từng công cụ (dưới) |
| Lịch sử chat | Mỗi lượt, gửi lại toàn bộ hội thoại trước | Mỗi ván một chat, khoảng 4–5 câu hỏi mỗi chat |
| Kích thước kho kiến thức | Không tốn | — |

### Quy tắc thiết kế

1. **Ngân sách kết quả cho từng công cụ** (tool registry trong backend cắt trước khi trả, dùng chung cho M3 và M12): `lookup_knowledge` tối đa 3 đoạn sách, mỗi đoạn 150–250 từ; `get_engine_lines` 3 biến × khoảng 8 nước; `list_mistakes` 5 sai lầm lớn nhất; `get_game` mặc định trả bản tóm tắt, PGN đầy đủ chỉ khi yêu cầu rõ.
2. **Tính trước “game digest”:** khi ván được đồng bộ, app chạy nền và lưu sẵn bản tóm tắt gồm khai cuộc, nước rời lý thuyết, diễn biến điểm, bước ngoặt, sai lầm kèm motif, đoạn kiến thức liên quan nhất. Lúc hỏi, Claude chỉ đọc bản này.
3. **Gộp nguồn ở phía app:** `lookup_knowledge` hỏi cây biến, thống kê, sách và tablebase, tự xếp hạng rồi trả một kết quả đã gộp, nên Claude gọi một lần thay vì ba bốn lần.
4. **Tốc độ trên máy:** tra SQLite và vector store mất vài chục mili giây; khi cần chạy Stockfish lúc hỏi, giới hạn khoảng 1 giây mỗi thế cờ và cache theo FEN; thế cờ trong ván đã phân tích dùng kết quả có sẵn.
5. **Đo thực tế:** tool registry ghi số token ước tính của mỗi lần gọi công cụ vào `tool_log` để biết công cụ nào tốn và điều chỉnh ngân sách.

### Ước tính: 3 ván hỏi chi tiết mỗi ngày

Giả định (cần đo lại khi chạy thật): mỗi ván một chat gồm 1 lượt tóm tắt và 6 câu hỏi; định nghĩa công cụ và hướng dẫn Project khoảng 4.500 token; mỗi câu hỏi gọi 2 công cụ, kết quả khoảng 2.500 token; câu trả lời khoảng 700 token. Mỗi lần Claude gọi công cụ, hội thoại được gửi lại, nên câu hỏi sau tốn hơn câu trước.

| Kịch bản | Token đầu vào | Token đầu ra |
| --- | --- | --- |
| 1 ván, 7 lượt (tăng dần từ \~15.000 đến \~62.000 mỗi lượt) | \~270.000 | \~6.000 |
| 3 ván/ngày, 7 lượt mỗi ván | \~800.000 | \~18.000 |
| 3 ván/ngày, 5 lượt mỗi ván (khuyến nghị) | \~450.000 | \~12.000 |

**Hạn mức gói Pro:** theo [Claude Help Center](https://support.claude.com/en/articles/11145838), gói Pro có giới hạn theo phiên 5 giờ và giới hạn theo tuần; Anthropic không công bố hạn mức theo số token cố định. Chat ngắn (4–5 câu mỗi ván) là cách hiệu quả nhất để ở trong hạn mức; câu hỏi thứ 6 trở đi về cùng ván nên mở chat mới, vì game digest đã đủ ngữ cảnh. Nếu vẫn thường chạm giới hạn: giảm ngân sách kết quả công cụ, rồi mới cân nhắc gói cao hơn.

## Chi phí

Chi phí phát sinh thêm là **0 USD/tháng**. Phần hỏi đáp dùng gói Claude Pro sẵn có; Stockfish, Chess.com API, Lichess API và các bộ dữ liệu đều miễn phí.

| Khoản | Chi phí | Ghi chú |
| --- | --- | --- |
| Claude Pro | Đã có | Phiên hỏi đáp qua Claude Desktop + MCP tính vào hạn mức sử dụng của gói, không tính phí API |
| Stockfish, `python-chess`, các thư viện | Miễn phí | Mã nguồn mở |
| Chess.com API, Lichess API | Miễn phí | Lichess cần tài khoản miễn phí để lấy token |
| Kho puzzle, dữ liệu khai cuộc | Miễn phí | Public domain / CC0 |
| Chứng chỉ ký số code | Không cần | Chỉ cần nếu phân phối app cho người khác |
| Chess.com Premium | Không bắt buộc | API công khai không phụ thuộc gói trả phí |

**Vì sao không dùng API:** [gói Claude trả phí không bao gồm quyền truy cập Claude API](https://support.claude.com/en/articles/9876003), nên app không tự gọi LLM mà để Claude Desktop (thuộc gói Pro) gọi công cụ của app qua MCP. Cách này dùng đúng mục đích của gói và không phụ thuộc chính sách về Agent SDK.

**Giữ hạn mức Pro:**

- Mỗi ván một cuộc chat mới; tránh một cuộc chat rất dài cho nhiều ván (ngữ cảnh càng dài càng tốn hạn mức).
- Công cụ trả về JSON gọn: chỉ các trường cần giảng, không trả cả PGN khi không cần.
- Việc không cần ngôn ngữ (chấm điểm, gợi ý nước, nhận xét theo mẫu, bài tập) luôn do app làm, không hỏi Claude.
- Khi chạm hạn mức, app vẫn dùng bình thường; chỉ cần chờ hạn mức làm mới để tiếp tục hỏi đáp.

**Người dùng chế độ chat trong app (M12):** tự trả phí API theo key của mình. Ước tính với 5–20 câu hỏi và 1–3 báo cáo ván mỗi ngày: [Claude Haiku 5.5](https://platform.claude.com/docs/en/about-claude/pricing) khoảng 0,4–1,4 USD/tháng, GPT-6.1 Terra khoảng 3,6–13,5 USD/tháng, [Gemini 3.1 Flash-Lite](https://ai.google.dev/gemini-api/docs/pricing) miễn phí trong giới hạn gói free hoặc khoảng 1–4 USD/tháng khi trả phí (giá tại 08/12/2026). M12 dừng khi vượt giới hạn chi phí tháng do người dùng đặt.

## Lộ trình triển khai và rủi ro

Xây theo 7 giai đoạn; mỗi giai đoạn kết thúc bằng một bản dùng được ngay. Vòng lặp mục tiêu (M11) được ưu tiên ngay sau nền tảng vì đây là giá trị cốt lõi; nội dung mở rộng để sau cùng.

1. **Nền tảng (M1, M2, M4, M8, M5 tối thiểu):** bàn cờ xem lại ván, nhập PGN, bảng phân tích top 3 nước, đồng bộ ván và Elo từ Chess.com và Lichess, phân tích nền từng nước theo quy ước tính chỉ số (xác suất thắng, giai đoạn, đồng hồ), nhận xét theo mẫu tại nước sai (chưa có tên đòn; motif thêm ở giai đoạn 2), khung i18n vi/en. M5 tối thiểu: nạp `chess-openings` vào `opening_nodes`, gắn ECO, tên khai cuộc và `left_theory_ply`. Đóng gói thử bằng PyInstaller ngay từ đây.
2. **Kiểm chứng giá trị (M6 bản thô):** bộ trích đặc trưng, `explain_move` tầng 1–3 và nhãn tư duy chạy bằng script trên 20 blunder thật, so với Chess.com Coach; kiểm tra quy tắc tư duy trên khoảng 50 sai lầm gắn nhãn tay. **Cổng quyết định:** lời giải thích phải rõ ràng hơn thì mới đầu tư tiếp vào hướng này; nếu không, chỉnh bộ trích đặc trưng trước.
3. **Chỉ số, mức chuẩn và hồ sơ khai cuộc (M11 phần 1):** bộ chỉ số kỹ năng theo giai đoạn; `tools/benchmark_builder` dựng bảng mức chuẩn và hồ sơ khai cuộc từ kho Lichess; trang “Mục tiêu” (đặt mục tiêu trong app, hiện tại so với mức chuẩn).
4. **Kết nối Claude (M3):** tool registry trong backend, MCP server (proxy) với 17 công cụ và ngân sách token, game digest, câu hỏi gợi ý, `explain_move` đủ 5 tầng, bộ quy tắc AI coach có phiên bản (`backend/coach/rules/`, `GET /coach/rules`), Project “Huấn luyện cờ” và các mẫu câu lệnh.
5. **Cải thiện và luyện tập (M11 phần 2, M6, M9):** bộ chọn trọng tâm theo quy tắc, trang “Cải thiện”, trang “Hồ sơ”, kho puzzle với bộ lọc, Elo puzzle theo chủ đề, repertoire suy ra từ ván, thẻ ôn FSRS, hồ sơ tư duy, phản hồi nhãn, chế độ luyện tư duy, tùy biến `coach_prefs`. Vòng lặp cốt lõi hoàn chỉnh.
6. **Khai cuộc và kiến thức (M5, M7, M10):** trang “Khai cuộc”, `compare_openings`, `verify_line`, chủ đề chiến thuật theo khai cuộc, pipeline nạp sách và embedding, tablebase, trang “Study” (bài học và bài tập khai cuộc, middlegame, tàn cuộc tốt, tàn cuộc xe; trắc nghiệm tổng hợp; tìm tọa độ; tính điểm, ôn tập, gợi ý bài theo Hồ sơ). *Trạng thái 2026-12-30: đã làm `verify_line`, client tablebase và trang Study với 46 bài (phần lớn được tạm duyệt khi chưa đọc từng bài, lỗi lời văn sửa sau); các phần khác chưa làm.*
7. **Chia sẻ và phát hành (M12):** chat trong app với API key riêng, kiểm tra câu trả lời tự động, giới hạn chi phí, chế độ không dùng LLM; kiểm tra bản mới qua GitHub Releases; file `.mcpb`; đóng gói kèm giấy phép GPLv3 và link mã nguồn. *Trạng thái 2026-12-25: đã làm, trừ ký số (không làm); chat mới thử với máy chủ giả lập, chưa thử với API thật.*

**Phiên bản 1 (v1) = giai đoạn 1–5:** đủ để bạn tự dùng hằng tuần với Claude Desktop: đồng bộ và phân tích ván, giải thích nhiều tầng, chẩn đoán tư duy, mục tiêu và mức chuẩn, trang Cải thiện. Trong v1, `compare_openings` và `verify_line` có thể đã khai báo nhưng trả lỗi `not_implemented` (`verify_line` có từ 2026-12-29); `lookup_knowledge` chỉ có phần `opening` (từ `opening_nodes`) và `stats` (Lichess Explorer, cần token), phần `books` và `tablebase` trả `not_implemented`. Claude nói rõ tính năng chưa có; vì chưa có `verify_line`, Claude không nêu biến nào ngoài kết quả công cụ (quy tắc G2). Giai đoạn 6–7 làm sau khi đã dùng v1 vài tuần.

### Phát triển bằng Claude Code

Code được viết với Claude Code (đi kèm gói Pro), theo từng giai đoạn ở trên. Tài liệu này là đặc tả; `docs/technical-design.md` là hợp đồng chi tiết (thư mục, schema, API, quy ước chỉ số).

1. **Chuẩn bị repo:** ba tài liệu nằm ở `docs/Chess_coach_app_description.md` (kiến trúc), `docs/technical-design.md` và `docs/coach-rules.md`; `CLAUDE.md` ở gốc repo ghi quy ước (mẫu bên dưới).
2. **Mỗi giai đoạn một milestone:** đầu mỗi giai đoạn, yêu cầu Claude Code đọc docs và lập kế hoạch (plan mode) trước khi viết code; chia thành các nhiệm vụ nhỏ, mỗi nhiệm vụ một commit có test.
3. **Tiêu chí nghiệm thu:** mỗi giai đoạn chỉ xong khi test tự động chạy qua và bộ cài PyInstaller chạy được trên một máy Windows sạch.
4. **Cập nhật docs cùng code:** đổi schema, API hay cách tính chỉ số thì sửa `docs/` trong cùng commit.

```markdown
# CLAUDE.md
## Nguồn sự thật
- docs/Chess_coach_app_description.md, docs/technical-design.md, docs/coach-rules.md. Đọc trước khi sửa.
- Phiên bản 1 = giai đoạn 1-5 trong docs/Chess_coach_app_description.md (mục Lộ trình).
- Mâu thuẫn: schema/chỉ số/API theo technical-design.md; phạm vi/lộ trình theo Chess_coach_app_description.md; hành vi AI coach theo coach-rules.md.
## Quy ước
- Python 3.15, FastAPI, ruff + mypy; React + TypeScript, ESLint.
- Không tính nước đi bằng LLM; mọi đánh giá từ Stockfish, hoặc từ tablebase khi thế cờ ≤ 7 quân.
- Ngưỡng phân loại nước và độ sâu đo chỉ số đọc từ config, không hard-code.
- Chuỗi giao diện qua i18n (vi, en); thuật ngữ cờ giữ tiếng Anh.
- Không ghi API key, token, nội dung sách vào log.
- Đổi schema = thêm file migration mới, không sửa file cũ.
## Lệnh
- Test: pytest; frontend: npm test
- Chạy dev: xem docs/technical-design.md, mục Cấu trúc thư mục
```

### Rủi ro và cách xử lý

| Rủi ro | Ảnh hưởng | Cách xử lý |
| --- | --- | --- |
| Mức chuẩn lệch so với người chơi Chess.com (khác nền tảng, khác thể thức) | Mục tiêu chỉ số quá cao hoặc quá thấp | Bảng quy đổi chỉnh được; dùng dải phân vị 25–75 thay vì một con số; kiểm tra lại sau khi Elo thật của người dùng thay đổi |
| Ít ván nên chỉ số dao động | Đọc nhiễu thành xu hướng, đổi kế hoạch quá sớm | Cửa sổ 100 ván, số mẫu tối thiểu cho từng chỉ số, hiển thị khoảng dao động; chỉ đánh dấu “đạt” khi giữ được 2 tuần |
| Người dùng bỏ luyện tập | Vòng lặp không chạy | Kế hoạch vừa sức với quỹ thời gian khai báo; phiên đánh giá tuần xem tỷ lệ hoàn thành và giảm tải nếu cần |
| Claude giảng sai hoặc bịa biến cờ | Người dùng học sai | Hướng dẫn Project yêu cầu chỉ nêu nước có trong kết quả công cụ; bảng phân tích trong app hiển thị số liệu gốc để đối chiếu |
| Chạm hạn mức sử dụng của gói Pro | Tạm không hỏi đáp được | Luyện tập và đo chỉ số không cần Claude; mỗi ván một chat, công cụ trả về gọn |
| Claude Desktop thay đổi cách cài MCP hoặc điều kiện gói | Phiên hỏi đáp ngừng hoạt động | M3 theo chuẩn MCP mở, dùng được với client khác; công cụ cũng dùng được cho module gọi API nếu cần |
| App chưa mở khi Claude gọi công cụ | Công cụ lỗi | M3 trả thông báo rõ “Hãy mở ChessCoach”; tùy chọn để M3 tự khởi động app |
| Lịch sử chat nằm ngoài app | Khó tra lại nội dung phiên | `save_session_note` lưu bài học vào app; kế hoạch và mục tiêu luôn nằm trong app |
| Lichess Opening Explorer ngừng hoặc đổi điều kiện | Mất thống kê nước cao thủ | Cache theo FEN; tùy chọn dựng sách khai cuộc offline từ kho Lichess |
| Chess.com giới hạn tốc độ hoặc đổi API | Đồng bộ lỗi | Gọi tuần tự, thử lại có giãn cách; cho phép nhập PGN thủ công |
| Laptop nóng khi phân tích liên tục | Trải nghiệm kém | Giới hạn luồng; dừng phân tích khi ẩn bảng hoặc chạy pin |
| Thư viện chưa hỗ trợ Python 3.15 (pywebview/pythonnet, PyInstaller, sentence-transformers/torch…) | Không build hoặc không đóng gói được | Kiểm tra wheel cho Windows ở đầu mỗi giai đoạn; dùng phương án thay thế (ví dụ `fastembed` thay `sentence-transformers`); hạ phiên bản Python chỉ khi đã thống nhất |

### Lưu ý pháp lý và điều khoản

- **Claude Pro:** app chỉ dùng Claude qua ứng dụng Claude Desktop chính thức và MCP, không lấy token đăng nhập của gói Pro để gọi từ app.
- **Sách cờ:** chỉ nạp sách đã mua, dùng cho riêng mình; không chia sẻ kho RAG hay app có kèm nội dung sách. Quy định bản quyền khác nhau tùy nơi; tài liệu này không phải tư vấn pháp lý.
- **Chess.com:** không đặt tên tính năng trùng tên của họ (ví dụ “Game Review”), không sao chép giao diện hay thương hiệu.
- **Stockfish (GPLv3):** dùng cá nhân không phát sinh nghĩa vụ; nếu phân phối app cho người khác, cần kèm giấy phép và đường dẫn mã nguồn Stockfish.

## Nguồn tham khảo

- [Claude Help: gói trả phí và Claude API được tính riêng](https://support.claude.com/en/articles/9876003)
- [Claude Help: dùng Claude Code với gói Pro/Max (giới hạn phiên 5 giờ và theo tuần)](https://support.claude.com/en/articles/11145838)
- [Claude Help: local MCP server trên Claude Desktop](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop)
- [Model Context Protocol: kết nối local server](https://modelcontextprotocol.io/docs/develop/connect-local-servers)
- [Chess.com Published-Data API](https://www.chess.com/news/view/published-data-api)
- [Chess.com Help: cách dùng dữ liệu PubAPI và yêu cầu về thương hiệu](https://support.chess.com/en/articles/9650547-how-do-i-use-chess-com-insights)
- [Lichess API (ván của người dùng, lịch sử Elo, Opening Explorer, Tablebase, token cá nhân)](https://lichess.org/api)
- [Lichess: export ván theo người dùng](https://www.mintlify.com/lichess-org/lila/api/users/games)
- [Lichess: Opening Explorer bắt buộc xác thực](https://lichess.org/@/thibault/blog/the-opening-explorer-now-requires-authentication/FSWh9Zg3)
- [Lichess open database (puzzle, ván rated, CC0)](https://database.lichess.org/)
- [Steps Method](https://lichess.org/@/HanSchut/blog/the-steps-method-for-learning-and-teaching-chess/L74I4Ihq)
- [ChessDojo Training Program](https://www.chess.com/blog/ChessDojo/launching-the-dojo-training-program-0-2400)
- [Claude API pricing](https://platform.claude.com/docs/en/about-claude/pricing)
- [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing)
- [Stockfish (Wikipedia)](<https://en.wikipedia.org/wiki/Stockfish_(chess)>)
