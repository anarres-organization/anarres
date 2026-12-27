"""The code that ran each frozen screen must stay byte for byte as its protocol bound it."""

import hashlib
import json
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


class FrozenCodeTest(unittest.TestCase):
    def test_code_matches_the_v3_and_v4_protocol_digests(self):
        for protocol in ("one-spec-screen-v3.protocol.json", "one-spec-screen-v4.protocol.json"):
            bound = json.loads((HERE / "protocols" / protocol).read_text())["code"]
            for name, digest in bound.items():
                actual = "sha256:" + hashlib.sha256((HERE / "code" / name).read_bytes()).hexdigest()
                self.assertEqual(actual, digest, f"{name} differs from {protocol}")

    def test_protocols_are_the_frozen_files(self):
        v3 = HERE / "protocols" / "one-spec-screen-v3.protocol.json"
        v4 = HERE / "protocols" / "one-spec-screen-v4.protocol.json"
        digest = lambda p: "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
        self.assertEqual(
            digest(v4), "sha256:1d236e42cf566e7e2caee858a0589a12490cc4f3a667fabf967aa4725974e492"
        )
        self.assertEqual(json.loads(v4.read_text())["companion_of"]["sha256"], digest(v3))


if __name__ == "__main__":
    unittest.main()
