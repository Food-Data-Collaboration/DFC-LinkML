#!/usr/bin/env python3
"""
OWL to LinkML Converter.

Converts OWL/RDF ontologies to LinkML schemas. Can be used with DFC ontologies
or generic OWL ontologies.

Usage:
    python3 owl2linkml.py --ontology-url URL --output schema.yaml

    # Use DFC config for DFC ontology
    python3 owl2linkml.py --config config/dfc-default.yaml --ontology-version 2.0.0

    # Generic OWL conversion
    python3 owl2linkml.py --ontology-url https://example.com/ontology.rdf --output my-schema.yaml

Options:
    --config          Path to YAML config file (optional)
    --ontology-url    Direct URL to OWL/RDF ontology
    --technical-url   URL to technical/imports ontology
    --ontology-version  Version string for URL generation
    --taxonomy-version  Version string for taxonomy enum URLs
    --output          Output file path
"""

import argparse
import json
import logging
import re
import sys
import urllib.request
from pathlib import Path
from typing import Optional

import click
import yaml
from rdflib import Graph, Namespace, URIRef
from rdflib.namespace import OWL, RDF, RDFS, SKOS

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

SCHEMA_BASE = "https://example.org/ontology"

DEFAULT_SKIP_CLASSES = {
    "Thing",
    "Entity",
    "topObjectProperty",
    "topDataProperty",
    "topAnnotationProperty",
}

DEFAULT_SKIP_PROPERTIES = {
    "topObjectProperty",
    "topDataProperty",
    "topAnnotationProperty",
    "deprecated",
    "versionInfo",
    "isDefinedBy",
    "seeAlso",
    "label",
    "comment",
}

DTYPE_MAP = {
    "http://www.w3.org/2001/XMLSchema#string": "string",
    "http://www.w3.org/2001/XMLSchema#integer": "integer",
    "http://www.w3.org/2001/XMLSchema#int": "integer",
    "http://www.w3.org/2001/XMLSchema#float": "float",
    "http://www.w3.org/2001/XMLSchema#double": "float",
    "http://www.w3.org/2001/XMLSchema#boolean": "boolean",
    "http://www.w3.org/2001/XMLSchema#date": "date",
    "http://www.w3.org/2001/XMLSchema#dateTime": "datetime",
    "http://www.w3.org/2001/XMLSchema#anyURI": "uri",
    "http://www.w3.org/2001/XMLSchema#NCName": "string",
    "http://www.w3.org/2001/XMLSchema#ID": "string",
    "http://www.w3.org/2001/XMLSchema#anyType": "string",
    "http://www.w3.org/2000/01/rdf-schema#Literal": "string",
}


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Convert OWL/RDF ontology to LinkML schema.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--config",
        "-c",
        help="Path to YAML config file with ontology-specific settings.",
    )
    parser.add_argument(
        "--ontology-url",
        help="Full URL to OWL/RDF ontology.",
    )
    parser.add_argument(
        "--technical-url",
        help="Full URL to Technical/imports ontology.",
    )
    parser.add_argument(
        "--ontology-version",
        default="1.0.0",
        help="Version string (used in default URL generation). Default: 1.0.0",
    )
    parser.add_argument(
        "--taxonomy-version",
        help="Version for taxonomy enum URLs. Defaults to ontology version.",
    )
    parser.add_argument(
        "--output",
        "-o",
        help="Output file path.",
    )
    parser.add_argument(
        "--no-download",
        action="store_true",
        help="Use cached local file instead of downloading.",
    )
    parser.add_argument(
        "--input-file",
        help="Path to local OWL file (for offline use).",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose output.",
    )
    return parser.parse_args(argv)


def get_ontology_url(version: str, custom_url: Optional[str]) -> str:
    """Build versioned ontology URL.

    Uses .rdf format (standard RDF/XML) instead of .owl (OWL/XML)
    because rdflib cannot parse the OWL/XML IRI element format.
    """
    if custom_url:
        return custom_url
    return f"https://w3id.org/dfc/ontology/v{version}/src/DFC_BusinessOntology.rdf"


def get_technical_url(version: str, custom_url: Optional[str]) -> str:
    """Build versioned technical ontology URL.

    Uses .rdf format for rdflib compatibility.
    """
    if custom_url:
        return custom_url
    return f"https://w3id.org/dfc/ontology/v{version}/src/DFC_TechnicalOntology.rdf"


def get_fullmodel_url(version: str, custom_url: Optional[str]) -> str:
    """Build versioned full model URL (includes business + technical)."""
    if custom_url:
        return custom_url
    return f"https://w3id.org/dfc/ontology/v{version}/src/DFC_FullModel.rdf"


def load_ontology(
    ontology_url: str,
    technical_url: Optional[str] = None,
    local_file: Optional[str] = None,
) -> Graph:
    """Load OWL ontology and optionally merge with technical ontology."""
    g = Graph()

    if local_file and Path(local_file).exists():
        logger.info(f"Loading from local file: {local_file}")
        g.parse(local_file, format="xml")
    else:
        logger.info(f"Downloading ontology from: {ontology_url}")
        g.parse(ontology_url, format="xml")

    if technical_url:
        logger.info(f"Loading technical ontology from: {technical_url}")
        try:
            g.parse(technical_url, format="xml")
        except Exception as e:
            logger.warning(f"Could not load technical ontology: {e}")

    logger.info(f"Loaded {len(g)} triples")
    return g


def get_classes(g: Graph, skip_classes: set[str] = None) -> set[str]:
    """Extract all class IRIs from the ontology."""
    if skip_classes is None:
        skip_classes = DEFAULT_SKIP_CLASSES
    classes = set()
    for s in g.subjects(RDF.type, OWL.Class):
        local = _local_name(s)
        if local and local not in skip_classes and not local.startswith("_"):
            classes.add(local)
    return classes


def get_data_properties(g: Graph, skip_properties: set[str] = None) -> dict[str, dict]:
    """Extract data properties with their domains and ranges."""
    if skip_properties is None:
        skip_properties = DEFAULT_SKIP_PROPERTIES
    props = {}
    for prop in g.subjects(RDF.type, OWL.DatatypeProperty):
        name = _local_name(prop)
        if not name or name in skip_properties:
            continue

        domains = _get_domains(g, prop, OWL.DatatypeProperty)
        ranges = _get_ranges(g, prop, OWL.DatatypeProperty)
        description = _get_description(g, prop)

        props[name] = {
            "domain": domains,
            "range": ranges[0] if len(ranges) == 1 else "string",
            "description": description or f"Data property from OWL: {name}",
            "namespace": _namespace_of(prop),
        }
        if _is_deprecated(g, prop):
            props[name]["deprecated"] = True
    return props


def get_object_properties(g: Graph, skip_properties: set[str] = None, skip_classes: set[str] = None) -> dict[str, dict]:
    """Extract object properties with their domains and ranges."""
    if skip_properties is None:
        skip_properties = DEFAULT_SKIP_PROPERTIES
    if skip_classes is None:
        skip_classes = DEFAULT_SKIP_CLASSES
    props = {}
    for prop in g.subjects(RDF.type, OWL.ObjectProperty):
        name = _local_name(prop)
        if not name or name in skip_properties:
            continue

        domains = _get_domains(g, prop, OWL.ObjectProperty)
        ranges = _get_object_ranges(g, prop, skip_classes)
        description = _get_description(g, prop)

        props[name] = {
            "domain": domains,
            "range": ranges[0] if len(ranges) == 1 else "string",
            "description": description or f"Object property from OWL: {name}",
            "namespace": _namespace_of(prop),
        }
        if _is_deprecated(g, prop):
            props[name]["deprecated"] = True
    return props


def get_subclass_relations(g: Graph, skip_classes: set[str] = None,
                           known_classes: set[str] = None) -> dict[str, str]:
    """Extract direct subclass relations.

    Handles both plain superclass IRIs and anonymous
    ``owl:intersectionOf`` superclasses of the form
    ``Class ⊓ Restriction...`` (e.g. Price is a QuantitativeValue this
    way): when exactly one intersection member is a known, non-skipped
    class, it is recorded as the parent. Direct URI parents always win so
    the result is deterministic regardless of triple order. Members that
    are not real classes (e.g. the ``DFC_BusinessOntology_Characteristic``
    union artefact) are ignored rather than recorded as dangling parents.
    """
    if skip_classes is None:
        skip_classes = DEFAULT_SKIP_CLASSES
    if known_classes is None:
        known_classes = get_classes(g, skip_classes)
    relations = {}
    deferred: list = []
    for sub_cls, super_cls in g.subject_objects(RDFS.subClassOf):
        sub_name = _local_name(sub_cls)
        if not sub_name or sub_name in skip_classes:
            continue
        if isinstance(super_cls, URIRef):
            super_name = _local_name(super_cls)
            if super_name and super_name not in skip_classes:
                relations[sub_name] = super_name
        else:
            deferred.append((sub_name, super_cls))
    for sub_name, super_cls in deferred:
        if sub_name in relations:
            continue
        inter = _get_property(g, super_cls, OWL.intersectionOf)
        if inter is None:
            continue
        named = [n for n in (_local_name(x) for x in g.items(inter))
                 if n and n not in skip_classes and n in known_classes]
        if len(named) == 1:
            relations[sub_name] = named[0]
        elif len(named) > 1:
            logger.warning(
                f"Ambiguous intersectionOf parent for {sub_name}: {named}; "
                f"skipping")
    return relations


def _local_name(iri: URIRef) -> Optional[str]:
    """Extract local name from IRI."""
    if isinstance(iri, URIRef):
        iri_str = str(iri)
        if "#" in iri_str:
            return iri_str.split("#")[-1]
        elif "/" in iri_str:
            return iri_str.split("/")[-1]
    return None


def _namespace_of(iri: URIRef) -> str:
    """Extract the namespace base of an IRI (includes trailing # or /)."""
    iri_str = str(iri)
    if "#" in iri_str:
        return iri_str.split("#")[0] + "#"
    if "/" in iri_str:
        return iri_str.rsplit("/", 1)[0] + "/"
    return iri_str


def _get_domains(
    g: Graph, prop: URIRef, prop_type: URIRef
) -> list[str]:
    """Get domain classes for a property."""
    domains = []
    for domain_uri in g.objects(prop, RDFS.domain):
        classes = _extract_classes_from_domain(g, domain_uri)
        domains.extend(classes)
    return sorted(set(domains))


def _extract_classes_from_domain(g: Graph, domain_node) -> list[str]:
    """Extract classes from a domain expression (handles unionOf)."""
    classes = []

    if isinstance(domain_node, URIRef):
        name = _local_name(domain_node)
        if name:
            classes.append(name)
    elif (union_of := _get_property(g, domain_node, OWL.unionOf)):
        for item in g.items(union_of):
            name = _local_name(item)
            if name:
                classes.append(name)
    elif (intersection_of := _get_property(g, domain_node, OWL.intersectionOf)):
        for item in g.items(intersection_of):
            name = _local_name(item)
            if name:
                classes.append(name)

    return classes


def _get_ranges(g: Graph, prop: URIRef, prop_type: URIRef) -> list[str]:
    """Get range datatypes for a data property."""
    ranges = []
    for range_node in g.objects(prop, RDFS.range):
        dtype = _resolve_datatype(range_node)
        if dtype:
            ranges.append(dtype)
    return list(set(ranges)) or ["string"]


def _get_object_ranges(g: Graph, prop: URIRef, skip_classes: set[str] = None) -> list[str]:
    """Get range classes for an object property."""
    if skip_classes is None:
        skip_classes = DEFAULT_SKIP_CLASSES
    ranges = []
    for range_node in g.objects(prop, RDFS.range):
        if isinstance(range_node, URIRef):
            name = _local_name(range_node)
            if name and name not in skip_classes:
                ranges.append(name)
        elif (union_of := _get_property(g, range_node, OWL.unionOf)):
            for item in g.items(union_of):
                name = _local_name(item)
                if name and name not in skip_classes:
                    ranges.append(name)
    if not ranges:
        # The DFC ontology expresses most object ranges via owl:Restriction
        # (onProperty + allValuesFrom/someValuesFrom) instead of rdfs:range.
        ranges = _get_restriction_ranges(g, prop, skip_classes)
    return list(set(ranges)) or ["string"]


def _get_restriction_ranges(g: Graph, prop: URIRef, skip_classes: set[str]) -> list[str]:
    """Get range classes from owl:Restriction allValuesFrom/someValuesFrom."""
    ranges = []
    for restriction in g.subjects(OWL.onProperty, prop):
        if (restriction, RDF.type, OWL.Restriction) not in g:
            continue
        for pred in (OWL.allValuesFrom, OWL.someValuesFrom):
            node = _get_property(g, restriction, pred)
            if node is None:
                continue
            if isinstance(node, URIRef):
                name = _local_name(node)
                if name and name not in skip_classes:
                    ranges.append(name)
            elif (union_of := _get_property(g, node, OWL.unionOf)):
                for item in g.items(union_of):
                    name = _local_name(item)
                    if name and name not in skip_classes:
                        ranges.append(name)
    return list(set(ranges))


def _resolve_datatype(range_node) -> Optional[str]:
    """Resolve datatype IRI to LinkML type."""
    if isinstance(range_node, URIRef):
        iri_str = str(range_node)
        if iri_str in DTYPE_MAP:
            return DTYPE_MAP[iri_str]
        if "XSD" in iri_str or "xsd" in iri_str:
            for xsd_key, linkml_type in DTYPE_MAP.items():
                if xsd_key in iri_str:
                    return linkml_type
    return None


def _get_description(g: Graph, entity: URIRef) -> Optional[str]:
    """Get rdfs:comment or skos:definition annotation."""
    for comment in g.objects(entity, RDFS.comment):
        return str(comment)
    return None


def _is_deprecated(g: Graph, entity: URIRef) -> bool:
    """True when the entity carries owl:deprecated.

    The DFC ontology annotates 8 subjects this way (Enterprise and seven
    properties). The annotation was previously unreachable because
    `deprecated` is in the default skip list -- that list is about not
    emitting an OWL *property* called `deprecated`, which is a different
    thing from reading the annotation off a class or property.
    """
    for value in g.objects(entity, OWL.deprecated):
        # The ontology uses xsd:boolean true; some annotations are present
        # but empty, which still means "deprecated".
        if value is None:
            return True
        if str(value).strip().lower() in ("", "true", "1"):
            return True
    return False


def get_deprecated_classes(g: Graph, skip_classes: set[str] = None) -> set[str]:
    """Classes carrying owl:deprecated, by local name."""
    if skip_classes is None:
        skip_classes = DEFAULT_SKIP_CLASSES
    out: set[str] = set()
    for cls in g.subjects(RDF.type, OWL.Class):
        name = _local_name(cls)
        if not name or name in skip_classes:
            continue
        if _is_deprecated(g, cls):
            out.add(name)
    return out


# OWL cardinality facets. `cardinality` is exact, `minCardinality`/`maxCardinality`
# are bounds, and `qualifiedCardinality` is exact-but-with-a-range -- all four are
# singleton assertions in DFC, so all four map onto min=1 plus, where the facet is
# an upper bound, max=1.
_CARDINALITY_FACETS = {
    OWL.cardinality: ("minimum_cardinality", "maximum_cardinality"),
    OWL.minCardinality: ("minimum_cardinality", None),
    OWL.maxCardinality: (None, "maximum_cardinality"),
    OWL.qualifiedCardinality: ("minimum_cardinality", "maximum_cardinality"),
}


def get_cardinality_restrictions(g: Graph, skip_classes: set[str] = None) -> dict:
    """Class-scoped cardinality restrictions, as {class: {property: {min?, max?}}}.

    The DFC ontology states multiplicity on 43 class restrictions, and every one
    of them is a singleton (`owl:cardinality 1`, `owl:minCardinality 1`, or
    `owl:qualifiedCardinality 1`). Nothing anywhere states `owl:maxCardinality`,
    so this function can only ever return min/max of 1 -- see
    `docs/concepts/cardinality.md` for why that is enough to fix the generated
    shape but not to derive it.

    Restricted to named classes: an anonymous restriction node (the subject of the
    `rdfs:subClassOf`) is never a class we emit, and a restriction whose subject
    is a blank node belongs to an intersection we do not model.
    """
    if skip_classes is None:
        skip_classes = DEFAULT_SKIP_CLASSES
    out: dict = {}
    for subject, restriction in g.subject_objects(RDFS.subClassOf):
        if not isinstance(subject, URIRef):
            continue
        class_name = _local_name(subject)
        if not class_name or class_name in skip_classes:
            continue
        on_property = g.value(restriction, OWL.onProperty)
        prop_name = _local_name(on_property) if on_property else None
        if not prop_name:
            continue
        for facet, (min_key, max_key) in _CARDINALITY_FACETS.items():
            value = g.value(restriction, facet)
            if value is None:
                continue
            try:
                n = int(value)
            except (TypeError, ValueError):
                continue
            entry = out.setdefault(class_name, {}).setdefault(prop_name, {})
            if min_key:
                entry[min_key] = n
            if max_key:
                entry[max_key] = n
            break
    return out


def get_functional_properties(g: Graph, skip_properties: set[str] = None) -> set[str]:
    """Properties declared owl:FunctionalProperty, i.e. at most one value.

    A property characteristic, not a class restriction: it holds for the property
    wherever it is used, so it becomes a slot-level `maximum_cardinality: 1`
    rather than a class-scoped `slot_usage` entry.
    """
    if skip_properties is None:
        skip_properties = DEFAULT_SKIP_PROPERTIES
    out: set[str] = set()
    for prop in g.subjects(RDF.type, OWL.FunctionalProperty):
        name = _local_name(prop)
        if name and name not in skip_properties:
            out.add(name)
    return out


def _to_curie(iri: URIRef, prefixes: dict[str, str]) -> str:
    """Shorten an IRI to a CURIE where a prefix matches, else return it whole.

    Needed because the vCard targets share local names with their DFC
    counterparts: vcard:Agent and dfc-b:Agent both local-name to "Agent",
    so keeping only the local name makes the two indistinguishable.
    """
    iri_str = str(iri)
    # Longest prefix first, so a specific prefix wins over a shorter one.
    for prefix in sorted(prefixes, key=len, reverse=True):
        base = prefixes[prefix]
        if base and iri_str.startswith(base):
            return f"{prefix}:{iri_str[len(base):]}"
    return iri_str


def get_equivalences(
    g: Graph, skip_classes: set[str] = None, prefixes: dict[str, str] = None,
    known_class_iris: set[str] = None, deprecated: set[str] = None,
) -> dict[str, str]:
    """Map each schema class to the CURIE it is owl:equivalentClass to.

    owl:equivalentClass is symmetric, so the graph holds each pair from both
    directions, and the vCard alignments are asserted *from the vCard side*:
    the subject is `vcard:Agent`, the object is `dfc-b:Agent`.

    Membership is decided on the **full IRI**, never the local name.
    `vcard:Agent` and `dfc-b:Agent` both local-name to "Agent", so a
    local-name test makes both sides look like schema classes and drops the
    assertion. That bug cost three of the four mappings before it was caught.

    For each pair, whichever side is a schema class becomes the key. When
    both sides are (Enterprise ~ Organization) only the deprecated side is a
    replacement, so the non-deprecated side is not recorded as one.

    The DFC v2.0.0 ontology yields:

      dfc-b:Agent        -> vcard:Agent
      dfc-b:Organization -> vcard:Organization
      dfc-b:Person       -> vcard:Individual
      dfc-b:Enterprise   -> dfc-b:Organization   (the deprecation replacement)
    """
    if skip_classes is None:
        skip_classes = DEFAULT_SKIP_CLASSES
    if prefixes is None:
        prefixes = {}
    if deprecated is None:
        deprecated = set()
    if known_class_iris is None:
        known_class_iris = {
            str(s) for s in g.subjects(RDF.type, OWL.Class)
            if _local_name(s) and _local_name(s) not in skip_classes
        }

    equivalents: dict[str, str] = {}
    for subject, obj in g.subject_objects(OWL.equivalentClass):
        sub_iri, obj_iri = str(subject), str(obj)
        if sub_iri == obj_iri:
            continue
        sub_known = sub_iri in known_class_iris
        obj_known = obj_iri in known_class_iris

        if sub_known and not obj_known:
            key, target = _local_name(subject), obj_iri
        elif obj_known and not sub_known:
            key, target = _local_name(obj), sub_iri
        elif sub_known and obj_known:
            # Both are schema classes: record the deprecated one only.
            sub_name, obj_name = _local_name(subject), _local_name(obj)
            if sub_name in deprecated and obj_name not in deprecated:
                key, target = sub_name, obj_iri
            else:
                continue
        else:
            continue
        if key in skip_classes:
            continue
        equivalents[key] = _to_curie(URIRef(target), prefixes)
    return equivalents


def _get_property(g: Graph, node, prop) -> Optional[object]:
    """Get a single property value."""
    for value in g.objects(node, prop):
        return value
    return None


def get_inverse_relationships(g: Graph, skip_properties: set[str] = None) -> dict[str, str]:
    """Extract owl:inverseOf relationships between object properties.
    
    Returns a dict mapping each property name to its inverse property name.
    owl:inverseOf is symmetric, so each pair appears once.
    """
    if skip_properties is None:
        skip_properties = DEFAULT_SKIP_PROPERTIES
    inverses = {}
    for prop, inverse in g.subject_objects(OWL.inverseOf):
        prop_name = _local_name(prop)
        inverse_name = _local_name(inverse)
        if not prop_name or not inverse_name:
            continue
        if prop_name in skip_properties or inverse_name in skip_properties:
            continue
        inverses[prop_name] = inverse_name
    return inverses


def build_linkml_schema(
    classes: set[str],
    data_props: dict,
    obj_props: dict,
    subclass_relations: dict[str, str],
    config: dict,
    inverse_relations: dict[str, str] = None,
    deprecated_classes: set[str] = None,
    equivalences: dict[str, str] = None,
    cardinality_restrictions: dict = None,
    functional_properties: set[str] = None,
) -> dict:
    """Build LinkML schema dictionary from config.

    Args:
        classes: Set of class names extracted from OWL
        data_props: Dict of data property info
        obj_props: Dict of object property info
        subclass_relations: Dict mapping class to parent class
        config: Configuration dict with ontology settings
        inverse_relations: Dict mapping property name to its inverse property name
        cardinality_restrictions: {class: {property: {minimum_cardinality?, maximum_cardinality?}}}
            from `get_cardinality_restrictions`, emitted as class-scoped `slot_usage`
        functional_properties: Property names from `get_functional_properties`, emitted
            as a slot-level `maximum_cardinality: 1`
    """
    ontology_version = config.get("ontology_version", "1.0.0")
    taxonomy_version = config.get("taxonomy_version", ontology_version)
    
    prefixes = dict(config.get("prefixes", {}))
    if "linkml" not in prefixes:
        prefixes["linkml"] = "https://w3id.org/linkml/"

    # Version the ontology prefixes so predicate URIs resolve to versioned https URLs.
    for prefix in ("dfc-b", "dfc-t"):
        base = prefixes.get(prefix)
        if base and "/v" not in base:
            prefixes[prefix] = _versioned_ontology_prefix(base, ontology_version)
    
    schema = {
        "id": config.get("id", f"https://example.org/{config.get('name', 'ontology')}"),
        "name": config.get("name", "ontology"),
        "title": config.get("title", "Generated from OWL"),
        "description": config.get("description", "Generated LinkML schema"),
        "version": ontology_version,
        "prefixes": prefixes,
        "imports": ["linkml:types"],
        "default_prefix": config.get("default_prefix", list(prefixes.keys())[0] if prefixes else "ontology"),
        "classes": {},
        "slots": {},
        "enums": {},
    }
    
    # LinkML's SchemaDefinition has no version keys beyond `version`, so the
    # ontology and taxonomy versions ride as annotations. Top-level keys make
    # the schema unloadable by LinkML tooling; see issue #49.
    version_annotations = {}
    if config.get("ontology_version"):
        version_annotations["ontology_version"] = ontology_version
    if config.get("taxonomy_version"):
        version_annotations["taxonomy_version"] = taxonomy_version
    if version_annotations:
        schema["annotations"] = version_annotations
    
    taxonomy_enums_config = config.get("taxonomy_enums", {})
    if taxonomy_enums_config:
        taxonomy_base = config.get("taxonomy_base", "https://w3id.org/dfc/taxonomies")
        schema["enums"] = build_taxonomy_enums(taxonomy_enums_config, taxonomy_version, taxonomy_base)

    slot_definitions = {}

    for prop_name, prop_info in data_props.items():
        slot_name = _to_snake_case(prop_name)
        slot_def = {
            "description": prop_info["description"],
            "range": prop_info["range"],
            "domain": prop_info.get("domain", []),
            "aliases": [prop_name],
            # `namespace` is not a LinkML SlotDefinition field; a top-level key
            # makes the schema unloadable by LinkML tooling (issue #49).
            # Versioned: upstream RDF mints this namespace bare (see
            # _versioned_namespace).
            "annotations": {
                "namespace": _versioned_namespace(
                    prop_info.get("namespace", ""), ontology_version
                )
            },
        }
        if prop_info.get("deprecated"):
            slot_def["deprecated"] = True
        slot_definitions[slot_name] = slot_def

    for prop_name, prop_info in obj_props.items():
        slot_name = _to_snake_case(prop_name)
        if slot_name in slot_definitions:
            continue
        slot_def = {
            "description": prop_info["description"],
            "range": prop_info["range"],
            "domain": prop_info.get("domain", []),
            "aliases": [prop_name],
            # `namespace` is not a LinkML SlotDefinition field; a top-level key
            # makes the schema unloadable by LinkML tooling (issue #49).
            # Versioned: upstream RDF mints this namespace bare (see
            # _versioned_namespace).
            "annotations": {
                "namespace": _versioned_namespace(
                    prop_info.get("namespace", ""), ontology_version
                )
            },
        }
        if prop_info.get("deprecated"):
            slot_def["deprecated"] = True
        slot_definitions[slot_name] = slot_def

    if inverse_relations:
        for prop_name, inverse_name in inverse_relations.items():
            slot_name = _to_snake_case(prop_name)
            inverse_slot_name = _to_snake_case(inverse_name)
            if slot_name in slot_definitions and inverse_slot_name in slot_definitions:
                slot_definitions[slot_name]["inverse"] = inverse_slot_name
                slot_definitions[inverse_slot_name]["inverse"] = slot_name

    # owl:FunctionalProperty is a property characteristic, so it constrains the
    # slot everywhere it is used rather than one class at a time.
    if functional_properties:
        for prop_name in functional_properties:
            slot_def = slot_definitions.get(_to_snake_case(prop_name))
            if slot_def is not None:
                slot_def["maximum_cardinality"] = 1

    # The ontology never states that a slot may repeat -- it only ever says
    # "exactly one". The n side therefore comes from the curated list in the
    # config, which is verified against the original DFC v2 connectors. It is
    # recorded as `multivalued` so the generators keep reading only the schema.
    #
    # This is deliberately *not* derived from the restrictions: absence of a
    # singleton restriction is not evidence of multiplicity in an open-world
    # ontology, and inferring it there is what the plural-name heuristic was
    # doing badly. `config/dfc-default.yaml` documents the provenance.
    multi_valued = (config.get("cardinality") or {}).get("multi_valued") or []
    for slot_name in multi_valued:
        slot_def = slot_definitions.get(slot_name)
        if slot_def is None:
            continue
        # A slot the ontology caps at 1 everywhere cannot be a collection.
        # `maximum_cardinality` and `multivalued` would otherwise contradict.
        if slot_def.get("maximum_cardinality") == 1:
            logger.warning(
                "cardinality.multi_valued names %s but the ontology caps it at "
                "1 (owl:FunctionalProperty); keeping it single-valued",
                slot_name,
            )
            continue
        slot_def["multivalued"] = True

    for class_name in sorted(classes):
        description_template = config.get("class_description_template", "OWL class: {class_name}")
        class_def = {
            "description": description_template.format(class_name=class_name),
        }

        if deprecated_classes and class_name in deprecated_classes:
            class_def["deprecated"] = True

        if equivalences and class_name in equivalences:
            # `equivalent_to` is not a LinkML ClassDefinition field; the
            # owl:equivalentClass target rides as an annotation (issue #49).
            class_def.setdefault("annotations", {})["equivalent_to"] = equivalences[class_name]

        if class_name in subclass_relations:
            class_def["is_a"] = subclass_relations[class_name]

        class_slots = []
        for slot_name, slot_def in slot_definitions.items():
            if slot_def.get("domain") and class_name in slot_def.get("domain", []):
                class_slots.append(slot_name)

        if class_slots:
            class_def["slots"] = class_slots

        # A restriction is scoped to the class that carries it, so it becomes a
        # class-scoped `slot_usage` rather than a slot-level flag. This matters:
        # `PhysicalPlace` restricts `hasAddress` to exactly one while `Agent` says
        # nothing, and the two are siblings, so a slot-level flag would be wrong
        # for both.
        if cardinality_restrictions and class_name in cardinality_restrictions:
            slot_usage = {}
            for prop_name, bounds in sorted(cardinality_restrictions[class_name].items()):
                usage_slot = _to_snake_case(prop_name)
                if usage_slot in class_slots:
                    slot_usage[usage_slot] = dict(bounds)
            if slot_usage:
                class_def["slot_usage"] = slot_usage

        schema["classes"][class_name] = class_def

    schema["slots"] = slot_definitions

    return schema


def _to_snake_case(name: str) -> str:
    """Convert CamelCase to snake_case with special case handling."""
    name = re.sub(r"(?<!^)(?=[A-Z])", "_", name)
    name = name.lower()
    
    special_cases = {
        "u_r_l": "url",
        "v_a_tnumber": "vat_number",
        "v_a_trate": "vat_rate",
        "v_a_tstatus": "vat_status",
        "organization_i_d": "organization_id",
        "operator_i_d": "operator_id",
    }
    return special_cases.get(name, name)


def _versioned_ontology_prefix(base: str, version: str) -> str:
    """Insert the version segment into an unversioned ontology prefix URL.

    ``https://w3id.org/dfc/ontology/src/DFC_BusinessOntology.owl#`` becomes
    ``https://w3id.org/dfc/ontology/v{version}/src/DFC_BusinessOntology.owl#``.
    Returns the original base unchanged if no ``/ontology/`` marker is found.
    """
    marker = "/ontology/"
    if marker in base:
        head, tail = base.split(marker, 1)
        return f"{head}{marker}v{version}/{tail}"
    return base


# Upstream RDF mints term namespaces two ways, both unversioned: the w3id
# ontology base, and a GitHub "latest release" download alias for the few
# properties declared in imported copies. Its JSON-LD context, by contrast,
# declares *versioned* prefixes. Only the DFC ontology namespaces are pinned
# here; external ones (skos, schema.org, vcard, geojson, ical) are untouched.
_GH_LATEST = "https://github.com/datafoodconsortium/ontology/releases/latest/download/"
_W3ID_VERSIONED = "https://w3id.org/dfc/ontology/v{version}/src/"


def _versioned_namespace(namespace: str, version: str) -> str:
    """Pin a DFC ontology term namespace to ``version``.

    A term namespace is not the fetch URL: the version lives in the path before
    the ``#``, and the local name is the stable term. An unversioned namespace
    follows the default branch to whatever ontology is published next, so a
    breaking release would silently reinterpret old data. See AGENTS.md
    "Versioned DFC URIs".
    """
    if namespace.startswith(_GH_LATEST):
        return _W3ID_VERSIONED.format(version=version) + namespace[len(_GH_LATEST):]
    return _versioned_ontology_prefix(namespace, version)


def fix_class_references(schema: dict) -> None:
    """Fix class references to use proper CamelCase names."""
    pass


def build_taxonomy_enums(taxonomy_enums_config: dict, taxonomy_version: str, taxonomy_base: str) -> dict:
    """Build enum definitions with reachable_from pointing to SKOS taxonomy files.

    `reachable_from` carries only fields LinkML's ``ReachabilityQuery`` defines,
    so the schema stays loadable by LinkML tooling. Project metadata about how
    concepts are collected goes in ``annotations`` instead.

    Upstream ``skos:hasTopConcept`` is deliberately *not* described as a
    navigation path. It lists only the top concepts (6 of 237 facets, 0 of 6
    scopes), while the connectors load every ``skos:Concept`` in the graph and
    key it on ``skos:notation``. A path would misdescribe the mechanism; see
    issue #49.

    Args:
        taxonomy_enums_config: Dict of enum configs from config file
        taxonomy_version: Version string for taxonomy
        taxonomy_base: Base URL for taxonomy files (should be without /v{version})

    Returns:
        Dict of enum definitions
    """
    enums = {}
    versioned_base = f"{taxonomy_base}/v{taxonomy_version}"
    for key, config in taxonomy_enums_config.items():
        enum_name = config.get("enum_name", key)
        description = config.get("description", f"Values from {key} taxonomy")
        source_path = config.get("source_path", f"{key}.json")
        source_class = config.get("source_class", "Concept")

        source_url = f"{versioned_base}/{source_path}"
        enums[enum_name] = {
            "description": description,
            "reachable_from": {
                "source_ontology": source_url,
            },
            "annotations": {
                "source_class": source_class,
            },
        }
    return enums


def load_config(config_path: Optional[str]) -> dict:
    """Load configuration from YAML file.
    
    Returns empty dict if no config file specified.
    """
    if not config_path:
        return {}
    with open(config_path) as f:
        return yaml.safe_load(f)


def get_default_url(version: str, base_url: str, filename: str) -> str:
    """Generate versioned URL for ontology file."""
    return f"{base_url}/v{version}/{filename}"


def save_schema(schema: dict, output_path: Path) -> None:
    """Save LinkML schema to YAML file."""
    with open(output_path, "w") as f:
        yaml.dump(
            schema,
            f,
            default_flow_style=False,
            sort_keys=False,
            allow_unicode=True,
            width=200,
        )
    logger.info(f"Schema saved to: {output_path}")


@click.command()
@click.option(
    "--config",
    "-c",
    "config_path",
    help="Path to YAML config file with ontology-specific settings.",
)
@click.option(
    "--ontology-url",
    help="Full URL to OWL/RDF ontology.",
)
@click.option(
    "--technical-url",
    help="Full URL to Technical/imports ontology.",
)
@click.option(
    "--ontology-version",
    default="1.0.0",
    help="Version string (used in default URL generation). Default: 1.0.0",
)
@click.option(
    "--taxonomy-version",
    help="Version for taxonomy enum URLs. Defaults to ontology version.",
)
@click.option(
    "--output",
    "-o",
    help="Output file path.",
)
@click.option(
    "--input-file",
    help="Path to local OWL file (for offline use).",
)
@click.option(
    "--verbose",
    "-v",
    is_flag=True,
    help="Enable verbose output.",
)
def main(
    config_path: Optional[str],
    ontology_url: Optional[str],
    technical_url: Optional[str],
    ontology_version: str,
    taxonomy_version: Optional[str],
    output: Optional[str],
    input_file: Optional[str],
    verbose: bool,
) -> None:
    """Convert OWL/RDF ontology to LinkML schema."""
    if verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    config = load_config(config_path)

    if taxonomy_version is None:
        taxonomy_version = config.get("taxonomy_version", ontology_version)

    if ontology_url is None:
        default_base = config.get("ontology_base", "https://w3id.org/dfc/ontology")
        ontology_filename = config.get("ontology_filename", "src/DFC_BusinessOntology.rdf")
        technical_filename = config.get("technical_filename", "src/DFC_TechnicalOntology.rdf")
        ontology_url = get_default_url(ontology_version, default_base, ontology_filename)
        technical_url = get_default_url(ontology_version, default_base, technical_filename)

    logger.info(f"Ontology URL: {ontology_url}")
    logger.info(f"Ontology version: {ontology_version}")
    if config.get("taxonomy_enums"):
        logger.info(f"Taxonomy version: {taxonomy_version}")

    g = load_ontology(ontology_url, technical_url, input_file)

    skip_classes = set(config.get("skip_classes", [])) or DEFAULT_SKIP_CLASSES
    skip_properties = set(config.get("skip_properties", [])) or DEFAULT_SKIP_PROPERTIES

    logger.info("Extracting classes...")
    classes = get_classes(g, skip_classes)
    logger.info(f"Found {len(classes)} classes")

    logger.info("Extracting data properties...")
    data_props = get_data_properties(g, skip_properties)
    logger.info(f"Found {len(data_props)} data properties")

    logger.info("Extracting object properties...")
    obj_props = get_object_properties(g, skip_properties, skip_classes)
    logger.info(f"Found {len(obj_props)} object properties")

    logger.info("Extracting subclass relations...")
    subclass_relations = get_subclass_relations(g, skip_classes, classes)
    logger.info(f"Found {len(subclass_relations)} subclass relations")

    logger.info("Extracting inverse relationships...")
    inverse_relations = get_inverse_relationships(g, skip_properties)
    logger.info(f"Found {len(inverse_relations)} inverse relationships")

    logger.info("Extracting deprecated classes...")
    deprecated_classes = get_deprecated_classes(g, skip_classes)
    logger.info(f"Found {len(deprecated_classes)} deprecated classes: "
                f"{sorted(deprecated_classes)}")

    # Prefixes are needed to render equivalence targets as CURIEs, so read
    # them before the equivalence pass.
    eq_prefixes = dict(config.get("prefixes", {}))
    if "vcard" not in eq_prefixes:
        eq_prefixes["vcard"] = "http://www.w3.org/2006/vcard/ns#"

    logger.info("Extracting class equivalences (owl:equivalentClass)...")
    # The DFC file also declares the vCard classes it imports, so
    # `rdf:type owl:Class` alone includes both sides of every alignment.
    # Restrict to the DFC ontology namespaces to get one side.
    dfc_namespaces = {
        eq_prefixes.get("dfc-b", ""), eq_prefixes.get("dfc-t", ""),
    } - {""}
    known_iris = {
        str(s) for s in g.subjects(RDF.type, OWL.Class)
        if any(str(s).startswith(ns) for ns in dfc_namespaces)
        and _local_name(s) in classes
    }
    equivalences = get_equivalences(
        g, skip_classes, eq_prefixes, known_iris, deprecated_classes,
    )
    logger.info(f"Found {len(equivalences)} equivalences: {equivalences}")

    cardinality_restrictions = get_cardinality_restrictions(g, skip_classes)
    functional_properties = get_functional_properties(g, skip_properties)
    logger.info(
        f"Found {sum(len(v) for v in cardinality_restrictions.values())} "
        f"class-scoped cardinality restrictions across "
        f"{len(cardinality_restrictions)} classes "
        f"(includes dfc-t classes, which are not emitted)"
    )
    logger.info(
        f"Found {len(functional_properties)} owl:FunctionalProperty declarations"
    )

    config["ontology_version"] = ontology_version
    config["taxonomy_version"] = taxonomy_version
    if "id" not in config:
        config["id"] = f"https://example.org/{config.get('name', 'ontology')}"

    schema = build_linkml_schema(
        classes,
        data_props,
        obj_props,
        subclass_relations,
        config,
        inverse_relations,
        deprecated_classes,
        equivalences,
        cardinality_restrictions,
        functional_properties,
    )

    n_usage = sum(
        len(v["slot_usage"]) for v in schema["classes"].values() if v.get("slot_usage")
    )
    n_slots_capped = sum(
        1 for v in schema["slots"].values() if v.get("maximum_cardinality") == 1
    )
    logger.info(
        f"Emitted {n_usage} class-scoped slot_usage entries and "
        f"{n_slots_capped} slots with maximum_cardinality: 1"
    )

    if output is None:
        name = config.get("name", "schema")
        output = f"{name}_{ontology_version.replace('.', '_')}.yaml"

    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    save_schema(schema, output_path)

    logger.info(f"Schema saved to: {output_path}")
    logger.info("Done!")


if __name__ == "__main__":
    main()