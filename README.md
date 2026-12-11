# RailTwin: 크레인 주행 레일 상주형 검측차

항만 갠트리 크레인이 달리는 **하부 주행 레일**을, 크레인과 별개인 소형 검측차가 레일 위에 상주하면서 반복해서 재고, 결함을 자동으로 찾아 종류를 가르고 진행을 예측하는 시스템입니다. 이 저장소에는 축소 모형 대차의 펌웨어, 서버, 판정 코드, 연구 코드가 있습니다.

> 2026-12에 방향을 바꿨습니다. 이전에는 크레인 구동부에 센서 모듈을 붙이는 방식이었습니다. 배경과 계획은 [`docs/개발계획_검측차전환.md`](docs/개발계획_검측차전환.md)에 있습니다.

## 무엇을 하려는가

- **기존 방식의 빈 곳:** 산업에서 쓰는 크레인 레일 검측은 사람이 로봇을 올려놓고 한 번 재는 출장 측량입니다. 측정 사이에 생기는 변화는 보지 못하고, 측정점 간격이 넓어 1 mm급 이음부 단차를 놓치기 쉽습니다.
- **우리 방식:** 검측차가 레일 위에 머물면서 같은 구간을 계속 잽니다. 차 밑의 거리 센서가 레일 면을 1 mm 간격으로 읽어 짧은 결함을 찾고, 회차별 값을 쌓아 추이를 봅니다.
- **찾는 결함:** 이음부 단차, 수직 변형(처짐), 좌우 높이차. 판정 기준은 ISO 12488-1입니다.
- **크레인과의 관계:** 크레인에는 아무것도 붙이지 않습니다. 크레인 제어에 개입하지 않고, 위험 구간을 알리는 신호만 냅니다.

## 구상과 구현의 구분

| 항목 | 실제 현장 구상 | 지금 모형에서 구현된 것 |
|---|---|---|
| 차량 | 레일 한 줄에 1대, 한 쌍이 나란히 주행. 크레인 양옆에 한 쌍씩 | 양쪽 레일에 걸친 대차 1대 (좌·우 센서를 한 틀에 묶은 형태) |
| 운용 | 크레인과 일정 간격을 유지하며 따라감 | 버튼을 누르면 25초 전진 |
| 이음부 단차·수직 변형 | 각 차량이 자기 레일에서 측정 | 구현됨 (판정 v2, 1D CNN 크기 추정은 기본 꺼짐) |
| 좌우 높이차 | 두 레일을 잇는 바깥 기준(레이저 등)이 필요. 방법 미정 | 대차가 양쪽을 잇고 있어 측정됨. 실제 구성에는 그대로 통하지 않음 |
| 위험 구간 대응 | 경보 신호 | 서버는 경보만 냄 (`GET /api/alert`, MQTT `rail/v1/alerts`). 펌웨어에는 예전 정지 명령을 받는 코드가 남아 있으나 서버가 보내지 않음 |
| 예측 | 회차별 추이로 한계 도달 시점 추정 | 주행별 판정 이력을 쌓는 것까지 (`GET /api/history`). 예측 계산은 아직 없음 |
| 서버 | 상시 수신 | 맥북에서 실행 (NCP 서버는 2026-12에 없앰) |

## 팀

* **김정우 (해양학과, 팀장):** 조립·시험, 일정
* **배준호 (정보컴퓨터공학부):** 서버·펌웨어·배포 등 소프트웨어 전체, AI 개발 PM
* **배용진 (기계공학부):** AI 연구 (거리 신호 1D CNN, 가상 주행 모형)
* **김병서 (기계공학부):** 대차 하드웨어, 가속도 신호

## 구성

* **대차 (Edge):** ESP32-S3-DevKitC-1 N16R8 1장. 좌·우 각 LR18-08U(거리), MPU-6050(가속도), ADS1115, L298N, JGB37-520(엔코더). 상세는 [`docs/hardware-configuration-history.md`](docs/hardware-configuration-history.md). 펌웨어는 `firmware/esp32_s3_rail_node/`.
* **전송:** 대차 → Wi-Fi MQTT → Mosquitto → FastAPI. 주행 중일 때만 보냅니다.
* **서버:** Python, FastAPI, InfluxDB. 화면으로는 WebSocket(`/ws`).
* **판정:** 주행이 끝나면 위치를 이음부 기준으로 보정하고, 레일 끝 높이를 복원해 결함의 종류·크기·위치를 냅니다 (`rail_judge_v2.py`). 1D CNN이 단차·처짐 크기를 추정합니다 (`rail_ai.py`, 기본 꺼짐). 같은 구간 3회 평균으로 정상·주의·위험을 정합니다.
* **화면:** 웹 대시보드, Unity WebGL(레일만).
* **모형 레일:** 25×25 mm, 60 cm 아연 각파이프 3개를 이은 180 cm.

## 실행

서버는 맥북에서 켭니다. 절차는 [`docs/mac-local-server.md`](docs/mac-local-server.md)에 있습니다.

1. **서버:** `.env`를 만들고 `docker compose -f docker-compose.yml -f docker-compose.mac.yml up -d --build`
2. **펌웨어:** `firmware/esp32_s3_rail_node/`에서 `secrets.h.example`을 `secrets.h`로 복사해 와이파이와 MQTT 비밀번호를 넣습니다. `config.h`의 `MQTT_HOST`를 맥북 주소로 바꿉니다. `secrets.h`는 커밋하지 않습니다.
3. **화면:** `http://localhost:8000/dashboard`
4. **대차 없이 보기:** `.env`의 `DEMO_MODE=true`면 가짜 데이터로 화면이 움직입니다.
5. **Unity WebGL (선택):** [`docs/mac-m5-unity-onboarding.md`](docs/mac-m5-unity-onboarding.md). 빌드 전에는 대시보드가 브라우저 레일 뷰를 씁니다.

## 문서

* **개발 계획과 결정 기록:** [`docs/개발계획_검측차전환.md`](docs/개발계획_검측차전환.md)
* **맥북에서 서버 실행:** [`docs/mac-local-server.md`](docs/mac-local-server.md)
* **판정 엔진 v2·AI 크기 추정:** [`docs/ai-judge.md`](docs/ai-judge.md), 좌표계 [`docs/coords-rail-sensor.md`](docs/coords-rail-sensor.md)
* **실험 절차:** [`docs/실험_체크리스트_2mm단차.md`](docs/실험_체크리스트_2mm단차.md)
* **ESP32 MQTT 계약:** [`docs/esp32-mqtt-contract.md`](docs/esp32-mqtt-contract.md)
* **센서 하드웨어 변경 이력:** [`docs/hardware-configuration-history.md`](docs/hardware-configuration-history.md)
* **연구 코드(가상 모형·AI 학습):** [`research/README.md`](research/README.md)
