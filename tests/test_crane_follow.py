import main
from crane_follow import VirtualCrane


def test_crane_starts_gap_ahead_of_cart_nose():
    crane = VirtualCrane(1800.0, gap_mm=200.0, nose_start_mm=600.0)
    assert crane.x_mm == 800.0
    assert not crane.moving and not crane.follow


def test_crane_moves_right_and_stops_one_gap_past_rail_end():
    crane = VirtualCrane(1800.0, gap_mm=200.0, nose_start_mm=600.0, speed_mm_s=30.0)
    crane.start()
    assert crane.follow
    crane.step(10.0)
    assert crane.x_mm == 1100.0
    crane.step(100.0)
    assert crane.x_mm == 2000.0  # 검측차 앞면 목표 = 2000 - 200 = 레일 끝 1800
    assert crane.at_end and not crane.moving
    crane.start()  # 끝 자리에서는 다시 출발하지 않는다
    assert not crane.moving


def test_stop_keeps_follow_and_reset_returns_to_start():
    crane = VirtualCrane(1800.0, speed_mm_s=30.0)
    crane.start()
    crane.step(5.0)
    crane.stop()
    x = crane.x_mm
    crane.step(5.0)
    assert crane.x_mm == x and crane.follow
    crane.reset()
    assert crane.x_mm == crane.start_x_mm and not crane.follow


def test_speed_is_clamped():
    crane = VirtualCrane(1800.0)
    crane.start(999.0)
    assert crane.speed_mm_s == 50.0


def test_snapshot_gap_from_cart_nose():
    crane = VirtualCrane(1800.0, gap_mm=200.0, nose_start_mm=600.0)
    assert crane.snapshot(700.0)["gap_now_mm"] == 100.0
    assert crane.mqtt_payload()["x_mm"] == 800.0


def test_cart_nose_uses_encoder_and_ignores_positions_before_reset(monkeypatch):
    monkeypatch.setattr(main, "latest_ws_payload_by_side", {
        "left": {"device_id": "rail-left-01", "ts": 100.0, "position_mm": 90.0},
        "right": {"device_id": "rail-right-01", "ts": 100.0, "position_mm": 110.0},
    })
    monkeypatch.setattr(main, "crane_reset_at", 0.0)
    assert main.estimated_cart_nose_mm() == 700.0
    monkeypatch.setattr(main, "crane_reset_at", 200.0)
    assert main.estimated_cart_nose_mm() is None
