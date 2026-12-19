"""Guards the default versions embedded by the generated vocabulary loaders.

Ontology and taxonomy versions move independently (`schema_meta`). The Ruby
VocabularyLoader used to default `ontology_version` to the *taxonomy* version,
masked because both pins were 2.0.0; TypeScript had the same swap. This pins
that each default comes from its own schema annotation.
"""
from scripts.generate_ruby_gem import (
    generate_vocabulary_loader as generate_ruby_vocabulary_loader,
)
from scripts.generate_typescript_connector import (
    generate_vocabulary_loader as generate_ts_vocabulary_loader,
)

SCHEMA = {
    'ontology_version': '2.0.0',
    'taxonomy_version': '2.1.0',
    'enums': {},
}


def test_ruby_vocabulary_loader_defaults():
    code = generate_ruby_vocabulary_loader(SCHEMA)
    assert 'taxonomy_version: "2.1.0", ontology_version: "2.0.0"' in code
    assert '__TAXONOMY_VERSION__' not in code
    assert '__ONTOLOGY_VERSION__' not in code


def test_typescript_vocabulary_loader_defaults():
    code = generate_ts_vocabulary_loader(SCHEMA)
    assert (
        'taxonomyVersion: string = "2.1.0", ontologyVersion: string = "2.0.0"'
        in code
    )
