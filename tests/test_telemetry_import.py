"""Known-value CSV and genuine MCAP import checks without native applications."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "beamng.cad/FramePipeline"))
import telemetry_import as telemetry


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TelemetryFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "measured.csv"
        self.output = self.root / "imported"
        self.association = dict(projectId="a" * 32, configuration="Measured frame", snapshot="b" * 64, revision="c" * 64)
        self.mapping = dict(version=1, format="csv", association=self.association,
                            provenance=dict(kind="physical", description="Known bench sensor fixture", locator="test-fixture:bench-1"),
                            coordinates=dict(telemetry.CANONICAL_COORDINATES), time=dict(field="clock", unit="ms"),
                            channels=dict(speed_m_s=dict(field="speed", unit="km/h"),
                                          yaw_rate_deg_s=dict(field="yaw", unit="rad/s"),
                                          FL_wheel_travel_mm=dict(field="travel", unit="m"),
                                          throttle=dict(field="throttle", unit="%")))
        self.source.write_text("clock,speed,yaw,travel,throttle\n1000,36,0,0.01,20\n1100,72,1.5707963267948966,0.02,30\n1200,108,3.141592653589793,0.03,40\n", encoding="utf-8")


class TelemetryImportTests(TelemetryFixture):
    def test_csv_known_conversions_identity_and_no_physical_qualification(self):
        receipt = telemetry.import_recording(self.source, self.mapping, self.output)
        saved, arrays = telemetry.load_recording(self.output, sha(self.output / "reduction.json"))
        self.assertEqual(saved, receipt)
        np.testing.assert_array_equal(arrays["t"], [0, .1, .2])
        np.testing.assert_allclose(arrays["speed_m_s"], [10, 20, 30], rtol=0, atol=1e-13)
        np.testing.assert_allclose(arrays["yaw_rate_deg_s"], [0, 90, 180], rtol=0, atol=1e-12)
        np.testing.assert_allclose(arrays["FL_wheel_travel_mm"], [10, 20, 30], rtol=0, atol=1e-12)
        np.testing.assert_allclose(arrays["throttle"], [.2, .3, .4], rtol=0, atol=1e-15)
        self.assertEqual(saved["source"]["sha256"], sha(self.source))
        self.assertEqual(saved["association"], self.association)
        self.assertEqual(saved["associationKind"], "declared_target")
        self.assertEqual(saved["provenance"]["kind"], "physical")
        self.assertEqual(saved["qualificationStatus"], "not_qualified")
        self.assertEqual(saved["numericalAcceptance"], "unscored")
        self.assertEqual(saved["coordinates"], telemetry.CANONICAL_COORDINATES)
        self.assertEqual(saved["units"]["yaw_rate_deg_s"], "deg/s")
        self.assertEqual(saved["timeBase"]["origin"], "1000")
        self.assertEqual((self.output / "receipt.sha256").read_text().strip(), sha(self.output / "reduction.json"))
        self.assertEqual(set(self.output.iterdir()), {self.output / name for name in ("channels.npz", "reduction.json", "receipt.sha256")})

    def test_declared_axis_signs_convert_without_rotating_frames(self):
        self.source.write_text("clock,lateral,heave,yaw,roll,pitch,steer,travel\n0,2,3,4,5,6,0.7,0.08\n1,4,6,8,10,12,0.9,0.09\n")
        self.mapping["time"]["unit"] = "s"
        self.mapping["channels"] = {key: dict(field=field, unit=unit) for key, field, unit in (
            ("lateral_m", "lateral", "m"), ("heave_m", "heave", "m"), ("yaw_rate_deg_s", "yaw", "deg/s"),
            ("roll_deg", "roll", "deg"), ("pitch_deg", "pitch", "deg"), ("steer", "steer", "1"),
            ("FL_wheel_travel_mm", "travel", "m"))}
        self.mapping["coordinates"].update(lateral="right", vertical="down", yaw="right", roll="right-up", pitch="nose-down", steer="left")
        telemetry.import_recording(self.source, self.mapping, self.output)
        receipt, arrays = telemetry.load_recording(self.output / "channels.npz")
        for key, expected in dict(lateral_m=[-2,-4], heave_m=[-3,-6], yaw_rate_deg_s=[-4,-8],
                                  roll_deg=[-5,-10], pitch_deg=[-6,-12], steer=[-.7,-.9], FL_wheel_travel_mm=[-80,-90]).items():
            np.testing.assert_allclose(arrays[key], expected, rtol=0, atol=1e-12)
        self.assertEqual(receipt["coordinates"], telemetry.CANONICAL_COORDINATES)
        self.assertEqual(receipt["mapping"]["coordinates"]["lateral"], "right")

    def test_invalid_csv_leaves_no_output_or_parent(self):
        for bad in (
            "clock,speed,yaw,travel,throttle\n1,1,1,1,1\n1,1,1,1,1\n",
            "clock,speed,yaw,travel,throttle\n2,1,1,1,1\n1,1,1,1,1\n",
            "clock,speed,yaw,travel,throttle\n1,1,1,1,1\nNaN,1,1,1,1\n",
            "clock,speed,yaw,travel,throttle\n1,1,1,1,1\n2,Inf,1,1,1\n",
            "clock,speed,yaw,travel,throttle\n1,1,1,1,1\n2,1,1,1\n",
            "clock,speed,yaw,travel,throttle\n1,1,1,1,1\n2,1,1,1,1,1\n",
            "clock,speed,speed,travel,throttle\n1,1,1,1,1\n2,1,1,1,1\n",
            "clock,speed,yaw,travel,throttle\n1,1,1,1,1\n",
        ):
            with self.subTest(bad=bad):
                self.source.write_text(bad)
                target = self.root / "new-parent" / "result"
                with self.assertRaises(ValueError):
                    telemetry.import_recording(self.source, self.mapping, target)
                self.assertFalse(target.parent.exists())

    def test_mapping_rejects_missing_channels_units_identity_and_provenance(self):
        variants = []
        for section, key, value in (("channels", "speed_m_s", dict(field="speed", unit="deg")),
                                    ("channels", "speed_m_s", dict(field="missing", unit="m/s")),
                                    ("coordinates", "frame", "world"), ("coordinates", "yaw", "clockwise"),
                                    ("association", "revision", "unspecified"), ("association", "configuration", "")):
            mapping = copy.deepcopy(self.mapping)
            mapping[section][key] = value
            variants.append(mapping)
        mapping = copy.deepcopy(self.mapping)
        del mapping["provenance"]["locator"]
        variants.append(mapping)
        mapping = copy.deepcopy(self.mapping)
        mapping["channels"] = {}
        variants.append(mapping)
        mapping = copy.deepcopy(self.mapping)
        mapping["channels"]["steering"] = dict(field="throttle", unit="1")
        variants.append(mapping)
        for mapping in variants:
            with self.subTest(mapping=mapping), self.assertRaises(ValueError):
                telemetry.import_recording(self.source, mapping, self.output)
            self.assertFalse(self.output.exists())

    def test_fresh_output_preserves_existing_files(self):
        self.output.mkdir()
        sentinel = self.output / "existing"
        sentinel.write_bytes(b"preserve")
        with self.assertRaisesRegex(ValueError, "fresh"):
            telemetry.import_recording(self.source, self.mapping, self.output)
        self.assertEqual(sentinel.read_bytes(), b"preserve")
        self.assertEqual(list(self.output.iterdir()), [sentinel])

    def test_native_steer_positive_right_is_preserved(self):
        self.assertEqual(telemetry.CANONICAL_COORDINATES["steer"], "right")
        self.source.write_text("clock,steer\n0,-0.9\n1,0.9\n")
        self.mapping["channels"] = dict(steer=dict(field="steer", unit="1"))
        telemetry.import_recording(self.source, self.mapping, self.output)
        _, arrays = telemetry.load_recording(self.output)
        np.testing.assert_array_equal(arrays["steer"], [-.9, .9])

    def test_distinct_speed_and_travel_quantities_keep_their_named_identity(self):
        self.source.write_text("clock,body_speed,magnitude,spawn_speed,local_travel,world_travel\n0,2,3,-4,.005,.006\n1,4,6,-8,.01,.012\n")
        self.mapping["channels"] = {key: dict(field=field, unit=unit) for key, field, unit in (
            ("speed_m_s", "body_speed", "m/s"), ("velocity_magnitude_m_s", "magnitude", "m/s"),
            ("spawn_forward_speed_m_s", "spawn_speed", "m/s"), ("FL_wheel_travel_mm", "local_travel", "m"),
            ("FL_world_z_travel_mm", "world_travel", "m"))}
        self.mapping["coordinates"]["vertical"] = "down"
        telemetry.import_recording(self.source, self.mapping, self.output)
        _, arrays = telemetry.load_recording(self.output)
        for key, expected in dict(speed_m_s=[2,4], velocity_magnitude_m_s=[3,6], spawn_forward_speed_m_s=[-4,-8],
                                  FL_wheel_travel_mm=[-5,-10], FL_world_z_travel_mm=[-6,-12]).items():
            np.testing.assert_array_equal(arrays[key], expected)

    def test_rewritten_receipts_still_require_canonical_units_and_matching_metadata(self):
        telemetry.import_recording(self.source, self.mapping, self.output)
        path = self.output / "reduction.json"
        original = path.read_bytes()
        changes = [("units", "speed_m_s", "km/h"), ("association", "revision", "d" * 64),
                   ("coordinates", "yaw", "right"), ("source", "format", "other"),
                   ("timeBase", "sourceUnit", "ns")]
        for section, key, value in changes:
            with self.subTest(section=section):
                receipt = json.loads(original)
                receipt[section][key] = value
                path.write_text(json.dumps(receipt))
                (self.output / "receipt.sha256").write_text(sha(path))
                with self.assertRaises(ValueError):
                    telemetry.load_recording(self.output, sha(path))

    def test_missing_optional_mcap_dependency_is_actionable(self):
        self.mapping.update(format="mcap-json", topic="/vehicle", time=dict(field="log_time", unit="ns"))
        with patch.dict(sys.modules, {"mcap.reader": None}):
            with self.assertRaisesRegex(ValueError, "python -m pip install"):
                telemetry.import_recording(self.source, self.mapping, self.output)
        self.assertFalse(self.output.exists())

    def test_physical_limitations_are_preserved_without_qualification(self):
        self.mapping["provenance"]["limitations"] = ["Installed speed calibration is unverified", "Mounting angle is unmeasured"]
        telemetry.import_recording(self.source, self.mapping, self.output)
        receipt, _ = telemetry.load_recording(self.output)
        self.assertEqual(receipt["provenance"]["limitations"], self.mapping["provenance"]["limitations"])
        self.assertEqual(receipt["qualificationStatus"], "not_qualified")
        self.mapping["provenance"]["limitations"] = []
        telemetry.import_recording(self.source, self.mapping, self.root / "empty-limitations")
        for bad in ("unmeasured", [""], [False]):
            self.mapping["provenance"]["limitations"] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                telemetry.import_recording(self.source, self.mapping, self.root / "bad-limitations")
            self.assertFalse((self.root / "bad-limitations").exists())

    def test_payload_receipt_sidecar_and_expected_hash_tampering(self):
        telemetry.import_recording(self.source, self.mapping, self.output)
        expected = sha(self.output / "reduction.json")
        for name in ("channels.npz", "reduction.json", "receipt.sha256"):
            with self.subTest(name=name):
                path = self.output / name
                before = path.read_bytes()
                path.write_bytes(before + b" ")
                try:
                    if name == "receipt.sha256":
                        path.write_text("0" * 64)
                    with self.assertRaises(ValueError):
                        telemetry.load_recording(self.output, expected)
                finally:
                    path.write_bytes(before)
        with self.assertRaisesRegex(ValueError, "expected SHA-256"):
            telemetry.load_recording(self.output, "0" * 64)

    def test_loader_hashes_the_same_payload_bytes_it_decodes(self):
        telemetry.import_recording(self.source, self.mapping, self.output)
        payload = self.output / "channels.npz"
        original_read = Path.read_bytes
        def mutate_after_read(path):
            raw = original_read(path)
            if path == payload:
                path.write_bytes(b"changed after read")
            return raw
        with patch.object(Path, "read_bytes", mutate_after_read):
            _, arrays = telemetry.load_recording(self.output)
        np.testing.assert_allclose(arrays["speed_m_s"], [10, 20, 30])
        with self.assertRaisesRegex(ValueError, "channels differ"):
            telemetry.load_recording(self.output)

    def test_loader_uses_original_reducer_receipt_with_explicit_pin(self):
        self.output.mkdir()
        np.savez_compressed(self.output / "channels.npz", t=[-.1, 0, .1], speed_m_s=[0., 1., 2.])
        receipt = dict(plan=dict(version=1, protocol="mochi.maneuverReduction/v1"), channels=["t", "speed_m_s"],
                       units=dict(t="s", speed_m_s="m/s"), recordingValid=True, quality=dict(flags=[]),
                       data="channels.npz", sha256=sha(self.output / "channels.npz"))
        (self.output / "reduction.json").write_text(json.dumps(receipt))
        with self.assertRaisesRegex(ValueError, "expected receipt"):
            telemetry.load_recording(self.output)
        _, arrays = telemetry.load_recording(self.output, sha(self.output / "reduction.json"))
        np.testing.assert_array_equal(arrays["t"], [-.1, 0, .1])

    def test_documented_cli_and_synthetic_provenance(self):
        self.mapping["provenance"] = dict(kind="synthetic", description="Synthetic verification fixture")
        config = self.root / "mapping.json"
        config.write_text(json.dumps(self.mapping))
        process = subprocess.run([sys.executable, str(ROOT / "beamng.cad/FramePipeline/telemetry_import.py"),
                                  "recording.importTelemetry", "--source", str(self.source), "--mapping", str(config),
                                  "--output", str(self.output)], text=True, capture_output=True)
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        result = json.loads(process.stdout)
        self.assertEqual(result["receiptSha256"], sha(self.output / "reduction.json"))
        self.assertEqual(result["qualificationStatus"], "not_qualified")
        self.assertEqual(telemetry.load_recording(self.output)[0]["provenance"]["kind"], "synthetic")


@unittest.skipUnless(importlib.util.find_spec("mcap"), "Install optional mcap package to exercise genuine MCAP fixtures")
class McapTelemetryImportTests(TelemetryFixture):
    def setUp(self):
        super().setUp()
        self.source = self.root / "measured.mcap"
        self.mapping.update(format="mcap-json", topic="/vehicle", time=dict(field="log_time", unit="ns"))
        self.mapping["channels"] = dict(speed_m_s=dict(field="motion.speed", unit="km/h"),
                                       yaw_rate_deg_s=dict(field="motion.yaw", unit="rad/s"))

    def write_mcap(self, rows, *, encoding="json", compression=None):
        from mcap.writer import CompressionType, Writer
        with self.source.open("wb") as stream:
            writer = Writer(stream, compression=compression or CompressionType.NONE, enable_data_crcs=True)
            writer.start(profile="")
            schema = writer.register_schema(name="vehicle.Telemetry", encoding="jsonschema",
                                            data=b'{"type":"object"}')
            topics = {}
            for topic, time, payload in rows:
                if topic not in topics:
                    topics[topic] = writer.register_channel(topic=topic, message_encoding=encoding, schema_id=schema)
                writer.add_message(channel_id=topics[topic], log_time=time, publish_time=time + 7,
                                   data=payload if isinstance(payload, bytes) else json.dumps(payload).encode())
            writer.finish()

    def test_mcap_single_topic_preserves_epoch_nanoseconds(self):
        epoch = 1_800_000_000_000_000_000
        self.write_mcap([("/vehicle", epoch, dict(motion=dict(speed=36, yaw=0))),
                         ("/vehicle", epoch + 1, dict(motion=dict(speed=72, yaw=np.pi / 2))),
                         ("/vehicle", epoch + 2, dict(motion=dict(speed=108, yaw=np.pi)))])
        telemetry.import_recording(self.source, self.mapping, self.output)
        receipt, arrays = telemetry.load_recording(self.output)
        np.testing.assert_array_equal(arrays["t"], [0, 1e-9, 2e-9])
        np.testing.assert_allclose(arrays["speed_m_s"], [10, 20, 30], rtol=0, atol=1e-13)
        np.testing.assert_allclose(arrays["yaw_rate_deg_s"], [0, 90, 180], rtol=0, atol=1e-12)
        self.assertEqual(receipt["timeBase"]["origin"], str(epoch))
        self.assertEqual(receipt["source"]["sha256"], sha(self.source))

    def test_mcap_multitopic_explicit_anchor_and_bounded_interpolation(self):
        epoch = 1_800_000_000_000_000_000
        self.mapping["channels"]["yaw_rate_deg_s"].update(topic="/gyro")
        self.mapping["maxInterpolationGap_s"] = .2
        self.write_mcap([("/gyro", epoch, dict(motion=dict(yaw=0))),
                         ("/vehicle", epoch, dict(motion=dict(speed=36))),
                         ("/vehicle", epoch + 100_000_000, dict(motion=dict(speed=72))),
                         ("/gyro", epoch + 200_000_000, dict(motion=dict(yaw=np.pi))),
                         ("/vehicle", epoch + 200_000_000, dict(motion=dict(speed=108)))])
        telemetry.import_recording(self.source, self.mapping, self.output)
        _, arrays = telemetry.load_recording(self.output)
        np.testing.assert_allclose(arrays["yaw_rate_deg_s"], [0, 90, 180], rtol=0, atol=1e-12)
        self.assertEqual(list(arrays), ["t", "speed_m_s", "yaw_rate_deg_s"])

    def test_mcap_rejects_file_order_clock_missing_topic_encoding_and_fields(self):
        cases = [([2, 1], "json", dict(motion=dict(speed=1, yaw=0)), "strictly increasing"),
                 ([1, 1], "json", dict(motion=dict(speed=1, yaw=0)), "strictly increasing"),
                 ([1, 2], "cdr", dict(motion=dict(speed=1, yaw=0)), "message_encoding=json"),
                 ([1, 2], "json", dict(motion=dict(speed=1)), "Missing JSON field"),
                 ([1, 2], "json", b'{"motion":{"speed":NaN,"yaw":0}}', "Non-finite JSON"),
                 ([1, 2], "json", b'{"motion":{"speed":1,"speed":2,"yaw":0}}', "Duplicate JSON")]
        for times, encoding, payload, error in cases:
            with self.subTest(error=error):
                self.write_mcap([("/vehicle", time, payload) for time in times], encoding=encoding)
                with self.assertRaisesRegex(ValueError, error):
                    telemetry.import_recording(self.source, self.mapping, self.output)
                self.assertFalse(self.output.exists())
        self.write_mcap([("/other", time, dict()) for time in [1,2]])
        with self.assertRaisesRegex(ValueError, "Anchor clock"):
            telemetry.import_recording(self.source, self.mapping, self.output)

    def test_mcap_rejects_interpolation_gap_and_extrapolation(self):
        self.mapping["channels"]["yaw_rate_deg_s"]["topic"] = "/gyro"
        for gap, gyro_end, message in [(None, 200_000_000, "finite number"), (.05, 200_000_000, "maxInterpolationGap"),
                                       (.2, 150_000_000, "extrapolation")]:
            with self.subTest(gap=gap, gyro_end=gyro_end):
                if gap is not None:
                    self.mapping["maxInterpolationGap_s"] = gap
                self.write_mcap([("/gyro", 0, dict(motion=dict(yaw=0))),
                                 ("/vehicle", 0, dict(motion=dict(speed=0))),
                                 ("/vehicle", 100_000_000, dict(motion=dict(speed=1))),
                                 ("/gyro", gyro_end, dict(motion=dict(yaw=1))),
                                 ("/vehicle", 200_000_000, dict(motion=dict(speed=2)))])
                with self.assertRaisesRegex(ValueError, message):
                    telemetry.import_recording(self.source, self.mapping, self.output)
                self.assertFalse(self.output.exists())

    def test_mcap_compressed_json_publish_clock_and_truncation(self):
        from mcap.writer import CompressionType
        self.mapping["time"]["field"] = "publish_time"
        self.write_mcap([("/vehicle", 1, dict(motion=dict(speed=36, yaw=0))),
                         ("/vehicle", 20_000_001, dict(motion=dict(speed=72, yaw=1)))], compression=CompressionType.ZSTD)
        telemetry.import_recording(self.source, self.mapping, self.output)
        receipt, arrays = telemetry.load_recording(self.output)
        self.assertEqual(receipt["timeBase"]["origin"], "8")
        np.testing.assert_array_equal(arrays["t"], [0, .02])
        self.source.write_bytes(self.source.read_bytes()[:50])
        with self.assertRaisesRegex(ValueError, "Invalid MCAP"):
            telemetry.import_recording(self.source, self.mapping, self.root / "truncated")


if __name__ == "__main__":
    unittest.main()
