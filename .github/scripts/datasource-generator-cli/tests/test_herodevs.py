"""
Tests for the HeroDevs NES datasource generator.
"""

from unittest.mock import MagicMock, patch

import pytest

from sources.herodevs import (
    fetch_herodevs_nes_spring_boot,
    fetch_releases,
    is_nes,
    nes_groups,
    spring_boot_versions,
)


@pytest.fixture(autouse=True)
def credentials(monkeypatch):
    monkeypatch.setenv("ARTIFACTORY_USER", "user")
    monkeypatch.setenv("ARTIFACTORY_TOKEN", "token")


def metadata(*versions: str) -> str:
    entries = "".join(f"<version>{v}</version>" for v in versions)
    return f"<metadata><versioning><versions>{entries}</versions></versioning></metadata>"


def bom(*dependencies: tuple[str, str, str], properties: str = "") -> str:
    entries = "".join(
        f"<dependency><groupId>{g}</groupId><artifactId>{a}</artifactId><version>{v}</version></dependency>"
        for g, a, v in dependencies
    )
    return (
        '<project xmlns="http://maven.apache.org/POM/4.0.0">'
        f"<properties>{properties}</properties>"
        f"<dependencyManagement><dependencies>{entries}</dependencies></dependencyManagement>"
        "</project>"
    )


class TestIsNes:
    @pytest.mark.parametrize(
        "version",
        [
            "3.5.16-spring-boot-3.5.23",
            "1.15.12-micrometer-1.15.15",
            "3.3.16-spring-kafka-3.3.18",
            "3.5.13-spring-data-jpa-3.5.16",
            "2025.0.13-spring-data-bom-2025.0.16",
            "2024.0.18-reactor-2024.0.22",
        ],
    )
    def test_nes(self, version: str):
        assert is_nes(version)

    @pytest.mark.parametrize(
        "version", ["2.21.6", "12.10.2.jre11", "4.0.0-M2", "33.4.0-jre", "3.5.16-spring-boot-3.5.17-trial"]
    )
    def test_not_nes(self, version: str):
        assert not is_nes(version)

    @pytest.mark.parametrize("version", ["1.15.12-micrometer-1.16.0", "1.0.0-alpha-1"])
    def test_unknown_format_fails(self, version: str):
        with pytest.raises(ValueError, match="Unrecognised NES version format"):
            is_nes(version)


class TestSpringBootVersions:
    def test_keeps_nes_from_major_3(self):
        content = metadata(
            "3.5.16-spring-boot-3.5.23",
            "2.7.18-spring-boot-2.7.21-trial",
            "2.7.18-spring-boot-2.7.47",
            "3.4.13",
            "4.0.1-spring-boot-4.0.3",
            "3.2.12-spring-boot-3.2.13",
        )
        assert spring_boot_versions(content) == [
            "3.2.12-spring-boot-3.2.13",
            "3.5.16-spring-boot-3.5.23",
            "4.0.1-spring-boot-4.0.3",
        ]

    def test_unknown_format_fails(self):
        with pytest.raises(ValueError):
            spring_boot_versions(metadata("4.0.1-spring-boot-4.1.0"))


class TestNesGroups:
    def test_groups_at_nes_versions_only(self):
        content = bom(
            ("com.fasterxml.jackson", "jackson-bom", "2.21.6"),
            ("org.springframework.kafka", "spring-kafka", "${spring-kafka.version}"),
            ("io.micrometer", "micrometer-bom", "${micrometer.version}"),
            ("org.springframework.boot", "spring-boot", "${project.version}"),
            properties="<spring-kafka.version>3.3.16-spring-kafka-3.3.18</spring-kafka.version>"
            "<micrometer.version>${micrometer-base}</micrometer.version>"
            "<micrometer-base>1.15.12-micrometer-1.15.15</micrometer-base>",
        )
        assert nes_groups(content, "3.5.16-spring-boot-3.5.19") == [
            "io.micrometer",
            "org.springframework.boot",
            "org.springframework.kafka",
        ]

    def test_no_nes_version_fails(self):
        with pytest.raises(ValueError, match="manages no NES version"):
            nes_groups(bom(("com.fasterxml.jackson", "jackson-bom", "2.21.6")), "3.5.16-spring-boot-3.5.19")

    def test_unresolved_property_fails(self):
        with pytest.raises(ValueError, match="Unresolved property"):
            nes_groups(bom(("io.micrometer", "micrometer-bom", "${missing}")), "3.5.16-spring-boot-3.5.19")


class TestFetch:
    def responses(self) -> dict:
        base = "https://artifacts.camunda.com/artifactory/herodevs-nes/org/springframework/boot/spring-boot-dependencies"
        version = "3.5.16-spring-boot-3.5.23"
        pom = MagicMock(text=bom(("io.micrometer", "micrometer-bom", "1.15.12-micrometer-1.15.15")))
        pom.headers = {"Last-Modified": "Wed, 02 Dec 2026 04:05:17 GMT"}
        return {
            f"{base}/maven-metadata.xml": MagicMock(text=metadata(version, "3.5.16")),
            f"{base}/{version}/spring-boot-dependencies-{version}.pom": pom,
        }

    def test_releases_with_their_groups(self):
        responses = self.responses()
        session = MagicMock()
        session.get.side_effect = lambda url, timeout: responses[url]
        with patch("sources.herodevs.requests.Session", return_value=session):
            assert fetch_herodevs_nes_spring_boot() == {
                "releases": [
                    {
                        "version": "3.5.16-spring-boot-3.5.23",
                        "releaseTimestamp": "2026-12-02T04:05:17Z",
                        "groups": ["io.micrometer"],
                    }
                ]
            }
        assert session.get.call_count == 2

    def test_missing_credentials_fail(self, monkeypatch):
        monkeypatch.delenv("ARTIFACTORY_TOKEN")
        with pytest.raises(ValueError, match="ARTIFACTORY_USER and ARTIFACTORY_TOKEN"):
            fetch_releases()
