"""가상 갠트리크레인과 검측차 추종 (2026-12-23).

실제 현장 구상: 크레인 제어 시스템이 크레인 위치를 주고, 검측차는 크레인과 일정 간격을 두고 따라간다.
축소 모형에는 크레인이 없으므로 서버가 크레인 위치를 만든다(가상 크레인).

- 좌표는 레일 좌표(mm, 레일 왼쪽 끝 0, 오른쪽 끝 RAIL_LENGTH_CM*10)다. 결함 구간·센서 위치와 같다.
- 크레인은 검측차 오른쪽(진행 방향 앞)에 있다. 간격은 "크레인 위치 - 검측차 앞면 위치"다.
- 크레인은 오른쪽으로만 가고, 레일 끝 + 간격(200 cm)에서 멈춘다. 그래야 검측차 앞면이 레일 끝(180 cm)까지 간다.
  모형에는 크레인이 없으니 레일 밖 20 cm 는 위치 값만 있는 가상 구간이다. 왼쪽으로 돌아가는 것은 리셋뿐이다.
- 속도 조절은 대차 펌웨어가 한다. 서버는 크레인 위치만 MQTT 로 보낸다(MQTT_CRANE_TOPIC).
  펌웨어는 위치가 CRANE_STALE_MS 동안 안 오면 멈춘다. 그래서 크레인이 서 있어도 위치를 계속 보낸다.

검측차 앞면 위치는 펌웨어와 같은 가정을 쓴다: 출발 때 앞면이 CART_NOSE_START_MM
(구동바퀴 접점 58 cm + 2 cm). 서버도 같은 식(출발 위치 + 엔코더 이동 거리)으로 앞면을 구해 화면에 간격을 보여 준다.
"""

from __future__ import annotations

import os
import time

CRANE_TOPIC = os.getenv("MQTT_CRANE_TOPIC", "rail/v1/crane/position")
# 축소 모형 20 cm. 현장 20 m 를 1/100 로 줄인 값.
FOLLOW_GAP_MM = float(os.getenv("CRANE_FOLLOW_GAP_MM", "200"))
# 출발 자세에서 검측차 앞면의 레일 위치. 펌웨어 config.h 의 CART_NOSE_START_MM 와 같아야 한다.
CART_NOSE_START_MM = float(os.getenv("CART_NOSE_START_MM", "600"))
# 크레인 기본 속도. 대차 평속(듀티 180, 약 5 cm/s)보다 느려야 대차가 따라잡는다.
CRANE_SPEED_MM_S = float(os.getenv("CRANE_SPEED_MM_S", "30"))
CRANE_SPEED_MAX_MM_S = 50.0
# 위치를 보내는 주기(초). 펌웨어는 1초 넘게 안 오면 멈춘다.
CRANE_TICK_S = 0.1


class VirtualCrane:
    """레일 위를 오른쪽으로 가는 가상 크레인. step(dt) 로 시간을 진행한다."""

    def __init__(
        self,
        rail_end_mm: float,
        *,
        gap_mm: float = FOLLOW_GAP_MM,
        nose_start_mm: float = CART_NOSE_START_MM,
        speed_mm_s: float = CRANE_SPEED_MM_S,
    ) -> None:
        self.rail_end_mm = float(rail_end_mm)
        self.gap_mm = float(gap_mm)
        self.nose_start_mm = float(nose_start_mm)
        self.speed_mm_s = self._clamp_speed(speed_mm_s)
        self.seq = 0
        self.reset()

    @property
    def start_x_mm(self) -> float:
        """출발 자세의 검측차 앞면에서 간격만큼 오른쪽."""
        return min(self.crane_end_mm, self.nose_start_mm + self.gap_mm)

    @property
    def crane_end_mm(self) -> float:
        """크레인이 서는 자리. 검측차가 간격을 두고 따라와 앞면이 레일 끝에 닿는 위치."""
        return self.rail_end_mm + self.gap_mm

    @staticmethod
    def _clamp_speed(value: float) -> float:
        return max(0.0, min(CRANE_SPEED_MAX_MM_S, float(value)))

    def reset(self) -> None:
        self.x_mm = self.start_x_mm
        self.moving = False
        self.follow = False
        self.updated_at = time.time()

    def start(self, speed_mm_s: float | None = None) -> None:
        if speed_mm_s is not None:
            self.speed_mm_s = self._clamp_speed(speed_mm_s)
        if self.at_end:
            return
        self.moving = True
        self.follow = True

    def stop(self) -> None:
        """크레인만 세운다. 검측차 추종은 켜 둔다(대차가 알아서 멈춰야 한다)."""
        self.moving = False

    @property
    def at_end(self) -> bool:
        return self.x_mm >= self.crane_end_mm - 1e-6

    def step(self, dt: float) -> None:
        self.seq += 1
        self.updated_at = time.time()
        if not self.moving or dt <= 0:
            return
        self.x_mm = min(self.crane_end_mm, self.x_mm + self.speed_mm_s * dt)
        if self.at_end:
            self.moving = False

    def mqtt_payload(self) -> dict:
        """대차 펌웨어가 읽는 메시지. 펌웨어는 x_mm 만 쓴다."""
        return {
            "type": "crane_position",
            "schema_version": 1,
            "x_mm": round(self.x_mm, 1),
            "moving": self.moving,
            "gap_mm": self.gap_mm,
            "seq": self.seq,
        }

    def snapshot(self, cart_nose_mm: float | None = None) -> dict:
        """대시보드로 보내는 상태. cart_nose_mm 이 있으면 화면용 간격 어림값을 붙인다."""
        gap_now = None
        if cart_nose_mm is not None:
            gap_now = round(self.x_mm - cart_nose_mm, 1)
        return {
            "type": "crane",
            "x_mm": round(self.x_mm, 1),
            "moving": self.moving,
            "follow": self.follow,
            "at_end": self.at_end,
            "speed_mm_s": self.speed_mm_s,
            "target_gap_mm": self.gap_mm,
            "start_x_mm": self.start_x_mm,
            "rail_end_mm": self.rail_end_mm,
            "crane_end_mm": self.crane_end_mm,
            "nose_start_mm": self.nose_start_mm,
            "cart_nose_mm": None if cart_nose_mm is None else round(cart_nose_mm, 1),
            "gap_now_mm": gap_now,
            "seq": self.seq,
            "updated_at": self.updated_at,
        }
