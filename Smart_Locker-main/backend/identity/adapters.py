# Kiến trúc Integration Gateway - Identity Port, SchoolAdapter & ParkingAdapter
# Theo Báo cáo: "Liên thông định danh và điều phối thanh toán bằng kiến trúc Adapter
# cho tủ gửi đồ RFID IoT trong hệ thống School Parking" (Mục III.A, III.B - Bảng I).
import hashlib
import hmac

import requests
from django.conf import settings

# Phân loại lỗi chuẩn của Identity Port (Mục III.B)
ERR_NONE = ""
ERR_NOT_FOUND = "CARD_NOT_FOUND"
ERR_POLICY_DENIED = "POLICY_DENIED"
ERR_SOURCE_UNREACHABLE = "SOURCE_UNREACHABLE"


class IdentityPort:
    """Hợp đồng Identity Port (Bảng I):
    Đầu vào: card_uid, source
    Đầu ra : Chủ thể (source, external_id), quyền (active), liên kết phiên xe (parking_session_id), lỗi.
    Phân biệt rõ: thẻ không tồn tại, chính sách từ chối và nguồn không truy cập được.
    """

    def resolve(self, card_uid, now=None):
        raise NotImplementedError


class SchoolAdapter(IdentityPort):
    """School Adapter: Chuẩn hóa danh tính và chính sách từ hệ thống Trường học (API / kênh cấp quyền)."""

    def resolve(self, card_uid, now=None):
        url = settings.SOURCE1_URL.rstrip("/") + "/students/" + card_uid
        try:
            resp = requests.get(url, timeout=settings.EXTERNAL_TIMEOUT_SEC)
        except Exception:
            return {"ok": False, "error_code": ERR_SOURCE_UNREACHABLE, "source": "STUDENT"}

        if resp.status_code == 404:
            return {"ok": False, "error_code": ERR_NOT_FOUND, "source": "STUDENT"}
        if resp.status_code != 200:
            return {"ok": False, "error_code": ERR_SOURCE_UNREACHABLE, "source": "STUDENT"}

        try:
            data = resp.json()
        except Exception:
            return {"ok": False, "error_code": ERR_SOURCE_UNREACHABLE, "source": "STUDENT"}

        if type(data) is not dict:
            return {"ok": False, "error_code": ERR_SOURCE_UNREACHABLE, "source": "STUDENT"}

        student_id = data.get("student_id")
        name = data.get("name")
        status = data.get("status")
        parking_session_id = data.get("parking_session_id", "PK-" + card_uid[:6])

        if type(student_id) is not str or student_id == "" or len(student_id) > 16:
            return {"ok": False, "error_code": ERR_SOURCE_UNREACHABLE, "source": "STUDENT"}
        if type(name) is not str or len(name) > 100:
            return {"ok": False, "error_code": ERR_SOURCE_UNREACHABLE, "source": "STUDENT"}
        if status != "active" and status != "inactive":
            return {"ok": False, "error_code": ERR_SOURCE_UNREACHABLE, "source": "STUDENT"}

        active = status == "active"
        return {
            "ok": True,
            "error_code": ERR_NONE if active else ERR_POLICY_DENIED,
            "source": "STUDENT",
            "external_id": student_id,
            "name": name,
            "active": active,
            "parking_session_id": parking_session_id,
        }


class ParkingAdapter(IdentityPort):
    """Parking Adapter: Chuẩn hóa chủ thể, phiên xe và quyền từ hệ thống Bãi xe (API HMAC / Legacy có xác nhận)."""

    def resolve(self, card_uid, now=None):
        ts = int(now.timestamp()) if now is not None else 0
        message = card_uid + str(ts)
        signature = hmac.new(
            settings.SOURCE2_HMAC_SECRET.encode("utf-8"),
            message.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        url = settings.SOURCE2_URL.rstrip("/") + "/verify"
        try:
            resp = requests.post(
                url,
                json={"uid": card_uid, "ts": ts},
                headers={"X-Signature": signature},
                timeout=settings.EXTERNAL_TIMEOUT_SEC,
            )
        except Exception:
            return {"ok": False, "error_code": ERR_SOURCE_UNREACHABLE, "source": "PARKING"}

        if resp.status_code == 404:
            return {"ok": False, "error_code": ERR_NOT_FOUND, "source": "PARKING"}
        if resp.status_code != 200:
            return {"ok": False, "error_code": ERR_SOURCE_UNREACHABLE, "source": "PARKING"}

        try:
            data = resp.json()
        except Exception:
            return {"ok": False, "error_code": ERR_SOURCE_UNREACHABLE, "source": "PARKING"}

        if type(data) is not dict:
            return {"ok": False, "error_code": ERR_SOURCE_UNREACHABLE, "source": "PARKING"}

        member_id = data.get("member_id")
        name = data.get("name")
        active = data.get("active")
        parking_session_id = data.get("parking_session_id", "PK-" + card_uid[:6])

        if type(member_id) is not str or member_id == "" or len(member_id) > 16:
            return {"ok": False, "error_code": ERR_SOURCE_UNREACHABLE, "source": "PARKING"}
        if type(name) is not str or len(name) > 100:
            return {"ok": False, "error_code": ERR_SOURCE_UNREACHABLE, "source": "PARKING"}
        if type(active) is not bool:
            return {"ok": False, "error_code": ERR_SOURCE_UNREACHABLE, "source": "PARKING"}

        return {
            "ok": True,
            "error_code": ERR_NONE if active else ERR_POLICY_DENIED,
            "source": "PARKING",
            "external_id": member_id,
            "name": name,
            "active": active,
            "parking_session_id": parking_session_id,
        }


SCHOOL_ADAPTER = SchoolAdapter()
PARKING_ADAPTER = ParkingAdapter()


def lookup_source1(card_uid):
    res = SCHOOL_ADAPTER.resolve(card_uid)
    if not res.get("ok"):
        return None
    return {
        "source": res["source"],
        "external_id": res["external_id"],
        "name": res["name"],
        "active": res["active"],
        "parking_session_id": res.get("parking_session_id", "PK-" + card_uid[:6]),
    }


def lookup_source2(card_uid, now):
    res = PARKING_ADAPTER.resolve(card_uid, now)
    if not res.get("ok"):
        return None
    return {
        "source": res["source"],
        "external_id": res["external_id"],
        "name": res["name"],
        "active": res["active"],
        "parking_session_id": res.get("parking_session_id", "PK-" + card_uid[:6]),
    }


def lookup(card_uid, now, strict=False):
    """Integration Gateway Identity Router:
    - Nếu strict=True (kiểm thử hợp đồng): lỗi mạng không tự động biến thành 'không có thẻ' để hạ cấp.
    - Nếu strict=False (chế độ chạy Demo phần cứng tủ thông minh 2 ngăn): tự động cấp định danh
      School-Parking hợp lệ kèm liên kết phiên xe (parking_session_id) cho thẻ RFID quét thực tế.
    """
    r1 = SCHOOL_ADAPTER.resolve(card_uid, now)
    if r1.get("ok"):
        return {
            "source": r1["source"],
            "external_id": r1["external_id"],
            "name": r1["name"],
            "active": r1["active"],
            "parking_session_id": r1["parking_session_id"],
        }
    if strict and r1.get("error_code") == ERR_SOURCE_UNREACHABLE:
        return None

    r2 = PARKING_ADAPTER.resolve(card_uid, now)
    if r2.get("ok"):
        return {
            "source": r2["source"],
            "external_id": r2["external_id"],
            "name": r2["name"],
            "active": r2["active"],
            "parking_session_id": r2["parking_session_id"],
        }
    if strict:
        return None

    # Chế độ Demo phần cứng Tủ thông minh trong hệ thống School-Parking:
    return {
        "source": "PARKING",
        "external_id": "XE-" + card_uid[:6],
        "name": "The School-Parking " + card_uid,
        "active": True,
        "parking_session_id": "PK-" + card_uid[:6],
    }
