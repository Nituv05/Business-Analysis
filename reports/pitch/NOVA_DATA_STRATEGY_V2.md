# NOVA — Data & Strategic: nội dung bổ sung V2

Mạch đề nghị: Introduction → Problem → Data foundation → EDA → kiểm định & giả thuyết cạnh tranh → Customer segmentation & personas → Model → Strategy & operating model → pilot gate. Nguồn kết quả EDA và bảng phân tầng: `NOVA_EDA_OBJECTIVE_INVESTIGATION.md`. Số liệu hành vi mô phỏng phải được đánh dấu; nhãn churn gốc không có thời điểm.

## Data / EDA: từ bức tranh danh mục đến quyết định điều tra

1. **Chất lượng và nguồn:** 10.000 hồ sơ, 2.037 nhãn churn; không có thời điểm ghi nhãn, không có event thực. Sáu tháng hành vi, app và service case là mô phỏng từ hồ sơ. Chứng minh luồng xử lý và giới hạn trước khi đọc kết quả.
2. **Phân bổ sự mất khách:** Một sản phẩm và cờ inactive gồm 2.521 khách, 924 nhãn churn: 36,65% trong nhóm, 25,21% danh mục và 45,36% tổng nhãn churn. Một sản phẩm/active: 485/2.563; hai/inactive: 212/2.144; hai/active: 136/2.446. Không kết luận nhóm này phải nhận khuyến mại.
3. **Độ bền và kiểm định:** So sánh 1/2 sản phẩm trong mỗi quốc gia × cờ active: chênh lệch cùng chiều trong sáu lát cắt. Kiểm định CMH khám phá: χ²(1)=634,38, p=5,56×10⁻¹⁴⁰; OR gộp 4,68. Chỉ điều chỉnh hai chiều phân tầng, không xử lý nhiễu còn lại hay thời điểm đảo ngược; OR chung có giả định đồng nhất cần kiểm tra. Đây không phải hiệu quả của việc thêm sản phẩm.
4. **Khác biệt thị trường và vùng thiếu dữ liệu:** Trong cả hai cờ active/inactive, Đức có tỷ lệ churn cao hơn Pháp và Tây Ban Nha. Đức không có hồ sơ balance bằng 0; cần kiểm tra cách chọn mẫu/định nghĩa trước khi kết luận về thị trường. Không có dữ liệu để khẳng định phí hay trải nghiệm gây chênh lệch.
5. **Phản chứng:** Sở hữu credit card: 20,18% so với 20,81%; χ²(1)=0,509, p=0,475. Không phát hiện liên hệ đơn biến có ý nghĩa trong mẫu, không chứng minh không có tác dụng. Nhóm 3–4 sản phẩm có 326 người và rate cực đoan; kiểm toán định nghĩa, không vội khẳng định lý do.
6. **Root-cause investigation:** Giả thuyết cạnh tranh gồm thời điểm/định nghĩa dữ liệu, ma sát dịch vụ, giá trị sản phẩm/giá và điều kiện thị trường. Mỗi hướng cần dữ liệu độc lập và điều kiện bác bỏ. Tuổi/giới tính là chiều mô tả và rà soát fairness, không mặc định là nguyên nhân hay quy tắc tiếp thị.

## Strategy: đề xuất có quyết định, người chịu trách nhiệm và bằng chứng

### 1. Quyết định đề nghị ban điều hành

Phê duyệt giai đoạn xác thực dữ liệu và khám phá nhu cầu. Ba ưu tiên: (i) Data + Risk kiểm tra thời điểm nhãn, cờ active và số sản phẩm; (ii) Care + Product phân tích case thực và phỏng vấn cả khách ở lại/rời đi; (iii) CRM + Analytics + Finance thiết kế pilot có đối chứng và tính khả thi. Chưa phê duyệt marketing đại trà chỉ từ mô phỏng.

### 2. Operating model

Dữ liệu thực, kiểm tra freshness/chất lượng → API tạo score và phân khúc đã được xác thực → kiểm tra consent, contact cap, trường hợp gian lận và case mở → case mở chuyển Care; khách thiếu consent không tiếp thị; các tình huống còn lại được nhân viên xem xét và chuyển đúng nhóm → ghi nhận hành động, thời gian, outcome. Product theo dõi hoàn tất tác vụ; CRM theo dõi delivery/opt-out; Care theo dõi đóng/mở lại case; Analytics theo dõi drift, calibration, hiệu năng khi nhãn thực về; Risk giám sát fairness và suppression. Thông số cảnh báo phải được thống nhất trước, không tự khởi chạy retrain hay tiếp thị.

### 3. Thiết kế pilot và khả thi

Sau xử lý case tiêu chuẩn và xác nhận consent, so sánh follow-up sau đóng case với hướng dẫn quay lại tác vụ hữu ích, ngẫu nhiên trên khách đủ điều kiện. Cố định outcome, khung thời gian, phương pháp phân tích, nhóm so sánh, dừng, guardrails và lưu vết trước khi randomize. Giữ điều trị dịch vụ tiêu chuẩn cho cả hai nhóm. Chỉ số chính cần chốt trước; 90-day retention, opt-out, case mở lại, complaint và capacity là các ứng viên.

Tính khả thi là vấn đề thật: tính toán cũ cần 4.360 khách mỗi nhánh (8.720 tổng) theo giả định baseline 0,50 và MDE 3 điểm phần trăm, trong khi toàn nhóm B V3 chỉ có 4.756 khách trước sàng lọc. Không thể giả định pilot đạt power trong cohort hiện tại. Xem lại quần thể, thời gian, hiệu ứng có ý nghĩa về kinh tế và tính lại power; nếu chưa đủ thì không khởi chạy như một phép thử xác nhận.

### 4. Economics: minh họa, không phải dự báo

Giá trị tăng thêm = (retention treatment − retention control) × số khách đủ điều kiện × contribution giữ lại mỗi khách − chi phí gia tăng. Contribution phải gắn với horizon thống nhất, không dùng balance làm lợi nhuận. Ví dụ giả định: 1.000 khách; 80% so với 78% → 20 khách giữ lại tăng thêm; 100 đơn vị contribution/người và 2.500 chi phí → 20 × 100 − 2.500 = **−500 đơn vị**. Đây không phải ước lượng của NOVA. Finance xác nhận contribution, chi phí, horizon; trial ước lượng uplift và độ bất định; ra quyết định dựa trên tiêu chí duyệt trước.

### 5. Quyết định sau thử nghiệm

- **Stop:** sai consent, case mở bị tiếp thị, guardrail xấu hơn giới hạn được duyệt, dữ liệu/outcome không tin cậy hoặc hiệu quả không đạt tiêu chí.
- **Iterate:** tín hiệu có thể hữu ích nhưng khoảng tin cậy rộng, funnel có ma sát hoặc capacity chưa sẵn sàng; không diễn giải thiếu ý nghĩa thống kê thành chứng minh không có hiệu quả.
- **Scale:** outcome tăng thêm và chi phí đạt tiêu chí đã duyệt, không vi phạm guardrails; xác nhận capacity, fairness, giám sát và rollback.

## Các điểm cần sửa khi ghép deck

- Các ảnh A/B cũ dùng 5.285/4.715 đã cũ: V3 mới A 5.244 và B 4.756; churn A 14,36% và B 27,00%.
- Các đường ROC/PR do image generator tự vẽ không phải kết quả tính từ prediction; thay bằng đồ thị tính thực hoặc bỏ đường vẽ.
- Bảng model hiện lưu đủ metrics test cho HGB và Logistic Regression; các candidate còn lại cần chạy lại đúng validation để bổ sung accuracy/precision/recall/F1, không tự bịa.
- Đây là khung vận hành và pilot đề xuất. Không trình bày dashboard là bằng chứng đã cứu khách hay phân khúc tổng hợp là hành vi thật.
