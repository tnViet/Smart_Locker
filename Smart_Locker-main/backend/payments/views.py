import hmac
import json
import re
from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone

from config.common import fail, find_logged, get_device, ok, read_body
from devices.models import RequestLog
from lockers import state
from lockers.models import Compartment, Session
from payments.charges import ORCHESTRATOR, sign
from payments.models import Payment

UINT32_MAX = 4294967295
DISPLAY_PAID = "Da thanh toan - Moi lay do"


def payment_check(request):
    if request.method != "POST":
        return fail("INVALID_PAYLOAD")
    device = get_device(request)
    if device is None:
        return fail("DEVICE_UNAUTHORIZED")
    body = read_body(request, 256)
    if body is None:
        return fail("INVALID_PAYLOAD")
    for name, max_len in [
        ("device_id", 16),
        ("request_id", 23),
        ("device_time", 25),
    ]:
        value = body.get(name)
        if type(value) is not str or len(value) > max_len:
            return fail("INVALID_PAYLOAD")
    session_id = body.get("session_id")
    if type(session_id) is not int or session_id < 0 or session_id > UINT32_MAX:
        return fail("INVALID_PAYLOAD")
    # Q12
    if body["device_id"] != device.device_id:
        return fail("DEVICE_UNAUTHORIZED")
    if re.fullmatch(re.escape(device.device_id) + r"-[0-9]{6}", body["request_id"]) is None:
        return fail("INVALID_PAYLOAD")
    try:
        device_time = datetime.fromisoformat(body["device_time"])
    except ValueError:
        return fail("INVALID_PAYLOAD")
    if device_time.tzinfo is None:
        return fail("INVALID_PAYLOAD")

    now = timezone.now()
    with transaction.atomic():
        state.run_time_checks(now)

    with transaction.atomic():
        # Q20
        comps_by_id = {}
        for comp in Compartment.objects.select_for_update().filter(device=device):
            comps_by_id[comp.id] = comp

        logged = find_logged(device, body["request_id"])
        if logged is not None:
            if logged["success"]:
                return ok(logged["data"])
            return fail(logged["error_code"])

        not_paid = {
            "paid": False,
            "compartment": 0,
            "unlock_ms": 0,
            "timeout_sec": 0,
            "display": "",
        }
        session = Session.objects.filter(
            id=session_id,
            compartment__device=device,
            state__in=["OCCUPIED", "RELEASING"],
        ).first()
        if session is None:
            response = fail("SESSION_NOT_FOUND")
        else:
            comp = comps_by_id[session.compartment_id]
            session.compartment = comp
            not_paid["compartment"] = comp.number
            opened = {
                "paid": True,
                "compartment": comp.number,
                "unlock_ms": settings.UNLOCK_MS,
                "timeout_sec": settings.DOOR_TIMEOUT_SEC,
                "display": DISPLAY_PAID,
            }
            rest_limit = now - timedelta(seconds=settings.LOCK_REST_SEC)

            if session.state == "RELEASING":
                if session.door_opened_at is None:
                    # Phan hoi truoc co the bi mat: tra lai lenh mo, khong ghi lai last_unlock_at
                    response = ok(opened)
                else:
                    # Q18: cua da mo
                    response = ok(
                        {
                            "paid": True,
                            "compartment": comp.number,
                            "unlock_ms": 0,
                            "timeout_sec": 0,
                            "display": "",
                        }
                    )
            elif session.payment_status != "PAID":
                response = ok(not_paid)
            elif comp.last_unlock_at is not None and comp.last_unlock_at > rest_limit:
                # Ngan chua nghi du 60 giay: chua mo, firmware hoi lai sau 2 giay
                response = ok(not_paid)
            else:
                if comp.status == "ERROR":
                    comp.status = "OCCUPIED"
                    comp.save()
                state.start_releasing(session, now)
                response = ok(opened)

        RequestLog.objects.create(
            device=device,
            request_id=body["request_id"],
            endpoint="payment/check",
            response=json.loads(response.content),
            created_at=now,
        )
    return response


def payments_callback(request):
    if request.method != "POST":
        return fail("INVALID_PAYLOAD")
    body = read_body(request, 512)
    if body is None:
        return fail("INVALID_PAYLOAD")

    # 1. Thieu truong, sai kieu
    pay_code = body.get("pay_code")
    amount = body.get("amount")
    ts = body.get("ts")
    signature = body.get("signature")
    if type(pay_code) is not str or len(pay_code) != 6:
        return fail("INVALID_PAYLOAD")
    if type(amount) is not int or amount < 0 or amount > UINT32_MAX:
        return fail("INVALID_PAYLOAD")
    if type(ts) is not int or ts < 0:
        return fail("INVALID_PAYLOAD")
    if type(signature) is not str or len(signature) != 64:
        return fail("INVALID_PAYLOAD")

    # 2. ts lech qua 300 giay hoac chu ky sai
    now = timezone.now()
    if abs(int(now.timestamp()) - ts) > 300:
        return fail("INVALID_SIGNATURE")
    expected = sign(settings.PAY_HMAC_SECRET, "%s|%d|%d" % (pay_code, amount, ts))
    if not hmac.compare_digest(expected, signature):
        return fail("INVALID_SIGNATURE")

    with transaction.atomic():
        payment = Payment.objects.select_for_update().filter(pay_code=pay_code).first()

        # 3. Khong co, da EXPIRED, hoac PENDING ma da qua han (Q19)
        if payment is None or payment.state == "EXPIRED":
            return fail("PAYMENT_NOT_FOUND")
        if payment.state == "PENDING" and payment.expires_at <= now:
            return fail("PAYMENT_NOT_FOUND")

        # 4. So tien khac
        if amount != payment.amount:
            return fail("INVALID_PAYLOAD")

        # 5. Da ghi nhan roi
        if payment.state == "PAID":
            return ok({"session_id": payment.session_id, "duplicate": True})

        # 6. Ghi nhan, khong doi state cua phien
        payment.state = "PAID"
        payment.paid_at = now
        payment.save()
        session = Session.objects.select_for_update().get(id=payment.session_id)
        session.payment_status = "PAID"
        session.save()
    return ok({"session_id": payment.session_id, "duplicate": False})


def bank_transfer_page(request, pay_code):
    """Trang cổng thanh toán tích hợp http://<IP>:9000/P/<MÃ_CODE> sau khi quét mã QR trên màn OLED GME12864-49:
    Cho phép người dùng chọn 1 trong 2 phương thức thanh toán theo Báo cáo:
    - P2 (Tích hợp với Vé gửi xe - BOOKED): Gộp phí tủ vào phiên gửi xe để tính tiền lúc lấy xe.
    - P1 (Thanh toán trực tiếp - PAID): Chuyển khoản VietQR trực tiếp hoặc nộp tiền mặt tại quầy.
    """
    code = (pay_code or "").strip().upper()
    now = timezone.now()
    chosen_mode = request.POST.get("mode", request.GET.get("mode", "")).upper()
    receipt_badge = ""

    with transaction.atomic():
        payment = (
            Payment.objects.select_for_update()
            .select_related("session", "session__user", "session__compartment")
            .filter(pay_code=code)
            .first()
        )
        if payment is None and code.startswith("SES"):
            try:
                sid = int(code[3:])
                payment = (
                    Payment.objects.select_for_update()
                    .select_related("session", "session__user", "session__compartment")
                    .filter(session_id=sid)
                    .order_by("-created_at")
                    .first()
                )
            except ValueError:
                payment = None

        if payment is None:
            return HttpResponse(
                "<html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
                "<title>Khong tim thay giao dich</title></head>"
                "<body style='font-family:sans-serif;text-align:center;padding:40px;background:#f8fafc;'>"
                "<h2 style='color:#dc2626;'>Mã thanh toán không tồn tại hoặc đã hết hạn</h2>"
                "<p>Vui lòng quét lại thẻ RFID trên tủ thông minh để tạo mã mới.</p></body></html>",
                status=404,
            )

        session = payment.session
        comp_num = session.compartment.number
        user_name = session.user.name
        card_uid = session.user.card_uid
        external_id = session.user.external_id or ("XE-" + card_uid[:6])
        parking_ses_id = "PK-" + card_uid[:6]
        duration_min = session.duration_min or 1
        amount = payment.amount

        if request.method == "POST":
            idem_key = "%s-SES-%d-%s" % (chosen_mode or "P1", session.id, payment.pay_code)
            if chosen_mode == "P2":
                res = ORCHESTRATOR.book_p2_to_parking(
                    charge_id=payment.pay_code,
                    session_id=session.id,
                    amount=amount,
                    idempotency_key=idem_key,
                    external_id=external_id,
                    parking_session_id=parking_ses_id,
                    source=session.user.source,
                    now=now,
                )
                receipt_badge = "P2 · BOOKED (Đã gộp vào vé gửi xe %s · Mã CT: %s)" % (
                    parking_ses_id,
                    res.get("receipt_id", "RCP-P2-" + payment.pay_code),
                )
            else:
                res = ORCHESTRATOR.confirm_p1_payment(
                    charge_id=payment.pay_code,
                    session_id=session.id,
                    amount=amount,
                    idempotency_key=idem_key,
                    receipt_session_id=session.id,
                    receipt_amount=amount,
                )
                receipt_badge = "P1 · PAID (Thanh toán trực tiếp · Mã CT: %s)" % (
                    res.get("receipt_id", "RCP-P1-" + payment.pay_code)
                )

            payment.state = "PAID"
            payment.paid_at = now
            payment.save()
            session.payment_status = "PAID"
            session.save()

        is_paid = (payment.state == "PAID") or (session.payment_status == "PAID")

    amount_fmt = "{:,}".format(amount).replace(",", ".")
    vietqr_img = (
        "https://img.vietqr.io/image/MB-0987654321-compact2.png?amount=%d&addInfo=LOCKER01%%20%s&accountName=SMART%%20LOCKER"
        % (amount, payment.pay_code)
    )

    if is_paid:
        if not receipt_badge:
            receipt_badge = "Đã xác nhận thanh toán hoàn tất (#%s)" % payment.pay_code
        action_html = (
            "<div style='background:#dcfce7;border:2px solid #16a34a;color:#15803d;padding:18px;border-radius:16px;"
            "font-weight:700;font-size:16px;margin-top:18px;line-height:1.5;'>"
            "✅ XÁC NHẬN THANH TOÁN THÀNH CÔNG!<br>"
            "<div style='font-size:13px;color:#166534;background:#bbf7d0;padding:6px 10px;border-radius:8px;margin:8px 0;'>%s</div>"
            "<span style='font-size:14px;font-weight:500;'>Chốt khóa Ngăn số %d đang tự động mở trên tủ. Mời bạn lấy đồ!</span>"
            "</div>" % (receipt_badge, comp_num)
        )
    else:
        host = request.get_host()
        if host.startswith("127.0.0.1") or host.startswith("localhost"):
            host = "192.168.1.235:9000"
        direct_url = "http://%s/P/%s" % (host, payment.pay_code)
        action_html = """
        <div style="margin-top:16px;text-align:left;">
          <!-- BƯỚC 1: MÀN HÌNH CHỌN PHƯƠNG THỨC SAU KHI QUÉT QR (DÀNH CHO NGƯỜI DÙNG KHÔNG PHẢI ADMIN) -->
          <div id="step-choose">
            <div style="font-size:13px;font-weight:700;color:#334155;margin-bottom:10px;text-transform:uppercase;letter-spacing:0.4px;text-align:center;">
              Vui lòng chọn phương thức thanh toán:
            </div>

            <div style="display:flex;flex-direction:column;gap:12px;">
              <!-- Lựa chọn 1: Thanh toán tích hợp với vé gửi xe -->
              <div onclick="chooseMethod('P2')" style="padding:16px;border-radius:14px;border:2px solid #2563eb;background:#eff6ff;cursor:pointer;transition:all 0.2s;">
                <div style="font-weight:800;color:#1d4ed8;font-size:16px;margin-bottom:4px;">
                  🚲 1. Thanh toán tích hợp (Tích hợp với vé gửi xe)
                </div>
                <div style="font-size:13px;color:#334155;line-height:1.4;">
                  Tích hợp phí tủ (<strong>%(amount_fmt)s ₫</strong>) vào vé gửi xe <strong>%(parking_ses_id)s</strong> và hiển thị cổng thanh toán <strong>%(direct_url)s</strong>.
                </div>
              </div>

              <!-- Lựa chọn 2: Thanh toán trực tiếp -->
              <div onclick="chooseMethod('P1')" style="padding:16px;border-radius:14px;border:2px solid #059669;background:#ecfdf5;cursor:pointer;transition:all 0.2s;">
                <div style="font-weight:800;color:#047857;font-size:16px;margin-bottom:4px;">
                  💳 2. Thanh toán trực tiếp
                </div>
                <div style="font-size:13px;color:#334155;line-height:1.4;">
                  Hiển thị cổng thanh toán trực tiếp <strong>%(direct_url)s</strong> để thanh toán ngay.
                </div>
              </div>
            </div>
          </div>

          <!-- BƯỚC 2A: HIỂN THỊ http://172.20.10.3:9000/P/<MÃ_CODE> ĐỂ THANH TOÁN TÍCH HỢP VÉ GỬI XE (P2) -->
          <div id="panel-p2" style="display:none;background:#eff6ff;border:2px solid #2563eb;border-radius:14px;padding:16px;margin-top:8px;">
            <div style="font-weight:800;color:#1e40af;font-size:16px;margin-bottom:8px;text-align:center;">
              🚲 Thanh toán tích hợp với Vé gửi xe
            </div>
            <div style="background:#dbeafe;border:1.5px solid #2563eb;color:#1e3a8a;padding:10px 12px;border-radius:10px;font-size:13px;font-weight:800;margin-bottom:10px;text-align:center;word-break:break-all;">
              🔗 <a href="%(direct_url)s" style="color:#1d4ed8;text-decoration:underline;">%(direct_url)s</a>
            </div>
            <div style="background:#ffffff;border:1px solid #bfdbfe;border-radius:10px;padding:10px;margin-bottom:12px;font-size:13px;line-height:1.6;">
              <div>Mã vé xe liên kết: <strong>%(parking_ses_id)s</strong> (Thẻ %(card_uid)s)</div>
              <div>Phí tích hợp vào vé gửi xe: <strong style="color:#dc2626;">%(amount_fmt)s ₫</strong></div>
              <div>Mã thanh toán: <strong>#%(pay_code)s</strong></div>
            </div>
            <form method="POST" style="margin:0;">
              <input type="hidden" name="mode" value="P2">
              <button type="submit" style="width:100%%;background:linear-gradient(135deg,#2563eb,#1d4ed8);color:#fff;border:none;padding:14px;border-radius:12px;font-size:15px;font-weight:700;cursor:pointer;box-shadow:0 4px 12px rgba(37,99,235,0.25);">
                ✅ XÁC NHẬN THANH TOÁN TÍCH HỢP VÉ XE & MỞ TỦ
              </button>
            </form>
            <button type="button" onclick="backToChoose()" style="width:100%%;margin-top:8px;background:transparent;border:1px solid #94a3b8;color:#475569;padding:10px;border-radius:10px;font-weight:600;cursor:pointer;">
              ← Chọn lại phương thức khác
            </button>
          </div>

          <!-- BƯỚC 2B: HIỂN THỊ http://172.20.10.3:9000/P/<MÃ_CODE> ĐỂ THANH TOÁN TRỰC TIẾP (P1) -->
          <div id="panel-p1" style="display:none;background:#f8fafc;border:2px solid #059669;border-radius:14px;padding:16px;text-align:center;margin-top:8px;">
            <div style="font-weight:800;color:#047857;font-size:16px;margin-bottom:6px;">
              💳 Thanh Toán Trực Tiếp
            </div>
            <div style="background:#ecfdf5;border:1.5px solid #059669;color:#065f46;padding:10px 12px;border-radius:10px;font-size:13px;font-weight:800;margin-bottom:10px;word-break:break-all;">
              🔗 <a href="%(direct_url)s" style="color:#047857;text-decoration:underline;">%(direct_url)s</a>
            </div>
            <img src="%(vietqr_img)s" alt="VietQR" style="width:200px;max-width:100%%;border-radius:10px;border:1px solid #e2e8f0;" onerror="this.style.display='none'">
            <div style="font-size:13px;color:#475569;margin:8px 0 12px;">
              Số tiền: <strong style="color:#059669;">%(amount_fmt)s ₫</strong> · Nội dung: <strong style="color:#0284c7;">LOCKER01 %(pay_code)s</strong>
            </div>
            <form method="POST" style="margin:0;">
              <input type="hidden" name="mode" value="P1">
              <button type="submit" style="width:100%%;background:linear-gradient(135deg,#059669,#10b981);color:#fff;border:none;padding:14px;border-radius:12px;font-size:15px;font-weight:700;cursor:pointer;box-shadow:0 4px 12px rgba(16,185,129,0.25);">
                🏦 XÁC NHẬN THANH TOÁN TRỰC TIẾP (%(amount_fmt)s ₫)
              </button>
            </form>
            <button type="button" onclick="backToChoose()" style="width:100%%;margin-top:8px;background:transparent;border:1px solid #94a3b8;color:#475569;padding:10px;border-radius:10px;font-weight:600;cursor:pointer;">
              ← Chọn lại phương thức khác
            </button>
          </div>
        </div>
        <script>
        function chooseMethod(mode) {
          document.getElementById('step-choose').style.display = 'none';
          if (mode === 'P2') {
            document.getElementById('panel-p2').style.display = 'block';
            document.getElementById('panel-p1').style.display = 'none';
          } else {
            document.getElementById('panel-p1').style.display = 'block';
            document.getElementById('panel-p2').style.display = 'none';
          }
        }
        function backToChoose() {
          document.getElementById('panel-p1').style.display = 'none';
          document.getElementById('panel-p2').style.display = 'none';
          document.getElementById('step-choose').style.display = 'block';
        }
        // Nếu URL có sẵn ?mode=P1 hoặc ?mode=P2 thì mở thẳng bước tương ứng
        (function() {
          var params = new URLSearchParams(window.location.search);
          var m = (params.get('mode') || '').toUpperCase();
          if (m === 'P1' || m === 'P2') chooseMethod(m);
        })();
        </script>
        """ % {
            "amount_fmt": amount_fmt,
            "parking_ses_id": parking_ses_id,
            "card_uid": card_uid,
            "vietqr_img": vietqr_img,
            "pay_code": payment.pay_code,
            "direct_url": direct_url,
        }

    html = """<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cổng Thanh Toán P1/P2 · Smart Locker</title>
</head>
<body style="margin:0;padding:14px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;background:#0f172a;color:#0f172a;display:flex;justify-content:center;">
  <div style="max-width:420px;width:100%%;background:#ffffff;border-radius:22px;padding:20px;box-shadow:0 20px 50px rgba(0,0,0,0.35);text-align:center;">
    <div style="display:inline-block;background:#e0f2fe;color:#0369a1;font-weight:700;font-size:11px;padding:5px 12px;border-radius:99px;letter-spacing:0.5px;">
      SCHOOL–PARKING SMART LOCKER · /P/%(pay_code)s
    </div>
    <h2 style="margin:8px 0 2px;font-size:21px;color:#0f172a;">Điều phối Thanh toán Ngăn số %(comp_num)d</h2>
    <div style="font-size:26px;font-weight:800;color:#0284c7;margin:4px 0 12px;">%(amount_fmt)s ₫</div>

    <div style="background:#f1f5f9;border-radius:12px;padding:10px 14px;text-align:left;font-size:13px;line-height:1.7;">
      <div><span style="color:#64748b;">Chủ phiên (RFID):</span> <strong style="float:right;">%(user_name)s (%(card_uid)s)</strong></div>
      <div><span style="color:#64748b;">Liên kết phiên xe:</span> <strong style="float:right;color:#2563eb;">%(parking_ses_id)s</strong></div>
      <div><span style="color:#64748b;">Thời gian lưu tủ:</span> <strong style="float:right;">%(duration_min)d phút</strong></div>
      <div><span style="color:#64748b;">Mã chứng từ:</span> <strong style="float:right;">#%(pay_code)s</strong></div>
    </div>

    %(action_html)s
  </div>
</body>
</html>""" % {
        "comp_num": comp_num,
        "pay_code": payment.pay_code,
        "amount_fmt": amount_fmt,
        "user_name": user_name,
        "card_uid": card_uid,
        "parking_ses_id": parking_ses_id,
        "duration_min": duration_min,
        "action_html": action_html,
    }
    return HttpResponse(html)

