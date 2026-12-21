# NOVA — Kiểm tra độ bền V3

Nguồn: dữ liệu gốc 10.000 khách; tính lại bằng `nova_sensitivity_analysis.py`, kết quả tại `NOVA_sensitivity_results.json`. Đây là EDA khám phá sau khi đã xem toàn bộ dữ liệu; không xem split 70/30 là tập xác nhận độc lập và không suy ra quan hệ nhân quả.

## Feature phân tích và độ bất định

`one_inactive = (products_number = 1) AND (active_member = 0)` là biến **mô tả danh mục**; không có nghĩa là nguyên nhân hoặc quy tắc chọn khách và chưa đưa vào classifier đang phục vụ. Nhóm này 924/2.521 = 36,65% (Wilson 95%: 34,79–38,55%); các khách còn lại 1.113/7.479 = 14,88% (14,09–15,71%). Chênh lệch 21,77 điểm %. Hai khoảng là cho từng tỷ lệ, không phải khoảng tin cậy của chênh lệch.

| Phân tích sensitivity | Nhóm one-inactive | Khách còn lại | Chênh lệch |
|---|---:|---:|---:|
| Toàn bộ | 36,65% | 14,88% | 21,77 điểm % |
| Không tính Đức | 30,48% | 11,85% | 18,64 điểm % |
| Chỉ balance dương | 34,23% | 19,28% | 14,94 điểm % |
| Chia ngẫu nhiên 70% | 37,05% | 14,70% | 22,35 điểm % |
| Chia ngẫu nhiên 30% | 35,70% | 15,30% | 20,41 điểm % |

Khi lọc, thành phần nhóm so sánh thay đổi; khoảng gap không phải causal effect và không chứng minh tác động của can thiệp. Chênh lệch còn hiện diện trong các phép kiểm đã chọn, nhưng độ lớn phụ thuộc tập so sánh. Lặp nhiều phân tích thăm dò làm tăng rủi ro chọn kết quả đẹp; cần xác nhận trên dữ liệu độc lập, có mốc thời gian và giả thuyết được định trước.

## Từ bằng chứng đến quyết định

- Timing/leakage: yêu cầu snapshot trước exit và định nghĩa active/product, không xem nhãn hiện tại là dự báo tương lai.
- Cơ chế dịch vụ: ghép lỗi/case thực có mốc thời gian; phỏng vấn cả khách ở lại và rời đi, không suy ra từ service case mô phỏng.
- Sản phẩm/giá và thị trường: đối chiếu cấu trúc khách, cách ghi số dư/sản phẩm, phí và lựa chọn thay thế. Tránh suy ra nguyên nhân từ số sản phẩm hoặc quốc gia.
- Can thiệp: chỉ sau khi có consent và đủ điều kiện; thử nghiệm đối chứng, định nghĩa outcome và guardrails trước, kiểm tra cỡ mẫu và contribution trước khi mở rộng.

Khác biệt thống kê, feature importance và phỏng vấn đơn lẻ không xác định root cause. Mô hình đang đánh giá nhãn tĩnh, không xác lập xác suất churn quý tới hoặc tác động chiến dịch.
