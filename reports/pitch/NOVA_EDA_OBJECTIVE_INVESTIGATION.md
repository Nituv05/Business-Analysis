# NOVA — EDA đa góc nhìn và điều tra giả thuyết

Đơn vị: khách hàng trong bộ dữ liệu Kaggle gốc `data/raw/Bank Customer Churn Prediction.csv`; 10.000 hồ sơ, 2.037 nhãn churn lịch sử. Các so sánh dưới đây là khám phá trên cùng một bộ dữ liệu, không có ngày ghi biến hay ngày churn. Vì vậy không khẳng định yếu tố nào gây ra churn. Các phép kiểm không giải quyết nhiễu, đảo chiều nguyên nhân hoặc sai lệch thu thập. Không dùng tuổi, quốc gia hay giới tính làm căn cứ đối xử khác biệt với khách hàng.

## 1. Quy mô và tỷ lệ: quan hệ sản phẩm × active-member

| Số sản phẩm | Cờ thành viên | Churn / khách | Tỷ lệ churn | Tỷ phần tổng 2.037 churn |
|---|---|---:|---:|---:|
| 1 | inactive | 924 / 2.521 | 36,65% | 45,36% |
| 1 | active | 485 / 2.563 | 18,92% | 23,81% |
| 2 | inactive | 212 / 2.144 | 9,89% | 10,41% |
| 2 | active | 136 / 2.446 | 5,56% | 6,68% |

Nhóm một sản phẩm + inactive chiếm 25,21% danh mục nhưng chứa 45,36% nhãn churn. Đây là điểm tập trung để điều tra hành trình, không phải danh sách tiếp thị. Hai cờ có thể phản ánh trạng thái sau khi quan hệ đã suy yếu hoặc đã đóng; sản phẩm và trạng thái không nhất thiết là các nguyên nhân độc lập. Nhóm 3–4 sản phẩm không nằm trong bảng này; phải giữ nguyên khi báo cáo toàn danh mục.

## 2. Kiểm tra độ bền của chênh lệch sản phẩm

Trong tất cả sáu tổ hợp quốc gia × active, tỷ lệ churn một sản phẩm lớn hơn hai sản phẩm. Ví dụ Pháp/inactive: 371/1.253 = 29,61% so với 77/1.098 = 7,01%; Đức/active: 203/629 = 32,27% so với 48/568 = 8,45%; Tây Ban Nha/active: 89/673 = 13,22% so với 30/609 = 4,93%.

Phép Cochran–Mantel–Haenszel khám phá, phân tầng theo 3 quốc gia × 2 cờ thành viên, chỉ trên khách có 1 hoặc 2 sản phẩm: H0 không có liên hệ có điều kiện giữa sản phẩm và churn; χ²(1)=634,38; p=5,56×10⁻¹⁴⁰; OR gộp 1 so với 2 sản phẩm = 4,68. Đây là liên hệ có điều kiện theo hai biến được chọn, không phải tác động nhân quả; OR gộp cần hiệu ứng tương đối đồng nhất và không kiểm soát tuổi hay các nhiễu chưa đo. Phân tích được chọn sau khi xem dữ liệu, không phải xác nhận tiền đăng ký.

## 3. Đối chiếu yếu tố thị trường

| Cờ thành viên | Pháp churn | Đức churn | Tây Ban Nha churn |
|---|---:|---:|---:|
| inactive | 512/2.423 = 21,13% | 518/1.261 = 41,08% | 272/1.165 = 23,35% |
| active | 298/2.591 = 11,50% | 296/1.248 = 23,72% | 141/1.312 = 10,75% |

Đức cao hơn trong cả hai lát cắt này, nhưng điều đó không cho biết nguyên nhân thuộc phí, kênh, trải nghiệm, cạnh tranh hay lựa chọn mẫu. Đức còn có 0 hồ sơ balance bằng 0: cấu trúc dữ liệu khác biệt và có vùng không có hỗ trợ so sánh. Kiểm tra định nghĩa balance và cách lấy mẫu trước khi quyết định phân tích thị trường.

## 4. Phản chứng và kiểm tra thiên lệch

Sở hữu thẻ: có thẻ 1.424/7.055 = 20,18%; không thẻ 613/2.945 = 20,81%. Pearson χ²(1)=0,509; p=0,475, chưa đủ bằng chứng về liên hệ đơn biến trong mẫu. Không chứng minh thẻ không có tác dụng với mọi nhóm hoặc mọi hành trình. Tenure 0–2: 528/2.496 = 21,15%; 3–5: 625/3.010 = 20,76%; 6–10: 884/4.494 = 19,67%; chưa suy diễn thời gian gắn bó gây churn. Sự khác biệt giới tính và tuổi có thể được báo cáo để kiểm tra công bằng nhưng không tự dùng làm chân dung nguyên nhân, quy tắc loại trừ hay treatment.

## 5. Cây giả thuyết nguyên nhân — chưa xác nhận

| Giả thuyết cạnh tranh | Điều dữ liệu hiện tại cho thấy | Cần thu thập/kiểm chứng | Kết quả có thể bác bỏ |
|---|---|---|---|
| Vấn đề định nghĩa/timing hoặc nhãn bị rò rỉ | product count cực đoan; active không rõ thời điểm | snapshot trước ngày exit, data dictionary, log đóng sản phẩm; so sánh mô hình chỉ dùng biến trước exit | chênh lệch biến mất khi dùng dữ liệu trước exit hoặc phát hiện biến ghi sau exit |
| Ma sát dịch vụ hoặc vấn đề chưa giải quyết | không có case dịch vụ thật; dữ liệu case hiện tại mô phỏng | reason codes, SLA, lịch sử khiếu nại trước exit, phỏng vấn khách ở lại và rời đi | không có khác biệt hoặc vấn đề xuất hiện sau exit |
| Giá trị sản phẩm/giá không phù hợp | số lượng sản phẩm có liên hệ, không có phí hay nhu cầu | fee schedules, offer eligibility, lý do lựa chọn/đóng sản phẩm, so sánh theo thời gian | khách phản hồi hài lòng và không khác biệt sau kiểm soát bối cảnh |
| Khác biệt vận hành/thị trường | chênh lệch giữa các quốc gia tồn tại trong các lát cắt cờ active | mẫu đại diện, kênh, định nghĩa sản phẩm, thời điểm, giá và đối thủ ở từng thị trường | chênh lệch mất đi sau khi kiểm tra nguồn và cấu trúc mẫu |

Ưu tiên đầu tiên là xác thực tính hợp lệ và thời gian dữ liệu; tiếp theo ghép bằng chứng định tính và case thực; sau đó thử nghiệm can thiệp với nhóm đối chứng, đo uplift và guardrails. Không gán nhãn đã xác nhận root cause từ p-value hay model importance. Các câu hỏi, phân tầng và kiểm định là thăm dò sau khi xem dữ liệu; cần dữ liệu độc lập để xác nhận.
