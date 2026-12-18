"""Strategy C package identity and version-pin guards.

Registry package names carry the DFC major.minor line (``-dfc-v2.0``), the
SDK version comes from ``config/dfc-release.yaml``, and each connector exposes
the SDK / ontology / taxonomy pins at runtime and in registry metadata where a
registry supports it. These tests keep all of those derived from one source
and fail if a generator or manifest drifts back to a legacy name.
"""
import json
import re
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from scripts import package_identity  # noqa: E402
from scripts import schema_meta  # noqa: E402

MANIFEST = REPO / 'config' / 'dfc-release.yaml'


def _manifest() -> dict:
    return yaml.safe_load(MANIFEST.read_text(encoding='utf-8'))


def _schema() -> dict:
    return yaml.safe_load(
        (REPO / 'src' / 'dfc_business_linkml_v2_0.yaml').read_text(encoding='utf-8')
    )


def _expected_pins() -> tuple[str, str, str]:
    return (
        package_identity.sdk_version(),
        package_identity.ontology_version(),
        package_identity.taxonomy_version(),
    )


def test_package_names_include_the_dfc_major_minor_line():
    names = package_identity.package_names()
    segment = package_identity.dfc_segment()
    assert segment == 'v2.0'
    assert names == {
        'typescript': f'@siol-data/linkml-connector-dfc-{segment}',
        'ruby': f'dfc-linkml-connector-dfc-{segment}',
        'php': f'siol-data/dfc-connector-dfc-{segment}',
    }


def test_package_names_are_derived_from_the_dfc_pins():
    manifest = _manifest()
    segment = package_identity.dfc_segment(manifest)
    assert segment == 'v%s.%s' % (
        manifest['dfc_ontology_version'].split('.')[0],
        manifest['dfc_ontology_version'].split('.')[1],
    )
    # The DFC segment follows the ontology version, not the SDK version.
    assert 'dfc-v%s' % manifest['sdk_version'].replace('.', '-') not in str(
        package_identity.package_names(manifest)
    )


def test_ontology_and_taxonomy_major_minor_must_agree():
    manifest = dict(_manifest())
    manifest['dfc_ontology_version'] = '2.0.0'
    manifest['dfc_taxonomy_version'] = '2.1.0'
    with pytest.raises(package_identity.PackageIdentityError):
        package_identity.package_names(manifest)


def test_legacy_names_are_not_current_package_names():
    names = set(package_identity.package_names().values())
    assert names.isdisjoint(package_identity.LEGACY_PACKAGE_NAMES.values())


def test_schema_annotations_match_the_release_manifest():
    schema = _schema()
    assert schema_meta.ontology_version(schema) == package_identity.ontology_version()
    assert schema_meta.taxonomy_version(schema) == package_identity.taxonomy_version()


def test_typescript_manifest_identity_matches():
    names = package_identity.package_names()
    sdk = package_identity.sdk_version()
    package = json.loads(
        (REPO / 'typescript-connector' / 'package.json').read_text(encoding='utf-8')
    )
    jsr = json.loads(
        (REPO / 'typescript-connector' / 'jsr.json').read_text(encoding='utf-8')
    )
    lock = json.loads(
        (REPO / 'typescript-connector' / 'package-lock.json').read_text(encoding='utf-8')
    )
    for manifest in (package, jsr, lock):
        assert manifest['name'] == names['typescript']
    for manifest in (package, jsr, lock, lock['packages']['']):
        assert manifest['version'] == sdk


def test_generator_emits_the_same_typescript_identity():
    from scripts.generate_typescript_connector import (
        generate_package_json,
        parse_schema,
    )
    data = json.loads(generate_package_json(parse_schema(
        REPO / 'src' / 'dfc_business_linkml_v2_0.yaml'
    )))
    assert data['name'] == package_identity.package_name('typescript')
    assert data['version'] == package_identity.sdk_version()


def test_ruby_gemspec_identity_and_metadata_match():
    names = package_identity.package_names()
    sdk = package_identity.sdk_version()
    gemspec = (
        REPO / 'ruby-gem' / f'{names["ruby"]}.gemspec'
    ).read_text(encoding='utf-8')
    assert "spec.name          = '%s'" % names['ruby'] in gemspec
    assert "spec.version       = '%s'" % sdk in gemspec
    assert 'spec.metadata' in gemspec
    assert '"dfc_sdk_version" => "%s"' % sdk in gemspec
    assert '"dfc_ontology_version" => "%s"' % package_identity.ontology_version() in gemspec
    assert '"dfc_taxonomy_version" => "%s"' % package_identity.taxonomy_version() in gemspec
    # The legacy gemspec file must not linger beside the new one.
    legacy = package_identity.LEGACY_PACKAGE_NAMES['ruby'] + '.gemspec'
    assert not (REPO / 'ruby-gem' / legacy).exists(), (
        f'legacy gemspec {legacy} still present; remove it'
    )


def test_generator_emits_the_same_ruby_identity_and_metadata():
    from scripts.generate_ruby_gem import generate_gemspec, parse_schema
    schema = parse_schema(REPO / 'src' / 'dfc_business_linkml_v2_0.yaml')
    name = package_identity.package_name('ruby')
    content = generate_gemspec(schema, name)
    assert f"spec.name          = '{name}'" in content
    sdk, ontology, taxonomy = _expected_pins()
    for key, value in (
        ('dfc_sdk_version', sdk),
        ('dfc_ontology_version', ontology),
        ('dfc_taxonomy_version', taxonomy),
    ):
        assert f'"{key}" => "{value}"' in content


@pytest.mark.parametrize('path', [
    REPO / 'composer.json',
    REPO / 'php-connector' / 'composer.json',
])
def test_php_manifests_identity_and_extra_metadata_match(path: Path):
    data = json.loads(path.read_text(encoding='utf-8'))
    sdk, ontology, taxonomy = _expected_pins()
    assert data['name'] == package_identity.package_name('php')
    assert data['extra']['dfc'] == {
        'sdk_version': sdk,
        'ontology_version': ontology,
        'taxonomy_version': taxonomy,
    }


def test_generator_emits_the_same_php_identity_and_metadata():
    from scripts.generate_php_connector import (
        generate_composer_json,
        generate_root_composer_json,
        parse_schema,
    )
    schema = parse_schema(REPO / 'src' / 'dfc_business_linkml_v2_0.yaml')
    sdk, ontology, taxonomy = _expected_pins()
    for content in (generate_composer_json(schema), generate_root_composer_json(schema)):
        data = json.loads(content)
        assert data['name'] == package_identity.package_name('php')
        assert data['extra']['dfc'] == {
            'sdk_version': sdk,
            'ontology_version': ontology,
            'taxonomy_version': taxonomy,
        }


def test_typescript_version_constants_match_the_pins():
    source = (REPO / 'typescript-connector' / 'src' / 'core' / 'version.ts').read_text(
        encoding='utf-8'
    )
    sdk, ontology, taxonomy = _expected_pins()
    assert f'export const SDK_VERSION = "{sdk}";' in source
    assert f'export const ONTOLOGY_VERSION = "{ontology}";' in source
    assert f'export const TAXONOMY_VERSION = "{taxonomy}";' in source
    index = (REPO / 'typescript-connector' / 'src' / 'index.ts').read_text(
        encoding='utf-8'
    )
    assert 'SDK_VERSION, ONTOLOGY_VERSION, TAXONOMY_VERSION' in index, (
        'version constants must be exported from the package entry point'
    )


def test_ruby_version_constants_match_the_pins():
    source = (REPO / 'ruby-gem' / 'lib' / 'dfc_linkml_connector.rb').read_text(
        encoding='utf-8'
    )
    sdk, ontology, taxonomy = _expected_pins()
    assert f"VERSION = '{sdk}'" in source
    assert f"ONTOLOGY_VERSION = '{ontology}'" in source
    assert f"TAXONOMY_VERSION = '{taxonomy}'" in source


def test_php_version_constants_match_the_pins():
    source = (REPO / 'php-connector' / 'src' / 'Connector.php').read_text(
        encoding='utf-8'
    )
    sdk, ontology, taxonomy = _expected_pins()
    assert f"public const SDK_VERSION = '{sdk}';" in source
    assert f"public const ONTOLOGY_VERSION = '{ontology}';" in source
    assert f"public const TAXONOMY_VERSION = '{taxonomy}';" in source


def test_publish_workflows_use_the_strategy_c_identity():
    names = package_identity.package_names()
    jsr = (REPO / '.github' / 'workflows' / 'publish-jsr.yml').read_text(
        encoding='utf-8'
    )
    assert f"- '{names['typescript']}@*'" in jsr
    rubygems = (REPO / '.github' / 'workflows' / 'publish-rubygems.yml').read_text(
        encoding='utf-8'
    )
    assert f"gem build {names['ruby']}.gemspec" in rubygems
    assert f"gem push {names['ruby']}-*.gem" in rubygems
    assert f"/versions/{names['ruby']}.json" in rubygems
    # The old gem name must not remain as a whole token in the workflow.
    legacy = package_identity.LEGACY_PACKAGE_NAMES['ruby']
    assert not re.search(rf'(?<!-){re.escape(legacy)}(?!-dfc)', rubygems), (
        'publish-rubygems.yml still references the legacy gem name'
    )


def test_docs_publish_a_compatibility_table():
    text = (REPO / 'docs' / 'sdk-contract.md').read_text(encoding='utf-8')
    names = package_identity.package_names()
    assert 'Package lines and version pins' in text
    for package in names.values():
        assert f'`{package}`' in text
    for legacy in package_identity.LEGACY_PACKAGE_NAMES.values():
        assert f'`{legacy}`' in text, (
            'the compatibility table should name the legacy package lines'
        )
    assert 'major.minor' in text


def test_readmes_use_the_strategy_c_names():
    names = package_identity.package_names()
    ts_readme = (REPO / 'typescript-connector' / 'README.md').read_text(encoding='utf-8')
    rb_readme = (REPO / 'ruby-gem' / 'README.md').read_text(encoding='utf-8')
    php_readme = (REPO / 'php-connector' / 'README.md').read_text(encoding='utf-8')
    assert f'npx jsr add {names["typescript"]}' in ts_readme
    assert f'gem \'{names["ruby"]}\'' in rb_readme
    assert f'composer require {names["php"]}' in php_readme
