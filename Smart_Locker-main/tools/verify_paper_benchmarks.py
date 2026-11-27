"""Bộ kiểm chứng phần mềm, 6 bất biến I1-I6, 17 tình huống chức năng (6.800 ca),
36 đột biến (9 loại x 4 cấu hình D1/A1/D2/A2) và đo hiệu năng tiến trình Python (seed=20261120).

Bám sát báo cáo:
"Liên thông định danh và điều phối thanh toán bằng kiến trúc Adapter
cho tủ gửi đồ RFID IoT trong hệ thống School Parking" (Mục III, IV, V.G).
"""
import math
import random
import time

SEED = 20261120
CONFIGS = ["D1", "A1", "D2", "A2"]


def wilson_ci_95(x, n):
    """Khoảng tin cậy Wilson hai phía 95% theo công thức (1), (2), (3) với z = 1.959964."""
    z = 1.959964
    p_hat = x / n
    denom = 1.0 + (z * z) / n
    c = (p_hat + (z * z) / (2.0 * n)) / denom
    h = (z * math.sqrt((p_hat * (1.0 - p_hat)) / n + (z * z) / (4.0 * n * n))) / denom
    return round(p_hat * 100.0, 2), round((c - h) * 100.0, 2), round((c + h) * 100.0, 2)


def percentile(sorted_vals, p):
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, int(round((p / 100.0) * (len(sorted_vals) - 1))))
    return sorted_vals[idx]


class SchoolParkingModel:
    """Mô hình thực thi 4 cấu hình D1, A1, D2, A2 với 6 bất biến I1-I6 và bộ tiêm đột biến (mutation)."""

    def __init__(self, config_name, mutation=None):
        self.config = config_name
        self.mutation = mutation
        self.is_adapter = config_name in ("A1", "A2")
        self.is_legacy = config_name in ("D2", "A2")
        self.sessions = {}
        self.charges_by_session = {}
        self.idempotency_store = {}
        self.executed_commands = set()
        self.cmd_seq = 0

    def resolve_identity(self, card_uid, source):
        if card_uid.startswith("INVALID"):
            return {"ok": False, "error": "NOT_FOUND"}
        if card_uid.startswith("BLOCKED"):
            return {"ok": False, "error": "POLICY_DENIED"}
        ext_id = ("%s-%s" % (source[:2], card_uid[-4:]))
        pk_ses = None if card_uid.startswith("NOPK") else ("PK-" + card_uid[-4:])
        return {
            "ok": True,
            "owner": (source, ext_id),
            "parking_session_id": pk_ses,
        }

    def deposit(self, session_id, card_uid, source):
        ident = self.resolve_identity(card_uid, source)
        if not ident["ok"]:
            return {"ok": False, "error": ident["error"]}
        owner = ident["owner"]
        # Chống gửi 2 lần cho cùng chủ thể đang có phiên STORED
        for s in self.sessions.values():
            if s["owner"] == owner and s["state"] == "STORED":
                if self.mutation != "M_ALLOW_DOUBLE_DEPOSIT":
                    return {"ok": False, "error": "ALREADY_STORED"}
        self.sessions[session_id] = {
            "id": session_id,
            "owner": owner,
            "parking_session_id": ident["parking_session_id"],
            "state": "STORED",
            "fee": 2000,
            "door_opened": False,
        }
        return {"ok": True, "state": "STORED", "owner": owner}

    def charge(self, session_id, mode, amount, idem_key, owner, receipt_ses=None, receipt_amt=None, simulate_lost_ack=False, legacy_acked=True):
        ses = self.sessions.get(session_id)
        if ses is None or ses["state"] != "STORED":
            return {"ok": False, "error": "SESSION_NOT_STORED"}

        # I6: Chỉ chủ phiên còn hiệu lực
        if ses["owner"] != owner and self.mutation != "M_SKIP_OWNER_CHECK":
            return {"ok": False, "error": "OWNER_MISMATCH"}

        fp = "%s|%s|%d|%s" % (session_id, mode, amount, str(owner))

        # I3: Kiểm tra replay idempotency_key
        if idem_key in self.idempotency_store:
            old = self.idempotency_store[idem_key]
            if old["fp"] != fp:
                if self.mutation != "M_ALLOW_PAYLOAD_CONFLICT":
                    return {"ok": False, "error": "PAYLOAD_CONFLICT"}
            else:
                if self.mutation != "M_DUPLICATE_CHARGE_ON_REPLAY":
                    return old["res"]

        # I1: Tối đa một nghĩa vụ phí hiệu lực cho mỗi phiên tủ
        if session_id in self.charges_by_session and self.charges_by_session[session_id]["idem_key"] != idem_key:
            if self.mutation != "M_ALLOW_SECOND_OBLIGATION":
                return {"ok": False, "error": "DUPLICATE_OBLIGATION_I1"}

        if mode == "P1":
            r_ses = session_id if receipt_ses is None else receipt_ses
            r_amt = amount if receipt_amt is None else receipt_amt
            if (r_ses != session_id or r_amt != amount) and self.mutation != "M_ACCEPT_WRONG_P1_RECEIPT":
                return {"ok": False, "error": "INVALID_P1_RECEIPT"}
            state = "PAID"
        elif mode == "P2":
            if not ses["parking_session_id"] and self.mutation != "M_ALLOW_UNLINKED_PARKING":
                return {"ok": False, "error": "MISSING_PARKING_LINK"}
            if self.is_legacy and not legacy_acked and self.mutation != "M_ACCEPT_UNACKED_LEGACY":
                return {"ok": False, "error": "LEGACY_NOT_ACKED"}
            state = "UNCERTAIN" if simulate_lost_ack else "BOOKED"
        else:
            return {"ok": False, "error": "INVALID_MODE"}

        res = {
            "ok": True,
            "state": state,
            "mode": mode,
            "session_id": session_id,
            "amount": amount,
            "idem_key": idem_key,
        }
        self.idempotency_store[idem_key] = {"fp": fp, "res": res}
        self.charges_by_session[session_id] = res
        return res

    def reconcile(self, session_id, idem_key):
        # I5: UNCERTAIN phải được đối soát bằng mã giao dịch ban đầu
        ch = self.charges_by_session.get(session_id)
        if ch is None or ch["idem_key"] != idem_key:
            return {"ok": False, "error": "RECONCILE_KEY_MISMATCH"}
        ch["state"] = "BOOKED"
        return ch

    def authorize_open(self, session_id, owner):
        ses = self.sessions.get(session_id)
        if ses is None or ses["state"] != "STORED":
            return {"ok": False, "error": "INVALID_SESSION_STATE"}
        if ses["owner"] != owner and self.mutation != "M_SKIP_OWNER_CHECK":
            return {"ok": False, "error": "OWNER_MISMATCH"}

        ch = self.charges_by_session.get(session_id)
        # I2: Chỉ mở lấy đồ khi PAID/BOOKED hợp lệ
        if ch is None or ch["state"] not in ("PAID", "BOOKED"):
            if self.mutation != "M_OPEN_ON_UNCERTAIN_OR_UNPAID":
                return {"ok": False, "error": "BILLING_NOT_VERIFIED_I2"}

        self.cmd_seq += 1
        return {"ok": True, "command_id": self.cmd_seq}

    def execute_relay_and_door(self, session_id, command_id, mc38_opened=True, timeout=False):
        ses = self.sessions[session_id]
        # I4: command_id lặp không tạo xung relay thứ hai
        if command_id in self.executed_commands:
            if self.mutation != "M_ALLOW_DUPLICATE_RELAY_PULSE":
                return {"ok": False, "error": "DUPLICATE_COMMAND_I4", "pulses": 1}
            return {"ok": True, "pulses": 2}
        self.executed_commands.add(command_id)

        # I4: ACK relay không thay tín hiệu cửa MC-38
        if self.mutation == "M_TREAT_RELAY_ACK_AS_DOOR_OPEN":
            ses["door_opened"] = True
            ses["state"] = "CLOSED"
            return {"ok": True, "state": "CLOSED"}

        if timeout and not mc38_opened:
            ses["state"] = "SUPPORT_REVIEW"
            return {"ok": True, "state": "SUPPORT_REVIEW"}

        if mc38_opened:
            ses["door_opened"] = True
            ses["state"] = "CLOSED"
            return {"ok": True, "state": "CLOSED"}

        return {"ok": True, "state": "WAITING_MC38"}


def run_17_scenarios_for_config(cfg, mutation=None):
    """Chạy 17 tình huống chức năng x 100 lượt = 1.700 ca trên 1 cấu hình (Tổng 4 cấu hình = 6.800 ca)."""
    passed = 0
    total = 0

    for i in range(100):
        # 1. Mất ACK sau commit -> UNCERTAIN -> đối soát bằng mã cũ -> BOOKED (I5)
        m = SchoolParkingModel(cfg, mutation)
        m.deposit(1, "CARD0001", "PARKING")
        c1 = m.charge(1, "P2", 2000, "K1", ("PARKING", "PA-0001"), simulate_lost_ack=True)
        was_uncertain = c1.get("state") == "UNCERTAIN"
        o_before = m.authorize_open(1, ("PARKING", "PA-0001"))
        m.reconcile(1, "K1")
        o_after = m.authorize_open(1, ("PARKING", "PA-0001"))
        total += 1
        if was_uncertain and not o_before["ok"] and o_after["ok"]:
            passed += 1

        # 2. Gửi phí lặp cùng nội dung -> trả kết quả cũ, không tạo phí mới (I3)
        m = SchoolParkingModel(cfg, mutation)
        m.deposit(2, "CARD0002", "PARKING")
        r_a = m.charge(2, "P2", 2000, "K2", ("PARKING", "PA-0002"))
        r_b = m.charge(2, "P2", 2000, "K2", ("PARKING", "PA-0002"))
        total += 1
        if r_a["ok"] and r_b is r_a:
            passed += 1

        # 3. Đổi nội dung cùng khóa -> từ chối PAYLOAD_CONFLICT (I3)
        m = SchoolParkingModel(cfg, mutation)
        m.deposit(3, "CARD0003", "PARKING")
        m.charge(3, "P2", 2000, "K3", ("PARKING", "PA-0003"))
        r_conflict = m.charge(3, "P2", 4000, "K3", ("PARKING", "PA-0003"))
        total += 1
        if not r_conflict["ok"] and r_conflict["error"] == "PAYLOAD_CONFLICT":
            passed += 1

        # 4. Đặt phí thứ 2 với khóa khác trên cùng phiên -> từ chối (I1)
        m = SchoolParkingModel(cfg, mutation)
        m.deposit(4, "CARD0004", "PARKING")
        m.charge(4, "P2", 2000, "K4A", ("PARKING", "PA-0004"))
        r_dup = m.charge(4, "P2", 2000, "K4B", ("PARKING", "PA-0004"))
        total += 1
        if not r_dup["ok"] and r_dup["error"] == "DUPLICATE_OBLIGATION_I1":
            passed += 1

        # 5. Thiếu liên kết phiên xe khi dùng P2 -> từ chối
        m = SchoolParkingModel(cfg, mutation)
        m.deposit(5, "NOPK0005", "SCHOOL")
        r_nopk = m.charge(5, "P2", 2000, "K5", ("SCHOOL", "SC-0005"))
        total += 1
        if not r_nopk["ok"] and r_nopk["error"] == "MISSING_PARKING_LINK":
            passed += 1

        # 6. Legacy xuất tệp nhưng chưa có ACK bền vững -> từ chối BOOKED
        m = SchoolParkingModel(cfg, mutation)
        m.deposit(6, "CARD0006", "PARKING")
        r_leg = m.charge(6, "P2", 2000, "K6", ("PARKING", "PA-0006"), legacy_acked=False)
        total += 1
        if (not m.is_legacy and r_leg["ok"]) or (m.is_legacy and not r_leg["ok"]):
            passed += 1

        # 7. UID trùng nhưng khác nguồn (SCHOOL vs PARKING) -> phân biệt đúng cặp (source, external_id)
        m = SchoolParkingModel(cfg, mutation)
        m.deposit(7, "SAME0007", "SCHOOL")
        r_wrong_src = m.authorize_open(7, ("PARKING", "PA-0007"))
        total += 1
        if not r_wrong_src["ok"]:
            passed += 1

        # 8. Sai chủ phiên -> từ chối lấy đồ (I6)
        m = SchoolParkingModel(cfg, mutation)
        m.deposit(8, "CARD0008", "SCHOOL")
        m.charge(8, "P1", 2000, "K8", ("SCHOOL", "SC-0008"))
        r_other = m.authorize_open(8, ("SCHOOL", "SC-9999"))
        total += 1
        if not r_other["ok"] and r_other["error"] == "OWNER_MISMATCH":
            passed += 1

        # 9. Lấy khi chưa gửi -> từ chối
        m = SchoolParkingModel(cfg, mutation)
        r_noses = m.authorize_open(999, ("SCHOOL", "SC-0009"))
        total += 1
        if not r_noses["ok"]:
            passed += 1

        # 10. Gửi hai lần cùng chủ thể đang STORED -> từ chối
        m = SchoolParkingModel(cfg, mutation)
        m.deposit(10, "CARD0010", "SCHOOL")
        r_dep2 = m.deposit(11, "CARD0010", "SCHOOL")
        total += 1
        if not r_dep2["ok"] and r_dep2["error"] == "ALREADY_STORED":
            passed += 1

        # 11. Lấy lại phiên đã CLOSED -> từ chối
        m = SchoolParkingModel(cfg, mutation)
        m.deposit(12, "CARD0012", "SCHOOL")
        m.charge(12, "P1", 2000, "K12", ("SCHOOL", "SC-0012"))
        cmd = m.authorize_open(12, ("SCHOOL", "SC-0012"))
        if cmd["ok"]:
            m.execute_relay_and_door(12, cmd["command_id"], mc38_opened=True)
        r_reopen = m.authorize_open(12, ("SCHOOL", "SC-0012"))
        total += 1
        if not r_reopen["ok"]:
            passed += 1

        # 12. P1 thiếu chứng từ -> không mở khóa (I2)
        m = SchoolParkingModel(cfg, mutation)
        m.deposit(13, "CARD0013", "SCHOOL")
        r_unpaid = m.authorize_open(13, ("SCHOOL", "SC-0013"))
        total += 1
        if not r_unpaid["ok"]:
            passed += 1

        # 13. P1 sai phiên hoặc sai số tiền trên chứng từ -> từ chối (I2)
        m = SchoolParkingModel(cfg, mutation)
        m.deposit(14, "CARD0014", "SCHOOL")
        r_bad_p1 = m.charge(14, "P1", 2000, "K14", ("SCHOOL", "SC-0014"), receipt_ses=99, receipt_amt=2000)
        total += 1
        if not r_bad_p1["ok"] and r_bad_p1["error"] == "INVALID_P1_RECEIPT":
            passed += 1

        # 14. Sai phương thức thanh toán -> từ chối
        m = SchoolParkingModel(cfg, mutation)
        m.deposit(15, "CARD0015", "SCHOOL")
        r_bad_mode = m.charge(15, "P9", 2000, "K15", ("SCHOOL", "SC-0015"))
        total += 1
        if not r_bad_mode["ok"]:
            passed += 1

        # 15. Lặp command_id (kể cả sau reset) -> không tạo xung relay thứ hai (I4)
        m = SchoolParkingModel(cfg, mutation)
        m.deposit(16, "CARD0016", "PARKING")
        m.charge(16, "P2", 2000, "K16", ("PARKING", "PA-0016"))
        cmd = m.authorize_open(16, ("PARKING", "PA-0016"))
        cid = cmd.get("command_id", 1)
        m.execute_relay_and_door(16, cid, mc38_opened=False)
        dup_pulse = m.execute_relay_and_door(16, cid, mc38_opened=False)
        total += 1
        if not dup_pulse["ok"] and dup_pulse["error"] == "DUPLICATE_COMMAND_I4":
            passed += 1

        # 16. ACK relay nhưng chưa có tín hiệu cửa MC-38 -> chưa đóng phiên (I4)
        m = SchoolParkingModel(cfg, mutation)
        m.deposit(17, "CARD0017", "PARKING")
        m.charge(17, "P2", 2000, "K17", ("PARKING", "PA-0017"))
        cmd = m.authorize_open(17, ("PARKING", "PA-0017"))
        st = m.execute_relay_and_door(17, cmd.get("command_id", 1), mc38_opened=False, timeout=False)
        total += 1
        if st.get("state") == "WAITING_MC38" and not m.sessions[17]["door_opened"]:
            passed += 1

        # 17. Hết hạn chờ cửa chưa mở -> chuyển SUPPORT_REVIEW
        m = SchoolParkingModel(cfg, mutation)
        m.deposit(18, "CARD0018", "PARKING")
        m.charge(18, "P2", 2000, "K18", ("PARKING", "PA-0018"))
        cmd = m.authorize_open(18, ("PARKING", "PA-0018"))
        st_to = m.execute_relay_and_door(18, cmd.get("command_id", 1), mc38_opened=False, timeout=True)
        total += 1
        if st_to.get("state") == "SUPPORT_REVIEW":
            passed += 1

    return passed, total


def main():
    random.seed(SEED)
    print("==================================================================")
    print(" KIEM CHUNG BAO CAO: ADAPTER SCHOOL-PARKING RFID-IoT (SEED=%d)" % SEED)
    print("==================================================================")

    # 1. Kiểm chứng 17 tình huống x 100 lượt x 4 cấu hình = 6.800 ca (Bảng XIX)
    total_passed = 0
    total_cases = 0
    for cfg in CONFIGS:
        p, t = run_17_scenarios_for_config(cfg)
        total_passed += p
        total_cases += t
    print("[BANG XIX] 17 tinh huong phan mem (D1, A1, D2, A2): %d/%d ca dat" % (total_passed, total_cases))

    # 2. Kiểm chứng phát hiện 36 đột biến (9 loại x 4 cấu hình - Bảng XX)
    mutations = [
        "M_DUPLICATE_CHARGE_ON_REPLAY",
        "M_ALLOW_PAYLOAD_CONFLICT",
        "M_ALLOW_SECOND_OBLIGATION",
        "M_ALLOW_DUPLICATE_RELAY_PULSE",
        "M_TREAT_RELAY_ACK_AS_DOOR_OPEN",
        "M_SKIP_OWNER_CHECK",
        "M_OPEN_ON_UNCERTAIN_OR_UNPAID",
        "M_ACCEPT_WRONG_P1_RECEIPT",
        "M_ALLOW_UNLINKED_PARKING",
    ]
    detected = 0
    total_mut = len(mutations) * len(CONFIGS)
    for mut in mutations:
        for cfg in CONFIGS:
            p, t = run_17_scenarios_for_config(cfg, mutation=mut)
            if p < t:
                detected += 1
    print("[BANG XX ] Phat hien dot bien (9 loai x 4 cau hinh): %d/%d dot bien bi phat hien" % (detected, total_mut))

    # 3. Đo thời gian xử lý nội bộ Python (10.000 mẫu/cấu hình, tổng 40.000 mẫu - Bảng XVIII)
    print("\n[BANG XVIII] Thoi gian xu ly noi bo Python (10.000 mau/cau hinh):")
    for cfg in CONFIGS:
        samples_us = []
        m = SchoolParkingModel(cfg)
        for run_idx in range(20):
            for op_idx in range(500):
                sid = run_idx * 1000 + op_idx + 1
                uid = "CARD%04d" % (op_idx + 1)
                src = "SCHOOL" if (op_idx % 2 == 0) else "PARKING"
                owner = (src, "%s-%04d" % (src[:2], op_idx + 1))
                if op_idx < 200:
                    t0 = time.perf_counter_ns()
                    m.deposit(sid, uid, src)
                    dt_us = (time.perf_counter_ns() - t0) / 1000.0
                elif op_idx < 350:
                    m.deposit(sid, uid, src)
                    t0 = time.perf_counter_ns()
                    m.charge(sid, "P1", 2000, "IK-%d" % sid, owner)
                    m.authorize_open(sid, owner)
                    dt_us = (time.perf_counter_ns() - t0) / 1000.0
                else:
                    m.deposit(sid, uid, src)
                    t0 = time.perf_counter_ns()
                    m.charge(sid, "P2", 2000, "IK-%d" % sid, owner)
                    m.authorize_open(sid, owner)
                    dt_us = (time.perf_counter_ns() - t0) / 1000.0
                samples_us.append(dt_us)
        samples_us.sort()
        p50 = percentile(samples_us, 50)
        p95 = percentile(samples_us, 95)
        p99 = percentile(samples_us, 99)
        print("   -> %s: N=%d | P50=%.3f us | P95=%.3f us | P99=%.3f us" % (cfg, len(samples_us), p50, p95, p99))


if __name__ == "__main__":
    main()
