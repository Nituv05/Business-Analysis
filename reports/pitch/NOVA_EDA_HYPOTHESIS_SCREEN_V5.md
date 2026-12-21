# NOVA — EDA và hypothesis screening V5

Phân tích tại `nova_eda_screening.py`; kết quả đầy đủ và mẫu số tại `NOVA_eda_screening_results.json`. Mười nhóm biến gốc được chia theo nhóm phân tích rồi kiểm định Pearson chi-square với H0: nhóm biến và nhãn churn lịch sử độc lập. Tất cả là phân tích khám phá sau khi đã xem dữ liệu. Hiệu chỉnh Benjamini–Hochberg chỉ bao gồm mười phép kiểm tại đây, không bao gồm tất cả thử nghiệm trước. Không thể diễn giải p-value thành xác suất giả thuyết đúng hay bằng chứng nhân quả.

| Nhóm biến | p đã điều chỉnh | Cramer's V | Nhận xét |
|---|---:|---:|---|
| Số sản phẩm | <0,001 | 0,388 | Tín hiệu mạnh trong mẫu; kiểm tra timing, và nhóm 3–4 nhỏ/bất thường. |
| Quốc gia | <0,001 | 0,174 | Liên hệ mô tả; khác biệt mẫu và điều kiện thị trường chưa được giải thích. |
| Cờ active-member | <0,001 | 0,156 | Định nghĩa và thời điểm ghi không rõ, có thể phản ánh quá trình rời bỏ. |
| Balance bằng 0 / dương | <0,001 | 0,122 | Cấu trúc balance khác nhau theo quốc gia; balance không phải lợi nhuận. |
| Nhóm credit score | 0,0491 | 0,029 | Liên hệ rất nhỏ; vượt ngưỡng p không có nghĩa tác động quan trọng về kinh doanh. |
| Tenure 0–2 / 3–5 / 6–10 | 0,343 | 0,016 | Không phát hiện liên hệ tổng thể ở ngưỡng 0,05; không chứng minh không có liên hệ trong mọi nhóm. |
| Tứ phân vị estimated salary | 0,437 | 0,017 | Không có tín hiệu tổng thể rõ trong các nhóm này; salary có đơn vị không rõ. |
| Sở hữu thẻ | 0,475 | 0,007 | Không phát hiện liên hệ tổng thể; xem thêm phép kiểm tương tác thăm dò với active trong V4. |

Tuổi và giới tính cũng được kiểm định trong tập 10 biến để không chọn kết quả theo ý muốn; chúng chỉ phục vụ mô tả/fairness, không được xem là cơ chế churn hoặc quy tắc điều trị. Nhóm tuổi có V=0,358, giới tính V=0,107; không suy luận nhân quả hoặc giá trị ưu tiên khách từ các con số này. Cramer's V phụ thuộc cách chia nhóm và không loại bỏ nhiễu; không so sánh đơn giản thành mức độ ảnh hưởng nhân quả.

## Insight mới: khác biệt nhỏ có thể đạt p < 0,05

Các nhóm credit score ≤579, 580–669, 670–739, ≥740 có rate tương ứng 22,02%, 20,56%, 18,62%, 20,22%; n tương ứng 2.362, 3.331, 2.428, 1.879. Giá trị p hiệu chỉnh 0,0491 ở cỡ mẫu 10.000 đi cùng V=0,029; không có cơ sở xem score là root cause hoặc mặc định xây một can thiệp. Kiểm tra khoảng tin cậy, các cách chia nhóm định trước, timing và dữ liệu độc lập trước khi hành động.

## Insight mới: 3–4 sản phẩm là một câu hỏi chất lượng dữ liệu

220/266 khách có 3 sản phẩm và 60/60 khách có 4 sản phẩm mang nhãn churn: 280/326 khách trong hai nhóm, trong khi 1 sản phẩm là 1.409/5.084 và 2 sản phẩm là 348/4.590. Cần kiểm tra số sản phẩm được đo trước hay sau đóng tài khoản, định nghĩa, provenance, phân phối và tính nhất quán bản ghi. Giá trị cực đoan là tín hiệu cần điều tra; nó không chứng minh lỗi hay nhiều sản phẩm gây churn.

## Root cause: kết luận và cách kiểm chứng

Chưa có đủ bằng chứng để chọn một nguyên nhân mới đã được xác minh. Bốn cơ chế cạnh tranh vẫn là timing/leakage, service friction, product/price mismatch và thị trường/mẫu. Kiểm tra bằng snapshot trước exit, log dịch vụ thực, biểu phí, phỏng vấn nhóm churn và retained; thiết kế so sánh hoặc thử nghiệm phù hợp sau khi định trước giả thuyết, outcome và guardrails. Xem `NOVA_EDA_OBJECTIVE_INVESTIGATION.md` và `NOVA_EDA_MULTIDIMENSION_V4.md` cho các phép phân tầng, phản chứng và điều kiện bác bỏ.
