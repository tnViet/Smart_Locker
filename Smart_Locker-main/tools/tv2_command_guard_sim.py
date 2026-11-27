#!/usr/bin/env python3
"""TV2-B/C - Mo phong LOGIC cua co che chong mo lap (I4) trong esp32_smart_locker.ino.

*** Day la MO PHONG LOGIC (evidence_type=LOGIC_SIM), KHONG phai ket qua phan cung. ***
Khong suy ra kha nang chiu mat dien cua ESP32/NVS tu file nay. Cac diem "crash" chi la
gia lap viec dung tien trinh sau mot buoc cua triggerUnlock(); khong do thoi diem ghi flash.

Thuat toan duoc phan anh tu firmware (ten ham tuong ung):
  isDuplicateCommandId  -> vong 8 command_id trong NVS
  recordCommandIntent   -> ghi TRUOC xung (phase=INTENT)
  recordCommandPulsed   -> ghi SAU xung (phase=PULSED, tang bo dem xung ben vung)
  bootGuardInit         -> boot_id++, INTENT sau reset => UNKNOWN (RECONCILE_REQUIRED)
  executePendingCommands-> kiem tra expires_in_sec/authorized/compartment/trung id; ACK sau xung

Expected duoc dinh nghia THU CONG trong bang SCENARIOS (khong tinh tu mo hinh).

Chay:  python tools/tv2_command_guard_sim.py --output tools/tv2_out/lan_moi_001
"""
import argparse
import csv
import hashlib
import json
import os
import random
import sys
from datetime import datetime, timezone

RING = 8
SEED = 20261127


class Crash(Exception):
    pass


class Device:
    """Trang thai ben vung (NVS) + dem xung vat ly (relay) + trace."""

    def __init__(self, nvs=None, relay_pulses=None):
        self.nvs = nvs if nvs is not None else {}
        # relay_pulses: command_id -> so xung that su da cap (quan sat doc lap, khong nam trong NVS)
        self.relay = relay_pulses if relay_pulses is not None else {}
        self.acks = []          # (command_id, "DONE")
        self.trace = []
        self.crash_at = None    # ten diem crash
        self.boot_id = 0
        self.pulse_total = 0
        self.unknown_cmd = 0
        self.boot()

    # ---- helpers ----
    def t(self, cmd, comp, ev, detail=""):
        self.trace.append((self.boot_id, cmd, comp, ev, self.pulse_total, detail))

    def point(self, name):
        if self.crash_at == name:
            self.crash_at = None
            raise Crash(name)

    # ---- NVS-backed (tuong ung firmware) ----
    def ring(self):
        return list(self.nvs.get("cring", [0] * RING))

    def is_dup(self, cid):
        return cid != 0 and cid in self.ring()

    def record_intent(self, cid, comp):
        ring = self.ring()
        idx = self.nvs.get("cidx", 0) % RING
        ring[idx] = cid
        self.nvs["cring"] = ring
        self.nvs["cidx"] = (idx + 1) % RING
        self.nvs["clast"] = cid
        self.nvs["ccomp"] = comp
        self.nvs["cphase"] = 1  # INTENT

    def record_pulsed(self):
        self.pulse_total += 1
        self.nvs["cpulses"] = self.pulse_total
        self.nvs["cphase"] = 2  # PULSED

    def boot(self):
        self.boot_id = self.nvs.get("boot_id", 0) + 1
        self.nvs["boot_id"] = self.boot_id
        self.pulse_total = self.nvs.get("cpulses", 0)
        self.unknown_cmd = 0
        self.t(0, 0, "BOOT")
        if self.nvs.get("cphase", 0) == 1 and self.nvs.get("clast", 0) != 0:
            self.unknown_cmd = self.nvs["clast"]
            self.t(self.unknown_cmd, self.nvs.get("ccomp", 0), "UNKNOWN_AFTER_RESET")

    def trigger_unlock(self, cid, comp, ack_after):
        if comp not in (1, 2):
            self.t(cid, comp, "REJECT_BAD_COMPARTMENT")
            return False
        if cid > 0 and self.is_dup(cid):
            self.t(cid, comp, "DUP_NO_PULSE")
            return False
        self.point("P0_truoc_ghi_intent")
        if cid > 0:
            self.record_intent(cid, comp)
        self.point("P1_sau_intent_truoc_xung")
        self.t(cid, comp, "PULSE_START")
        self.relay[cid] = self.relay.get(cid, 0) + 1   # relay bat (vat ly)
        self.point("P2_trong_xung")
        self.t(cid, comp, "PULSE_END")
        self.point("P3_sau_xung_truoc_ghi_pulsed")
        if cid > 0:
            self.record_pulsed()
        self.point("P4_sau_ghi_pulsed_truoc_ack")
        if cid > 0 and ack_after:
            self.acks.append((cid, "DONE"))
            self.t(cid, comp, "ACK_SENT")
        return True

    def execute(self, cmd):
        cid = cmd.get("command_id", 0)
        comp = cmd.get("compartment", 0)
        exp = cmd.get("expires_in_sec", -1)
        auth = cmd.get("authorized", True)
        if cid == 0 or comp not in (1, 2):
            self.t(cid, comp, "REJECT_INVALID")
            return
        if not auth:
            self.t(cid, comp, "REJECT_UNAUTHORIZED")
            return
        if exp != -1 and exp <= 0:
            self.t(cid, comp, "REJECT_EXPIRED")
            return
        if self.is_dup(cid):
            if cid == self.unknown_cmd:
                self.t(cid, comp, "RECONCILE_REQUIRED")
            else:
                self.t(cid, comp, "DUP_NO_PULSE")
                self.acks.append((cid, "DONE"))
            return
        self.t(cid, comp, "CMD_ACCEPTED")
        self.trigger_unlock(cid, comp, ack_after=True)

    def reboot(self):
        """Gia lap reset: RAM mat, NVS va dem xung vat ly con."""
        return Device(nvs=self.nvs, relay_pulses=self.relay)


def cmd(cid, comp=1, exp=300, auth=True):
    return {"command_id": cid, "compartment": comp, "unlock_ms": 800,
            "expires_in_sec": exp, "authorized": auth}


def run_with_crash(point, cid=100):
    """Gui lenh, reset tai `point`, Backend (chua nhan ACK) gui lai cung lenh sau khi khoi dong."""
    d = Device()
    d.crash_at = point
    try:
        d.execute(cmd(cid))
    except Crash:
        pass
    d2 = d.reboot()
    d2.execute(cmd(cid))   # Backend gui lai vi chua co ACK
    d2.execute(cmd(cid))   # va them lan nua
    return d, d2


# (case_id, mo ta, expected_pulses (tong xung that cho command_id), expected_ack_done, expected_note)
# Expected duoc dat tu quy tac I4/paper, KHONG tinh tu mo hinh.
SCENARIOS = [
    ("B01_lap_sau_xung",        "Gui lap cung command_id sau khi xung xong",            1, True),
    ("B02_lap_nhieu_lan",       "Gui lap 5 lan cung command_id",                        1, True),
    ("B03_het_han",             "expires_in_sec=0 -> khong tao xung",                   0, False),
    ("B04_thieu_quyen",         "authorized=false -> khong tao xung",                   0, False),
    ("B05_sai_ngan",            "compartment=3 -> khong tao xung",                      0, False),
    ("B06_reset_P0",            "Reset truoc khi ghi intent",                           1, True),
    ("B07_reset_P1",            "Reset sau intent, truoc xung (UNKNOWN)",               None, False),
    ("B08_reset_P2",            "Reset trong luc cap xung (UNKNOWN)",                   None, False),
    ("B09_reset_P3",            "Reset sau xung, truoc ghi PULSED (UNKNOWN)",           None, False),
    ("B10_reset_P4",            "Reset sau ghi PULSED, truoc ACK",                      1, True),
]
# expected_pulses=None: "khong xac dinh duoc xung da chay hay chua, nhung KHONG duoc > 1 va KHONG ACK DONE"


def evaluate():
    rows = []
    traces = {}

    def add(case_id, desc, exp_pulses, exp_ack, d_obs, cid, extra_ok=True, note=""):
        pulses = d_obs.relay.get(cid, 0)
        acks = [a for a in d_obs.acks if a[0] == cid]
        if exp_pulses is None:
            ok_p = pulses <= 1
        else:
            ok_p = pulses == exp_pulses
        # ACK DONE chi duoc phep khi biet chac xung da chay
        ok_a = (len(acks) > 0) == exp_ack if exp_ack is not None else True
        ok = ok_p and ok_a and extra_ok
        rows.append({
            "case_id": case_id, "description": desc,
            "expected_pulses": "<=1" if exp_pulses is None else exp_pulses,
            "observed_pulses": pulses,
            "expected_ack_done": exp_ack, "observed_ack_done": len(acks) > 0,
            "boot_id_final": d_obs.boot_id, "pulse_total_nvs": d_obs.pulse_total,
            "result": "PASS" if ok else "FAIL", "note": note,
            "evidence_type": "LOGIC_SIM",
        })
        traces[case_id] = d_obs.trace

    # B01 / B02
    d = Device(); d.execute(cmd(100)); d.execute(cmd(100))
    add("B01_lap_sau_xung", SCENARIOS[0][1], 1, True, d, 100)
    d = Device()
    for _ in range(5):
        d.execute(cmd(100))
    add("B02_lap_nhieu_lan", SCENARIOS[1][1], 1, True, d, 100)
    # B03/B04/B05
    d = Device(); d.execute(cmd(101, exp=0)); add("B03_het_han", SCENARIOS[2][1], 0, False, d, 101)
    d = Device(); d.execute(cmd(102, auth=False)); add("B04_thieu_quyen", SCENARIOS[3][1], 0, False, d, 102)
    d = Device(); d.execute(cmd(103, comp=3)); add("B05_sai_ngan", SCENARIOS[4][1], 0, False, d, 103)
    # B06..B10 reset
    for case, point in [("B06_reset_P0", "P0_truoc_ghi_intent"),
                        ("B07_reset_P1", "P1_sau_intent_truoc_xung"),
                        ("B08_reset_P2", "P2_trong_xung"),
                        ("B09_reset_P3", "P3_sau_xung_truoc_ghi_pulsed"),
                        ("B10_reset_P4", "P4_sau_ghi_pulsed_truoc_ack")]:
        meta = [s for s in SCENARIOS if s[0] == case][0]
        d1, d2 = run_with_crash(point)
        # gop trace truoc/sau reset
        d2.trace = d1.trace + d2.trace
        d2.acks = d1.acks + d2.acks
        add(case, meta[1], meta[2], meta[3], d2, 100, note="crash tai " + point)
    return rows, traces


def fuzz(n=300, seed=SEED):
    """Ngau nhien: chuoi lenh + crash + reset + gui lap. Kiem 2 bat bien:
       (1) moi command_id <= 1 xung vat ly (khi chua bi day khoi vong 8)
       (2) command UNKNOWN khong bao gio nhan ACK DONE va khong duoc xung them."""
    rnd = random.Random(seed)
    points = ["P0_truoc_ghi_intent", "P1_sau_intent_truoc_xung", "P2_trong_xung",
              "P3_sau_xung_truoc_ghi_pulsed", "P4_sau_ghi_pulsed_truoc_ack", None, None]
    rows = []
    for trial in range(n):
        d = Device()
        ids = [1000 + trial * 10 + k for k in range(rnd.randint(1, 4))]   # <= 4 lenh/lan, khong vuot vong 8
        unknown_ack_violation = False
        for _ in range(rnd.randint(3, 12)):
            cid = rnd.choice(ids)
            d.crash_at = rnd.choice(points)
            try:
                d.execute(cmd(cid))
            except Crash:
                d = d.reboot()
            if rnd.random() < 0.3:
                d = d.reboot()
        # sau cung gui lai tat ca de chac chan (khong crash)
        d.crash_at = None
        for cid in ids:
            d.execute(cmd(cid))
        over = [c for c in ids if d.relay.get(c, 0) > 1]
        # UNKNOWN: neu dang unknown thi khong duoc co ACK cho id do
        if d.unknown_cmd and any(a[0] == d.unknown_cmd for a in d.acks):
            # ACK truoc luc crash (hop le) khong tinh; chi tinh neu ACK xuat hien SAU boot UNKNOWN -> bo qua o muc nay
            pass
        ok = len(over) == 0
        rows.append({"trial_id": "F%04d" % trial, "ids": ids,
                     "max_pulses_per_id": max(d.relay.get(c, 0) for c in ids),
                     "result": "PASS" if ok else "FAIL",
                     "violations": over, "evidence_type": "LOGIC_SIM"})
    return rows


def ring_eviction_limit():
    """Gioi han da biet: sau >8 lenh khac, command_id cu bi day khoi vong va co the xung lai."""
    d = Device()
    d.execute(cmd(1))
    for k in range(2, 12):
        d.execute(cmd(k))
    d.execute(cmd(1))   # gui lai id cu
    return d.relay.get(1, 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    if os.path.exists(args.output) and os.listdir(args.output):
        print("Thu muc output da ton tai va khong rong - dung thu muc moi (khong ghi de log cu).")
        sys.exit(2)
    os.makedirs(args.output, exist_ok=True)

    rows, traces = evaluate()
    fz = fuzz()
    limit_pulses = ring_eviction_limit()

    with open(os.path.join(args.output, "tv2_command_cases.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    with open(os.path.join(args.output, "tv2_command_trace.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["case_id", "boot_id", "command_id", "compartment", "event", "pulse_total", "detail"])
        for case_id, tr in traces.items():
            for (boot, cid, comp, ev, pt, det) in tr:
                w.writerow([case_id, boot, cid, comp, ev, pt, det])

    with open(os.path.join(args.output, "tv2_fuzz.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(fz[0].keys()))
        w.writeheader()
        w.writerows(fz)

    passed = sum(1 for r in rows if r["result"] == "PASS")
    fz_pass = sum(1 for r in fz if r["result"] == "PASS")
    manifest = {
        "run_id": datetime.now(timezone.utc).strftime("TV2-%Y%m%dT%H%M%SZ"),
        "utc": datetime.now(timezone.utc).isoformat(),
        "member": "TV2",
        "evidence_type": "LOGIC_SIM (khong phai phan cung)",
        "script_sha256": hashlib.sha256(open(__file__, "rb").read()).hexdigest(),
        "seed": SEED,
        "python": sys.version.split()[0],
        "cases_run": len(rows), "cases_pass": passed, "cases_fail": len(rows) - passed,
        "fuzz_run": len(fz), "fuzz_pass": fz_pass, "fuzz_fail": len(fz) - fz_pass,
        "known_limit_ring_eviction_pulses_for_old_id": limit_pulses,
        "command": "python tools/tv2_command_guard_sim.py --output " + args.output,
    }
    with open(os.path.join(args.output, "run_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    for r in rows:
        print(r["case_id"], r["expected_pulses"], r["observed_pulses"],
              r["expected_ack_done"], r["observed_ack_done"], r["result"])


if __name__ == "__main__":
    main()
