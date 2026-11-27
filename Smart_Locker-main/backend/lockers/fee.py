# Tinh phi, Thiet ke backend muc 1.5


def duration_minutes(occupied_at, now):
    if occupied_at is None:
        return 1
    seconds = (now - occupied_at).total_seconds()
    if seconds <= 0:
        return 1
    # Lam tron len toi thieu 1 phut de khi demo gui/lay do luon tinh phi ro rang
    mins = int(seconds // 60)
    return mins if mins >= 1 else 1


def compute_fee(duration_min, rule, source):
    block_min = rule.block_min if (rule is not None and rule.block_min > 0) else 30
    block_fee = rule.block_fee if (rule is not None and rule.block_fee > 0) else 2000
    d_min = duration_min if (duration_min is not None and duration_min >= 1) else 1
    blocks = (d_min + block_min - 1) // block_min
    fee = blocks * block_fee
    return fee if fee > 0 else 2000
