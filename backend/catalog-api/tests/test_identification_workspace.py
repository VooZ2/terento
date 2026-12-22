"""Presentation contract: source decisions are never exact-model approval."""
import unittest
from copy import deepcopy
from terento_catalog.admin import device_identification_page


def mapping(status='PENDING', **changes):
    return dict(dict(id=1, kind='XML_PART_NUMBER', value='006-B4953-00', status=status,
                     source_url='https://apps.garmin.com/source', source_version='reviewed revision',
                     source_names=['fenix® 9 Pro - 47 mm', 'fenix® 9 Pro - inReach 47 mm'], history=[]), **changes)


def device(key='watch', **changes):
    return dict(dict(id=key, model='fēnix 9 Pro', variant='47 mm, AMOLED, inReach',
                     identityMappings=[mapping()]), **changes)


class ModelSourcesTests(unittest.TestCase):
    def render(self, devices, **kwargs):
        return device_identification_page(devices, {'username': 'operator'}, 'csrf-test', **kwargs).decode()

    def main(self, devices, **kwargs):
        return self.render(devices, **kwargs).split('<main', 1)[1].split('</main>', 1)[0]

    def test_list_is_model_code_and_one_state(self):
        main = self.main([device()])
        self.assertIn('<h1>Model sources</h1>', main)
        self.assertIn("<th scope='col'>Model</th><th scope='col'>Garmin code</th>"
                      "<th scope='col' class='column-status'>State</th></tr>", main)
        self.assertEqual(main.count("<tr data-source-state='pending'>"), 1)
        # The list changes nothing: no form that saves, no row action.
        self.assertNotIn("method='post'", main)
        self.assertNotIn('Action', main)
        self.assertNotIn("class='back-link'", main)

    def test_state_says_what_the_links_of_a_model_add_up_to(self):
        for mappings, state, text in (
            ([], 'missing', 'No source'),
            ([mapping()], 'pending', 'Needs review'),
            ([mapping('APPROVED')], 'approved', 'Approved'),
            ([mapping('REJECTED')], 'rejected', 'Rejected'),
            ([mapping('APPROVED'), mapping(id=2)], 'pending', '1 of 2 approved'),
            ([mapping('APPROVED'), mapping('REJECTED', id=2)], 'approved', '1 of 2 approved'),
        ):
            with self.subTest(text=text, state=state):
                rows = self.main([device(identityMappings=mappings)]).split("id='identification-rows'", 1)[1]
                self.assertIn(f"data-source-state='{state}'", rows)
                self.assertIn(f'<span>{text}</span>', rows)

    def test_pending_models_come_first(self):
        body = self.main([device('approved', model='AAA', identityMappings=[mapping('APPROVED')]), device('pending', model='ZZZ')])
        self.assertLess(body.index('device=pending'), body.index('device=approved'))

    def test_summary_is_plain_numbers(self):
        rows = [device('pending'), device('approved', identityMappings=[mapping('APPROVED')]),
                device('rejected', identityMappings=[mapping('REJECTED')]), device('missing', identityMappings=[])]
        main = self.main(rows)
        card = main.split("aria-label='Model source states'", 1)[1].split("<section class='identification-list'", 1)[0]
        for label in ('Needs review', 'Approved', 'Rejected', 'No source'):
            self.assertIn(f"<span class='admin-metric-label'>{label}</span>", card)
        self.assertEqual(card.count(">1</strong>"), 4)
        for absent in ('admin-scope-chip', "data-tone='danger'"):
            self.assertNotIn(absent, card)

    def test_filter_bar_opens_at_all_and_the_query_fills_the_search(self):
        body = self.render([device(), device('approved', identityMappings=[mapping('APPROVED')])], query='<fēnix>')
        bar = body.split("id='identification-filters'", 1)[1].split('</form>', 1)[0]
        for state, label in (('all', 'All'), ('pending', 'Needs review'), ('approved', 'Approved'),
                             ('rejected', 'Rejected'), ('missing', 'No source')):
            pressed = 'true' if state == 'all' else 'false'
            self.assertIn(f"data-source-filter='{state}' aria-pressed='{pressed}'>{label}</button>", bar)
        self.assertIn("value='&lt;fēnix&gt;'", bar)
        self.assertIn("aria-live='polite'>2 models</p>", bar)
        self.assertIn("id='identification-filter-empty' data-state='filtered' hidden>No models for this filter.</p>", body)
        self.assertIn("addEventListener('admin:table-sorted'", body)

    def test_unknown_model_and_empty_catalog(self):
        self.assertIn("role='alert'>This model is unavailable.</p>", self.main([device()], device_id='missing'))
        empty = self.main([])
        self.assertIn('No models in the catalog.', empty)
        self.assertNotIn("id='identification-filters'", empty)

    def test_detail_names_the_model_and_lists_its_codes(self):
        rows = [device(), device('other', variant='51 mm', identityMappings=[mapping('REJECTED')])]
        before = deepcopy(rows)
        body = self.render(rows, device_id='watch')
        main = body.split('<main', 1)[1].split('</main>', 1)[0]
        self.assertIn('<h1>fēnix 9 Pro · 47 mm, AMOLED, inReach</h1>', main)
        self.assertIn("<p class='back-link'><a href='/admin/device-identification'>", main)
        for heading in ('Garmin code', 'Source says', 'Source', 'State', 'Decision'):
            self.assertIn(f'>{heading}</th>', main)
        self.assertIn('fenix® 9 Pro - inReach 47 mm', main)
        self.assertIn('Also: fēnix 9 Pro · 51 mm', main)  # the same code names two models
        self.assertNotIn("id='identification-filters'", main)
        self.assertEqual(rows, before)
        self.assertIn('No source for this model.', self.main([device(identityMappings=[])], device_id='watch'))

    def test_change_form_is_closed_and_has_no_default_decision(self):
        body = self.render([device(identityMappings=[mapping(), mapping(id=2, kind='USB', value='091e:5359')])], device_id='watch')
        form = body.split("<summary>Change a decision</summary>", 1)[1].split('</form>', 1)[0]
        for text in ("method='post' action='/admin/devices/identity-mapping'", "name='csrf_token' value='csrf-test'",
                     "<select name='mapping_id'><option value='1'>006-B4953-00", "<option value='2'>091e:5359", "name='reason' required",
                     "name='status' value='APPROVED'>Approve<", "name='status' value='REJECTED'>Reject<"):
            self.assertIn(text, form)
        self.assertNotIn("<select name='status'", form)
        self.assertNotIn("<details class='admin-card admin-disclosure' open", body)
        for text in ('new FormData(form, event.submitter)', "document.querySelectorAll('.identity-mapping-review')",
                     'controller.abort(), 20000', 'Could not confirm the save.', 'Your session expired.',
                     "if (!response.redirected) throw new Error('save')"):
            self.assertIn(text, body)

    def test_source_values_are_escaped_and_unsafe_source_is_not_linked(self):
        body = self.render([device(identityMappings=[mapping('REJECTED', source_url='javascript:alert(1)',
                    source_names=['<img src=x onerror=alert(1)>'], review_reason='<script>bad</script>')])], device_id='watch')
        for unsafe in ('href="javascript:', "href='javascript:", '<img src=x', '<script>bad'):
            self.assertNotIn(unsafe, body)
        self.assertIn('&lt;img src=x onerror=alert(1)&gt;', body)
        self.assertIn('<td>No link</td>', body)

    def test_codes_follow_the_same_order_and_share_one_technical_disclosure(self):
        rows = [device(identityMappings=[mapping(kind='RETAIL_SKU', value='010-1'), mapping(), mapping(kind='USB', value='091e:5359')])]
        body = self.main(rows, device_id='watch')
        self.assertLess(body.index('006-B4953-00'), body.index('091e:5359'))
        self.assertLess(body.index('091e:5359'), body.index('010-1'))
        self.assertEqual(body.count('<summary>Technical details</summary>'), 1)

    def test_a_decision_shows_its_reason_and_who_made_it(self):
        entry = dict(previous_status='PENDING', new_status='APPROVED', created_at='2026-09-15')
        for reason, reviewed_by, shown, author in (
            ('Evidence checked', 1, 'Evidence checked', 'administrator 1'),
            ('Claude agent: Garmin names this model', None, 'Garmin names this model', 'Claude'),
            ('Imported', None, 'Imported', 'catalog import'),
        ):
            with self.subTest(author=author):
                body = self.main([device(identityMappings=[mapping('APPROVED', review_reason=reason, reviewed_by=reviewed_by,
                                 reviewed_at='2026-09-15', history=[dict(entry, reason=reason, reviewed_by=reviewed_by)])])], device_id='watch')
                decision = body.split("<td class='row-detail'>", 1)[1].split('</td>', 1)[0]
                self.assertTrue(decision.startswith(shown), decision)
                self.assertEqual('Claude' in decision, author == 'Claude')
                history = body.split("<ul class='identification-history'>", 1)[1].split('</ul>', 1)[0]
                self.assertIn(author, history)
                self.assertIn('Pending → Approved', history)


if __name__ == '__main__':
    unittest.main()
