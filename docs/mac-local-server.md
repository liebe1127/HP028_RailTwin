# 맥북에서 서버 실행하기

NCP 서버는 2026-12에 없앴다. 실험과 시연을 할 때 맥북에서 서버를 켠다.

> 확인 상태 (2026-12-11): 설정 파일은 `docker compose config`로 값이 맞게 합쳐지는 것까지 확인했다.
> 맥북에서 실제로 켜서 대차 데이터가 들어오는 것은 아직 확인하지 않았다. 처음 켤 때 아래 "확인" 절을 끝까지 따라가 본다.

## 무엇이 켜지나

| 이름 | 하는 일 | 맥에서 열리는 곳 |
|---|---|---|
| mosquitto | 대차가 보내는 데이터를 받는 MQTT 중계 | 1883번 포트 |
| influxdb | 주행 기록 저장. `/runs` 의 CSV가 여기서 나온다 | 맥 안에서만 (8086) |
| railtwin | FastAPI 서버. 판정과 대시보드 | `http://localhost:8000/dashboard` |

Grafana는 NCP 서버와 함께 없앴다. 지난 주행은 `/runs` 의 CSV로 본다.

## 준비 (처음 한 번)

1. Docker Desktop을 설치하고 실행한다.
2. 저장소를 받는다. 이미 있으면 `git pull`로 main을 맞춘다.
3. 저장소 폴더에 `.env`를 만든다. 둘 중 하나를 고른다.
   - **NCP 서버의 `.env`를 그대로 쓴다 (권장).** 백업 `~/RailTwin-backup`의 압축 파일 안 `app/untracked.tar.gz`에 들어 있다. MQTT 비밀번호가 대차 펌웨어에 들어 있는 값과 같아서 펌웨어는 주소만 고치면 된다.
   - **새로 만든다.** `cp .env.example .env` 뒤에 아래 값을 채운다. 좌·우 MQTT 비밀번호를 바꾸면 펌웨어 `secrets.h`도 같은 값으로 고쳐 다시 올려야 한다.

`.env`에 있어야 하는 값:

| 항목 | 값 |
|---|---|
| `MQTT_LEFT_PASSWORD`, `MQTT_RIGHT_PASSWORD` | 대차 펌웨어 `secrets.h`와 같은 값 |
| `MQTT_BACKEND_PASSWORD` | 긴 임의 문자열 |
| `INFLUX_TOKEN`, `INFLUX_ORG`, `INFLUX_ADMIN_PASSWORD` | 처음 켤 때 이 값으로 InfluxDB가 만들어진다. 나중에 바꾸면 접속이 안 된다 |
| `DEMO_MODE` | `false` (실물 대차). `true`면 가짜 데이터 |
| `RAIL_JUDGE` | `v2` |
| `RAIL_AI` | `0` (재적응이 끝나기 전) |
| `RAIL_ENCODER_ZERO_MM` | `20` (11/7 줄자 실측) |

`.env`의 `MQTT_HOST`, `MQTT_TLS`, `INFLUX_URL`은 서버용 값이 남아 있어도 된다. `docker-compose.mac.yml`이 맥에 맞는 값으로 고정한다.

## 켜기

저장소 폴더에서:

```bash
docker compose -f docker-compose.yml -f docker-compose.mac.yml up -d --build
```

처음에는 이미지를 받느라 몇 분 걸린다.

## 대차를 맥북에 연결하기

1. 맥북과 대차를 같은 와이파이에 붙인다. 학교 와이파이(로그인 창이 뜨는 것)는 대차가 붙지 못한다. 휴대폰 핫스팟이나 실험실 공유기를 쓴다.
2. 맥북의 주소를 본다.
   ```bash
   ipconfig getifaddr en0
   ```
3. `firmware/esp32_s3_rail_node/config.h`의 `MQTT_HOST`를 그 주소로 바꾼다. 지금 값은 없앤 NCP 서버 주소다.
4. 펌웨어를 다시 올린다. 보드 ESP32S3 Dev Module, "USB" 포트.
5. 맥이 "들어오는 연결을 허용할까요"라고 물으면 허용한다.

와이파이를 바꾸면 맥북 주소가 달라진다. 그때마다 2~4를 다시 한다. 핫스팟 하나를 정해 두고 쓰면 주소가 덜 바뀐다.

## 확인

- [ ] `docker compose -f docker-compose.yml -f docker-compose.mac.yml ps` 에서 세 개가 모두 켜져 있다
- [ ] `curl http://localhost:8000/` 의 `judge`가 v2, ai false, 180 cm, 36구간이다
- [ ] `http://localhost:8000/dashboard` 가 열린다
- [ ] 대차 BOOT 주행 중 대시보드에 값이 들어온다
- [ ] 주행 뒤 `http://localhost:8000/runs` 에 그 주행의 CSV가 보인다
- [ ] 주행 뒤 `http://localhost:8000/api/history` 에 그 주행의 판정이 한 줄 늘었다
- [ ] `http://localhost:8000/api/alert` 가 열린다 (결함이 없으면 `level` 은 `ok`)

값이 안 들어오면 `docker compose -f docker-compose.yml -f docker-compose.mac.yml logs mosquitto` 에서 대차가 접속했는지 먼저 본다. 접속 기록이 없으면 주소나 와이파이 문제이고, 비밀번호 오류가 찍히면 `.env`와 `secrets.h`가 다른 것이다.

## 크레인 추종 시험 (2026-12-23, 펌웨어 0.8.0)

대시보드 "크레인 추종" 패널에서 가상 갠트리크레인을 움직이면 대차가 앞 간격 20 cm를 두고 따라간다.

1. 대차를 출발 자세(구동바퀴 접점 58 cm, 레일 왼쪽 끝)에 두고 "시작 자리로 리셋"을 누른다. 크레인이 80 cm로 가고 엔코더가 0이 된다
2. 속도(기본 3 cm/s)를 정하고 "크레인 출발"을 누른다. 대차에 추종 켜기 명령이 간다
3. "크레인 정지"를 누르면 크레인이 서고, 대차는 간격이 20 cm에 닿으면 스스로 선다
4. 크레인은 레일 끝을 20 cm 지난 200 cm에서 서고, 대차는 앞면이 레일 끝 180 cm에 닿으면 선다. 미끄러지면 끝을 조금 넘을 수 있으니 처음에는 레일 끝에 막이를 두고 손으로 받칠 준비를 한다

크레인 위치는 서버가 `rail/v1/crane/position`으로 보낸다. 서버를 끄거나 와이파이가 끊기면 대차는 1초 안에 선다. ACL(`deploy/mosquitto/acl`)이 바뀌었으므로 처음 한 번은 서버를 다시 켠다.

## 끄기

```bash
docker compose -f docker-compose.yml -f docker-compose.mac.yml down
```

주행 기록은 Docker 볼륨에, 기준선과 주행별 판정 이력(`rail_history.jsonl`)은 저장소의 `local-data/` 폴더에 남는다. `down -v`는 주행 기록까지 지우므로 쓰지 않는다.

## NCP 때와 다른 점

- 맥북이 켜져 있고 서버를 켰을 때만 동작한다. 팀원이 밖에서 대시보드를 볼 수 없다.
- 주소가 `https://223.130.128.198:8000` 에서 `http://localhost:8000` 으로 바뀐다. 문서에 옛 주소가 남아 있으면 이 주소로 읽는다.
- GitHub에 올려도 자동으로 반영되지 않는다. 코드를 바꾼 뒤에는 `git pull` 하고 "켜기" 명령을 다시 실행한다. 서버가 다시 시작되면 3회 평균 기록이 지워진다.
- NCP에 쌓였던 주행 기록은 백업 안의 InfluxDB 저장소에 있다. 맥으로 옮기는 절차는 아직 만들지 않았다. 9/28 실측 CSV는 따로 보관돼 있어 재생에는 지장이 없다.
