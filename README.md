# Helpdesk Agent — NovaTech Store

Dự án bài tập thực hành **Helpdesk Agent** cho doanh nghiệp hư cấu **NovaTech Store**.

## 1. Giới thiệu doanh nghiệp hư cấu

- **Tên doanh nghiệp:** NovaTech Store
- **Lĩnh vực:** Cửa hàng bán lẻ thiết bị và phụ kiện công nghệ (bàn phím cơ, chuột không dây, tai nghe, hub USB-C, giá đỡ laptop, cáp sạc).
- **Kênh hỗ trợ:** Web chat và hotline CSKH hỗ trợ khách hàng tra cứu đơn hàng, kiểm tra tồn kho, tư vấn chính sách và tiếp nhận yêu cầu hậu mãi.

## 2. 5 loại yêu cầu khách hàng hay gửi

1. **Tra cứu trạng thái đơn hàng (`order_tracking`)**
   - Khách hàng muốn biết đơn hàng đang ở trạng thái nào (đã xác nhận, đang đóng gói, đang giao hay đã hoàn tất) hoặc kiểm tra thời gian dự kiến nhận hàng.
   - Thông tin thường kèm theo: mã đơn hàng (`order_id`) hoặc số điện thoại đặt hàng (`phone`).
   - *Ví dụ:* "Kiểm tra giúp mình đơn hàng ORD-1002 giao tới đâu rồi, SĐT 0901234567."

2. **Kiểm tra tồn kho & tình trạng sản phẩm (`inventory_check`)**
   - Khách hàng hỏi xem một sản phẩm cụ thể (màu sắc, phiên bản, switch/kết nối) còn hàng hay hết hàng, số lượng còn lại hoặc giá bán hiện tại.
   - *Ví dụ:* "Bàn phím cơ KeyChron K2 Pro bản switch Brown còn hàng không shop?"

3. **Yêu cầu đổi trả, bảo hành & hoàn tiền (`return_refund`)**
   - Khách hàng phản ánh sản phẩm bị lỗi kỹ thuật, hư hỏng khi vận chuyển, giao sai mẫu và muốn đổi sản phẩm mới, gửi bảo hành hoặc yêu cầu hoàn tiền.
   - *Ví dụ:* "Đơn ORD-1001 mình mới nhận bị kẹt phím Space, shop hỗ trợ đổi mới giúp mình."

4. **Hỏi đáp chính sách bán hàng & giao nhận (`policy_inquiry`)**
   - Khách hàng thắc mắc về phí vận chuyển, thời gian giao hàng, điều kiện đổi trả trong 7 ngày, chính sách bảo hành 12 tháng hoặc các hình thức thanh toán.
   - *Ví dụ:* "Shop có hỗ trợ đổi trả miễn phí nếu sản phẩm bị lỗi trong tuần đầu không?"

5. **Tạo phiếu hỗ trợ / khiếu nại & yêu cầu xử lý gấp (`support_ticket`)**
   - Khách hàng gặp sự cố ngoài luồng tự động (muốn đổi địa chỉ nhận gấp, huỷ đơn vừa đặt, giao thiếu phụ kiện, hoặc yêu cầu nhân viên CSKH liên hệ lại) cần tạo ticket để bộ phận hỗ trợ xử lý.
   - *Ví dụ:* "Mình vừa đặt đơn ORD-1005 nhưng ghi nhầm địa chỉ, tạo hỗ trợ đổi giúp mình sang quận 3 với số 0912345678."
