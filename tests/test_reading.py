from tests.support import WorkshopCase, sample


class ReadingTests(WorkshopCase):
    def test_receipts_survive_restart_and_actual_page_can_continue(self):
        edition = self.publish()
        cover = self.issue(edition['edition_id'])
        detail = self.follow(cover['issue_id'])
        self.assertEqual(cover['source'], {'kind': 'entrance', 'entrance': 'main'})
        self.assertEqual(cover['range'], {'first': 1, 'last': 4})
        self.assertEqual(detail['edition_id'], edition['edition_id'])
        self.assertEqual(detail['page']['page_id'], 'B')
        self.assertEqual(detail['range'], {'first': 3, 'last': 4})
        self.assertEqual(detail['source'], {
            'kind': 'reference', 'source_issue_id': cover['issue_id'], 'reference_id': 'read-detail',
        })
        self.restart()
        self.assertEqual(self.receipt(cover['issue_id']), cover)
        self.assertEqual(self.receipt(detail['issue_id']), detail)
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM issues'), 2)
        reserve = self.follow(detail['issue_id'], 'to-reserve')
        self.assertEqual(reserve['page']['page_id'], 'C')
        self.assertEqual(reserve['range'], {'first': 1, 'last': 2})
        self.assertEqual(reserve['source']['source_issue_id'], detail['issue_id'])
        self.assertEqual(reserve['sequence'], detail['sequence'] + 1)

    def test_exact_slice_keeps_entire_target_page(self):
        case = sample()
        case['draft']['paragraphs'][1]['lines'] = ['一号提示', '请从左侧等候']
        case['draft']['paragraphs'][2]['lines'] = ['二号提示', '请扶右侧栏杆']
        edition = self.publish(case)
        cover = self.issue(edition['edition_id'])
        issued = self.follow(cover['issue_id'])
        self.assertEqual(issued['page']['lines'], [
            '一号提示', '请从左侧等候', '二号提示', '请扶右侧栏杆',
        ])
        self.assertEqual(issued['range'], {'first': 3, 'last': 4})
        self.assertEqual([ref['reference_id'] for ref in issued['page']['references']], ['to-reserve'])
        self.assertEqual(issued['source'], {
            'kind': 'reference', 'source_issue_id': cover['issue_id'], 'reference_id': 'read-detail',
        })
        self.restart()
        self.assertEqual(self.receipt(issued['issue_id']), issued)
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM issues'), 2)

    def test_unknown_receipt_and_source_do_not_issue(self):
        edition = self.publish()
        cover = self.issue(edition['edition_id'])
        self.receipt(999, status=404)
        self.follow(999, status=404)
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM issues'), 1)
        self.assertEqual(self.receipt(cover['issue_id']), cover)

    def test_reference_from_another_page_cannot_use_sequence(self):
        edition = self.publish()
        cover = self.issue(edition['edition_id'])
        self.follow(cover['issue_id'], 'to-reserve', status=422)
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM issues'), 1)
        detail = self.follow(cover['issue_id'])
        self.assertEqual(detail['page']['page_id'], 'B')
        self.assertEqual(detail['sequence'], cover['sequence'] + 1)

    def test_old_edition_still_issues_after_an_independent_edition(self):
        original = self.publish()
        revised = self.publish(sample('revised-route'))
        self.assertEqual(self.current_id(), revised['edition_id'])
        old_cover = self.issue(original['edition_id'])
        new_entry = self.issue(revised['edition_id'])
        self.assertEqual(old_cover['edition_id'], original['edition_id'])
        self.assertEqual(old_cover['page']['page_id'], 'A')
        self.assertEqual(new_entry['page']['page_id'], 'B')
        self.assertEqual(new_entry['page']['lines'][0], '南门集合位置')
        old_detail = self.follow(old_cover['issue_id'])
        self.assertEqual(old_detail['edition_id'], original['edition_id'])
        self.assertEqual(old_detail['page']['page_id'], 'B')
        self.assertEqual(old_detail['page']['lines'][0], '在标记线内停一下')
        self.assertEqual(old_detail['range'], {'first': 3, 'last': 4})
        self.restart()
        self.assertEqual(self.receipt(old_cover['issue_id']), old_cover)
        self.assertEqual(self.receipt(old_detail['issue_id']), old_detail)

    def test_unknown_edition_or_entrance_cannot_issue(self):
        edition = self.publish()
        self.issue(999, status=404)
        self.issue(edition['edition_id'], 'undeclared', status=404)
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM issues'), 0)
