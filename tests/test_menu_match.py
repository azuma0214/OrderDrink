import json
from pathlib import Path

import pytest

from adapters.menu_match import MenuMatcher, normalize_menu_name
from core.types import MenuCandidate


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = json.loads(
    (Path(__file__).parent / "fixtures" / "menu_match_cases.json").read_text(encoding="utf-8-sig")
)
MENU = json.loads((ROOT / "menu.json").read_text(encoding="utf-8-sig"))


@pytest.mark.parametrize("case", FIXTURES, ids=lambda case: case["id"])
def test_menu_lookup_fixtures(case):
    matcher = MenuMatcher(MENU, enable_embeddings=False)
    result = matcher.resolve(case["query"])

    assert (result.item_id if result else None) == case["item_id"]
    actual_ids = [candidate.item_id for candidate in result.candidates] if result else []
    if case["method"] == "fuzzy":
        assert actual_ids[:len(case["candidate_ids"])] == case["candidate_ids"]
        assert result.needs_confirmation
    else:
        assert actual_ids == case["candidate_ids"]
    assert (result.method if result else None) == case["method"]
    if case["item_id"] is None and case["candidate_ids"]:
        assert result.needs_confirmation is True
        assert result.item_id is None


def test_every_canonical_name_and_alias_has_an_exact_path():
    matcher = MenuMatcher(MENU, enable_embeddings=False)
    for item in MENU["items"]:
        for name in [item["name"], *(item.get("aliases") or [])]:
            result = matcher.resolve(name)
            assert result is not None, name
            assert result.item_id == item["id"], name
            assert result.method == "exact", name


def test_normalization_folds_width_case_space_and_punctuation():
    assert normalize_menu_name(" ＡBC，四季春！ ") == "abc四季春"


def test_duplicate_alias_stays_ambiguous_and_has_no_item_id():
    menu = {
        "items": [
            {"id": "A01", "name": "飲料甲", "aliases": ["共用別名"], "sizes": {"M": 1, "L": 2}},
            {"id": "B01", "name": "飲料乙", "aliases": ["共用別名"], "sizes": {"M": 1, "L": 2}},
        ]
    }
    result = MenuMatcher(menu, enable_embeddings=False).resolve("共用別名")

    assert result is not None
    assert result.item_id is None
    assert result.method == "ambiguous_exact"
    assert [candidate.item_id for candidate in result.candidates] == ["A01", "B01"]


def test_candidate_restriction_only_uses_supplied_menu_ids():
    matcher = MenuMatcher(MENU, enable_embeddings=False)
    supplied = [MenuCandidate(item_id="TE04", name="黃金烏龍", aliases=("烏龍",))]
    result = matcher.resolve("四季春", candidates=supplied)
    assert result is None
