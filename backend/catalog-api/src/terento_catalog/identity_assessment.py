"""Deterministic evidence checks; never grants transport or publication permission."""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import Any

from .installation_policy import AMBIGUOUS_REPORTED_BASE_MODELS, GENERATION_LABEL_BASE_MODEL_ALIASES

VERSION = 7

# Historical review statuses are not observations of a device model. Match
# only the legacy model field; original MTP/XML values remain evidence.
LEGACY_MODEL_PLACEHOLDERS = frozenset({
    'identity pending', 'identity unresolved',
    'identity not identifiable', 'identity resolved',
})

# Garmin watches of these models state the feature in their own product name, so
# the plain name is the model without it. Reports up to 2026-12-24: all 43
# fēnix 9 Pro inReach reports say "fenix 9 Pro - inReach, 51mm" (Garmin's
# device list has both names for one code), in the MTP name and in the
# GarminDevice.xml description. Solar appears only in the description: 12 Edge
# 840 Solar reports say "Edge 840 Solar" there and "Edge 840" over MTP. Edge
# 540 and 1040 follow the same naming; no Solar report exists yet.
# Reviewed exact model names only: elsewhere a missing word proves nothing.
SELF_NAMED_FEATURES: dict[str, frozenset[str]] = {
    'fenix 9 pro': frozenset({'inreach', 'solar'}),
    'edge 540': frozenset({'solar'}),
    'edge 840': frozenset({'solar'}),
    'edge 1040': frozenset({'solar'}),
}
REPORTED_NAME_FIELDS = ('rawMTPModel', 'garminModelDescription', 'model')
FEATURE_NAME_FIELDS = {'inreach': REPORTED_NAME_FIELDS, 'solar': ('garminModelDescription',)}

CORRECTABLE_FIELDS = {'model', 'variant', 'rawMTPModel', 'garminModelDescription',
                      'garminModelPartNumber', 'caseSizeMm', 'displayType', 'usbVendorID', 'usbProductID'}


def _case_size(value: Any) -> int | None:
    """Return a numeric case size, treating malformed input as unknown."""
    if type(value) is int and 1 <= value <= 999:
        return value
    if isinstance(value, str) and re.fullmatch(r'\d{1,3}', value.strip()):
        parsed = int(value.strip())
        return parsed if 1 <= parsed <= 999 else None
    return None


def _screen_label(value: Any) -> str | None:
    labels = {'amoled': 'AMOLED', 'microled': 'MicroLED', 'mip': 'MIP'}
    return labels.get(normalized(value))


def validate_correction(field: str, value: Any) -> None:
    if field not in CORRECTABLE_FIELDS:
        raise ValueError('unsupported identity source field')
    if value is None:
        return
    if field in {'caseSizeMm', 'usbVendorID', 'usbProductID'}:
        lower, upper = (1, 999) if field == 'caseSizeMm' else (0, 65535)
        if type(value) is not int or not lower <= value <= upper:
            raise ValueError('invalid numeric identity source')
    elif (not isinstance(value, str) or not value.strip() or len(value) > 160
          or '/Users/' in value or 'file://' in value or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise ValueError('invalid identity text')
    elif field == 'garminModelPartNumber' and re.fullmatch(r'[A-Za-z0-9-]{1,64}', value) is None:
        raise ValueError('invalid XML part number')


def apply_corrections(event: dict, corrections: list[dict]) -> dict:
    effective = dict(event)
    effective['_sourceOverrides'] = {}
    for correction in corrections:
        field = correction['field']
        effective[field] = correction['corrected_value']
        effective['_sourceOverrides'][field] = f"admin correction {correction['id']} ({field})"
    return effective


# assess_identity compares every report with every catalog record, so without
# a cache each catalog name is re-normalized once per report (a device page
# with hundreds of reports took seconds). Both helpers are pure functions of
# the text, so caching changes no result.
@lru_cache(maxsize=8192)
def _normalized_text(text: str) -> str:
    # Trademark signs are not letters: NFKD turns "epix™" into "epixTM".
    text = unicodedata.normalize('NFKD', re.sub('[\u2122\u2120\u00ae]', ' ', text)).lower()
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]+', ' ', text).strip()


@lru_cache(maxsize=8192)
def _model_label_text(text: str) -> str:
    text = _normalized_text(text).removeprefix('garmin ')
    return re.split(r'\b(?:\d{2,3}\s*mm|amoled|microled|mip|solar|sapphire|inreach)\b', text)[0].strip()


def normalized(value: Any) -> str:
    return _normalized_text(str(value or ''))


def model_label(value: Any) -> str:
    return _model_label_text(str(value or ''))


def _ambiguous_names(catalog_labels: set[str]) -> dict[str, frozenset[str]]:
    """Reviewed names several catalog generations report (installation_policy),
    while real catalog rows carry the name: the name or any listed model."""
    return {name: frozenset({name, *targets}) for name, targets in AMBIGUOUS_REPORTED_BASE_MODELS.items()
            if name in catalog_labels}


def _identity_observations(event: dict) -> dict[str, Any]:
    """Collect safe, independently reported identity facts.

    Catalog rows and an administrator's selected ID are deliberately not part
    of this collection.  In particular, the legacy ``displayType=Solar``
    value contributes Solar evidence only; it never becomes a screen type.
    """
    sources = event.get('_sourceOverrides', {})
    labels = [(sources.get(key, key), event.get(key))
              for key in REPORTED_NAME_FIELDS
              if event.get(key) and not (
                  key == 'model' and normalized(event[key]) in LEGACY_MODEL_PLACEHOLDERS)]
    texts = [(key, normalized(value)) for key, value in labels]
    if event.get('variant'):
        texts.append((sources.get('variant', 'variant'), normalized(event['variant'])))
    sizes = [(key, int(match.group(1))) for key, text in texts
             for match in re.finditer(r'\b(\d{2,3})\s*mm\b', text)]
    case_size = _case_size(event.get('caseSizeMm'))
    if case_size is not None:
        sizes.append((sources.get('caseSizeMm', 'caseSizeMm'), case_size))
    screens = []
    for key, text in texts + [(sources.get('displayType', 'displayType'), normalized(event.get('displayType')))]:
        for token, screen in (('microled', 'MicroLED'), ('amoled', 'AMOLED'), ('mip', 'MIP')):
            if token in text.split():
                screens.append((key, screen))
    solar = []
    if any('solar' in text.split() for _, text in texts):
        solar.append((next(key for key, text in texts if 'solar' in text.split()), True))
    if normalized(event.get('displayType')) == 'solar':
        solar.append((sources.get('displayType', 'displayType'), True))
    inreach = []
    if any('inreach' in text.split() for _, text in texts):
        inreach.append((next(key for key, text in texts if 'inreach' in text.split()), True))
    part_number = event.get('garminModelPartNumber')
    part_kind = 'RETAIL_SKU' if str(part_number or '').startswith('010-') else 'XML_PART_NUMBER'
    codes = {part_kind: part_number, 'USB': None}
    if isinstance(event.get('usbVendorID'), int) and isinstance(event.get('usbProductID'), int):
        codes['USB'] = f"{event['usbVendorID']:04x}:{event['usbProductID']:04x}"
    return {
        'labels': labels,
        'sizes': sizes,
        'screens': screens,
        'solar': solar,
        'inreach': inreach,
        'part_kind': part_kind,
        'codes': codes,
    }


def selected_identity_conflicts(
    event: dict, device: dict, mappings: list[dict] | None = None,
) -> list[dict[str, Any]]:
    """Return only concrete contradictions for one independently selected ID.

    Missing facts are intentionally absent from the result.  This helper is
    used by manual review validation so a submitted catalog ID cannot become
    its own evidence through ``canonicalDeviceId``.
    """
    observations = _identity_observations(event)
    conflicts: list[dict[str, Any]] = []
    expected_model = model_label(device.get('model'))
    # A reviewed ambiguous name ("epix") is no contradiction of any generation
    # it names, and a reviewed generation-label alias ("epix Pro") is none of
    # the catalog model it names ("epix Pro (Gen 2)").
    for source, value in observations['labels']:
        reported_model = model_label(value)
        if (reported_model and expected_model and reported_model != expected_model
                and GENERATION_LABEL_BASE_MODEL_ALIASES.get(reported_model) != expected_model
                and expected_model not in AMBIGUOUS_REPORTED_BASE_MODELS.get(reported_model, ())):
            conflicts.append({'field': 'model', 'source': source,
                              'reported': reported_model, 'reportedRaw': value,
                              'selected': expected_model})
    expected_size = _case_size(device.get('case_size_mm'))
    if expected_size is not None:
        for source, value in observations['sizes']:
            if value != expected_size:
                conflicts.append({'field': 'caseSizeMm', 'source': source,
                                  'reported': value, 'reportedRaw': value,
                                  'selected': expected_size})
    expected_screen = _screen_label(device.get('screen_technology')) or device.get('screen_technology')
    if expected_screen:
        for source, value in observations['screens']:
            if value != expected_screen:
                conflicts.append({'field': 'screenTechnology', 'source': source,
                                  'reported': value, 'reportedRaw': value,
                                  'selected': expected_screen})
    if device.get('solar') is False and observations['solar']:
        conflicts.append({'field': 'solar', 'source': observations['solar'][0][0],
                          'reported': True, 'reportedRaw': True, 'selected': False})
    if device.get('inreach') is False and observations['inreach']:
        conflicts.append({'field': 'inReach', 'source': observations['inreach'][0][0],
                          'reported': True, 'reportedRaw': True, 'selected': False})
    if mappings:
        device_id = str(device.get('id') or '')
        for kind, value in observations['codes'].items():
            if value is None:
                continue
            approved_ids = {
                str(mapping.get('device_model_id'))
                for mapping in mappings
                if mapping.get('kind') == kind
                and mapping.get('value') == value
                and mapping.get('status') == 'APPROVED'
            }
            rejected = any(
                mapping.get('kind') == kind and mapping.get('value') == value
                and mapping.get('status') == 'REJECTED'
                and str(mapping.get('device_model_id')) == device_id
                for mapping in mappings)
            # Same rule as assess_identity: while another target of the code
            # is still PENDING, its review is incomplete and the approved
            # targets do not yet rule other models out for certain.
            pending_alternatives = any(
                mapping.get('kind') == kind and mapping.get('value') == value
                and mapping.get('status') == 'PENDING'
                and str(mapping.get('device_model_id')) not in approved_ids
                for mapping in mappings)
            if (approved_ids and device_id not in approved_ids) or rejected:
                # A completely reviewed Garmin code link, or a REJECTED one, is
                # a hard fact: no assignment, manual or not, may contradict it
                # (owner decision 2026-11-16).
                conflicts.append({'field': kind, 'source': f'{kind} mapping',
                                  'reported': value, 'mappingDeviceIds': sorted(approved_ids),
                                  'rejectedMapping': rejected,
                                  'hard': rejected or not pending_alternatives})
    return conflicts


def hard_identity_conflicts(conflicts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The conflicts with a reviewed Garmin XML part number or USB code link."""
    return [conflict for conflict in conflicts if conflict.get('hard')]


def _unstated_self_named_feature(candidate: dict, feature_name: str) -> bool:
    """The row has a feature its watch would state in its name, and it did not.

    Only a name from a field that states the feature counts. A sized model
    also needs the size in that name: a bare "fēnix 9 Pro" is a shortened
    name, not Garmin's full product name.
    """
    if feature_name not in SELF_NAMED_FEATURES.get(model_label(candidate.get('model')), ()):
        return False
    checks = {check.get('name'): check for check in candidate['checks']}
    size, model = checks.get('size') or {}, checks.get('model') or {}
    named = model if size.get('expected') is None else size
    if not any(evidence.get('source') in FEATURE_NAME_FIELDS[feature_name] for evidence in named.get('evidence', [])):
        return False
    return any(feature.get('name') == feature_name and feature.get('expected') is True
               for feature in model.get('features', []))


def preferred_candidates(assessment: dict) -> list[dict]:
    """Prefer explicitly observed features over less-specific catalog rows.

    The assessment retains every candidate and never treats an unknown
    feature as a negative fact; this only narrows the choice among them. A
    missing feature word narrows it only for ``SELF_NAMED_FEATURES``.
    """
    candidates = [c for c in assessment.get('candidates', [])
                  if not c.get('conflict') and c.get('checks')
                  and not any(k.get('state') == 'CONFLICT' for k in c['checks'])]
    for feature_name in ('inreach', 'solar'):
        explicit = [c for c in candidates if any(
            f.get('name') == feature_name and f.get('expected') is True
            and any(e.get('source') == 'model text' and e.get('value') is True for e in f.get('evidence', []))
            for k in c['checks'] for f in k.get('features', []))]
        if explicit:
            candidates = explicit
        else:
            candidates = [c for c in candidates if not _unstated_self_named_feature(c, feature_name)] or candidates
    # A reported case size prefers the rows that state that size over a
    # same-name row whose size the catalog does not know (the unsized legacy
    # epix Pro (Gen 2) row next to its 42, 47 and 51 mm rows). A row with a
    # different size is already a conflict.
    sized = [c for c in candidates if any(k.get('name') == 'size' and k.get('state') == 'MATCH' for k in c['checks'])]
    if sized:
        candidates = sized
    return candidates


def indistinguishable_candidates(assessment: dict) -> list[str]:
    """Catalog variants the reported facts can never tell apart, or ``[]``.

    True only when no model is resolved and every remaining candidate (after
    ``preferred_candidates``) has the same model name, matches every reported
    name, and is a reviewed target of a reported Garmin code whose review is
    complete, for example fēnix 8 Pro 51 mm AMOLED and MicroLED, which share
    one name and one code. Such a result is "variant unknown"
    (``NOT_IDENTIFIABLE``) instead of waiting in Identity review; it never
    affects write authorization, which ignores identity.
    """
    if assessment.get('canonicalDeviceId'):
        return []
    candidates = preferred_candidates(assessment)
    if len(candidates) < 2 or len({model_label(c.get('model')) for c in candidates}) != 1:
        return []
    for candidate in candidates:
        checks = candidate.get('checks') or []
        model = next((c for c in checks if c.get('name') == 'model'), None)
        codes = [c for c in checks if c.get('name') in {'xmlPartNumber', 'usb'}]
        if (not model or model.get('observedState') != 'MATCH'
                or any(c.get('pendingAlternativeTargets') for c in codes)
                or not any(c.get('state') == 'MATCH' for c in codes)):
            return []
    return sorted(str(c['deviceId']) for c in candidates)


def assess_identity(event: dict, devices: list[dict], mappings: list[dict]) -> dict:
    """Five checks per candidate, retaining ambiguity and shared provenance."""
    observations = _identity_observations(event)
    labels = observations['labels']
    sizes = observations['sizes']
    screens = observations['screens']
    solar = bool(observations['solar'])
    inreach = bool(observations['inreach'])
    part_kind = observations['part_kind']
    codes = observations['codes']
    observed_mappings = {kind: [m for m in mappings if m['kind'] == kind and m['value'] == value]
                         for kind, value in codes.items()}
    matched = {kind: [m for m in group if m['status'] == 'APPROVED'] for kind, group in observed_mappings.items()}
    # Reviewing only one target of a shared code must not turn that code into
    # an apparently unique identifier. Pending alternative targets block
    # positive checks and derived properties until the whole scope is reviewed.
    incomplete = {kind: bool({m['device_model_id'] for m in observed_mappings[kind] if m['status'] == 'PENDING'}
                             - {m['device_model_id'] for m in group}) for kind, group in matched.items()}
    by_id = {d['id']: d for d in devices}
    # A reviewed generation-label alias (contracts/INSTALLATION_AUTHORIZATION.md)
    # names the catalog model of a watch that reports its name without the
    # generation label: reported "epix Pro" is the catalog "epix Pro (Gen 2)".
    # Same exact whole-name table as write authorization, and likewise not
    # applied when a real catalog row carries the alias name.
    catalog_labels = {model_label(d.get('model')) for d in devices}
    aliases = {alias: target for alias, target in GENERATION_LABEL_BASE_MODEL_ALIASES.items()
               if alias not in catalog_labels}

    def reported_label(value: Any) -> str:
        return aliases.get(model_label(value), model_label(value))

    # A reviewed ambiguous name ("epix", reported by the original epix and
    # epix (Gen 2)) names every listed generation, so the name alone never
    # picks one; codes, sizes or review decide.
    ambiguous = _ambiguous_names(catalog_labels)

    def names(value: Any, expected: str) -> bool:
        return expected in ambiguous.get(reported_label(value), {reported_label(value)})

    # XML provides the primary model. Specifications may fill an unobserved
    # property only when every variant compatible with the observations agrees
    # and each fact has reviewed provenance. Shared USB codes cannot widen it.
    observed_model_labels = {reported_label(value) for _, value in labels if reported_label(value)}
    specification_model = next(iter(observed_model_labels), '') if len(observed_model_labels) == 1 else ''
    if specification_model in ambiguous:
        specification_model = ''
    specification_targets = [d for d in devices if specification_model
        and model_label(d.get('model')) == specification_model
        and all(reported_label(value) == specification_model for _, value in labels)
        and all(d.get('case_size_mm') is None or _case_size(d.get('case_size_mm')) == value for _, value in sizes)
        and all(d.get('screen_technology') is None or d['screen_technology'] == value for _, value in screens)
        and (not solar or d.get('solar') is not False)
        and (not inreach or d.get('inreach') is not False)]
    specification_facts = {}
    for field in ('screen_technology', 'solar', 'inreach'):
        values = {d.get(field) for d in specification_targets}
        if specification_targets and len(values) == 1 and None not in values and all(
                (d.get('specification_evidence') or {}).get(field, {}).get('source')
                for d in specification_targets):
            specification_facts[field] = [
                ('catalog specification: ' + d['specification_evidence'][field]['source'], d[field])
                for d in specification_targets]
    candidates = []
    for device in devices:
        device_id = device['id']
        expected = model_label(device.get('model'))
        label_matches = [(key, value) for key, value in labels if names(value, expected)]
        linked = any(any(m['device_model_id'] == device_id for m in group) for group in matched.values())
        if not label_matches and not linked and event.get('canonicalDeviceId') != device_id:
            continue
        checks = []

        def check(name, evidence, target, conflict=False):
            values = [value for _, value in evidence]
            state = 'CONFLICT' if conflict or (target is not None and any(v != target for v in values)) else (
                'MATCH' if target is not None and values and all(v == target for v in values) else 'MISSING')
            checks.append({'name': name, 'state': state, 'expected': target,
                           'evidence': [{'source': key, 'value': value} for key, value in evidence]})

        check('model', [(f'{key} (reviewed ambiguous name)', expected) if reported_label(value) in ambiguous
                        and names(value, expected) else
                        (key if reported_label(value) == model_label(value) else f'{key} (reviewed alias)',
                         reported_label(value)) for key, value in labels], expected)
        model_check = checks[-1]
        model_check['observedState'] = model_check['state']
        derived_size, derived_screen = list(sizes), list(screens)
        features = {'solar': [('model text', True)] if solar else [],
                    'inreach': [('model text', True)] if inreach else []}
        for kind, group in matched.items():
            if incomplete[kind]:
                continue
            # A shared mapping only proves a property when every mapped variant agrees.
            targets = [by_id.get(m['device_model_id'], {}) for m in group]
            for field, result in (('case_size_mm', derived_size), ('screen_technology', derived_screen),
                                  ('solar', features['solar']), ('inreach', features['inreach'])):
                values = {d.get(field) for d in targets}
                if targets and len(values) == 1 and None not in values:
                    result.append((kind + ':' + str(codes[kind]), next(iter(values))))
        if not derived_screen:
            derived_screen.extend(specification_facts.get('screen_technology', []))
        for feature in features:
            if not features[feature]:
                features[feature].extend(specification_facts.get(feature, []))
        # An absent word is never a negative feature observation. Keep the
        # feature checks inside the model row with their original provenance.
        model_check['features'] = []
        for feature, evidence in features.items():
            target = device.get(feature)
            values = [value for _, value in evidence]
            state = ('CONFLICT' if target is not None and any(v != target for v in values)
                     else 'MATCH' if target is not None and values else 'MISSING')
            model_check['features'].append({'name': feature, 'state': state, 'expected': target,
                'evidence': [{'source': key, 'value': value} for key, value in evidence]})
            if state == 'CONFLICT' or (state == 'MISSING' and model_check['state'] == 'MATCH'):
                model_check['state'] = state
        check('size', derived_size, _case_size(device.get('case_size_mm')))
        check('screen', derived_screen, _screen_label(device.get('screen_technology')) or device.get('screen_technology'))
        checks[-1]['catalogSource'] = (device.get('specification_evidence') or {}).get('screen_technology')
        for name, kind in (('xmlPartNumber', part_kind), ('usb', 'USB')):
            group = matched[kind]
            matches = [m for m in group if m['device_model_id'] == device_id]
            # A reviewed REJECTED link says this code is not this model.
            rejected = any(m['status'] == 'REJECTED' and m['device_model_id'] == device_id
                           for m in observed_mappings[kind])
            checks.append({'name': name, 'state': 'CONFLICT' if rejected else (
                               'MISSING' if incomplete[kind] else ('MATCH' if matches else ('CONFLICT' if group else 'MISSING'))),
                           'pendingAlternativeTargets': incomplete[kind],
                           'value': codes[kind], 'codeKind': kind, 'evidence': [
                               {'source': m['source_url'], 'version': m['source_version'],
                                'value': m['value'], 'deviceId': m['device_model_id']} for m in group]})
            if rejected:
                checks[-1]['rejectedMapping'] = True
        candidates.append({'deviceId': device_id, 'model': device['model'],
                           'checks': checks, 'conflict': any(c['state'] == 'CONFLICT' for c in checks)})
    possible = [c for c in candidates if not c['conflict']]
    exact = [c for c in possible if all(k['state'] == 'MATCH' for k in c['checks'])]
    preferred = preferred_candidates({'candidates': candidates})
    resolved, resolution = None, None
    if len(possible) == 1 and len(exact) == 1:
        resolved, resolution = exact[0]['deviceId'], 'EXACT'
    elif len(preferred) == 1 and preferred[0]['checks'][0]['observedState'] == 'MATCH':
        # Owner decision 2026-10-11: the one suggested catalog model whose name
        # every reported label matches is the exact model even when size,
        # screen or code checks lack evidence. Every other same-name row is
        # excluded by a reported contradiction, a reported Solar/inReach
        # feature or a reported case size that only the sized rows state.
        # An unreviewed code mapping to a model outside the candidate
        # set still leaves the choice to review.
        candidate_ids = {c['deviceId'] for c in candidates}
        if all(m['device_model_id'] in candidate_ids
               for group in observed_mappings.values() for m in group if m['status'] == 'PENDING'):
            resolved, resolution = preferred[0]['deviceId'], 'SINGLE_MATCH'
    facts = {
        'model': [{'source': source, 'value': value} for source, value in labels],
        'caseSizeMm': [{'source': source, 'value': value} for source, value in sizes],
        'screenTechnology': [{'source': source, 'value': value} for source, value in screens],
        'solar': [{'source': source, 'value': value} for source, value in observations['solar']],
        'inReach': [{'source': source, 'value': value} for source, value in observations['inreach']],
        'codes': [{'kind': kind, 'value': value} for kind, value in codes.items() if value is not None],
    }
    return {'version': VERSION, 'reportedCanonicalDeviceId': event.get('canonicalDeviceId'), 'canonicalDeviceId': resolved,
            'state': 'RESOLVED' if resolved else 'UNRESOLVED', 'resolution': resolution,
            'facts': facts, 'candidates': candidates}
