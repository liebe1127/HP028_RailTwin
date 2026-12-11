"""경보 신호와 주행 이력 (2026-12 전환: 대차 감속·정지 대신 경보만 낸다)."""

import json
import os
import tempfile
import unittest
from pathlib import Path

import main
import rail_defect
import replay_csv
from rail_defect import DefectRuleEngine, history_record, read_history, worst_alert

DATA = Path(__file__).resolve().parents[1] / "배준호_전달" / "레일측정데이터"


class FakeMqtt:
    def __init__(self) -> None:
        self.sent: list[tuple[str, dict, bool]] = []

    def publish(self, topic, payload, qos=0, retain=False):
        self.sent.append((topic, json.loads(payload), retain))


class AlertTests(unittest.TestCase):
    def setUp(self) -> None:
        self._client = main.mqtt_command_client
        self._connected = main.mqtt_state.get("connected")
        self._state = dict(main.alert_state)
        self.fake = FakeMqtt()
        main.mqtt_command_client = self.fake
        main.mqtt_state["connected"] = True
        main.last_alert_key = None

    def tearDown(self) -> None:
        main.mqtt_command_client = self._client
        main.mqtt_state["connected"] = self._connected
        main.alert_state.clear()
        main.alert_state.update(self._state)
        main.last_alert_key = None

    def test_worst_alert_picks_highest_and_skips_unknown(self) -> None:
        self.assertEqual(worst_alert(["ok", "caution", None, "stop"]), "caution")
        self.assertEqual(worst_alert(["danger", "caution"]), "danger")
        self.assertEqual(worst_alert([]), "ok")

    def test_build_alert_lists_each_zone_once(self) -> None:
        zone = {"defect_type": "joint_step", "stage": "danger", "side": "both",
                "from_mm": 600.0, "to_mm": 1200.0, "magnitude_mm": 1.8, "limit_mm": 1.0}
        quiet = {"defect_type": "vertical", "stage": "ok", "side": "both", "from_mm": 0.0, "to_mm": 50.0}
        alert = main.build_alert({
            "left": {"alert_level": "caution", "defects": [zone, quiet]},
            "right": {"alert_level": "danger", "defects": [dict(zone)]},
        })
        self.assertEqual(alert["level"], "danger")
        self.assertEqual(len(alert["zones"]), 1)
        self.assertEqual(alert["zones"][0]["defect_type"], "joint_step")

    def test_alert_goes_out_only_when_it_changes(self) -> None:
        alert = {"level": "danger", "zones": []}
        self.assertTrue(main.publish_alert(alert, source="mqtt"))
        self.assertFalse(main.publish_alert(dict(alert), source="mqtt"))
        self.assertTrue(main.publish_alert({"level": "ok", "zones": []}, source="mqtt"))
        self.assertEqual([item[1]["level"] for item in self.fake.sent], ["danger", "ok"])
        self.assertTrue(all(topic == main.MQTT_ALERT_TOPIC and retain for topic, _, retain in self.fake.sent))
        self.assertEqual(main.alert_state["level"], "ok")

    def test_server_never_sends_motion_to_the_cart(self) -> None:
        self.assertFalse(hasattr(main, "publish_motion_command"))
        main.publish_alert({"level": "danger", "zones": []}, source="mqtt")
        self.assertFalse(any("/command" in topic for topic, _, _ in self.fake.sent))
        snapshot = main.update_downlink_snapshot("mqtt", {"left": {"alert_level": "caution", "defects": []}}, mirror=False)
        self.assertNotIn("motion", snapshot)
        self.assertEqual(snapshot["alert"]["level"], "caution")


@unittest.skipUnless(DATA.is_dir(), "레일측정데이터 폴더가 없다")
class HistoryTests(unittest.TestCase):
    def _run(self, engine: DefectRuleEngine, step_runs: int = 4) -> None:
        engine.baseline_mode = True
        for path in replay_csv.files_for(str(DATA), 1)[:3]:
            replay_csv.feed(engine, path)
        engine.baseline_mode = False
        for path in replay_csv.files_for(str(DATA), 2)[:step_runs]:
            replay_csv.feed(engine, path)

    def test_each_analyzed_pass_adds_one_line(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            history = os.path.join(folder, "sub", "rail_history.jsonl")
            engine = DefectRuleEngine(segment_count=36, rail_length_cm=180.0,
                                      baseline_file=os.path.join(folder, "baseline.json"), history_file=history)
            self._run(engine, step_runs=4)
            rows = read_history(history)
            self.assertEqual(len(rows), 4)            # 기준선 등록 3회는 이력에 넣지 않는다
            self.assertTrue(all(row["defect_type"] == "joint_step" for row in rows))
            self.assertEqual(rows[-1]["stage"], "danger")
            self.assertGreater(rows[-1]["sizes_mm"]["joint_step"], 1.0)
            self.assertLess(rows[0]["recorded_at"], rows[-1]["recorded_at"] + 1e-6)
            self.assertEqual(len(read_history(history, limit=2)), 2)
            self.assertNotIn("joint_raw_mm", rows[0])

    def test_replay_engine_and_unset_env_keep_no_history(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            before = set(os.listdir(folder))
            replay = DefectRuleEngine(segment_count=36, rail_length_cm=180.0, baseline_file=None)
            self.assertIsNone(replay.history_file)
            self._run(replay, step_runs=3)
            self.assertEqual(set(os.listdir(folder)), before)
        saved = os.environ.pop("RAIL_HISTORY_FILE", None)
        try:
            self.assertIsNone(DefectRuleEngine(baseline_file=None).history_file)
            with tempfile.TemporaryDirectory() as folder:
                os.environ["RAIL_BASELINE_FILE"] = os.path.join(folder, "baseline.json")
                try:
                    self.assertIsNone(DefectRuleEngine().history_file)      # 환경 변수가 없으면 운영 엔진도 쌓지 않는다
                    os.environ["RAIL_HISTORY_FILE"] = os.path.join(folder, "h.jsonl")
                    self.assertEqual(DefectRuleEngine().history_file, os.path.join(folder, "h.jsonl"))
                    self.assertIsNone(DefectRuleEngine(baseline_file=None).history_file)
                finally:
                    os.environ.pop("RAIL_BASELINE_FILE", None)
                    os.environ.pop("RAIL_HISTORY_FILE", None)
        finally:
            if saved is not None:
                os.environ["RAIL_HISTORY_FILE"] = saved

    def test_broken_lines_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "h.jsonl")
            good = history_record({"defect_type": "normal", "stage": "ok", "defects": []}, recorded_at=10.0)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(good) + "\n{깨진 줄\n\n")
            rows = read_history(path)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["judge"], rail_defect.JUDGE_VERSION)
        self.assertEqual(read_history(None), [])
        self.assertEqual(read_history("/없는/파일.jsonl"), [])


if __name__ == "__main__":
    unittest.main()
