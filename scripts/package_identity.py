"""Strategy C package identity derived from ``config/dfc-release.yaml``.

A connector's registry identity is versioned by the DFC major.minor line it
implements, for example ``@siol-data/linkml-connector-dfc-v2.0`` or
``siol-data/dfc-connector-dfc-v2.0``. A breaking DFC 3.0 release must not
reuse a registry name whose latest version 2.x consumers already depend on, so
the DFC line is part of the package name rather than only its version number.

The rule is derived once here so the generators, the release script and the
guard tests cannot disagree:

- the ``v{major}.{minor}`` segment comes from ``dfc_ontology_version``;
- ``dfc_taxonomy_version`` must share that major.minor, because a DFC release
  line cannot be named coherently when its handles live on two different lines.

The legacy package names (used up to SDK 2.1.0) are kept only so guard tests
can assert that new manifests do not fall back to them.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST = REPO / "config" / "dfc-release.yaml"

SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")

# Package names published through SDK 2.1.0. New releases use the DFC-line
# names from package_names(); these must not reappear in generated manifests.
LEGACY_PACKAGE_NAMES = {
    "typescript": "@siol-data/linkml-connector",
    "ruby": "dfc-linkml-connector",
    "php": "siol-data/dfc-connector",
}


class PackageIdentityError(ValueError):
    """Raised when the release manifest cannot name a coherent package line."""


def load_manifest(path: str | Path | None = None) -> dict[str, Any]:
    manifest_path = Path(path) if path is not None else DEFAULT_MANIFEST
    if not manifest_path.is_file():
        raise PackageIdentityError(f"release manifest not found: {manifest_path}")
    data = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise PackageIdentityError(
            f"release manifest is not a mapping: {manifest_path}"
        )
    return data


def semver_parts(version: Any, field: str) -> tuple[int, int, int]:
    match = SEMVER.match(str(version).strip()) if version is not None else None
    if not match:
        raise PackageIdentityError(
            f"{field} {version!r} is not X.Y.Z; fix config/dfc-release.yaml"
        )
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def dfc_segment(manifest: dict[str, Any] | None = None) -> str:
    """The ``v{major}.{minor}`` segment in every Strategy C package name.

    Refuses to name a package when ontology and taxonomy disagree on their
    major.minor version: both pins define the same DFC release line.
    """
    manifest = manifest if manifest is not None else load_manifest()
    ontology = manifest.get("dfc_ontology_version")
    taxonomy = manifest.get("dfc_taxonomy_version")
    onto = semver_parts(ontology, "dfc_ontology_version")
    tax = semver_parts(taxonomy, "dfc_taxonomy_version")
    if onto[:2] != tax[:2]:
        raise PackageIdentityError(
            f"dfc_ontology_version ({ontology}) and dfc_taxonomy_version "
            f"({taxonomy}) disagree on major.minor; a DFC package line can "
            "only name one DFC version"
        )
    return f"v{onto[0]}.{onto[1]}"


def package_names(manifest: dict[str, Any] | None = None) -> dict[str, str]:
    """The three registry package names for the current DFC line."""
    segment = dfc_segment(manifest)
    return {
        "typescript": f"@siol-data/linkml-connector-dfc-{segment}",
        "ruby": f"dfc-linkml-connector-dfc-{segment}",
        "php": f"siol-data/dfc-connector-dfc-{segment}",
    }


def package_name(language: str, manifest: dict[str, Any] | None = None) -> str:
    names = package_names(manifest)
    if language not in names:
        raise PackageIdentityError(f"unknown connector language {language!r}")
    return names[language]


def sdk_version(manifest: dict[str, Any] | None = None) -> str:
    manifest = manifest if manifest is not None else load_manifest()
    version = manifest.get("sdk_version")
    semver_parts(version, "sdk_version")
    return str(version)


def ontology_version(manifest: dict[str, Any] | None = None) -> str:
    manifest = manifest if manifest is not None else load_manifest()
    version = manifest.get("dfc_ontology_version")
    semver_parts(version, "dfc_ontology_version")
    return str(version)


def taxonomy_version(manifest: dict[str, Any] | None = None) -> str:
    manifest = manifest if manifest is not None else load_manifest()
    version = manifest.get("dfc_taxonomy_version")
    semver_parts(version, "dfc_taxonomy_version")
    return str(version)
