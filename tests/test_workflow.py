import json
import unittest

from tests.support import WorkshopCase, sample


class WorkshopWorkflowTests(WorkshopCase):
    def test_sample_day(self):
        case = sample()
        manuscript = self.save(case['draft'])
        proof = self.prove(manuscript['draft_id'], case['lines_per_page'])
        editions = self.approve(proof['proof_id'], case['entrances'])
        edition_id = editions['edition']['edition_id']
        cover = self.issue(edition_id)
        detail = self.follow(cover['issue_id'])
        handover = self.handover()
        self.restart()
        replayed = self.receipt(detail['issue_id'])
        handover_replayed = self.report(handover['handover_id'])

        expected = {
            'pages': ['A', 'B', 'C'],
            'placements': [
                {'occurrence_id': 'x', 'range': {'first': 1, 'last': 2}},
                {'occurrence_id': 'y', 'range': {'first': 3, 'last': 4}},
            ],
            'target': {'page_id': 'B', 'range': {'first': 3, 'last': 4}},
        }
        target = proof['references'][0]
        actual = {
            'pages': [page['page_id'] for page in proof['pages']],
            'placements': proof['pages'][1]['occurrences'],
            'target': {'page_id': target['target_page_id'], 'range': target['target_range']},
        }
        downstream_expected = {
            'issued_page': 'B',
            'issued_range': {'first': 3, 'last': 4},
            'replayed_range': {'first': 3, 'last': 4},
            'issue_source': {'kind': 'reference', 'source_issue_id': cover['issue_id'], 'reference_id': 'read-detail'},
            'handover_pages': ['A', 'B'],
            'handover_count': 2,
        }
        downstream_actual = {
            'issued_page': detail['page']['page_id'],
            'issued_range': detail['range'],
            'replayed_range': replayed['range'],
            'issue_source': detail['source'],
            'handover_pages': [entry['page_id'] for entry in handover_replayed['entries']],
            'handover_count': handover_replayed['count'],
        }
        self.assertEqual(actual, expected)
        self.assertEqual(downstream_actual, downstream_expected)
        self.assertEqual(editions['current_edition_id'], edition_id)
        self.assertEqual(cover['page']['page_id'], 'A')
        self.assertEqual(detail['edition_id'], edition_id)
        self.assertEqual(self.receipt(cover['issue_id']), cover)
        self.assertEqual(replayed, detail)
        self.assertEqual(handover_replayed, handover)
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM issues'), 2)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v1',
            'input': case,
            'expected': expected,
            'actual': actual,
            'downstream_expected': downstream_expected,
            'downstream_actual': downstream_actual,
            'code_paths': [
                'proof/pagination.py', 'proof/targets.py', 'release/approval.py',
                'counter/follow.py', 'counter/receipts.py', 'handover/reconcile.py',
            ],
            'oracle': '手算每页四行，封面占一页，两处同文各两行填满 B。按 y 的出现位置取 B 第 3–4 行，备用页未发。交接核对前两次实际领页。',
        }, ensure_ascii=True, separators=(',', ':')), flush=True)

    def test_reinitialize_keeps_records_and_registers_new_shift_once(self):
        case = sample()
        saved = self.save(case['draft'])
        proof = self.prove(saved['draft_id'])
        edition = self.approve(proof['proof_id'], case['entrances'])['edition']
        cover = self.issue(edition['edition_id'])
        original_report = self.handover()
        self.restart(('early', 'relief', 'relief'))
        self.restart(('early', 'relief'))

        self.assertEqual(self.current_id(), edition['edition_id'])
        self.assertEqual(self.receipt(cover['issue_id']), cover)
        self.assertEqual(self.report(original_report['handover_id']), original_report)
        self.assertEqual(self.handover(), original_report)
        self.issue(edition['edition_id'], shift_id='early', status=422)
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM shifts WHERE shift_id = ?', ('relief',)), 1)
        relief = self.follow(cover['issue_id'], shift_id='relief')
        self.assertEqual(relief['range'], {'first': 3, 'last': 4})
        self.assertEqual(relief['shift_id'], 'relief')
        self.assertEqual(relief['sequence'], cover['sequence'] + 1)
        late = self.issue(edition['edition_id'], shift_id='late')
        self.assertEqual(late['shift_id'], 'late')

        new_proof = self.prove(saved['draft_id'])
        self.assertEqual(new_proof['pages'], proof['pages'])
        self.assertEqual(new_proof['references'], proof['references'])
        republished = self.approve(proof['proof_id'], case['entrances'])['edition']
        self.assertEqual(republished['proof_id'], proof['proof_id'])
        self.assertEqual(republished['pages'], edition['pages'])
        revised = self.save(sample('revised-route')['draft'])
        self.assertEqual(revised['revision'], 2)


if __name__ == '__main__':
    unittest.main(defaultTest='WorkshopWorkflowTests.test_sample_day')
