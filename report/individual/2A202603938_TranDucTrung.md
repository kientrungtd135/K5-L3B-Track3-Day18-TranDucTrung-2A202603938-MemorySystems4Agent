# Báo cáo cá nhân — Day18 Track3

## Thông tin và tái hiện

- Họ tên: Trần Đức Trung
- MSSV: 2A202603938
- Repo: https://github.com/kientrungtd135/K5-L3B-Track3-Day18-TranDucTrung-2A202603938-MemorySystems4Agent
- Commit code và log đã chạy: `c4ff26e1fd94892e2304669895f32f7d507dd27e`. Đã chạy lại checker, toàn bộ test và benchmark trên commit này; benchmark khớp log đã commit.
- Môi trường: Windows, PowerShell, Python 3.12.10. Cài bằng `python -m pip install -r lab/config/requirements.txt`. Chạy `python lab/tools/check_frozen.py`, `python lab/tools/test_lab.py -q`, `python lab/src/benchmark.py`.

## Thiết kế CP1–CP3

`estimate_tokens` dùng `ceil(len(text.strip())/4)`, cùng một hàm ở hai agent. Baseline giữ toàn bộ cặp user/assistant trong RAM, khóa theo `(user_id, thread_id)`. Nó suy fact từ các câu khẳng định của thread hiện tại và không ghi file. `token_usage` chỉ cộng user và assistant phát sinh; `prompt_token_usage` cộng toàn bộ message cũ và user hiện tại mỗi lượt.

Advanced lưu các fact đã trích vào `profiles/<user-id>-<hash>/User.md`. ID chỉ nhận chữ, số, dấu gạch dưới và gạch ngang; hash phân biệt ID, đường dẫn nằm dưới root. Mỗi lần cập nhật, key mới thay giá trị cũ. Bộ trích fact bỏ câu hỏi, câu nhắc lại, câu đùa và địa điểm đi họp; với correction nó chọn địa điểm/nghề mới. Hồ sơ được đọc từ đĩa ở mỗi lượt nên instance mới vẫn recall được. Đây là parser quy tắc, không phải hiểu ngữ nghĩa tổng quát.

`CompactMemoryManager` giữ nguyên `keep_messages` message gần nhất; khi tổng token của summary và messages vượt `threshold_tokens`, phần cũ thành summary fact ngắn. Summary trước được hợp nhất với fact vừa trích và counter chỉ tăng khi có message cũ được chuyển. Advanced tính prompt từ profile, summary và recent messages, gồm user hiện tại đúng một lần. Thread được tách theo cặp user/thread. Ngưỡng là điều kiện kích hoạt, không phải trần cứng cho một message dài.

## Hai bảng benchmark CP4

Nguồn: `lab/results/benchmark.txt`, chạy với thư mục tạm riêng cho mỗi agent và suite. Mỗi câu recall mở thread mới ngay sau conversation tương ứng. Tất cả lượt training và recall đều được cộng vào token và compaction.

### Standard — 10 conversation, 101 lượt training, 14 câu recall

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2148 | 9981 | 0 | 1 | 0 | 0 |
| Advanced | 2311 | 15409 | 1 | 5 | 226 | 0 |

### Long-context stress — 1 conversation, 16 lượt training, 3 câu recall

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2504 | 21023 | 0 | 1 | 0 | 0 |
| Advanced | 2577 | 7214 | 1 | 5 | 191 | 6 |

Recall chuẩn hóa Unicode NFC và `casefold()`. Mỗi câu được 1 nếu đủ mọi chuỗi kỳ vọng, 0.5 nếu có một phần, 0 nếu không có hoặc expected rỗng. Quality = `min(5, 4 × recall_points + 1 nếu câu trả lời không rỗng và dài không quá 500 ký tự)`, lấy trung bình các câu recall. Nó phụ thuộc chuỗi kỳ vọng và độ dài, không đánh giá tính đúng ngữ nghĩa hoặc câu trả lời chứa fact cũ mâu thuẫn. Đã chạy benchmark hai lần với state sạch và đối chiếu output trùng nhau.

## Phân tích và test CP5

Advanced tốn prompt hơn Baseline trong Standard (15409 so với 9981) vì mỗi lượt mang theo hồ sơ, trong khi thread ngắn chưa compact. Ở Stress, sáu lần compact giảm prompt còn 7214 so với 21023, nhưng hồ sơ tăng 191 byte và output agent cũng có thêm token. Baseline đạt recall 0 qua thread mới đúng với thiết kế; Advanced đạt 1 nhờ hồ sơ trên đĩa. `memory_growth_bytes` chỉ đo profile, chưa đo RAM của summary và message.

Ca correction ngoài dataset dùng Nha Trang → Huế, rồi thêm Hà Nội là nơi đi họp và product manager là câu đùa. Test yêu cầu câu trả lời chứa Huế/backend engineer, không chứa các giá trị nhiễu/cũ. Một lỗi tìm được khi chạy benchmark: câu lệnh “Nhắc lại ... tên ...” bị bộ trích fact ghi đè tên thật; đã bổ sung lọc câu nhắc lại, và Stress recall tăng từ 0.833 lên 1.0. Bốn test cốt lõi kiểm tra CRUD, compact, recall qua instance mới so với Baseline, và prompt load luồng dài. Log thật ở `lab/results/pytest-core.txt` (27 passed) và `pytest-student.txt` (8 passed, gồm ba test bonus); toàn suite 55 passed, frozen 39/39 OK.

Rủi ro còn lại: parser có thể bỏ sót cách diễn đạt khác hoặc ghi nhầm câu khẳng định giả định; summary chỉ giữ fact trích được, nên có thể mất ý định và chi tiết dài khác. Token chỉ là ước lượng ký tự, không phải hóa đơn provider. Recall chuỗi không phạt việc một câu có cả fact đúng và sai; test correction riêng mới kiểm trường hợp đó.

## Bonus và tự đánh giá

**B1 — confidence threshold.** `profile_confidence` trả 0.55 cho câu có “có lẽ/hình như/chắc là”, 0.9 cho khẳng định rõ, 0.99 cho correction. `AdvancedAgent` chỉ upsert khi mức này đạt `LabConfig.confidence_threshold`. Test đối chứng: cùng “Có lẽ mình ở Huế” không lưu với ngưỡng 0.7 nhưng lưu với 0.5; “Mình ở Đà Nẵng” lưu với 0.7. Nguy cơ: confidence xét toàn message, có thể bỏ cả fact rõ nếu cùng message chứa một câu do dự.

**B2 — memory decay.** Bật bằng `MEMORY_DECAY_DAYS` (số nguyên dương; mặc định 0 là tắt). Khi bật, timestamp UTC được lưu riêng trong `timestamps.json` cho fact cập nhật. Fact preference (`interests`, `response_style`, đồ ăn/uống, pet) quá tuổi bị xóa trước lượt tiếp theo; tên, nơi ở và nghề được bảo vệ. Test dùng đồng hồ cố định: sau 31 ngày với hạn 30 ngày, `interests` biến mất nhưng tên/nơi ở còn, và việc chạy decay lần nữa không xóa thêm. Lợi ích là giới hạn preference cũ; rủi ro là quên preference vẫn còn đúng. Metadata là chi phí lưu trữ ngoài chỉ số `Memory growth (bytes)` hiện tại, vốn chỉ đo `User.md`.

**B3 — live path.** Khi `LabConfig.live_mode=True` và không `force_offline`, hai agent dùng `build_chat_model(config.model).invoke(...)`; Baseline truyền lịch sử thread, Advanced truyền profile, summary và recent messages. Output lấy text từ AIMessage, ghi mode và token input provider nếu có. Khi `force_offline=True`, vẫn dùng đường offline. Test với model giả kiểm prompt, đường gọi provider và mode; log `lab/results/bonus-tests.txt` có ba test bonus qua. Sau đó chạy provider CKEY thật qua endpoint OpenAI compatible `https://api.xah.io/v1`, model `gpt-5.5`, với dữ liệu tổng hợp trong `lab/tests/student/live_provider_demo.py`; log `lab/results/bonus-live.txt` không chứa key. CKEY dùng `LLM_PROVIDER=custom`, `CUSTOM_BASE_URL` và `CUSTOM_API_KEY` trong `.env` bị Git bỏ qua. `gpt-4o-mini` trả 404 nên chuyển sang `gpt-5.5` theo [hướng dẫn CKEY](https://ckey.vn/en/llm-api/setup).

Trong lượt recall thread mới, Baseline offline và live đều không biết tên/nơi ở; Advanced offline trả “Lan Anh; Huế”, Advanced live trả “Bạn tên Lan Anh và đang sống ở Huế.” `provider_input_tokens` của lượt recall là 44 (Baseline) và 54 (Advanced), trong khi estimator báo 8 và 45; đây là hai phép đo khác nhau và không suy thành hóa đơn chính xác. Chạy live có thể phát sinh phí/độ trễ; không gửi dữ liệu cá nhân thật. Cách gọi `invoke` và `usage_metadata` đối chiếu với [tài liệu LangChain](https://docs.langchain.com/oss/python/integrations/chat/amazon_nova).

**Tự đánh giá tạm tính (không phải điểm của TA):**

| Tiêu chí | Tự đánh giá | Bằng chứng hoặc phần còn thiếu |
|---|---:|---|
| C1–C3 | 30/30 | CP1, test compact/CRUD/estimator |
| C4 | 10/10 | Baseline và counter, test CP2 |
| C5–C6 | 25/25 | Restart, correction và isolation, test CP3/test cá nhân |
| C7–C8 | 20/20 | Hai bảng, phép đo, test spy và chạy lại |
| C9 | 5/5 | Bốn test cốt lõi có assertion |
| C10 | 9/10 | Báo cáo/log gắn với commit code; tên repo còn `L3B` thay vì `L34` theo mẫu nộp |
| **Bắt buộc** | **99/100** | Tạm tính theo bằng chứng local; chưa tính bước nộp LMS |
| B1 | 3/3 | Test ngưỡng thấp/cao |
| B2 | 3/3 | Test thời gian cố định và fact được bảo vệ |
| B3 | 4/4 | Có code, test model giả và log provider thật với đối chứng offline |
| **Bonus** | **10/10** | Tạm tính theo bằng chứng local |

Không tự suy điểm chính thức chỉ từ số test pass; TA còn đọc code và vấn đáp.

## AI, tài liệu và khó khăn

Dùng Codex để đọc yêu cầu, đề xuất/triển khai code, viết test, chạy benchmark và nháp báo cáo. Kết quả trong bảng lấy từ log chạy local, không phải số liệu ví dụ. Nguồn tham khảo: `docs/CHECKPOINTS.md`, `docs/contracts.md`, `docs/RULES.md`, `docs/RUBRIC.md`, scaffold trong repo, [hướng dẫn API CKEY](https://ckey.vn/en/llm-api/setup) và [tài liệu LangChain](https://docs.langchain.com/oss/python/integrations/chat/amazon_nova). Khó khăn chính là phân biệt fact bền vững với câu hỏi/nhiễu và tránh ghi đè tên từ một câu recall; bộ lọc câu nhắc lại đã sửa lỗi này. Chủ repo cần tự kiểm chứng, hiểu và giải thích được code khi nộp bài cá nhân.
