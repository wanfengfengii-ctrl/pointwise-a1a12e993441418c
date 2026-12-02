from copy import deepcopy

from tests.support import WorkshopCase, sample


class PublicationTests(WorkshopCase):
    def test_same_text_occurs_at_two_print_positions(self):
        case = sample()
        saved = self.save(case['draft'])
        self.assertEqual(saved['revision'], 1)
        self.assertEqual(saved['paragraphs'][1]['lines'], saved['paragraphs'][2]['lines'])
        proof = self.prove(saved['draft_id'])
        self.assertEqual([page['page_id'] for page in proof['pages']], ['A', 'B', 'C'])
        expected = [
            {'occurrence_id': 'x', 'range': {'first': 1, 'last': 2}},
            {'occurrence_id': 'y', 'range': {'first': 3, 'last': 4}},
        ]
        self.assertEqual(proof['pages'][1]['occurrences'], expected)
        cue = proof['references'][0]
        self.assertEqual(cue['source_page_id'], 'A')
        self.assertEqual(cue['target_page_id'], 'B')
        self.assertEqual(cue['target_occurrence_ids'], ['y'])
        self.assertEqual(cue['target_range'], {'first': 3, 'last': 4})
        publication = self.approve(proof['proof_id'], case['entrances'])
        edition_id = publication['edition']['edition_id']
        self.assertEqual(publication['current_edition_id'], edition_id)
        receipt = self.issue(edition_id, 'detail')
        self.assertEqual(receipt['page']['occurrences'], expected)
        self.assertEqual(receipt['page']['lines'], case['draft']['paragraphs'][1]['lines'] * 2)
        self.assertEqual(receipt['range'], {'first': 1, 'last': 4})

    def test_draft_validation_does_not_use_revision_numbers(self):
        valid = sample()['draft']
        invalid = [
            {**valid, 'paragraphs': []},
            {**valid, 'paragraphs': [{'occurrence_id': 'cover', 'lines': []}]},
            {**valid, 'paragraphs': [{'occurrence_id': 'cover', 'lines': [' ', '\t']}]},
            {**valid, 'paragraphs': valid['paragraphs'] + [valid['paragraphs'][0]]},
            {**valid, 'references': [valid['references'][0], valid['references'][0]]},
        ]
        for field in ('source', 'first', 'last'):
            other = deepcopy(valid)
            other['references'][0][field] = 'missing'
            invalid.append(other)
        for index, payload in enumerate(invalid):
            with self.subTest(index=index):
                self.request('/drafts', payload, status=422)
        first = self.save(valid)
        self.request('/drafts', invalid[-1], status=422)
        second = self.save(sample('revised-route')['draft'])
        self.assertEqual((first['revision'], second['revision']), (1, 2))
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM drafts'), 2)

    def test_explicit_blank_lines_keep_their_positions(self):
        paragraph = {'occurrence_id': 'notice', 'lines': ['  路线 ', '', '请慢行', ' ' ]}
        draft = self.save({'book': 'blank-lines', 'paragraphs': [paragraph], 'references': []})
        proof = self.prove(draft['draft_id'])
        self.assertEqual(len(proof['pages']), 1)
        self.assertEqual(proof['pages'][0]['lines'], paragraph['lines'])
        self.assertEqual(proof['pages'][0]['occurrences'], [
            {'occurrence_id': 'notice', 'range': {'first': 1, 'last': 4}},
        ])

    def test_previous_proof_retains_its_revision(self):
        original = sample()
        revised = sample('revised-route')
        old_draft = self.save(original['draft'])
        old_proof = self.prove(old_draft['draft_id'])
        new_draft = self.save(revised['draft'])
        new_proof = self.prove(new_draft['draft_id'])
        self.assertEqual((old_proof['revision'], new_proof['revision']), (1, 2))

        old = self.approve(old_proof['proof_id'], original['entrances'])['edition']
        new = self.approve(new_proof['proof_id'], revised['entrances'])['edition']
        self.assertEqual(self.current_id(), new['edition_id'])
        self.assertEqual(old['draft_id'], old_draft['draft_id'])
        self.assertEqual(old['proof_id'], old_proof['proof_id'])
        old_page = self.issue(old['edition_id'])['page']
        self.assertEqual(old_page['lines'], old_proof['pages'][0]['lines'])
        self.assertEqual(old_page['occurrences'], old_proof['pages'][0]['occurrences'])
        self.assertEqual(old_page['references'], [old_proof['references'][0]])
        new_page = self.issue(new['edition_id'])['page']
        self.assertEqual(new_page['page_id'], 'B')
        self.assertEqual(new_page['lines'], revised['draft']['paragraphs'][1]['lines'])

    def test_oversize_has_no_proof_id(self):
        lines = ['路线说明', '第 2 行', '第 3 行', '第 4 行', '第 5 行']
        draft = self.save({
            'book': 'oversize',
            'paragraphs': [{'occurrence_id': 'notice', 'lines': lines}],
            'references': [],
        })
        error = self.prove(draft['draft_id'], 4, status=422)
        self.assertNotIn('proof_id', error)
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM proofs'), 0)
        proof = self.prove(draft['draft_id'], 5)
        self.assertEqual(proof['pages'][0]['lines'], lines)
        self.assertEqual(proof['pages'][0]['occurrences'][0]['range'], {'first': 1, 'last': 5})

    def test_invalid_capacity_has_no_proof(self):
        draft = self.save(sample()['draft'])
        for value in (0, -4, 2.5, 4.0, True, False, None, '4'):
            with self.subTest(capacity=value):
                self.prove(draft['draft_id'], value, status=422)
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM proofs'), 0)

    def test_cross_page_target_cannot_be_signed(self):
        existing = self.publish()
        payload = sample()['draft']
        payload['paragraphs'][1]['lines'].append('再前进一步')
        payload['paragraphs'][2]['lines'].append('保持扶手可用')
        payload['references'][0]['first'] = 'x'
        draft = self.save(payload)
        self.prove(draft['draft_id'], status=422)
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM proofs'), 1)
        self.assertEqual(self.current_id(), existing['edition_id'])
        self.assertEqual(self.issue(existing['edition_id'])['page']['page_id'], 'A')

    def test_reversed_range_has_no_proof(self):
        payload = sample()['draft']
        payload['references'][0]['last'] = 'x'
        draft = self.save(payload)
        self.prove(draft['draft_id'], status=422)
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM proofs'), 0)

    def test_unknown_proof_keeps_current_edition(self):
        existing = self.publish()
        self.approve(999, sample()['entrances'], status=404)
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM editions'), 1)
        self.assertEqual(self.current_id(), existing['edition_id'])
        self.assertEqual(self.issue(existing['edition_id'])['page']['page_id'], 'A')

    def test_invalid_entrance_keeps_current_edition(self):
        existing = self.publish()
        revised = sample('revised-route')
        draft = self.save(revised['draft'])
        proof = self.prove(draft['draft_id'])
        for entrances in (
            [{'name': 'main', 'page_id': 'Z'}],
            [{'name': 'main', 'page_id': 'A'}, {'name': 'main', 'page_id': 'B'}],
            [],
        ):
            with self.subTest(entrances=entrances):
                self.approve(proof['proof_id'], entrances, status=422)
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM editions'), 1)
        self.assertEqual(self.current_id(), existing['edition_id'])
        issued = self.issue(existing['edition_id'])
        self.assertEqual(issued['page']['lines'], sample()['draft']['paragraphs'][0]['lines'])
