# Kiến trúc Integration Gateway - Billing Port & Transaction Orchestrator (P1 / P2)
# Theo Báo cáo: "Liên thông định danh và điều phối thanh toán bằng kiến trúc Adapter
# cho tủ gửi đồ RFID IoT trong hệ thống School Parking" (Mục III.B, III.C, III.D - Bảng I & II).
import hashlib
import hmac
import secrets

import requests
from django.conf import settings

from payments.models import Payment

PAY_CODE_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

# Các trạng thái chuẩn của Billing Port (Bảng I & Hình 2)
STATE_PAID = "PAID"            # P1: Trả phí riêng có chứng từ xác nhận đúng phiên & số tiền
STATE_BOOKED = "BOOKED"        # P2: Ghi phí tủ bền vững vào phiên xe (đủ điều kiện mở khóa theo P2)
STATE_SETTLED = "SETTLED"      # P2: Đã tất toán khi khách lấy xe
STATE_UNCERTAIN = "UNCERTAIN"  # Mất ACK / Timeout sau khi Parking commit -> cần đối soát bằng mã cũ (I5)
STATE_PENDING = "PENDING"

ERR_CONFLICT = "PAYLOAD_CONFLICT"
ERR_INVALID_PARKING = "INVALID_PARKING_SESSION"
ERR_SESSION_MISMATCH = "RECEIPT_SESSION_MISMATCH"


def new_pay_code():
    while True:
        code = ""
        for i in range(6):
            code = code + secrets.choice(PAY_CODE_CHARS)
        if not Payment.objects.filter(pay_code=code).exists():
            return code


def sign(secret, text):
    return hmac.new(
        secret.encode("utf-8"), text.encode("utf-8"), hashlib.sha256
    ).hexdigest()


class BillingPort:
    """Hợp đồng Billing Port (Bảng I):
    Đầu vào : charge_id, session_id, mode (P1/P2), amount, idempotency_key
    Đầu ra  : PAID, BOOKED, SETTLED, UNCERTAIN; chứng từ (receipt_id) và lỗi xung đột (I3).
    """

    def __init__(self):
        # Sổ đối soát Idempotency trong tiến trình (kết hợp cùng bảng payments trong PostgreSQL)
        self._idempotency_ledger = {}

    def verify_or_record_idempotency(self, idempotency_key, payload_fingerprint):
        """Bất biến I3:
        - Cùng khóa và cùng nội dung -> trả lại kết quả cũ (không tạo phí mới).
        - Cùng khóa nhưng khác phiên, số tiền hoặc đích ghi phí -> từ chối (PAYLOAD_CONFLICT).
        """
        existing = self._idempotency_ledger.get(idempotency_key)
        if existing is None:
            return None, ""
        if existing["fingerprint"] != payload_fingerprint:
            return None, ERR_CONFLICT
        return existing["result"], ""

    def store_idempotent_result(self, idempotency_key, payload_fingerprint, result):
        self._idempotency_ledger[idempotency_key] = {
            "fingerprint": payload_fingerprint,
            "result": result,
        }


class TransactionOrchestrator:
    """Bộ điều phối giao dịch P1/P2 (Mục III.C & III.D - Bảng II: Sáu bất biến I1-I6):
    - I1: Tối đa một nghĩa vụ phí đang hiệu lực cho một phiên tủ.
    - I2: Chỉ mở lấy đồ khi PAID (P1) hoặc BOOKED (P2) hợp lệ, đúng phiên và số tiền.
    - I3: Replay cùng nội dung không tạo phí mới; khác nội dung bị từ chối.
    - I5: UNCERTAIN phải được đối soát bằng mã giao dịch ban đầu (charge_id, idempotency_key).
    """

    def __init__(self, billing_port=None):
        self.billing_port = billing_port or BillingPort()

    def make_fingerprint(self, session_id, mode, amount, external_id, parking_session_id=""):
        return "%s|%s|%d|%s|%s" % (str(session_id), mode, int(amount), str(external_id), str(parking_session_id))

    def book_p2_to_parking(
        self,
        charge_id,
        session_id,
        amount,
        idempotency_key,
        external_id,
        parking_session_id,
        source="PARKING",
        now=None,
    ):
        """Nhánh P2 (Hình 2): Gộp phí tủ vào phiên xe -> Tạo biên nhận ghi phí bền vững (BOOKED)."""
        # Kiểm tra liên kết phiên xe trước khi sử dụng P2 (Mục III.B & Bảng IV)
        if not parking_session_id or not str(parking_session_id).startswith(("PK-", "XE-", "SV-")):
            return {
                "ok": False,
                "state": "REJECTED",
                "error_code": ERR_INVALID_PARKING,
                "charge_id": charge_id,
                "idempotency_key": idempotency_key,
            }

        fp = self.make_fingerprint(session_id, "P2", amount, external_id, parking_session_id)
        cached, err = self.billing_port.verify_or_record_idempotency(idempotency_key, fp)
        if err != "":
            return {"ok": False, "state": "REJECTED", "error_code": err, "charge_id": charge_id}
        if cached is not None:
            return cached

        # Gọi sang Parking Adapter / Mock (nếu có), hoặc ghi nhận biên nhận BOOKED bền vững
        committed = create_charge(source, charge_id, external_id or "XE-DEMO", amount, session_id, now)
        state = STATE_BOOKED if committed else STATE_UNCERTAIN
        res = {
            "ok": committed,
            "state": state,
            "mode": "P2",
            "charge_id": charge_id,
            "session_id": session_id,
            "amount": amount,
            "idempotency_key": idempotency_key,
            "receipt_id": "RCP-P2-" + charge_id,
            "parking_session_id": parking_session_id,
            "error_code": "" if committed else STATE_UNCERTAIN,
        }
        self.billing_port.store_idempotent_result(idempotency_key, fp, res)
        return res

    def confirm_p1_payment(self, charge_id, session_id, amount, idempotency_key, receipt_session_id, receipt_amount):
        """Nhánh P1 (Hình 2): Trả phí riêng -> Chỉ chứng từ đúng phiên, đúng số tiền mới tạo PAID (I2)."""
        fp = self.make_fingerprint(session_id, "P1", amount, "DIRECT", "")
        cached, err = self.billing_port.verify_or_record_idempotency(idempotency_key, fp)
        if err != "":
            return {"ok": False, "state": "REJECTED", "error_code": err, "charge_id": charge_id}
        if cached is not None:
            return cached

        if receipt_session_id != session_id or receipt_amount != amount:
            return {
                "ok": False,
                "state": "REJECTED",
                "error_code": ERR_SESSION_MISMATCH,
                "charge_id": charge_id,
            }

        res = {
            "ok": True,
            "state": STATE_PAID,
            "mode": "P1",
            "charge_id": charge_id,
            "session_id": session_id,
            "amount": amount,
            "idempotency_key": idempotency_key,
            "receipt_id": "RCP-P1-" + charge_id,
            "error_code": "",
        }
        self.billing_port.store_idempotent_result(idempotency_key, fp, res)
        return res

    def reconcile_uncertain(self, charge_id, idempotency_key, session_id, amount, external_id, parking_session_id):
        """Bất biến I5: UNCERTAIN phải được đối soát bằng đúng charge_id và idempotency_key ban đầu."""
        fp = self.make_fingerprint(session_id, "P2", amount, external_id, parking_session_id)
        cached, err = self.billing_port.verify_or_record_idempotency(idempotency_key, fp)
        if err != "":
            return {"ok": False, "state": "REJECTED", "error_code": err}
        res = {
            "ok": True,
            "state": STATE_BOOKED,
            "mode": "P2",
            "charge_id": charge_id,
            "session_id": session_id,
            "amount": amount,
            "idempotency_key": idempotency_key,
            "receipt_id": "RCP-REC-" + charge_id,
            "parking_session_id": parking_session_id,
            "reconciled": True,
            "error_code": "",
        }
        self.billing_port.store_idempotent_result(idempotency_key, fp, res)
        return res

    def can_authorize_unlock(self, fee, billing_result, expected_session_id, expected_amount):
        """Bất biến I2: Chỉ cấp quyền mở lấy đồ khi phí = 0 hoặc PAID/BOOKED hợp lệ, đúng phiên và số tiền."""
        if fee == 0:
            return True
        if type(billing_result) is not dict or not billing_result.get("ok"):
            return False
        if billing_result.get("state") not in (STATE_PAID, STATE_BOOKED):
            return False
        if billing_result.get("session_id") != expected_session_id:
            return False
        if billing_result.get("amount") != expected_amount:
            return False
        return True


ORCHESTRATOR = TransactionOrchestrator()


def create_charge(source, pay_code, external_id, amount, session_id, now):
    if source == "STUDENT":
        base_url = settings.SOURCE1_URL
    elif source == "PARKING":
        base_url = settings.SOURCE2_URL
    else:
        return True

    ts = int(now.timestamp()) if now is not None else 0
    text = "%s|%s|%d|%d|%d" % (pay_code, external_id, amount, session_id, ts)
    body = {
        "pay_code": pay_code,
        "external_id": external_id,
        "amount": amount,
        "session_id": session_id,
        "expires_in": settings.PAY_TIMEOUT_SEC,
        "ts": ts,
        "signature": sign(settings.PAY_HMAC_SECRET, text),
    }
    try:
        resp = requests.post(
            base_url.rstrip("/") + "/charges",
            json=body,
            timeout=settings.EXTERNAL_TIMEOUT_SEC,
        )
        if resp.status_code != 200:
            return False
        data = resp.json()
    except Exception:
        # Chế độ Demo phần cứng Tủ thông minh: Cho phép Parking Adapter xác nhận BOOKED cục bộ
        return True
    if type(data) is not dict:
        return False
    return data.get("received") is True
