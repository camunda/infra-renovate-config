"""
Tests for the herodevs.json5 versioning.
"""

import re
from pathlib import Path

import pytest

PRESET = Path(__file__).parents[4] / "herodevs.json5"


@pytest.fixture(scope="module")
def versioning() -> re.Pattern:
    regex = re.search(r'versioning: "regex:(.*)",', PRESET.read_text()).group(1)
    return re.compile(regex.replace("\\\\", "\\").replace("(?<", "(?P<"))


class TestPresetVersioning:
    """The herodevs.json5 versioning must read every NES version format."""

    @pytest.mark.parametrize(
        "version,expected",
        [
            ("3.5.17", (3, 5, 17, None)),
            ("3.5.16-spring-boot-3.5.23", (3, 5, 23, None)),
            ("1.15.12-micrometer-1.15.15", (1, 15, 15, None)),
            ("3.5.13-spring-data-jpa-3.5.16", (3, 5, 16, None)),
            ("2025.0.13-spring-data-bom-2025.0.16", (2025, 0, 16, None)),
            ("2024.0.18-reactor-2024.0.22", (2024, 0, 22, None)),
            ("2.7.18-spring-boot-2.7.21-trial", (2, 7, 21, "trial")),
        ],
    )
    def test_parses(self, versioning: re.Pattern, version: str, expected: tuple):
        match = versioning.match(version)
        assert match is not None
        parsed = (int(match["major"]), int(match["minor"]), int(match["patch"]), match["compatibility"])
        assert parsed == expected
