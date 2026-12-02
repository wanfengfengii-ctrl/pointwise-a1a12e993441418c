from tests.support import WorkshopCase


class HandoverTests(WorkshopCase):
    def test_unissued_proof_page_is_absent_and_frozen_report_survives(self):
        edition = self.publish()
        self.assertEqual([page['page_id'] for page in edition['pages']], ['A', 'B', 'C'])
        cover = self.issue(edition['edition_id'])
        detail = self.follow(cover['issue_id'])
        self.receipt(detail['issue_id'])
        report = self.handover()
        self.assertEqual(report['count'], 2)
        self.assertEqual([entry['page_id'] for entry in report['entries']], ['A', 'B'])
        self.assertEqual([entry['issue_id'] for entry in report['entries']], [cover['issue_id'], detail['issue_id']])
        self.assertEqual(report['entries'][1]['range'], {'first': 3, 'last': 4})
        self.assertEqual(report['entries'][1]['source'], detail['source'])
        self.restart()
        reserve = self.follow(detail['issue_id'], 'to-reserve', 'late')
        self.assertEqual(reserve['page']['page_id'], 'C')
        self.assertEqual(self.report(report['handover_id']), report)

    def test_repeated_page_counts_each_real_issue(self):
        edition_id = self.publish()['edition_id']
        first = self.issue(edition_id, 'detail')
        second = self.issue(edition_id, 'main')
        third = self.issue(edition_id, 'detail')
        report = self.handover()
        self.assertEqual(report['count'], 3)
        self.assertNotEqual(first['issue_id'], third['issue_id'])
        self.assertCountEqual(
            [(entry['issue_id'], entry['page_id']) for entry in report['entries']],
            [(first['issue_id'], 'B'), (second['issue_id'], 'A'), (third['issue_id'], 'B')],
        )

    def test_report_keeps_issue_order_after_later_work_and_restart(self):
        edition_id = self.publish()['edition_id']
        receipts = [self.issue(edition_id, entrance) for entrance in ('detail', 'main', 'detail')]
        report = self.handover()
        self.assertEqual([entry['page_id'] for entry in report['entries']], ['B', 'A', 'B'])
        for entry, receipt in zip(report['entries'], receipts):
            self.assertEqual(entry['edition_id'], edition_id)
            self.assertEqual(entry['issue_id'], receipt['issue_id'])
            self.assertEqual(entry['sequence'], receipt['sequence'])
        self.issue(edition_id, shift_id='late')
        self.restart()
        self.assertEqual(self.report(report['handover_id']), report)

    def test_commit_order_controls_issue_and_seal_boundary(self):
        edition_id = self.publish()['edition_id']
        first = self.issue(edition_id, shift_id='early')
        early = self.handover('early')
        self.assertEqual([entry['issue_id'] for entry in early['entries']], [first['issue_id']])
        late = self.handover('late')
        self.assertEqual((late['count'], late['entries']), (0, []))
        self.issue(edition_id, shift_id='late', status=422)
        self.follow(first['issue_id'], shift_id='late', status=422)
        self.assertEqual(self.report(late['handover_id']), late)
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM issues'), 1)

    def test_repeated_close_returns_original_after_late_issue(self):
        edition_id = self.publish()['edition_id']
        self.issue(edition_id)
        report = self.handover()
        self.issue(edition_id, 'detail', 'late')
        self.assertEqual(self.handover(), report)
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM handovers'), 1)

    def test_unknown_shift_and_handover_create_no_report(self):
        self.handover('unknown', status=404)
        self.report(999, status=404)
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM handovers'), 0)

    def test_shift_qualification_allows_following_in_an_open_shift(self):
        edition_id = self.publish()['edition_id']
        cover = self.issue(edition_id)
        self.issue(edition_id, shift_id='unknown', status=404)
        self.follow(cover['issue_id'], shift_id='unknown', status=404)
        self.handover()
        self.issue(edition_id, status=422)
        self.follow(cover['issue_id'], status=422)
        detail = self.follow(cover['issue_id'], shift_id='late')
        self.assertEqual(detail['shift_id'], 'late')
        self.assertEqual(detail['page']['page_id'], 'B')
        self.assertEqual(detail['sequence'], cover['sequence'] + 1)
