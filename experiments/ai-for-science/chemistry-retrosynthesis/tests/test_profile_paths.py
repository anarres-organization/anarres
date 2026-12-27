"""Profile import and export must stay inside their declared directories."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from anarres_chemistry_adapter.cli import _export_profiles, _verify_candidate_profile
from anarres_chemistry_adapter.source import ChemistrySourceError, SealedSplitError


class ProfilePathTests(unittest.TestCase):
    def test_profile_filename_traversal_is_rejected_before_read_or_write(self) -> None:
        for filename in ("../escape.json", "/outside.json", "nested/profile.json"):
            candidate = {"profile_file": filename}
            protocol = {"candidates": {"candidate": candidate}}
            with (
                self.subTest(filename=filename),
                patch("anarres_chemistry_adapter.cli.read_json", return_value=protocol) as reader,
                patch("anarres_chemistry_adapter.cli.write_profile_input") as writer,
            ):
                with self.assertRaises(ChemistrySourceError):
                    _export_profiles(Path("study"), Path("output"), force=True)
                reader.assert_called_once_with(Path("study/PROSPECTIVE_STUDY_PROTOCOL.json"))
                reader.reset_mock()
                with self.assertRaises(ChemistrySourceError):
                    _verify_candidate_profile(Path("study"), "candidate", candidate)
                reader.assert_not_called()
                writer.assert_not_called()

    def test_profile_symlinks_cannot_escape_or_touch_sealed_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "output"
            output.mkdir()
            alias = output / "candidate.profile-input.json"
            protocol = {"candidates": {"candidate": {"profile_file": alias.name}}}
            for target, error in (
                ("outside.json", ChemistrySourceError),
                ("heldout.jsonl", SealedSplitError),
            ):
                with self.subTest(target=target):
                    alias.symlink_to(root / target)
                    with (
                        patch(
                            "anarres_chemistry_adapter.cli.read_json", side_effect=[protocol, {}]
                        ),
                        patch("anarres_chemistry_adapter.cli.write_profile_input") as writer,
                        self.assertRaises(error),
                    ):
                        _export_profiles(root, output, force=True)
                    writer.assert_not_called()
                    alias.unlink()


if __name__ == "__main__":
    unittest.main()
