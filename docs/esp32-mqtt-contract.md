# ESP32 MQTT 데이터 계약

이 문서는 저장소 `firmware/esp32_c3_rail_sensor/`가 가정한 업링크이다. 2026-09-24 조립 실물은 ESP32-S3-DevKitC-1 1장이고, 브링업은 USB 시리얼이다. 그 보드가 이 토픽으로 좌·우를 어떻게 나눌지는 아직 정하지 않았다. 장치 ID `rail-left-01` / `rail-right-01`는 이 계약의 필드이지, 실물에 C3가 두 장 있다는 뜻이 아니다.

## 연결

- 센서 업링크: `mqtt://<맥북 주소>:1883` (`docs/mac-local-server.md`)
- 화면 다운링크: `ws://localhost:8000/ws`
- 웹 대시보드: `http://localhost:8000/dashboard`
- 인증: 장치별 MQTT username/password. username은 `device_id`와 같다.
- 전송 품질: 텔레메트리와 상태 모두 QoS 1
- 계약 버전: `schema_version=1`

이 계약은 좌·우 스트림을 장치 두 개로 나눈다. 조립 실물의 MCU는 한 장이다.

- 왼쪽: `device_id=rail-left-01`, `rail_side=left`, MQTT user `rail-left-01`
- 오른쪽: `device_id=rail-right-01`, `rail_side=right`, MQTT user `rail-right-01`

FastAPI는 `railtwin-backend` 계정으로 구독만 한다. 두 장치는 같은 WiFi와 브로커를 사용할 수 있지만 `device_id`, `rail_side`, MQTT 비밀번호는 반드시 달라야 한다.

## 토픽

| 용도 | 토픽 | retain | 비고 |
|---|---|---|---|
| 센서 배치 | `rail/v1/nodes/{device_id}/telemetry` | 아니오 | 10샘플 JSON 배치 |
| 접속 상태 | `rail/v1/nodes/{device_id}/status` | 예 | online 상태와 LWT offline |
| 명령 (서버 → 대차) | `rail/v1/nodes/{device_id}/command` | 아니오 | 위치 0, 크레인 추종 켜기·끄기 |
| 크레인 위치 (서버 → 대차) | `rail/v1/crane/position` | 아니오 | 10 Hz, QoS 0. 왼쪽 연결만 구독 |

## node_status

연결 직후 retained `online`을 발행하고, 예기치 않은 끊김에는 브로커가 LWT `offline`을 발행한다.

```json
{
  "type": "node_status",
  "schema_version": 1,
  "device_id": "rail-left-01",
  "rail_side": "left",
  "boot_id": "a1b2c3d4",
  "firmware_version": "0.3.0",
  "status": "online",
  "status_flags": 0
}
```

## sensor_batch

```json
{
  "type": "sensor_batch",
  "schema_version": 1,
  "device_id": "rail-left-01",
  "rail_side": "left",
  "boot_id": "a1b2c3d4",
  "firmware_version": "0.3.0",
  "batch_seq": 42,
  "dropped_batches": 0,
  "status_flags": 0,
  "samples": [
    {
      "sample_seq": 420,
      "uptime_us": 12503400,
      "position_mm": 1234.5,
      "sensor_distance_mm": 4.21,
      "adc_raw": 16420,
      "adc_voltage_v": 1.02,
      "sensor_voltage_v": 8.07,
      "accel_mps2": [0.02, -0.01, 9.79],
      "gyro_radps": [0.01, 0.00, -0.02]
    }
  ]
}
```

## 필드 원칙

- `device_id`: 영구 장치 식별자. 좌·우 장치가 서로 다른 값을 사용하며 MQTT username과 같다.
- `rail_side`: `left` 또는 `right`.
- `boot_id`: 부팅할 때 생성하는 8자리 16진수. 재부팅 후 배치 순번이 1로 초기화된 새 스트림을 구분한다.
- `batch_seq`, `sample_seq`: 연결이 끊겨도 증가하는 순번. QoS 1 중복과 유실 검출에 사용한다.
- `uptime_us`: ESP32 단조 증가 시간. 서버가 배치 안의 상대 샘플 시각을 복원한다.
- `position_mm`: 엔코더 기반 주행 위치. 교정 전에는 `null`.
- `sensor_distance_mm`: LR18 전압-거리 교정 결과. 교정 전에는 `null`.
- `adc_raw`, `adc_voltage_v`, `sensor_voltage_v`: 교정과 회로 검증용 원시·환산값.
- `accel_mps2`: MPU6050 가속도 X/Y/Z, 단위 m/s².
- `gyro_radps`: MPU6050 자이로 X/Y/Z, 단위 rad/s.
- `status_flags`: MPU6050/ADS1115 연결 실패와 엔코더/LR18 미교정 상태를 나타내는 비트 마스크.

`sensor_distance_mm`는 센서와 금속 사이의 거리이며 곧바로 레일 변형량이 아니다. 서버가 좌·우 간격을 묶어 `m`, `Δ`와 충격 `apeak`, 기울기 `tilt_deg`로 이음부 단차·수직 변형·좌우 높이차를 판정한다.

토픽의 `{device_id}`와 JSON `device_id`가 다르면 FastAPI는 메시지를 버린다.

## 서버가 대차에 보내는 명령

2026-12부터 서버는 대차를 감속·정지시키는 명령(`{"motion": ...}`)을 보내지 않는다. 위험 구간은 아래 "경보"로만 알린다.

`rail/v1/nodes/{device_id}/command`에는 두 가지가 나간다.

- 위치 리셋 `{"action": "zero"}`: 대시보드 위치 리셋, 크레인 리셋
- 크레인 추종 `{"follow": "on"}` / `{"follow": "off"}`: 크레인 출발 때 켜고, 크레인 리셋 때 끈다 (2026-12-23, 펌웨어 0.8.0)

펌웨어 0.6.9-draft부터 `motion` 명령 처리를 뺐다. 서버 명령은 `{"action": "zero"}`(0.8.0부터 `follow`도)만 받고, 다른 명령은 시리얼에 "모르는 명령 무시"로 찍고 버린다 (0.6.8까지는 모르는 명령도 정지로 읽었다). 주행·정지는 BOOT 버튼과 USB 시리얼 글자로만 한다. ESP32는 서버와 상관없이 세로 가속도가 중력 대비 4 m/s²를 넘으면 스스로 멈춘다 (대차 보호용, `c` 또는 다음 BOOT 주행으로 해제).

## 크레인 추종 (2026-12-23, 펌웨어 0.8.0)

결함 때문에 대차를 세우는 것이 아니다. 크레인과 일정 간격을 두고 따라가는 주행 방식이다.

서버의 가상 갠트리크레인(`crane_follow.py`)이 `rail/v1/crane/position`에 10 Hz로 위치를 보낸다. 크레인이 서 있어도 보낸다.

```json
{"type": "crane_position", "schema_version": 1, "x_mm": 1158.8, "moving": false, "gap_mm": 200.0, "seq": 3021}
```

- `x_mm`: 크레인 위치. 레일 좌표(왼쪽 끝 0, 오른쪽 끝 1800). 크레인은 검측차 앞면이 레일 끝까지 가도록 2000까지 간다
- 펌웨어는 `x_mm`만 쓴다. 차체 앞면 = `CART_NOSE_START_MM`(600) + 엔코더로 간 거리(좌·우 평균)
- 간격(크레인 − 앞면)이 목표 200 mm보다 60 mm 이상 크면 평속(듀티 180), 그 사이에서는 듀티를 `DUTY_FOLLOW_MIN`(100)까지 줄이고, 목표에 닿으면 멈춘다. 멈춘 뒤에는 10 mm 더 벌어져야 다시 출발한다. 뒤로는 가지 않는다
- 위치가 1초 넘게 안 오면 멈춘다
- 추종 중에는 바퀴를 돌릴 때(멈춘 뒤 0.7초 포함)만 배치를 보낸다
- 시리얼 `g`, `s`, `b`, `0`, BOOT 는 추종을 끈다. 추종 중 BOOT 는 비상 정지다. 시리얼 `f`로 켜고 끈다
- 크레인과 대차가 같은 레일 좌표를 쓰려면 리셋 때 대차가 출발 자세(구동바퀴 접점 58 cm)에 있어야 한다

## 경보 (서버 → 받는 쪽)

서버는 경보가 바뀔 때마다 `rail/v1/alerts`(환경 변수 `MQTT_ALERT_TOPIC`)에 QoS 1, retain 으로 발행한다. 같은 값은 `GET /api/alert`로도 읽는다.

```json
{
  "level": "danger",
  "zones": [
    {"defect_type": "joint_step", "stage": "danger", "side": "both",
     "from_mm": 500.0, "to_mm": 1300.0, "magnitude_mm": 1.97, "limit_mm": 1.0}
  ],
  "updated_at": "2026-12-11T09:19:29+00:00",
  "source": "mqtt"
}
```

- `level`: 검측차 앞쪽 레일의 상태. `ok`, `caution`, `danger`. 진행 방향으로 `RAIL_ALERT_LOOKAHEAD`(기본 2)구간 앞까지 본다
- `zones`: 주의·위험으로 판정된 레일 구간. 검측차 위치와 상관없이 지금 알고 있는 전부. 위치는 센서 기준 레일 mm
- 단계는 같은 구간 3회 평균부터 나오므로 경보도 3회째 주행부터 나온다
- 서버는 크레인도 대차도 세우지 않는다. 받는 쪽(크레인 운영 시스템 등)이 판단한다
- 더미 주행과 재생(실측·가상)은 경보를 내지 않는다

## ACK와 유실

MQTT QoS 1의 PUBACK는 브로커 수락을 뜻하며 규칙 판정이나 InfluxDB 저장 완료를 뜻하지 않는다. FastAPI는 `(device_id, rail_side, boot_id)` 단위로 `batch_seq`를 추적해 재전송 중복을 제거한다.

브로커에 연결되지 않은 동안 펌웨어는 미발행 배치를 제한된 RAM Queue에 보관한다. 초과 시 가장 오래된 배치를 버리며 `dropped_batches`를 증가시킨다. 브로커는 FastAPI가 잠시 내려간 동안 QoS 1 메시지를 보관할 수 있다.

## 샘플링

- MPU6050: 100Hz
- ADS1115: 20Hz
- 전송: IMU 10샘플을 한 배치로 묶어 10Hz

서버는 좌·우 샘플을 구간으로 모아 네 분류를 판정한다. 웨이블릿·파고율은 쓰지 않는다. 채널당 200Hz를 넘겨 샘플링해도 LR18 응답은 100Hz이므로 새 정보가 늘지 않는다.
