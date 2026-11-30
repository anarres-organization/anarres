import importlib.util
import sys
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("build_paloma_panel.py")
SPEC = importlib.util.spec_from_file_location("build_paloma_panel", MODULE_PATH)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


def test_selection_is_deterministic_and_seeded() -> None:
    examples = [{"example_id": str(index), "text": f"text {index}"} for index in range(50)]
    first = MODULE.select_examples(examples, source="source", seed=11, count=8)
    repeated = MODULE.select_examples(reversed(examples), source="source", seed=11, count=8)
    different = MODULE.select_examples(examples, source="source", seed=12, count=8)
    assert first == repeated
    assert first != different
    assert len({row["example_id"] for row in first}) == 8
