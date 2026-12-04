"""
Tests for the herodevs.json5 package list sync.
"""

import json
from pathlib import Path

import pytest

from sync import BEGIN, END, current_groups, group_prefixes, latest_per_line, main, render

REPOSITORY_PRESET = Path(__file__).parents[4] / "herodevs.json5"

PRESET = f"""{{
  packageRules: [
    {{
      matchPackageNames: [
        {BEGIN}
        "/^org\\\\.springframework(\\\\..+)?:/",
        {END}
      ],
    }},
  ],
}}
"""


def release(version: str, *groups: str) -> dict:
    return {"version": version, "groups": list(groups)}


class TestLatestPerLine:
    def test_newest_of_each_line(self):
        releases = [
            release("3.4.13-spring-boot-3.4.27"),
            release("3.5.16-spring-boot-3.5.9"),
            release("3.5.16-spring-boot-3.5.23"),
            release("3.4.13-spring-boot-3.4.26"),
        ]
        assert [r["version"] for r in latest_per_line(releases)] == [
            "3.4.13-spring-boot-3.4.27",
            "3.5.16-spring-boot-3.5.23",
        ]


class TestGroupPrefixes:
    def test_parent_groups_cover_subgroups(self):
        groups = ["org.springframework.boot", "io.micrometer", "org.springframework", "org.springframework.data"]
        assert group_prefixes(groups) == ["io.micrometer", "org.springframework"]

    def test_sibling_prefix_is_not_a_parent(self):
        assert group_prefixes(["io.micrometer", "io.micrometerx"]) == ["io.micrometer", "io.micrometerx"]


class TestRender:
    def test_replaces_only_the_generated_block(self):
        rendered = render(PRESET, ["io.micrometer", "org.springframework"])
        assert current_groups(rendered) == ["io.micrometer", "org.springframework"]
        assert '        "/^io\\\\.micrometer(\\\\..+)?:/",\n' in rendered
        assert render(rendered, ["io.micrometer", "org.springframework"]) == rendered
        assert rendered.replace('        "/^io\\\\.micrometer(\\\\..+)?:/",\n', "") == PRESET

    def test_missing_markers_fail(self):
        with pytest.raises(ValueError, match="BEGIN generated"):
            render("{}", ["io.micrometer"])


class TestMain:
    def run(self, tmp_path, monkeypatch, releases: list[dict]) -> tuple[str, str]:
        datasource = tmp_path / "herodevs-nes-spring-boot.json"
        datasource.write_text(json.dumps({"releases": releases}))
        preset = tmp_path / "herodevs.json5"
        preset.write_text(PRESET)
        summary = tmp_path / "summary.md"
        monkeypatch.setattr(
            "sys.argv",
            ["sync.py", "--datasource", str(datasource), "--preset", str(preset), "--summary", str(summary)],
        )
        assert main() == 0
        return preset.read_text(), summary.read_text()

    def test_adds_groups_of_latest_releases(self, tmp_path, monkeypatch):
        preset, summary = self.run(
            tmp_path,
            monkeypatch,
            [
                release("3.5.16-spring-boot-3.5.22", "org.springframework", "io.projectreactor"),
                release("3.5.16-spring-boot-3.5.23", "org.springframework", "io.micrometer"),
            ],
        )
        assert current_groups(preset) == ["io.micrometer", "org.springframework"]
        assert "Added: io.micrometer\n" in summary
        assert "io.projectreactor" not in summary

    def test_removes_groups(self, tmp_path, monkeypatch):
        preset, summary = self.run(tmp_path, monkeypatch, [release("3.5.16-spring-boot-3.5.23", "io.micrometer")])
        assert current_groups(preset) == ["io.micrometer"]
        assert "Removed: org.springframework\n" in summary

    def test_unchanged(self, tmp_path, monkeypatch):
        preset, summary = self.run(tmp_path, monkeypatch, [release("3.5.16-spring-boot-3.5.23", "org.springframework")])
        assert preset == PRESET
        assert "Added: none\n\nRemoved: none\n" in summary


def test_repository_preset_has_a_generated_block():
    groups = current_groups(REPOSITORY_PRESET.read_text())
    assert groups and groups == group_prefixes(groups)
