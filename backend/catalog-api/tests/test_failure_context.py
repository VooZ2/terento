"""Schema/runtime parity, privacy, persistence, and per-result context presentation."""
from copy import deepcopy
import json
import re
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator
from terento_catalog.compatibility_evidence import validate_event, EvidenceValidationError
from terento_catalog.failure_context import CONFLICTING_APPS, CONTEXT_ENUMS, PROTECTION_ENUMS, COUNT_FIELDS, TARGET_FIELDS, BOUNDARIES, BOUNDARY_STAGES, AFFECTED_FOLDERS, DELTA_REASONS, INVENTORY_RULES, INVENTORY_SIDES
from terento_catalog.map_events import MapEventValidationError, validate_map_event
from terento_catalog.admin import _github_issue_report, _diagnostic_technical_details
from test_operation_diagnostic_delivery import IntakeDatabase
from test_compatibility_evidence import event as legacy_event

ROOT = Path(__file__).resolve().parents[3]


def fixture(name='preflight'):
    return json.loads((ROOT / f'contracts/fixtures/compatibility-event.valid-context-{name}.json').read_text())


class FailureContextTests(unittest.TestCase):
    def setUp(self):
        self.schema = Draft202012Validator(json.loads((ROOT / 'contracts/compatibility-event.schema.json').read_text()))

    def check(self, event, accepted=True):
        if accepted:
            self.schema.validate(event)
            self.assertEqual(validate_event(json.dumps(event).encode()), event)
        else:
            self.assertFalse(self.schema.is_valid(event), event)
            with self.assertRaises(EvidenceValidationError):
                validate_event(json.dumps(event).encode())

    def test_every_event_fixture_gives_the_result_in_its_name(self):
        for kind, validate, error in (
            ('compatibility-event', validate_event, EvidenceValidationError),
            ('map-event', validate_map_event, MapEventValidationError),
        ):
            schema = Draft202012Validator(json.loads((ROOT / f'contracts/{kind}.schema.json').read_text()))
            paths = sorted((ROOT / 'contracts/fixtures').glob(f'{kind}.*.json'))
            self.assertTrue(paths)
            for path in paths:
                with self.subTest(path.name):
                    raw = path.read_bytes()
                    event = json.loads(raw)
                    if path.name.startswith(f'{kind}.valid'):
                        schema.validate(event)
                        validate(raw)
                    else:
                        self.assertFalse(schema.is_valid(event))
                        with self.assertRaises(error):
                            validate(raw)

    def test_fixtures_and_legacy_versions(self):
        for name in ('preflight', 'cleanup', 'contours-cleanup', 'cleanup-declined'):
            self.check(fixture(name))
        for version in (1, 2, 3, 4):
            event = legacy_event(schemaVersion=version) if version < 3 else fixture()
            event.pop('failureContext', None)
            event['schemaVersion'] = version
            if version < 4:
                event['deletionToken'] = 'a' * 64
            self.check(event)
            if version < 4:
                for key in ('failureContext', 'originalFailureContext'):
                    candidate = deepcopy(event)
                    candidate[key] = fixture()['failureContext']
                    self.check(candidate, False)

    def test_enums_are_closed_and_schema_matches_runtime(self):
        schema = self.schema.schema['$defs']['failureContext']
        for key, values in CONTEXT_ENUMS.items():
            self.assertEqual(schema['properties'][key]['enum'], list(values))
            for hostile in ('/Users/private/map.img', {'raw': 'secret'}, ['native'], None):
                candidate = fixture()
                candidate['failureContext'][key] = hostile
                self.check(candidate, False)
        for key, values in PROTECTION_ENUMS.items():
            self.assertEqual(schema['properties']['protection']['properties'][key]['enum'], list(values))

    def test_v4_null_is_absent_but_objects_remain_strict(self):
        for name in ('preflight', 'cleanup', 'contours-cleanup'):
            base = fixture(name)
            for terminal in ('absent', 'null', 'object'):
                for original in ('absent', 'null', 'object'):
                    if original == 'object' and 'originalFailureContext' not in base:
                        continue
                    candidate = deepcopy(base)
                    for key, value in (('failureContext', terminal), ('originalFailureContext', original)):
                        if value == 'absent':
                            candidate.pop(key, None)
                        elif value == 'null':
                            candidate[key] = None
                    self.check(candidate, original != 'object' or terminal == 'object')
        for outcome in ('FAILED', 'SUCCEEDED', 'NOT_STARTED'):
            candidate = fixture()
            candidate.update(failureContext=None, originalFailureContext=None, phaseOutcome=outcome)
            if outcome == 'SUCCEEDED':
                candidate.update(automaticFinishingResult='VERIFIED', failureStage=None, failureCode=None)
            else:
                candidate['automaticFinishingResult'] = 'NOT_REACHED'
            self.check(candidate)
        for version in (1, 2, 3):
            candidate = legacy_event(schemaVersion=version) if version < 3 else fixture()
            candidate.update(schemaVersion=version, deletionToken='a' * 64)
            candidate.pop('failureContext', None)
            for key in ('failureContext', 'originalFailureContext'):
                self.check({**candidate, key: None}, False)
        for key in ('failureContext', 'originalFailureContext'):
            for invalid in ({}, [], False, 0, ''):
                candidate = fixture('cleanup')
                candidate[key] = invalid
                self.check(candidate, False)

    def test_build32_wire_fixture_stays_accepted(self):
        # Reconstructed from the fixture in the immutable build32 tag, with its
        # release labels; not claimed to be captured production telemetry.
        event = json.loads((ROOT / 'contracts/fixtures/compatibility-event.valid-build32-without-context.json').read_text())
        self.assertEqual(event['appBuild'], '32')
        self.assertNotIn('failureContext', event)
        self.assertNotIn('originalFailureContext', event)
        self.check(event)
        self.check({**event, 'failureContext': None, 'originalFailureContext': None})

    def test_privacy_and_nonrecursive_allowlist(self):
        for key in ('rawPath', 'filename', 'serial', 'unitID', 'objectID', 'parentID', 'hash', 'sha256', 'nativeError', 'classSource', 'failureContext', 'originalFailureContext'):
            for location in ('context', 'protection', 'original'):
                candidate = fixture('cleanup')
                target = candidate['originalFailureContext'] if location != 'context' else candidate['failureContext']
                if location == 'protection':
                    target = target['protection']
                target[key] = 'private'
                self.check(candidate, False)
        for key in ('failureContext', 'originalFailureContext'):
            for bad in ({}, [], 'private'):
                candidate = fixture('cleanup')
                candidate[key] = bad
                self.check(candidate, False)

    def test_numeric_bounds_and_nullable_targets(self):
        for field, low, high in (('retryCount', 0, 255), ('nativeResultCode', -(2**31), 2**31 - 1)):
            for value in (low, high, low - 1, high + 1, True, False, '1'):
                candidate = fixture()
                candidate['failureContext'][field] = value
                self.check(candidate, type(value) is int and low <= value <= high)
        for field in COUNT_FIELDS + ('stableIdentityComparisonVersion',):
            low, high = (1, 2) if field == 'stableIdentityComparisonVersion' else (0, 16384)
            for value in (low, high, low - 1, high + 1, True, '1', None):
                candidate = fixture('cleanup')
                candidate['originalFailureContext']['protection'][field] = value
                self.check(candidate, type(value) is int and low <= value <= high)
        for field in TARGET_FIELDS:
            for value in (True, False, None, 0, 1, 'private'):
                candidate = fixture('cleanup')
                candidate['originalFailureContext']['protection'][field] = value
                self.check(candidate, value is None or type(value) is bool)
        for field in ('nativeCodeNamespace', 'nativeResultCode'):
            candidate = fixture()
            del candidate['failureContext'][field]
            self.check(candidate, False)

    def test_cleanup_and_optional_component_consistency(self):
        candidate = fixture('cleanup')
        del candidate['failureContext']
        self.check(candidate, False)
        for field, value in (('boundary', 'write'), ('componentKind', 'contours')):
            candidate = fixture('cleanup')
            candidate['failureContext'][field] = value
            self.check(candidate, False)
        for boundary in ('write', 'cleanup', 'initial_inventory', 'prewrite_protection'):
            candidate = fixture('cleanup')
            candidate['originalFailureContext']['boundary'] = boundary
            self.check(candidate, False)
        candidate = fixture('cleanup')
        candidate['failureStage'] = 'verify'
        self.check(candidate, False)
        for field, value in (('optionalComponentSelected', False), ('optionalComponentOutcome', 'VERIFIED'), ('optionalComponentFailureStage', 'verify')):
            candidate = fixture('contours-cleanup')
            candidate[field] = value
            self.check(candidate, False)
        candidate = fixture('contours-cleanup')
        candidate['failureContext']['componentKind'] = 'main'
        self.check(candidate, False)
        candidate = fixture('contours-cleanup')
        del candidate['failureContext']['componentKind']
        self.check(candidate, False)
        candidate = fixture()
        candidate.update(phaseOutcome='NOT_STARTED', automaticFinishingResult='NOT_REACHED')
        self.check(candidate, False)

    def test_persistence_roundtrip_duplicate_and_old_null(self):
        db = IntakeDatabase()
        self.addCleanup(db.sqlite.close)
        candidate = validate_event(json.dumps(fixture('cleanup')).encode())
        self.assertTrue(db.insert_compatibility_event(candidate))
        row = db.rows()[0]
        self.assertEqual(row['failure_context'], candidate['failureContext'])
        self.assertEqual(row['original_failure_context'], candidate['originalFailureContext'])
        replacement = deepcopy(candidate)
        replacement['failureContext']['devicePresence'] = 'absent'
        self.assertFalse(db.insert_compatibility_event(replacement))
        self.assertEqual(db.rows()[0]['failure_context'], candidate['failureContext'])
        old = fixture()
        del old['failureContext']
        old['id'] = 'aabbccdd-1111-4111-8111-111111111112'
        self.assertTrue(db.insert_compatibility_event(old))
        self.assertIsNone(db.rows()[1]['failure_context'])
        self.assertIsNone(db.rows()[1]['original_failure_context'])

    def test_observed_contradictions_and_cleanup_attempt(self):
        for name in ('cleanup', 'contours-cleanup'):
            candidate = fixture(name)
            candidate.update(cleanupAttempted=False, cleanupSucceeded=False)
            self.check(candidate, False)
            del candidate['originalFailureContext']
            self.check(candidate, False)
        for reason, field, bad in (
            ('target-present-before-write', 'targetPresent', False),
            ('target-missing', 'targetPresent', True),
            ('target-duplicate', 'targetUnique', True),
            ('target-duplicate', 'targetPresent', False),
            ('target-filename-mismatch', 'targetFilenameMatches', True),
            ('target-size-mismatch', 'targetSizeMatches', True),
        ):
            for original in (False, True):
                candidate = fixture('cleanup')
                context = candidate['originalFailureContext']
                context['protection'] = {'protectionBoundary': 'post-write', 'protectionReason': reason, field: bad}
                if reason == 'target-present-before-write':
                    context['boundary'] = 'prewrite_protection'
                    context['protection']['protectionBoundary'] = 'pre-write'
                if not original:
                    candidate['failureContext'] = candidate.pop('originalFailureContext')
                    candidate['failureStage'] = BOUNDARY_STAGES[context['boundary']]
                    candidate['failureCode'] = 'INSTALL_FAILED_PROTECTION_VIOLATION'
                self.check(candidate, False)
                context['protection'][field] = None
                self.check(candidate)
                del context['protection'][field]
                self.check(candidate)

    def test_declined_cleanup_from_released_clients(self):
        # 1.0.0 refuses automatic cleanup before any device mutation and still
        # sends a derived cleanup context with cleanupAttempted=false.
        declined = fixture('cleanup-declined')
        self.check(declined)
        for change in (
            {'failureContext': {**declined['failureContext'], 'classificationSource': 'native'}},
            {'failureContext': {**declined['failureContext'], 'resultKind': 'native_error'}},
            {'failureContext': {**declined['failureContext'], 'nativeCodeNamespace': 'terento_map_write', 'nativeResultCode': -7}},
            {'cleanupSucceeded': True},
            {'originalFailureContext': None},
        ):
            candidate = deepcopy(declined)
            candidate.update(deepcopy(change))
            self.check(candidate, False)
        candidate = deepcopy(declined)
        del candidate['originalFailureContext']
        self.check(candidate, False)

    def test_map_write_native_code(self):
        candidate = fixture('preflight')
        candidate['failureContext'].update(boundary='write', operation='write', classificationSource='native',
                                          resultKind='native_error', nativeCodeNamespace='terento_map_write',
                                          nativeResultCode=-7)
        candidate['failureContext'].pop('nativeCategory', None)
        candidate.update(failureStage='write', failureCode='INSTALL_FAILED_WRITE', writeStarted=True,
                         phaseOutcome='FAILED', automaticFinishingResult='FAILED', nativeFailureCode='SEND_OBJECT_FAILED')
        self.check(candidate)

    def test_map_write_send_step_and_ptp_response(self):
        # Next client: the step of a failed native send and the PTP response
        # the watch returned (or the Mac's PTP-layer error) for that step.
        def send_failure(**context):
            candidate = fixture('preflight')
            candidate['failureContext'].update(boundary='write', operation='write', classificationSource='native',
                                              resultKind='native_error', nativeCodeNamespace='terento_map_write',
                                              nativeResultCode=-7, **context)
            candidate['failureContext'].pop('nativeCategory', None)
            candidate.update(failureStage='write', failureCode='INSTALL_FAILED_WRITE', writeStarted=True,
                             phaseOutcome='FAILED', automaticFinishingResult='FAILED', nativeFailureCode='SEND_OBJECT_FAILED')
            return candidate

        for step in CONTEXT_ENUMS['writeFailureStep']:
            with self.subTest(step=step):
                self.check(send_failure(writeFailureStep=step))
        for step, code in (('object_info', 0x2019), ('object_info', 0x200C), ('object_data', 0x02FF),
                           ('object_data', 1), ('object_info', 0xFFFF)):
            with self.subTest(step=step, code=code):
                self.check(send_failure(writeFailureStep=step, ptpResponseCode=code))
        for hostile in (
            {'writeFailureStep': 'Object Info'}, {'writeFailureStep': ''}, {'writeFailureStep': None},
            {'writeFailureStep': 'object_info', 'ptpResponseCode': 0},
            {'writeFailureStep': 'object_info', 'ptpResponseCode': 0x10000},
            {'writeFailureStep': 'object_info', 'ptpResponseCode': '0x2019'},
            {'writeFailureStep': 'object_info', 'ptpResponseCode': True},
            {'writeFailureStep': 'source_open', 'ptpResponseCode': 0x2019},
            {'writeFailureStep': 'unknown', 'ptpResponseCode': 0x2019},
            {'ptpResponseCode': 0x2019},
            {'writeFailureStep': 'object_info', 'ptpText': 'Device Busy'},
        ):
            with self.subTest(hostile=hostile):
                self.check(send_failure(**hostile), False)
        # Only an attempted native send (-7) has a send step; a refusal (-25)
        # or any other namespace never carries one.
        refused = send_failure()
        refused['failureContext']['nativeResultCode'] = -25
        self.check(refused)
        refused['failureContext']['writeFailureStep'] = 'object_info'
        self.check(refused, False)
        verify = fixture('preflight')
        verify['failureContext'].update(boundary='readback', operation='readback', classificationSource='native',
                                       executionMode='worker', resultKind='native_error',
                                       nativeCodeNamespace='terento_map_verify', nativeResultCode=-7,
                                       writeFailureStep='object_data', ptpResponseCode=0x02FF)
        verify['failureContext'].pop('nativeCategory', None)
        verify.update(failureStage='verify', failureCode='INSTALL_BLOCKED_VERIFICATION_REQUIRED', writeStarted=True,
                      remoteObjectCreated=True, cleanupAttempted=False, cleanupSucceeded=False,
                      transferProgressBucket='100', phaseOutcome='FAILED', automaticFinishingResult='FAILED',
                      nativeFailureCode='READBACK_FAILED')
        self.check(verify, False)
        # Both schemas and the app's closed enum carry exactly these values.
        support = json.loads((ROOT / 'contracts/support-report.schema.json').read_text())
        self.assertEqual(support['$defs']['failureContext']['properties']['writeFailureStep']['enum'],
                         list(CONTEXT_ENUMS['writeFailureStep']))
        swift = (ROOT / 'app/TerentoCore/Sources/TerentoPoC/Installation/InstallationTransportProtocols.swift').read_text()
        enum = swift.split('enum WriteFailureStep', 1)[1].split('\n    }\n', 1)[0]
        self.assertEqual(re.findall(r'= "([^"]+)"', enum), list(CONTEXT_ENUMS['writeFailureStep']))
        # Admin and the GitHub issue body show the step and a named PTP response.
        context = send_failure(writeFailureStep='object_info', ptpResponseCode=0x2019)['failureContext']
        row = {'map_result_index': 0, 'failure_context': context}
        _, report = _github_issue_report('Edge 540', [row])
        self.assertIn('Failure write failure step: object\\_info', report)
        self.assertIn('Failure ptp response code: 0x2019 DeviceBusy', report)
        details = _diagnostic_technical_details(row, 1)
        self.assertIn('object_info', details)
        self.assertIn('0x2019 DeviceBusy', details)
        row['failure_context'] = send_failure(writeFailureStep='object_data', ptpResponseCode=0x7777)['failureContext']
        _, report = _github_issue_report('Edge 540', [row])
        self.assertIn('Failure ptp response code: 0x7777', report)
        row['failure_context'] = send_failure()['failureContext']
        _, report = _github_issue_report('Edge 540', [row])
        self.assertIn('Failure write failure step: unavailable', report)
        self.assertIn('Failure ptp response code: unavailable', report)

    def test_conflicting_apps_only_with_busy_session(self):
        # Apps newer than 1.3.0: the known apps running when the watch's
        # session could not be opened (terento_snapshot -5); [] = none running.
        def busy(**context):
            candidate = fixture('preflight')
            candidate['failureContext'].update(boundary='initial_snapshot', operation='snapshot',
                                              classificationSource='native', resultKind='native_error',
                                              nativeCategory='session_open', nativeCodeNamespace='terento_snapshot',
                                              nativeResultCode=-5, **context)
            return candidate

        for apps in ([], ['garmin_express'], ['garmin_express_service', 'openmtp'], list(CONFLICTING_APPS)):
            with self.subTest(apps=apps):
                self.check(busy(conflictingApps=apps))
        for hostile in (['Garmin Express'], ['garmin_express', 'garmin_express'], 'garmin_express', [None],
                        [{'name': 'x'}], ['/Applications/Garmin Express.app'], None, list(CONFLICTING_APPS) + ['openmtp']):
            with self.subTest(hostile=hostile):
                self.check(busy(conflictingApps=hostile), False)
        other = busy(conflictingApps=['openmtp'])
        other['failureContext']['nativeResultCode'] = -2
        self.check(other, False)
        support = json.loads((ROOT / 'contracts/support-report.schema.json').read_text())
        for schema in (support, self.schema.schema):
            self.assertEqual(schema['$defs']['failureContext']['properties']['conflictingApps']['items']['enum'],
                             list(CONFLICTING_APPS))
        row = {'map_result_index': 0, 'failure_context': busy(conflictingApps=['garmin_express_service'])['failureContext']}
        _, report = _github_issue_report('Edge 840', [row])
        self.assertIn('garmin\\_express\\_service', report)
        self.assertIn('garmin_express_service', _diagnostic_technical_details(row, 1))
        row['failure_context'] = busy(conflictingApps=[])['failureContext']
        self.assertIn('none running', _diagnostic_technical_details(row, 1))
        row['failure_context'] = busy()['failureContext']
        _, report = _github_issue_report('Edge 840', [row])
        self.assertIn('Failure conflicting apps: unavailable', report)

    def test_affected_folder_is_a_closed_coarse_location(self):
        schema = self.schema.schema['$defs']['failureContext']['properties']['protection']['properties']
        self.assertEqual(schema['affectedFolder']['enum'], list(AFFECTED_FOLDERS))
        support = json.loads((ROOT / 'contracts/support-report.schema.json').read_text())
        support_lists = []

        def collect(node):
            if isinstance(node, dict):
                if 'affectedFolder' in node.get('properties', {}):
                    support_lists.append(node['properties']['affectedFolder']['enum'])
                for value in node.values():
                    collect(value)
            elif isinstance(node, list):
                for value in node:
                    collect(value)
        collect(support)
        self.assertEqual(support_lists, [list(AFFECTED_FOLDERS)])
        for folder in ('Metrics', 'Sleep', 'map-file', 'garmin-root', 'garmin-other', 'outside-garmin'):
            for key in ('failureContext', 'originalFailureContext'):
                with self.subTest(folder=folder, key=key):
                    candidate = fixture('cleanup')
                    if key == 'failureContext':
                        candidate['failureContext'] = candidate.pop('originalFailureContext')
                        candidate['failureStage'] = 'verify'
                    candidate[key]['protection']['affectedFolder'] = folder
                    self.check(candidate)
        for hostile in ('/GARMIN/Metrics/private.fit', 'metrics', 'Music', '', None, 1, ['Metrics']):
            with self.subTest(hostile=hostile):
                candidate = fixture('cleanup')
                candidate['originalFailureContext']['protection']['affectedFolder'] = hostile
                self.check(candidate, False)
        for reason in PROTECTION_ENUMS['protectionReason']:
            if reason in DELTA_REASONS:
                continue
            with self.subTest(reason=reason):
                candidate = fixture('cleanup')
                context = candidate['originalFailureContext']
                context['protection'] = {'protectionReason': reason, 'protectionBoundary': 'post-write',
                                         'affectedFolder': 'Metrics'}
                if reason == 'target-present-before-write':
                    context['boundary'] = 'prewrite_protection'
                    context['protection']['protectionBoundary'] = 'pre-write'
                self.check(candidate, False)
        # The app's closed enum sends exactly these values, in this order.
        swift = (ROOT / 'app/TerentoCore/Sources/TerentoPoC/Installation/InstallationTransportProtocols.swift').read_text()
        enum = swift.split('enum AffectedFolder', 1)[1].split('\n    }\n', 1)[0]
        self.assertEqual(re.findall(r'= "([^"]+)"', enum), list(AFFECTED_FOLDERS))
        declined = fixture('cleanup-declined')
        declined['originalFailureContext']['protection']['affectedFolder'] = 'Metrics'
        self.check(declined)
        row = {'map_result_index': 0, 'failure_context': declined['originalFailureContext']}
        _, report = _github_issue_report('Test watch', [row])
        self.assertIn('Failure affectedfolder: Metrics', report)
        self.assertIn('affectedFolder', _diagnostic_technical_details(row, 1))

    def test_inventory_rule_names_the_broken_rule_and_side(self):
        schema = self.schema.schema['$defs']['failureContext']['properties']['protection']['properties']
        self.assertEqual(schema['inventoryRule']['enum'], list(INVENTORY_RULES))
        self.assertEqual(schema['inventorySide']['enum'], list(INVENTORY_SIDES))
        support = json.loads((ROOT / 'contracts/support-report.schema.json').read_text())
        support_lists = []

        def collect(node):
            if isinstance(node, dict):
                if 'affectedFolder' in node.get('properties', {}):
                    support_lists.append((node['properties']['inventoryRule']['enum'],
                                          node['properties']['inventorySide']['enum']))
                for value in node.values():
                    collect(value)
            elif isinstance(node, list):
                for value in node:
                    collect(value)
        collect(support)
        self.assertEqual(support_lists, [(list(INVENTORY_RULES), list(INVENTORY_SIDES))])

        def prewrite(**protection):
            candidate = fixture()
            candidate['failureStage'] = 'preflight'
            candidate['failureContext'] = {
                'boundary': 'prewrite_protection', 'classificationSource': 'derived', 'devicePresence': 'unknown',
                'operation': 'protection_check', 'resultKind': 'protection_failed',
                'protection': {'protectionBoundary': 'pre-write', 'protectionReason': 'inventory-ambiguous',
                               'beforeObjectCount': 546, 'afterObjectCount': 546, 'targetPresent': False,
                               'targetUnique': False, **protection},
            }
            return candidate

        for rule in INVENTORY_RULES:
            for side in INVENTORY_SIDES:
                with self.subTest(rule=rule, side=side):
                    if rule == 'unresolved-difference':
                        self.check(prewrite(inventoryRule=rule))
                        self.check(prewrite(inventoryRule=rule, inventorySide=side), False)
                    else:
                        self.check(prewrite(inventoryRule=rule, inventorySide=side))
                        self.check(prewrite(inventoryRule=rule), False)
        # A released client without the fields stays accepted.
        self.check(prewrite())
        for hostile in ('/GARMIN/Map/x.img', 'malformedLocation', '', None, 1, ['missing-ancestor']):
            with self.subTest(hostile=hostile):
                self.check(prewrite(inventoryRule=hostile, inventorySide='live'), False)
                self.check(prewrite(inventoryRule='missing-ancestor', inventorySide=hostile), False)
        self.check(prewrite(inventorySide='live'), False)
        for reason in PROTECTION_ENUMS['protectionReason']:
            if reason == 'inventory-ambiguous':
                continue
            with self.subTest(reason=reason):
                candidate = prewrite(inventoryRule='missing-ancestor', inventorySide='baseline')
                candidate['failureContext']['protection']['protectionReason'] = reason
                for key in ('targetPresent', 'targetUnique'):
                    candidate['failureContext']['protection'].pop(key)
                self.check(candidate, False)
        # Post-write inventories use the same names.
        postwrite = fixture('cleanup')
        postwrite['originalFailureContext']['protection'] = {
            'protectionBoundary': 'post-write', 'protectionReason': 'inventory-ambiguous',
            'inventoryRule': 'ambiguous-location', 'inventorySide': 'live'}
        postwrite['originalFailureContext']['boundary'] = 'postwrite_protection'
        self.check(postwrite)
        # The app's closed enums send exactly these values, in this order.
        swift = (ROOT / 'app/TerentoCore/Sources/TerentoPoC/Installation/InstallationTransportProtocols.swift').read_text()
        rules = swift.split('enum InventoryRule', 1)[1].split('\n    }\n', 1)[0]
        sides = swift.split('enum InventorySide', 1)[1].split('\n    }\n', 1)[0]
        self.assertEqual(re.findall(r'= "([^"]+)"', rules), list(INVENTORY_RULES))
        self.assertEqual(re.findall(r'= "([^"]+)"', sides), list(INVENTORY_SIDES))
        candidate = prewrite(inventoryRule='missing-ancestor', inventorySide='baseline')
        row = {'map_result_index': 0, 'failure_context': candidate['failureContext']}
        _, report = _github_issue_report('Test watch', [row])
        self.assertIn('Failure inventoryrule: missing-ancestor', report)
        self.assertIn('Failure inventoryside: baseline', report)
        details = _diagnostic_technical_details(row, 1)
        self.assertIn('inventoryRule', details)
        self.assertIn('missing-ancestor', details)

    def test_map_verify_native_code(self):
        # Next client: the native sampled read-back result after a complete
        # write; automatic cleanup is declined and the original failure kept.
        candidate = fixture('preflight')
        candidate['failureContext'].update(boundary='readback', operation='readback', classificationSource='native',
                                          executionMode='worker', resultKind='native_error',
                                          nativeCodeNamespace='terento_map_verify', nativeResultCode=-11)
        candidate['failureContext'].pop('nativeCategory', None)
        candidate.update(failureStage='verify', failureCode='INSTALL_BLOCKED_VERIFICATION_REQUIRED', writeStarted=True,
                         remoteObjectCreated=True, cleanupAttempted=False, cleanupSucceeded=False,
                         transferProgressBucket='100', phaseOutcome='FAILED', automaticFinishingResult='FAILED',
                         nativeFailureCode='READBACK_FAILED')
        self.check(candidate)
        candidate['failureContext']['nativeCodeNamespace'] = 'terento_map_readback'
        self.check(candidate, False)

    def test_protection_reason_boundary_matrix(self):
        allowed = {
            'target-present-before-write': {'prewrite_protection'},
            'target-missing': {'target_validation', 'postwrite_protection'},
            'target-duplicate': {'target_validation', 'postwrite_protection'},
            'target-invalid': {'target_validation', 'postwrite_protection'},
            'target-filename-mismatch': {'target_validation', 'postwrite_protection'},
            'target-size-mismatch': {'target_validation', 'postwrite_protection'},
            'non-target-object-added': {'prewrite_protection', 'postwrite_protection'},
            'preexisting-object-removed': {'prewrite_protection', 'postwrite_protection'},
            'preexisting-object-changed': {'prewrite_protection', 'postwrite_protection'},
            'inventory-ambiguous': {'prewrite_protection', 'postwrite_protection'},
        }
        self.assertEqual(set(allowed), set(PROTECTION_ENUMS['protectionReason']))
        for reason, boundaries in allowed.items():
            for boundary in BOUNDARIES:
                for original in (False, True):
                    for nullable in (False, True):
                        with self.subTest(reason=reason, boundary=boundary, original=original, nullable=nullable):
                            candidate = fixture('cleanup')
                            context = candidate['originalFailureContext']
                            context['boundary'] = boundary
                            context['protection'] = {
                                'protectionReason': reason,
                                'protectionBoundary': 'pre-write' if boundary == 'prewrite_protection' else 'post-write',
                            }
                            if nullable:
                                context['protection'].update(dict.fromkeys(TARGET_FIELDS))
                            if not original:
                                candidate['failureContext'] = candidate.pop('originalFailureContext')
                                candidate['failureStage'] = BOUNDARY_STAGES[boundary]
                            self.check(candidate, boundary in boundaries)

    def test_report_preserves_zero_false_and_unknown(self):
        context = fixture()['failureContext']
        context['nativeResultCode'] = 0
        row = {'map_result_index': 0, 'failure_context': context}
        _, report = _github_issue_report('Test watch', [row])
        self.assertIn('Failure retry count: 0', report)
        self.assertIn('Failure native result code: 0', report)
        row['failure_context'] = fixture('cleanup')['originalFailureContext']
        row['failure_context']['protection']['targetItemIDMatches'] = False
        _, report = _github_issue_report('Test watch', [row])
        self.assertIn('Failure targetitemidmatches: False', report)
        self.assertIn('Failure targetpathmatches: unavailable', report)

    def test_reports_keep_component_and_result_provenance(self):
        db = IntakeDatabase()
        self.addCleanup(db.sqlite.close)
        candidate = fixture('contours-cleanup')
        candidate.update(provider='custom', region='custom', mapRelease='custom')
        db.insert_compatibility_event(candidate)
        row = db.rows()[0]
        sibling = dict(row, provider='opentopomap', map_result_index=1, failure_context=None, original_failure_context=None)
        _, report = _github_issue_report('Test watch', [sibling, row])
        first, second = report.split('## mapResultIndex 0 diagnostics')
        self.assertIn('Source: Custom import', second)
        self.assertIn('manually imported IMG', second)
        self.assertIn('Original file provenance: not tracked', second)
        self.assertIn('Failure stage: cleanup', second)
        self.assertIn('Failure component: contours', second)
        self.assertIn('Original failure protection reason: preexisting-object-changed', second)
        self.assertIn('Failure boundary: unavailable', first)
        self.assertNotIn('postwrite_protection', first)
        technical = _diagnostic_technical_details(row, 1)
        self.assertIn('cleanup', technical)
        self.assertIn('targetItemIDMatches', technical)
        # Telemetry strings are escaped even when they look like markup; only
        # the module's own Yes/No/— markup is emitted as is.
        hostile = _diagnostic_technical_details(dict(
            row, transport="<span></dd></dl></details></dialog><a href='https://evil.example'>Sign in</a>",
            raw_mtp_model="<span>fenix</span>", cleanup_attempted=None, cleanup_succeeded=True), 1)
        self.assertNotIn("<a href='https://evil.example'>", hostile)
        self.assertIn("&lt;span&gt;&lt;/dd&gt;", hostile)
        self.assertIn("&lt;span&gt;fenix&lt;/span&gt;", hostile)
        self.assertIn("<dt>Cleanup succeeded</dt><dd>Yes</dd>", hostile)
        self.assertNotIn('postwrite_protection', _diagnostic_technical_details(sibling, 1))
        malicious = dict(row, failure_context={'boundary': '/Users/private', 'filename': 'secret.img'})
        _, report = _github_issue_report('Test watch', [malicious])
        self.assertNotIn('/Users/private', report)
        self.assertNotIn('secret.img', report)
