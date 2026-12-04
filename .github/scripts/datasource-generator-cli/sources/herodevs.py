"""HeroDevs NES Spring Boot releases and the groups each one patches, read from Artifactory."""

import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import timezone
from email.utils import parsedate_to_datetime
from typing import Optional

import requests

REGISTRY_URL = "https://artifacts.camunda.com/artifactory/herodevs-nes"
BOM_PATH = "org/springframework/boot/spring-boot-dependencies"
MIN_MAJOR = 3

POM_NS = {"m": "http://maven.apache.org/POM/4.0.0"}
TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

# {oss}-{product}-{nes} on the same major.minor, e.g. 1.15.12-micrometer-1.15.15
NES_VERSION = re.compile(r"^(\d+\.\d+)\.\d+-[a-z][a-z0-9-]*-\1\.\d+$")
# Anything shaped {version}-{word}-{version} must be a NES_VERSION, so a new format fails loudly.
NES_LIKE = re.compile(r"^\d[\w.]*-[a-z][a-z0-9-]*-\d[\w.]*$")
PROPERTY = re.compile(r"\$\{([^}]+)\}")


@dataclass(frozen=True)
class NesRelease:
    """A NES Spring Boot release and the groups its BOM manages at a NES version."""

    version: str
    groups: tuple[str, ...]
    release_timestamp: Optional[str] = None

    def to_dict(self) -> dict:
        result = {"version": self.version}
        if self.release_timestamp:
            result["releaseTimestamp"] = self.release_timestamp
        # Not a Renovate field (Renovate drops it); read by .github/scripts/herodevs-preset/sync.py.
        result["groups"] = list(self.groups)
        return result


def version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version))


def is_nes(version: str) -> bool:
    """Whether version is a NES build; raises on a NES-like version of unknown format."""
    if not NES_LIKE.match(version):
        return False
    if not NES_VERSION.match(version):
        raise ValueError(f"Unrecognised NES version format: {version}")
    return True


def spring_boot_versions(metadata: str) -> list[str]:
    """NES versions in spring-boot-dependencies' maven-metadata.xml from MIN_MAJOR up, oldest first."""
    versions = []
    for element in ET.fromstring(metadata).findall("versioning/versions/version"):
        version = (element.text or "").strip()
        major = re.match(r"(\d+)\.", version)
        if major and int(major.group(1)) >= MIN_MAJOR and is_nes(version):
            versions.append(version)
    return sorted(versions, key=version_key)


def resolve(value: str, properties: dict) -> str:
    """Expand ${...} properties, failing on any left unresolved."""
    for _ in range(10):
        expanded = PROPERTY.sub(lambda m: properties.get(m.group(1), m.group(0)), value)
        if expanded == value:
            break
        value = expanded
    if "${" in value:
        raise ValueError(f"Unresolved property in {value}")
    return value.strip()


def nes_groups(pom: str, version: str) -> list[str]:
    """Groups the BOM manages at a NES version, including those of imported BOMs."""
    root = ET.fromstring(pom)
    properties = {el.tag.split("}")[-1]: (el.text or "").strip() for el in root.findall("m:properties/*", POM_NS)}
    properties["project.version"] = version

    groups = set()
    for dependency in root.findall("m:dependencyManagement/m:dependencies/m:dependency", POM_NS):
        if is_nes(resolve(dependency.findtext("m:version", "", POM_NS), properties)):
            groups.add(resolve(dependency.findtext("m:groupId", "", POM_NS), properties))

    if not groups:
        raise ValueError(f"spring-boot-dependencies {version} manages no NES version")
    return sorted(groups)


def last_modified(response: requests.Response) -> Optional[str]:
    header = response.headers.get("Last-Modified")
    if not header:
        return None
    return parsedate_to_datetime(header).astimezone(timezone.utc).strftime(TIMESTAMP_FORMAT)


def get(session: requests.Session, path: str) -> requests.Response:
    response = session.get(f"{REGISTRY_URL}/{path}", timeout=60)
    response.raise_for_status()
    return response


def fetch_releases() -> list[NesRelease]:
    """Every NES Spring Boot release from MIN_MAJOR up, failing rather than returning a partial list."""
    user, token = os.environ.get("ARTIFACTORY_USER"), os.environ.get("ARTIFACTORY_TOKEN")
    if not user or not token:
        raise ValueError("ARTIFACTORY_USER and ARTIFACTORY_TOKEN must be set")
    session = requests.Session()
    session.auth = (user, token)

    releases = []
    for version in spring_boot_versions(get(session, f"{BOM_PATH}/maven-metadata.xml").text):
        response = get(session, f"{BOM_PATH}/{version}/spring-boot-dependencies-{version}.pom")
        releases.append(NesRelease(version, tuple(nes_groups(response.text, version)), last_modified(response)))

    if not releases:
        raise ValueError("No NES Spring Boot release found")
    return releases


def fetch_herodevs_nes_spring_boot() -> dict:
    return {"releases": [release.to_dict() for release in fetch_releases()]}
