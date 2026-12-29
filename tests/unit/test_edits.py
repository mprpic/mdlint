import pytest

from mdlint.edits import safe_edits


class TestSafeEdits:
    """Tests for safe_edits()."""

    @pytest.mark.parametrize(
        ("harmful", "expected"),
        [
            ("", "abcdefgh"),
            ("a", "bcdefgh"),
            ("dh", "abcefg"),
            ("abcdefgh", ""),
        ],
    )
    def test_leaves_out_harmful_edits(self, harmful: str, expected: str) -> None:
        """Every edit is chosen except the harmful ones, in the original order."""
        chosen = safe_edits(list("abcdefgh"), lambda edits: not set(harmful) & set(edits))

        assert chosen == list(expected)

    def test_edits_that_are_only_harmful_together(self) -> None:
        """Of two edits that are safe alone but not together, the first is chosen."""
        chosen = safe_edits(list("abcd"), lambda edits: not {"b", "c"} <= set(edits))

        assert chosen == ["a", "b", "d"]

    def test_no_edits(self) -> None:
        """Nothing is checked if there is nothing to choose from."""
        assert safe_edits([], lambda edits: pytest.fail("called")) == []

    def test_few_checks_for_one_harmful_edit(self) -> None:
        """The number of checks grows with the harmful edits, not with all of them."""
        checks = []

        def is_safe(edits: list[int]) -> bool:
            checks.append(edits)
            return 700 not in edits

        assert len(safe_edits(list(range(1000)), is_safe)) == 999
        assert len(checks) <= 21
