# NOVA — EDA đa góc nhìn V4

Nguồn là 10.000 hồ sơ tĩnh và nhãn churn lịch sử trong file gốc. Các bảng và kiểm định được tạo lại bằng `nova_multidimensional_analysis.py`; kết quả đầy đủ và mẫu số nằm trong `NOVA_multidimensional_results.json`. Mọi kiểm định dưới đây là thăm dò sau khi xem dữ liệu, chưa hiệu chỉnh toàn bộ các phép so sánh và chưa xác thực độc lập.

## 1. Thị trường × trạng thái quan hệ

| Quốc gia | Inactive: churn / khách | Active: churn / khách |
|---|---:|---:|
| Pháp | 512/2.423 = 21,13% | 298/2.591 = 11,50% |
| Đức | 518/1.261 = 41,08% | 296/1.248 = 23,72% |
| Tây Ban Nha | 272/1.165 = 23,35% | 141/1.312 = 10,75% |

Tín hiệu Đức cao hơn trong hai lát cắt, không chứng minh chất lượng vận hành kém hơn. Kiểm tra cách chọn mẫu, định nghĩa biến, sản phẩm, giá, kênh và dữ liệu thời gian. Không so sánh như thể các danh mục đã giống nhau.

## 2. Thẻ tín dụng × active: tại sao phản chứng cần xem sâu

| Cờ thành viên | Có thẻ | Không thẻ |
|---|---:|---:|
| Inactive | 942/3.448 = 27,32% | 360/1.401 = 25,70% |
| Active | 482/3.607 = 13,36% | 253/1.544 = 16,39% |

Tổng thể p=0,475; CMH phân tầng theo cờ active p=0,362, OR gộp 0,95. Nhưng OR theo từng tầng lần lượt 1,09 và 0,79: phép Wald so sánh hai log-OR cho z=2,91, p=0,0036, **chưa hiệu chỉnh cho nhiều phép kiểm**. Đây là dấu hiệu thăm dò về sự khác biệt liên hệ theo tầng, không chứng minh hiệu ứng hay cơ chế thẻ. Khi hiệu ứng khác nhau giữa các tầng, OR gộp che mất cấu trúc và cần thận trọng. Cần định trước phép kiểm và xác nhận bằng dữ liệu độc lập có mốc thời gian.

## 3. Fairness audit: không biến khác biệt giới tính thành target

Nhãn churn theo giới tính ghi trong nguồn nữ/nam: Pháp 460/2.261 = 20,34% / 350/2.753 = 12,71%; Đức 448/1.193 = 37,55% / 366/1.316 = 27,81%; Tây Ban Nha 231/1.089 = 21,21% / 182/1.388 = 13,11%. CMH thăm dò theo quốc gia OR gộp 1,69, χ²(1)=107,83, p<0,001; chưa điều chỉnh các yếu tố khác, chưa xác nhận giả định hiệu ứng chung. Những con số này yêu cầu kiểm tra đại diện, chênh lệch error/coverage/calibration và quyết định governance; chúng không cho biết nhu cầu hay nguyên nhân rời bỏ và không phải quy tắc loại trừ/đề nghị theo giới tính. Bỏ một biến khỏi model cũng không tự bảo đảm không thiên lệch.

## 4. Đường từ insight sang điều tra và hành động

1. **Data owner** xác nhận thời điểm đo và định nghĩa churn, active, product; kiểm toán leakage và nhóm 3–4 sản phẩm.
2. **Care + Product** thu thập lịch sử case và hành trình thực, kết hợp phỏng vấn nhóm ở lại/rời đi để phân biệt giả thuyết ma sát dịch vụ, giá và sản phẩm.
3. **Risk + Analytics** định trước so sánh, kiểm soát multiplicity, rà soát khoảng tin cậy, fairness và xác nhận trên cohort độc lập.
4. **CRM + Finance** chỉ chọn treatment sau khi kiểm tra eligibility, consent, chi phí và cỡ mẫu; thử nghiệm có đối chứng để đo incremental outcome, không suy luận tác động từ score.

Kết hợp `NOVA_RIGOR_V3.md` (feature mô tả và sensitivity), `NOVA_EDA_OBJECTIVE_INVESTIGATION.md` (phản chứng và giả thuyết cạnh tranh), và `NOVA_DATA_STRATEGY_V2.md` (luồng vận hành, economics và pilot gate). Chưa xác định root cause bằng dữ liệu đang có.
