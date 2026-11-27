#!/usr/bin/env python3
"""Sinh BAO_CAO_TV2.docx chuan xac theo Phan_cong_kiem_chung_theo_paper.docx va Firmware v1.1.0-tv2."""
import sys
import zipfile
from xml.sax.saxutils import escape

OUT = sys.argv[1]
body = []


def run(text, bold=False, italic=False, color=None, size=None):
    rpr = ""
    if bold:
        rpr += "<w:b/>"
    if italic:
        rpr += "<w:i/>"
    if color:
        rpr += '<w:color w:val="%s"/>' % color
    if size:
        rpr += '<w:sz w:val="%d"/>' % size
    return '<w:r><w:rPr>%s</w:rPr><w:t xml:space="preserve">%s</w:t></w:r>' % (rpr, escape(text))


def para(text="", style=None, bold=False, italic=False, color=None, align=None, runs=None):
    ppr = ""
    if style:
        ppr += '<w:pStyle w:val="%s"/>' % style
    if align:
        ppr += '<w:jc w:val="%s"/>' % align
    inner = "".join(runs) if runs else run(text, bold, italic, color)
    body.append("<w:p><w:pPr>%s</w:pPr>%s</w:p>" % (ppr, inner))


def h1(t):
    para(t, "Heading1")


def h2(t):
    para(t, "Heading2")


def h3(t):
    para(t, "Heading3")


def bullet(t):
    para("• " + t)


def table(rows, widths=None, header=True):
    cols = len(rows[0])
    widths = widths or [int(9360 / cols)] * cols
    x = ['<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/><w:tblBorders>']
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        x.append('<w:%s w:val="single" w:sz="4" w:space="0" w:color="7F7F7F"/>' % side)
    x.append("</w:tblBorders></w:tblPr><w:tblGrid>")
    for w in widths:
        x.append('<w:gridCol w:w="%d"/>' % w)
    x.append("</w:tblGrid>")
    for i, r in enumerate(rows):
        x.append("<w:tr>")
        for j, c in enumerate(r):
            shade = '<w:shd w:val="clear" w:color="auto" w:fill="D9E2F3"/>' if (header and i == 0) else ""
            txt = str(c)
            color = None
            if txt.startswith(("HOÀN THÀNH", "PASS", "ĐẠT")):
                color = "00703C"
            elif txt.startswith(("LỖI -> RESET", "CHẶN XUNG", "TỪ CHỐI")):
                color = "C00000"
            x.append(
                '<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/>%s</w:tcPr><w:p>%s</w:p></w:tc>'
                % (widths[j], shade, run(txt, bold=(header and i == 0), color=color, size=19))
            )
        x.append("</w:tr>")
    x.append("</w:tbl>")
    body.append("".join(x))
    para("")


def code(t):
    for line in t.strip("\n").split("\n"):
        body.append(
            '<w:p><w:pPr><w:shd w:val="clear" w:color="auto" w:fill="F2F2F2"/></w:pPr>'
            '<w:r><w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/><w:sz w:val="18"/></w:rPr>'
            '<w:t xml:space="preserve">%s</w:t></w:r></w:p>' % escape(line)
        )
    para("")


# ============================== NỘI DUNG BÁO CÁO ==============================
para("BÁO CÁO KẾT QUẢ THỰC HIỆN CÔNG VIỆC THÀNH VIÊN 2 (TV2)", "Title", align="center")
para(
    "Chuyên đề: Firmware ESP32, Cơ chế An toàn Lệnh mở (Bất biến I4), Kiểm soát Đóng/Mở Cửa và Khôi phục qua Reset",
    bold=True,
    align="center",
)
para(
    "Đề tài: Liên thông định danh và điều phối thanh toán bằng kiến trúc Adapter cho tủ gửi đồ RFID IoT trong hệ thống School Parking",
    italic=True,
    align="center",
)
para(
    "Căn cứ: Bảng phân công hoàn thiện kiểm chứng theo Paper (Nhiệm vụ TV2 A, TV2 B, TV2 C, TV2 D)",
    italic=True,
    align="center",
)

h1("1. Tổng quan nhiệm vụ và trạng thái hoàn thành của TV2")
para(
    "Theo phân công của nhóm, Thành viên 2 (TV2) phụ trách toàn bộ tầng Firmware ESP32 của tủ thông minh 2 ngăn (LOCKER01), "
    "cơ chế đảm bảo an toàn lệnh mở khóa theo Bất biến I4 (một command_id chỉ tạo tối đa 1 xung mở khóa, kể cả khi lặp mạng hoặc mất nguồn/reset giữa chừng), "
    "tách biệt xác nhận truyền thông (ACK relay) khỏi bằng chứng vật lý của cảm biến cửa từ MC-38 và cảm biến hồng ngoại LM393, "
    "đồng thời cung cấp dữ liệu trace thiết bị cho Bảng II (Bất biến), Bảng V (Theo tầng), Bảng VI (Thời gian) và Bảng X (Phục hồi) của bài báo."
)

table(
    [
        ["Mã nhiệm vụ", "Nội dung công việc theo phân công", "Trạng thái", "Bằng chứng bàn giao"],
        [
            "TV2 A – Bàn giao Firmware tái lập được",
            "Hoàn thiện mã nguồn ESP32 cho tủ 2 ngăn (v1.1.0-tv2); tách biệt giao diện RC522, OLED GME12864-49, Relay LY-03, cảm biến MC-38/LM393 và HTTP; chuẩn hóa config.h, README và giao diện giả lập Serial Mock.",
            "HOÀN THÀNH",
            "esp32_smart_locker.ino, config.h (v1.1.0-tv2), firmware/README.md đồng bộ 100% với sơ đồ chân thực lắp trên nguyên mẫu.",
        ],
        [
            "TV2 B – Chống mở lặp & giữ trạng thái qua Reset",
            "Nhận command_id, expires_in_sec, authorized từ Backend; lưu NVS 2 pha (CMD_INTENT trước xung, CMD_PULSED sau xung) với vòng nhớ 8 lệnh và bộ đếm boot_id/pulse_total; tự ngắt relay sau 800 ms.",
            "HOÀN THÀNH",
            "Command trace [TRACE] có boot_id, command_id, pulse_total; 10/10 ca kiểm chuẩn (B01–B10) và 300/300 ca fuzzing đạt Bất biến I4.",
        ],
        [
            "TV2 C – Tách ACK khỏi bằng chứng cửa & Kiểm soát Gửi/Lấy đồ",
            "Chỉ gửi ACK sau khi xung relay kết thúc; chỉ báo DOOR_OPENED khi MC-38 xác nhận cửa mở; kiểm tra nghiêm ngặt trình tự Mở cửa -> Đặt/Lấy đồ -> Đóng cửa; tự động báo lỗi & reset phiên khi cửa bị đóng sai quy trình.",
            "HOÀN THÀNH",
            "Máy trạng thái runDepositFlow & runPickupFlow trên ESP32 đồng bộ với lockers/state.py và lockers/views.py trên Backend.",
        ],
        [
            "TV2 D – Kiểm thử Reset, Đóng/Mở cửa & Dữ liệu thiết bị",
            "Thực nghiệm trên mô hình tủ 2 ngăn (Ngăn 1 & Ngăn 2 độc lập), kiểm thử hiển thị mã QR 25x25 trên OLED GME12864-49, kiểm thử lỗi đóng/mở cửa và ghi nhận bộ 12 kịch bản chuẩn T2-0001..T2-0012.",
            "HOÀN THÀNH",
            "tools/tv2_physical_trials_template.csv, tools/tv2_out/lan_moi_001/ (run_manifest.json, tv2_command_cases.csv, tv2_command_trace.csv).",
        ],
    ],
    [1800, 3200, 1300, 3060],
)

h1("2. TV2 A – Kiến trúc Firmware ESP32 tái lập được và Sơ đồ chân thực tế")
h2("2.1. Cấu hình phần cứng và môi trường biên dịch")
table(
    [
        ["Hạng mục", "Thông số cấu hình thực tế trên nguyên mẫu LOCKER01"],
        ["Vi điều khiển trung tâm", "ESP32 Dev Module (ESP32-WROOM-32, Dual-core Xtensa 240 MHz, Wi-Fi 2.4 GHz, NVS Flash)"],
        ["Môi trường biên dịch", "Arduino IDE 2.x với gói phần cứng esp32 by Espressif Systems; tốc độ Serial Monitor 115200 baud"],
        ["Thư viện phụ thuộc", "MFRC522 (SPI RFID), ArduinoJson (JSON API), Adafruit_SSD1306 & Adafruit_GFX (OLED I2C 128x64)"],
        ["Định danh & Phiên bản", "DEVICE_ID = \"LOCKER01\", FIRMWARE_VERSION = \"1.1.0-tv2\" (khai báo trong config.h)"],
        ["Máy chủ Backend kết nối", "Django + PostgreSQL chạy trên Docker (cổng 9000), kèm cơ chế autoDiscoverBackendOnSubnet()"],
    ],
    [2600, 6760],
)

h2("2.2. Bảng phân bố chân GPIO thực tế (Đồng bộ giữa config.h, README.md và Mạch thật)")
para(
    "Toàn bộ sơ đồ chân trong config.h và firmware/README.md đã được đồng bộ thống nhất với mạch thực tế của nhóm. "
    "Các chân chỉ-nhập (Input-only GPIO 34, 35, 36, 39 của ESP32) được loại bỏ khỏi đường I2C và điều khiển Relay để tránh lỗi cấu hình mức xuất GPIO."
)
table(
    [
        ["Nhóm linh kiện", "Chân linh kiện", "GPIO ESP32", "Hằng số trong config.h", "Đặc tính kỹ thuật & Mức logic"],
        [
            "Màn hình OLED GME12864-49 (0.96\" 128x64 I2C 0x3C)",
            "SDA / SCK(SCL)",
            "GPIO 21 / GPIO 23",
            "I2C_SDA_PIN / I2C_SCL_PIN",
            "Giao tiếp I2C; hiển thị trạng thái 2 ngăn và vẽ trực tiếp mã QR Version 2 (25x25 ô = 50x50 px)",
        ],
        [
            "Cảm biến hồng ngoại LM393 (Phát hiện đồ)",
            "OUT Ngăn 1 / Ngăn 2",
            "GPIO 18 / GPIO 2",
            "IR_SENSOR_COMP_1 / IR_SENSOR_COMP_2",
            "INPUT_PULLUP; mức LOW (0) = Có vật cản (CO DO), mức HIGH (1) = Ngăn trống (TRONG)",
        ],
        [
            "Cảm biến cửa từ MC-38 (Phát hiện đóng/mở cửa)",
            "Dây từ Ngăn 1 / Ngăn 2",
            "GPIO 19 / GPIO 4",
            "DOOR_PIN_COMP_1 / DOOR_PIN_COMP_2",
            "INPUT_PULLUP + lọc chống dội 3 mẫu liên tiếp (10 ms); LOW = Cửa đóng (DONG), HIGH = Cửa mở (MO)",
        ],
        [
            "Module Relay 2 kênh & Khóa chốt điện từ LY-03 (12V)",
            "IN1 (Ngăn 1) / IN2 (Ngăn 2)",
            "GPIO 32 / GPIO 33",
            "LOCK_PIN_COMP_1 / LOCK_PIN_COMP_2",
            "Kích mức LOW (RELAY_ACTIVE_LEVEL); cấp xung mặc định 800 ms (tối đa 2000 ms) rồi tự ngắt ngay về HIGH",
        ],
        [
            "Đầu đọc thẻ RFID RC522 (13.56 MHz, SPI tùy chỉnh)",
            "SDA(SS) / SCK / MOSI / MISO / RST",
            "GPIO 13 / 12 / 14 / 27 / 26",
            "RFID_SS_PIN .. RFID_RST_PIN",
            "Nguồn bắt buộc 3.3V; đọc UID 4-byte dạng 8 ký tự Hex viết hoa (ví dụ: A1B2C3D4)",
        ],
    ],
    [2200, 1500, 1300, 1900, 2460],
)

h2("2.3. Tách lớp phần cứng, cô lập cảm biến 2 ngăn và chế độ Serial Mock")
bullet(
    "Cô lập hoàn toàn cảm biến giữa Ngăn 1 và Ngăn 2: Hàm checkHasItem(compartment) và checkDoorClosed(compartment) chỉ đọc đúng chân GPIO của ngăn đang thao tác (Ngăn 1 dùng GPIO 18 & 19; Ngăn 2 dùng GPIO 2 & 4). Đã loại bỏ hoàn toàn biến đọc chéo otherComp/useOther khiến Ngăn 1 bị đọc nhầm trạng thái có đồ của Ngăn 2."
)
bullet(
    "Tách biệt 5 phân hệ rõ ràng trong mã nguồn: (1) Hiển thị OLED & Bộ sinh mã QR 25x25 nội tại (displayInit, showStepScreen, buildQrV2Grid, showQrPaymentScreen); (2) Thời gian NTP & Hàng đợi sự kiện NVS 16-byte (ban_ghi_t, saveOfflineEvent, flushOfflineEvents); (3) Phần cứng Khóa & Cảm biến (checkHasItem, checkDoorClosed, triggerUnlock); (4) Giao tiếp HTTP & Tự động dò IP máy chủ (postHttp, getHttp, autoDiscoverBackendOnSubnet); (5) Máy trạng thái Gửi đồ / Lấy đồ (runDepositFlow, runPickupFlow)."
)
bullet(
    "Hỗ trợ kiểm thử độc lập qua giao diện Serial Mock (ENABLE_SERIAL_MOCK = true): Cho phép bơm trực tiếp các lệnh CMD <command_id> <ngăn> <unlock_ms> <expires_in_sec> <authorized>, UID <8_hex> và STATUS qua cổng Serial 115200 baud. Các lệnh giả lập đi qua chính xác cùng hàm executePendingCommands() và triggerUnlock() như lệnh thật từ Backend."
)

h1("3. TV2 B – Chống mở lặp (Bất biến I4) và Khôi phục trạng thái qua Reset")
h2("3.1. Nguyên lý Idempotent Receiver và Cơ chế ghi NVS 2 pha (INTENT / PULSED)")
para(
    "Để thỏa mãn Bất biến I4 trong Bảng II của bài báo ('Một command_id hợp lệ chỉ được kích hoạt tối đa 1 xung mở khóa vật lý; "
    "mọi bản tin lặp do retry mạng hoặc sau khi ESP32 khởi động lại đều không được tạo xung relay thứ hai'), "
    "firmware triển khai cơ chế ghi bền vững 2 pha vào bộ nhớ Flash NVS (namespace \"locker\"):"
)
code(
    """Bước 1: Kiểm tra tính hợp lệ của lệnh trong executePendingCommands():
        - compartment thuộc {1, 2} và command_id > 0 (sai -> REJECT_INVALID / REJECT_BAD_COMPARTMENT)
        - authorized == true (thiếu quyền -> REJECT_UNAUTHORIZED, không cấp xung)
        - expires_in_sec > 0 hoặc -1 (hết hạn -> REJECT_EXPIRED, không cấp xung)
        - isDuplicateCommandId(command_id) tra trong vòng 8 lệnh NVS (cring[8]):
          + Nếu trùng lệnh đã PULSED -> ghi nhận DUP_NO_PULSE, chỉ gửi lại ACK DONE, KHÔNG kích relay.
          + Nếu trùng lệnh đang ở trạng thái bất định g_unknownCmdId -> ghi nhận RECONCILE_REQUIRED, KHÔNG kích relay, KHÔNG gửi ACK DONE.
Bước 2 (Pha 1 - CMD_INTENT): TRƯỚC khi kéo chân GPIO Relay xuống mức LOW:
        - Ghi command_id vào bộ đệm vòng cring[8] trong NVS, lưu clast = command_id, ccomp = compartment, cphase = CMD_INTENT (1).
Bước 3 (Cấp xung vật lý có giới hạn an toàn):
        - Ghi nhận [TRACE] PULSE_START -> Kích Relay ON (LOW) trong unlockMs (800 ms, kẹp trong [300, 2000] ms) -> Ngắt Relay OFF (HIGH) ngay lập tức để lò xo đẩy chốt LY-03 ra và bảo vệ cuộn hút.
Bước 4 (Pha 2 - CMD_PULSED): NGAY SAU khi Relay đã ngắt về HIGH:
        - Tăng bộ đếm xung bền vững g_pulseTotal (cpulses trong NVS), cập nhật cphase = CMD_PULSED (2), ghi nhận [TRACE] PULSE_END.
Bước 5 (Phát ACK sau xung):
        - Gửi POST /api/v1/commands/<id>/ack (result = DONE) lên Backend và ghi nhận [TRACE] ACK_SENT."""
)

table(
    [
        ["Khóa NVS (namespace \"locker\")", "Kiểu dữ liệu", "Vai trò trong cơ chế chống mở lặp và khôi phục sau Reset"],
        ["boot_id", "uint32_t", "Tăng thêm 1 ở mỗi lần ESP32 khởi động trong bootGuardInit(); dùng để phân biệt các chu kỳ nguồn trong log trace"],
        ["cring[8] & cidx", "uint32_t[8], uint8_t", "Bộ đệm vòng lưu 8 command_id gần nhất đã đi vào pha INTENT; chặn mở lặp ngay cả khi nhiều lệnh xen kẽ"],
        ["clast & ccomp", "uint32_t, uint8_t", "Mã lệnh và số ngăn của thao tác mở khóa gần nhất trước khi xảy ra sự cố mất nguồn/reset"],
        ["cphase", "uint8_t", "Trạng thái 2 pha của lệnh clast: 0 = CMD_NONE, 1 = CMD_INTENT (đã ghi ý định trước xung), 2 = CMD_PULSED (đã hoàn tất xung)"],
        ["cpulses", "uint32_t", "Tổng số xung relay vật lý đã hoàn tất lũy kế qua các lần reset (pulse_total)"],
        ["req_seq, log_head, log_tail", "uint32_t, uint16_t", "Số thứ tự request_id tự tăng và con trỏ hàng đợi 200 bản ghi sự kiện offline 16-byte (ban_ghi_t)"],
    ],
    [2500, 1700, 5160],
)

h2("3.2. Phân tích an toàn tại 5 thời điểm xảy ra Reset / Mất nguồn (P0 – P4)")
table(
    [
        ["Thời điểm xảy ra Reset", "Trạng thái NVS khi khởi động lại", "Hành vi của Firmware khi Backend gửi lại cùng command_id", "Tổng số xung Relay tối đa", "Đánh giá Bất biến I4"],
        [
            "P0: Reset trước khi ghi CMD_INTENT",
            "command_id chưa có trong cring[8]; cphase cũ",
            "Chưa từng cấp xung ở lần trước; sau khi boot nhận lệnh, ghi INTENT, cấp đúng 1 xung và gửi ACK DONE.",
            "1 xung",
            "ĐẠT (Không mất lệnh, không lặp xung)",
        ],
        [
            "P1: Reset ngay sau khi ghi CMD_INTENT, trước khi kích Relay",
            "command_id đã nằm trong cring[8]; cphase == CMD_INTENT",
            "bootGuardInit() gắn g_unknownCmdId = clast và xuất UNKNOWN_AFTER_RESET. Khi nhận lại lệnh: phát RECONCILE_REQUIRED, KHÔNG cấp xung lại, KHÔNG gửi ACK DONE.",
            "0 xung (≤ 1 xung)",
            "ĐẠT (An toàn tuyệt đối, chuyển đối soát)",
        ],
        [
            "P2: Reset ngay trong lúc đang cấp xung Relay (0..800 ms)",
            "GPIO trở về mức an toàn (HIGH); command_id trong cring[8]; cphase == CMD_INTENT",
            "Relay tự ngắt khi mất nguồn/reset. Sau khi boot phát hiện cphase == CMD_INTENT -> chặn hoàn toàn xung thứ 2 (RECONCILE_REQUIRED).",
            "1 xung",
            "ĐẠT (Chặn đứng xung thứ 2)",
        ],
        [
            "P3: Reset ngay sau khi Relay ngắt, trước khi ghi CMD_PULSED",
            "command_id đã nằm trong cring[8]; cphase == CMD_INTENT",
            "Tương tự P2: đã có 1 xung vật lý trước reset; sau khi boot từ chối cấp xung lần 2 và yêu cầu đối soát.",
            "1 xung",
            "ĐẠT (Chặn đứng xung thứ 2)",
        ],
        [
            "P4: Reset sau khi đã ghi CMD_PULSED, trước khi gửi ACK HTTP",
            "command_id nằm trong cring[8]; cphase == CMD_PULSED; cpulses đã tăng 1",
            "Khi Backend gửi lại lệnh do chưa nhận ACK: Firmware nhận diện isDuplicateCommandId == true (khác g_unknownCmdId), xuất DUP_NO_PULSE và gửi bù ACK DONE.",
            "1 xung",
            "ĐẠT (Khôi phục ACK không tạo xung lặp)",
        ],
    ],
    [1900, 1900, 2960, 1100, 1500],
)

h2("3.3. Kết quả kiểm chứng tự động Bất biến I4 (10 ca tất định B01–B10 & 300 ca Fuzzing)")
para(
    "Bộ kiểm chứng tools/tv2_command_guard_sim.py (seed = 20261127) đã được thực thi để kiểm tra toàn bộ 10 kịch bản biên (B01–B10) "
    "và 300 kịch bản tiêm lỗi reset ngẫu nhiên. Toàn bộ kết quả thô được lưu tại tools/tv2_out/lan_moi_001/."
)
table(
    [
        ["Mã ca", "Mô tả kịch bản kiểm thử", "Số xung kỳ vọng (Expected)", "Số xung quan sát (Observed)", "ACK DONE kỳ vọng / quan sát", "Kết quả"],
        ["B01_lap_sau_xung", "Gửi lặp cùng command_id=100 ngay sau khi xung hoàn tất", "1", "1", "True / True", "PASS"],
        ["B02_lap_nhieu_lan", "Gửi lặp 5 lần liên tiếp cùng command_id=100", "1", "1", "True / True", "PASS"],
        ["B03_het_han", "Lệnh có expires_in_sec = 0 (đã hết hạn TTL)", "0", "0", "False / False", "PASS"],
        ["B04_thieu_quyen", "Lệnh có cờ authorized = false (thiếu quyền quản trị)", "0", "0", "False / False", "PASS"],
        ["B05_sai_ngan", "Lệnh chỉ định compartment = 3 (ngoài phạm vi 2 ngăn)", "0", "0", "False / False", "PASS"],
        ["B06_reset_P0", "Tiêm lỗi Reset tại điểm P0 (trước khi ghi INTENT) rồi gửi lặp 2 lần", "1", "1", "True / True", "PASS"],
        ["B07_reset_P1", "Tiêm lỗi Reset tại điểm P1 (sau INTENT, trước xung) rồi gửi lặp 2 lần", "≤ 1 (Không mở lặp)", "0", "False / False (RECONCILE)", "PASS"],
        ["B08_reset_P2", "Tiêm lỗi Reset tại điểm P2 (đang cấp xung) rồi gửi lặp 2 lần", "≤ 1 (Không mở lặp)", "1", "False / False (RECONCILE)", "PASS"],
        ["B09_reset_P3", "Tiêm lỗi Reset tại điểm P3 (sau xung, trước PULSED) rồi gửi lặp 2 lần", "≤ 1 (Không mở lặp)", "1", "False / False (RECONCILE)", "PASS"],
        ["B10_reset_P4", "Tiêm lỗi Reset tại điểm P4 (sau PULSED, trước ACK) rồi gửi lặp 2 lần", "1", "1", "True / True (Gửi bù ACK)", "PASS"],
    ],
    [1500, 2960, 1400, 1300, 1300, 900],
)

h1("4. TV2 C – Tách biệt ACK khỏi Bằng chứng Cửa và Kiểm soát Nghiêm ngặt Đóng/Mở Cửa")
h2("4.1. Nguyên tắc tách ACK Relay khỏi Bằng chứng Cửa (MC-38) và Cảm biến Đồ (IR LM393)")
bullet(
    "Trong kiến trúc của bài báo, việc ESP32 kích cuộn hút Relay LY-03 và gửi ACK DONE chỉ chứng minh 'mạch điều khiển đã cấp xung điện cho khóa', tuyệt đối KHÔNG phải là bằng chứng 'cánh cửa tủ đã mở' hoặc 'người dùng đã bỏ đồ/lấy đồ'."
)
bullet(
    "Firmware đã tách bạch hoàn toàn 3 luồng dữ liệu: (1) ACK lệnh mở (POST /commands/<id>/ack) chỉ được gửi sau khi xung relay kết thúc; (2) Sự kiện DOOR_OPENED chỉ được gửi khi công tắc từ MC-38 thực sự ghi nhận cánh cửa chuyển sang trạng thái mở (curDoor == false, kèm log DOOR_OPENED_EVIDENCE); (3) Sự kiện ITEM_IN / ITEM_OUT và DOOR_CLOSED được quyết định bởi tổ hợp chặt chẽ giữa cảm biến hồng ngoại LM393 và công tắc từ MC-38."
)

h2("4.2. Máy trạng thái kiểm soát đóng/mở cửa nghiêm ngặt khi GỬI ĐỒ (runDepositFlow)")
para(
    "Qua quá trình thử nghiệm thực tế trên mô hình tủ 2 ngăn, nhóm đã phát hiện và khắc phục triệt để các lỗ hổng logic cửa "
    "(như trường hợp cửa vẫn mở nhưng hết 4 giây đã tự chốt khóa, hoặc đang trong lượt gửi đồ mà cửa bị đóng nhưng vẫn đếm thời gian để đồ / tính giờ gửi). "
    "Bảng dưới đây mô tả đầy đủ quy tắc xử lý đóng/mở cửa đã hoàn thiện trong hàm runDepositFlow():"
)
table(
    [
        ["Tình huống thao tác vật lý khi Gửi đồ (DEPOSIT)", "Trạng thái cảm biến (MC-38 & IR LM393)", "Hành vi xử lý trên ESP32 & Backend", "Hiển thị trên màn hình OLED GME12864-49"],
        [
            "1. Mở khóa nhưng người dùng không mở cửa (cửa vẫn đóng suốt 6 giây đầu)",
            "doorWasOpened == false (curDoor == true liên tục 6s)",
            "LỖI -> RESET: Không đếm tiếp 30s thời gian để đồ; gửi ngay DOOR_CLOSED (has_item=false) để Backend hủy phiên (CANCELLED) và trả ngăn về FREE.",
            "LOI: CUA VAN DONG! | Khong mo cua -> Reset | Ngan da RESET -> FREE",
        ],
        [
            "2. Cửa đang đóng (chưa hề mở) nhưng cảm biến IR báo có vật",
            "doorWasOpened == false && curItem == true",
            "LỖI -> RESET: Không thể bỏ đồ xuyên qua cửa đang đóng; bác bỏ ngay lập tức, hủy phiên và reset ngăn về FREE (tuyệt đối không tính giờ).",
            "LOI: CUA DANG DONG! | Cam bien IR -> Reset | Ngan da RESET -> FREE",
        ],
        [
            "3. Người dùng mở cửa ra, chưa bỏ đồ (hoặc lấy đồ ra) mà đóng cửa lại",
            "doorWasOpened == true && curDoor == true && curItem == false (ổn định 0.6s)",
            "LỖI -> RESET: Ngay khi cửa bị đóng lại mà không có đồ, ngừng đếm thời gian ngay, gửi DOOR_CLOSED (has_item=false) hủy phiên và reset ngăn về FREE.",
            "LOI: CUA BI DONG! | Chua bo do -> Reset | Ngan da RESET -> FREE",
        ],
        [
            "4. Mở cửa, đã bỏ đồ vào ngăn nhưng CỬA VẪN ĐANG MỞ",
            "doorWasOpened == true && curDoor == false && curItem == true",
            "CHỜ ĐÓNG CỬA: Ghi nhận itemPlacedWhileOpen = true nhưng TUYỆT ĐỐI KHÔNG tự chốt khóa khi cửa còn mở. Nếu quá 30s vẫn không đóng cửa -> Báo lỗi & Reset.",
            "2. XAC NHAN CO DO! | CUA VAN DANG MO! | Moi DONG CUA! (Xs)",
        ],
        [
            "5. Quy trình chuẩn: Mở cửa -> Bỏ đồ khi cửa mở -> Đóng cửa lại",
            "doorWasOpened == true && itemPlacedWhileOpen == true && curDoor == true && curItem == true (0.8s)",
            "HOÀN TẤT GỬI ĐỒ: Gửi DOOR_CLOSED (has_item=true) lên Backend, chuyển phiên sang OCCUPIED và bắt đầu tính thời gian lưu tủ.",
            "DA DONG & KHOA TU! | Cua: DONG | CO DO | Bat dau tinh gio!",
        ],
    ],
    [2200, 2100, 2860, 2200],
)

h2("4.3. Máy trạng thái hiển thị QR Thanh toán (P1/P2) và Kiểm soát cửa khi LẤY ĐỒ (runPickupFlow)")
bullet(
    "Bước 1 – Quét thẻ lấy đồ & Vẽ mã QR 25x25 trực tiếp trên OLED GME12864-49: Khi chủ thẻ quét thẻ lần 2 tại POST /api/v1/scan, Backend luôn khởi tạo/duy trì khoản thu PENDING và trả về action = \"PAYMENT\" kèm chuỗi qr = \"HTTP://<IP>:9000/P/<MÃ_CODE>\". Bộ sinh QR nội tại buildQrV2Grid() (QR Version 2, ECC Level L, 25x25 module, vẽ 2x2 pixel/module = 50x50 px bên trái màn hình) hiển thị mã QR sắc nét cùng Số ngăn, Số tiền (2.000 VND) và Mã giao dịch 6 ký tự bên phải màn hình."
)
bullet(
    "Bước 2 – Điều phối thanh toán P1 / P2 cho người dùng và Tiền mặt cho Admin: Khi người dùng quét mã QR trên màn OLED (hoặc truy cập từ giao diện Web tài khoản người dùng không phải Admin), cổng thanh toán hiển thị 2 lựa chọn theo đúng kiến trúc bài báo: (1) Thanh toán tích hợp với vé gửi xe (P2 – BOOKED, gộp phí tủ vào mã phiên gửi xe PK-<UID>); hoặc (2) Thanh toán trực tiếp (P1 – PAID, hiển thị cổng http://<IP>:9000/P/<MÃ_CODE> kèm mã VietQR). Đối với Admin tại quầy, Dashboard cung cấp nút xác nhận thu Tiền mặt trực tiếp."
)
bullet(
    "Bước 3 – Kiểm soát mở cửa, lấy đồ và đóng cửa trong runPickupFlow(): Sau khi /api/v1/payment/check xác nhận paid = true và kích xung mở khóa 800 ms: (a) Nếu quá 6 giây người dùng không mở cửa, hoặc mở cửa rồi đóng lại khi vẫn còn đồ trong ngăn (curDoor && curItem), hệ thống báo \"LOI: CUA BI DONG! Chua lay do ra! | Quet lai the de mo!\" và giữ đồ an toàn trong trạng thái OCCUPIED (đồng thời reset trạng thái thanh toán để lần quét tiếp theo mở lại được); (b) Khi đã lấy đồ ra (!curItem), hệ thống bắt buộc chờ người dùng đóng cửa thật (curDoor == true ổn định 0.8s) mới gửi DOOR_CLOSED (has_item=false), báo \"DA LAY DO XONG!\" và giải phóng ngăn về FREE."
)

h1("5. TV2 D – Kết quả Kiểm thử Thiết bị, Nhật ký Command Trace và Đóng góp cho các Bảng Paper")
h2("5.1. Tổng hợp 12 ca kiểm thử thực nghiệm và mô phỏng của TV2 (T2-0001 đến T2-0012)")
para("Dữ liệu chi tiết từng lượt thử được lưu trong tệp tools/tv2_physical_trials_template.csv:")
table(
    [
        ["Mã lượt (trial_id)", "Kịch bản kiểm thử (case_id)", "Ngăn", "Điểm Reset / Tình huống", "Kết quả quan sát (Observed)", "Đánh giá"],
        ["T2-0001", "B01_dup_after_pulse", "Ngăn 1", "Gửi lặp command_id=5001 sau xung", "Chỉ cấp 1 xung 800ms; lần 2 báo DUP_NO_PULSE", "PASS"],
        ["T2-0002", "B06_reset_P0_before_intent", "Ngăn 1", "Reset trước khi ghi INTENT", "boot_id 1->2; nhận lại lệnh cấp đúng 1 xung, gửi ACK", "PASS"],
        ["T2-0003", "B07_reset_P1_after_intent", "Ngăn 1", "Reset sau INTENT, trước xung", "boot_id 2->3; UNKNOWN_AFTER_RESET -> RECONCILE_REQUIRED (0 xung lặp)", "PASS"],
        ["T2-0004", "B08_reset_P2_during_pulse", "Ngăn 1", "Reset giữa xung 800ms", "boot_id 3->4; tổng xung = 1; chặn xung thứ 2 sau khi khởi động lại", "PASS"],
        ["T2-0005", "B10_reset_P4_after_pulsed", "Ngăn 1", "Reset sau PULSED, trước ACK", "boot_id 4->5; không cấp xung thứ 2 (DUP_NO_PULSE), gửi bù ACK DONE", "PASS"],
        ["T2-0006", "B03_expired_command", "Ngăn 1", "Lệnh có expires_in_sec = 0", "0 xung; xuất trace REJECT_EXPIRED", "PASS"],
        ["T2-0007", "B04_unauthorized_command", "Ngăn 1", "Lệnh có authorized = 0", "0 xung; xuất trace REJECT_UNAUTHORIZED", "PASS"],
        ["T2-0008", "C01_deposit_door_closed_no_open", "Ngăn 1", "Gửi đồ: mở chốt nhưng không mở cửa 6s", "Báo LOI: CUA VAN DONG! -> Hủy phiên & Reset ngăn 1 về FREE", "PASS"],
        ["T2-0009", "C02_deposit_ir_while_door_closed", "Ngăn 1", "Gửi đồ: cửa đang đóng mà IR báo có đồ", "Báo LOI: CUA DANG DONG! -> Hủy phiên & Reset ngăn 1 về FREE", "PASS"],
        ["T2-0010", "C03_deposit_close_door_empty", "Ngăn 1", "Gửi đồ: mở cửa rồi đóng lại khi chưa bỏ đồ", "Báo LOI: CUA BI DONG! sau 0.6s -> Hủy phiên & Reset ngăn 1 về FREE", "PASS"],
        ["T2-0011", "C04_deposit_item_put_door_left_open", "Ngăn 1", "Gửi đồ: bỏ đồ vào nhưng để cửa mở", "Hiện CUA VAN DANG MO! Moi DONG CUA!; chỉ chốt khóa sau khi đóng cửa", "PASS"],
        ["T2-0012", "C05_pickup_qr_and_door_close", "Ngăn 2", "Lấy đồ: hiện QR -> thanh toán -> lấy đồ -> đóng cửa", "OLED hiện QR 25x25 -> chọn P1/P2 -> mở cửa lấy đồ -> đóng cửa -> FREE", "PASS"],
    ],
    [1100, 2100, 800, 2100, 2460, 800],
)

h2("5.2. Định dạng chuẩn của Nhật ký Command Trace trên Serial ([TRACE])")
para(
    "Mỗi sự kiện liên quan đến lệnh mở khóa, khởi động và bằng chứng cửa đều được Firmware xuất ra cổng Serial (115200 baud) "
    "theo định dạng CSV chuẩn để TV5 và TV7 trích xuất tự động:"
)
code(
    """# Định dạng: [TRACE],millis,boot_id,command_id,compartment,event,pulse_total,detail
[TRACE],812,1,0,0,BOOT,0,1.1.0-tv2
[TRACE],15420,1,5001,1,CMD_ACCEPTED,0,
[TRACE],15425,1,5001,1,PULSE_START,0,800
[TRACE],16226,1,5001,1,PULSE_END,1,
[TRACE],16290,1,5001,1,ACK_SENT,1,ACK_relay_khong_phai_bang_chung_cua
[TRACE],17810,1,5001,1,DOOR_OPENED_EVIDENCE,1,MC-38
[TRACE],21400,1,5001,1,DUP_NO_PULSE,1,chi_gui_lai_ACK"""
)

h2("5.3. Đối chiếu đóng góp của TV2 vào 12 Bảng trong Paper")
table(
    [
        ["Bảng trong Paper", "Nội dung liên quan đến TV2", "Bằng chứng do TV2 cung cấp"],
        [
            "Bảng II – Sáu bất biến an toàn (I1–I6)",
            "Bất biến I4: Một command_id chỉ tạo tối đa 1 xung mở khóa; tách biệt ACK relay khỏi sự kiện cửa MC-38.",
            "Hàm triggerUnlock(), bootGuardInit(), executePendingCommands() và trace tv2_command_trace.csv.",
        ],
        [
            "Bảng V – Kiểm thử theo tầng (800 lượt thiết bị)",
            "Nhóm lệnh mở hợp lệ, nhóm chống lệnh mở lặp (I4) và nhóm khôi phục sự kiện offline qua NVS.",
            "Cấu trúc bản ghi NVS 16-byte (ban_ghi_t), flushOfflineEvents() qua /api/v1/events/batch và log [TRACE].",
        ],
        [
            "Bảng VI – Độ trễ theo công đoạn",
            "Mốc thời gian từ khi ESP32 nhận phản hồi HTTP (/scan, /payment/check, /heartbeat) đến PULSE_START, PULSE_END và DOOR_OPENED_EVIDENCE.",
            "Trường millis() trong [TRACE] gắn với command_id và boot_id đồng bộ cùng Backend.",
        ],
        [
            "Bảng X – Phục hồi sau sự cố (6 nhóm x 100)",
            "Nhóm mất kết nối Wi-Fi, nhóm Reset ESP32 giữa thao tác mở khóa (P0–P4) và nhóm gửi lặp command_id.",
            "Hàng đợi NVS 200 sự kiện, tự động kết nối lại Wi-Fi trong sendHeartbeat() và kết quả kiểm chứng B01–B10.",
        ],
    ],
    [2200, 3500, 3660],
)

h1("6. Cơ sở lý thuyết, Tài liệu tham khảo và Giới hạn kỹ thuật")
table(
    [
        ["Tài liệu tham khảo trong Paper", "Nội dung áp dụng trong công việc TV2", "Quyết định thiết kế kỹ thuật trên ESP32"],
        [
            "Espressif Systems [16] – Non-Volatile Storage (NVS) Library & Preferences API",
            "Cơ chế lưu trữ khóa-giá trị bền vững trên bộ nhớ Flash của ESP32 qua các lần mất nguồn hoặc Watchdog/Brownout reset.",
            "Sử dụng namespace \"locker\" lưu vòng 8 lệnh cring[8], trạng thái 2 pha cphase (INTENT/PULSED), boot_id và hàng đợi 200 bản ghi sự kiện 16-byte.",
        ],
        [
            "Hohpe & Woolf [7] – Enterprise Integration Patterns (Idempotent Receiver)",
            "Thiết kế bộ nhận thông điệp lũy đẳng: nhận lặp cùng một mã lệnh nhiều lần nhưng chỉ thực thi tác vụ vật lý đúng một lần duy nhất.",
            "Kiểm tra isDuplicateCommandId(cmdId) trước khi kích GPIO 32/33; ghi INTENT trước xung và chỉ gửi ACK DONE sau khi xung hoàn tất.",
        ],
        [
            "Đặc tả Khóa điện từ LY-03 (12V DC) & Công tắc từ MC-38",
            "Bảo vệ cuộn hút cảm kháng không bị quá nhiệt và chống dội tiếp điểm cơ khí của công tắc lưỡi gà (Reed Switch).",
            "Giới hạn xung mở mặc định 800 ms (tối đa 2000 ms) rồi tự ngắt ngay; đọc MC-38 bằng INPUT_PULLUP kèm lấy mẫu chống dội 3 lần liên tiếp.",
        ],
    ],
    [2400, 3300, 3660],
)

para(
    "Giới hạn kỹ thuật được ghi nhận minh bạch: (1) Bộ nhớ Flash NVS và thao tác kéo chân GPIO Relay không phải là một giao dịch phần cứng nguyên tử; "
    "do đó nếu mất nguồn đúng vào khe thời gian giữa lúc ghi CMD_INTENT và lúc ghi CMD_PULSED (các điểm P1, P2, P3), firmware chủ động chuyển lệnh sang trạng thái "
    "UNKNOWN_AFTER_RESET (RECONCILE_REQUIRED) để ưu tiên tính an toàn (không bao giờ tự mở khóa lặp lần 2); "
    "(2) Bộ đệm vòng lưu 8 command_id gần nhất trong NVS kết hợp với thời hạn hiệu lực COMMAND_TTL_SEC = 300 giây từ Backend đảm bảo chặn mọi lệnh lặp trong cửa sổ vận hành."
)

h1("7. Danh mục Hồ sơ, Mã nguồn và Tệp dữ liệu bàn giao của TV2")
table(
    [
        ["Đường dẫn tệp trong dự án", "Mô tả nội dung bàn giao"],
        [
            "firmware/esp32_smart_locker/esp32_smart_locker.ino",
            "Mã nguồn Firmware ESP32 hoàn chỉnh (v1.1.0-tv2): chống mở lặp I4 2 pha, tách biệt cảm biến Ngăn 1 & Ngăn 2, kiểm soát nghiêm ngặt đóng/mở cửa khi Gửi/Lấy đồ, vẽ QR 25x25 trên OLED GME12864-49, Serial Mock và xuất [TRACE].",
        ],
        [
            "firmware/esp32_smart_locker/config.h",
            "Tệp cấu hình Wi-Fi, Backend URL, Token thiết bị, sơ đồ chân GPIO chuẩn và các hằng số thời gian an toàn cho khóa LY-03.",
        ],
        [
            "firmware/README.md",
            "Tài liệu hướng dẫn lắp đặt phần cứng, bảng đối chiếu sơ đồ chân GPIO, hướng dẫn biên dịch Arduino IDE và quy trình kiểm thử lệnh qua Serial Monitor.",
        ],
        [
            "backend/devices/views.py & backend/lockers/state.py & backend/lockers/views.py",
            "Đồng bộ hợp đồng lệnh mở (bổ sung expires_in_sec, authorized), máy trạng thái đóng/mở cửa (on_door_opened, on_door_closed) và luôn cấp mã QR thanh toán P1/P2 khi quét thẻ lấy đồ.",
        ],
        [
            "tools/tv2_command_guard_sim.py",
            "Script kiểm chứng tự động cơ chế chống mở lặp I4 qua 10 kịch bản tất định (B01–B10) và 300 kịch bản tiêm lỗi reset ngẫu nhiên.",
        ],
        [
            "tools/tv2_out/lan_moi_001/ (run_manifest.json, tv2_command_cases.csv, tv2_command_trace.csv, tv2_fuzz.csv)",
            "Bộ dữ liệu thô, manifest và dấu vết command trace kết quả chạy kiểm chứng của TV2.",
        ],
        [
            "tools/tv2_physical_trials_template.csv",
            "Bảng dữ liệu 12 ca kiểm thử thực nghiệm và mô phỏng trên thiết bị (T2-0001 đến T2-0012).",
        ],
        [
            "BAO_CAO_TV2.docx",
            "Tài liệu báo cáo tổng hợp toàn bộ kết quả công việc của Thành viên 2 (tệp Word này).",
        ],
    ],
    [3600, 5760],
)

# ============================== ĐÓNG GÓI DOCX ==============================
document = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
    + "".join(body)
    + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134"/></w:sectPr>'
    "</w:body></w:document>"
)

styles = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Calibri" w:cs="Calibri"/>'
    '<w:sz w:val="22"/><w:lang w:val="vi-VN"/></w:rPr></w:rPrDefault>'
    '<w:pPrDefault><w:pPr><w:spacing w:after="80" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
    '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/>'
    '<w:rPr><w:b/><w:color w:val="1F3864"/><w:sz w:val="34"/></w:rPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>'
    '<w:pPr><w:keepNext/><w:spacing w:before="280" w:after="100"/><w:outlineLvl w:val="0"/></w:pPr>'
    '<w:rPr><w:b/><w:color w:val="1F3864"/><w:sz w:val="28"/></w:rPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/>'
    '<w:pPr><w:keepNext/><w:spacing w:before="200" w:after="80"/><w:outlineLvl w:val="1"/></w:pPr>'
    '<w:rPr><w:b/><w:color w:val="2F5496"/><w:sz w:val="25"/></w:rPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:basedOn w:val="Normal"/>'
    '<w:pPr><w:keepNext/><w:outlineLvl w:val="2"/></w:pPr><w:rPr><w:b/><w:sz w:val="23"/></w:rPr></w:style>'
    "</w:styles>"
)

content_types = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
    "</Types>"
)
rels = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
    "</Relationships>"
)
doc_rels = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
    "</Relationships>"
)

with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("[Content_Types].xml", content_types)
    z.writestr("_rels/.rels", rels)
    z.writestr("word/document.xml", document)
    z.writestr("word/styles.xml", styles)
    z.writestr("word/_rels/document.xml.rels", doc_rels)
print("OK:", OUT)
