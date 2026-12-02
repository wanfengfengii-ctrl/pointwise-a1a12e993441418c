from tests.support import WorkshopCase

ROUTE = {'draft': {'book': 'pickup-book', 'paragraphs': [
    {'occurrence_id': 'cover', 'lines': ['封面一', '封面二', '封面三', '封面四']},
    {'occurrence_id': 'detail', 'lines': ['详情一', '详情二', '详情三', '详情四']},
], 'references': []}, 'lines_per_page': 4,
    'entrances': [{'name': 'main', 'page_id': 'A'}, {'name': 'detail', 'page_id': 'B'}]}


class PickupTests(WorkshopCase):
    def setUp(self):
        super().setUp()
        self.edition_id = self.publish(ROUTE)['edition_id']

    def ticket(self, request_id='t1', entrance='main', shift_id='early', *, status=201):
        return self.request('/pickup-tickets', {
            'request_id': request_id, 'shift_id': shift_id,
            'edition_id': self.edition_id, 'entrance': entrance,
        }, status=status)

    def transfer(self, *, status=202, request_id='c1'):
        return self.request('/pickup-transfers', {
            'request_id': request_id, 'from_shift': 'early', 'to_shift': 'late',
        }, status=status)

    def test_ticket_shape_and_single_item(self):
        body = self.ticket()
        self.assertEqual(body['edition_id'], self.edition_id)
        self.assertEqual(body['page']['page_id'], 'A')
        self.assertEqual(body['range'], {'first': 1, 'last': 4})
        self.assertEqual(len(body['items']), 1)
        self.assertEqual(body['items'][0]['kind'], 'pickup-ticket')
        self.assertEqual(body['items'][0]['ticket_id'], body['ticket_id'])

    def test_request_id_replays_and_changes_conflict(self):
        first = self.ticket()
        self.assertEqual(self.ticket(), first)
        self.ticket('t1', 'detail', status=409)
        self.ticket('t2', shift_id='late', status=409)

    def test_tickets_stop_once_a_transfer_is_accepted(self):
        ticket = self.ticket()
        self.transfer()
        self.ticket('t2', status=409)
        self.assertEqual(self.ticket(), ticket)

    def test_unknown_or_invalid_ticket_fields(self):
        self.request('/pickup-tickets', {
            'request_id': 'r', 'shift_id': 'early', 'edition_id': 999, 'entrance': 'main',
        }, status=404)
        self.ticket('r2', 'missing', status=404)
        self.ticket('', status=422)
        self.ticket('r3', shift_id='unknown', status=404)

    def test_ticket_waits_for_evidence_and_reports_missing(self):
        ticket = self.ticket()
        self.request(f'/pickup-tickets/{ticket["ticket_id"]}', status=202)
        self.request('/pickup-tickets/999', status=404)
        early = self.request('/handovers', {'shift_id': 'early'}, status=202)
        self.assertEqual(early['shift_id'], 'early')
        self.assertEqual(early['missing'], [ticket['ticket_id']])


class TransferTests(WorkshopCase):
    def setUp(self):
        super().setUp()
        self.edition_id = self.publish(ROUTE)['edition_id']
        self.cover = self.request('/pickup-tickets', {
            'request_id': 'cover', 'shift_id': 'early',
            'edition_id': self.edition_id, 'entrance': 'main',
        }, status=201)['ticket_id']
        self.detail = self.request('/pickup-tickets', {
            'request_id': 'detail', 'shift_id': 'early',
            'edition_id': self.edition_id, 'entrance': 'detail',
        }, status=201)['ticket_id']

    def test_transfer_items_cover_every_early_ticket(self):
        body = self.request('/pickup-transfers', {
            'request_id': 'c', 'from_shift': 'early', 'to_shift': 'late',
        }, status=202)
        self.assertEqual({item['ticket_id'] for item in body['items']}, {self.cover, self.detail})
        self.assertTrue(all(item['kind'] == 'pickup-transfer' for item in body['items']))
        self.assertTrue(all(item['transfer_id'] == body['transfer_id'] for item in body['items']))

    def test_duplicate_and_changed_transfer_requests(self):
        first = self.request('/pickup-transfers', {
            'request_id': 'c', 'from_shift': 'early', 'to_shift': 'late',
        }, status=202)
        self.assertEqual(self.request('/pickup-transfers', {
            'request_id': 'c', 'from_shift': 'early', 'to_shift': 'late',
        }, status=202), first)
        self.request('/pickup-transfers', {
            'request_id': 'c', 'from_shift': 'late', 'to_shift': 'early',
        }, status=409)
        self.request('/pickup-transfers', {
            'request_id': 'c2', 'from_shift': 'early', 'to_shift': 'late',
        }, status=409)

    def test_invalid_transfers(self):
        self.request('/pickup-transfers', {
            'request_id': 'x', 'from_shift': 'late', 'to_shift': 'early',
        }, status=409)
        self.request('/pickup-transfers', {
            'request_id': 'y', 'from_shift': 'unknown', 'to_shift': 'late',
        }, status=404)
        self.request('/pickup-transfers', {
            'request_id': '', 'from_shift': 'early', 'to_shift': 'late',
        }, status=422)

    def test_missing_list_starts_with_every_ticket(self):
        transfer = self.request('/pickup-transfers', {
            'request_id': 'c', 'from_shift': 'early', 'to_shift': 'late',
        }, status=202)
        report = self.request(f'/pickup-transfers/{transfer["transfer_id"]}', status=202)
        self.assertEqual(report['missing'], [self.cover, self.detail])
        self.request('/pickup-transfers/999', status=404)

    def test_machine_delivery_and_attribution_resolve_the_desk(self):
        transfer = self.request('/pickup-transfers', {
            'request_id': 'c', 'from_shift': 'early', 'to_shift': 'late',
        }, status=202)
        transfer_id = transfer['transfer_id']
        machine = self.machine()
        paper = [self.request('/pickup-tickets', {
            'request_id': name, 'shift_id': 'early',
            'edition_id': self.edition_id, 'entrance': entrance,
        }, status=201)['items'] for name, entrance in (('cover', 'main'), ('detail', 'detail'))]
        for items in paper:
            for item in items:
                machine.request('/pickup-exchange', {'item': item}, status=200)
        for item in transfer['items']:
            reply = machine.request('/pickup-exchange', {'item': item}, status=200)
            for outbound in reply['items']:
                self.request('/pickup-exchange', {'item': outbound}, status=200)
        self.assertEqual(self.request(
            f'/pickup-transfers/{transfer_id}', status=200), {
            'transfer_id': transfer_id, 'missing': []})
        pickup = machine.request('/pickups', {'ticket_id': self.cover}, status=201)
        receipt = pickup['receipt']
        self.assertEqual((receipt['shift_id'], receipt['transfer_id']), ('late', transfer_id))
        for outbound in pickup['items']:
            self.request('/pickup-exchange', {'item': outbound}, status=200)
        ticket_view = self.request(f'/pickup-tickets/{self.cover}')
        self.assertEqual(ticket_view, {'ticket_id': self.cover, 'receipt': receipt})
        self.assertEqual(machine.request(f'/pickups/{self.cover}')['receipt'], receipt)
        self.assertEqual(machine.request(f'/pickups/{self.cover}')['receipt'], receipt)
        self.assertEqual(machine.request('/pickups', {'ticket_id': self.cover}, status=201)
                         ['receipt'], receipt)

    def test_transfer_replay_turns_into_two_hundred_after_resolution(self):
        transfer = self.request('/pickup-transfers', {
            'request_id': 'c', 'from_shift': 'early', 'to_shift': 'late',
        }, status=202)
        machine = self.machine()
        for item in transfer['items']:
            reply = machine.request('/pickup-exchange', {'item': item}, status=200)
            for outbound in reply['items']:
                self.request('/pickup-exchange', {'item': outbound}, status=200)
        replay = self.request('/pickup-transfers', {
            'request_id': 'c', 'from_shift': 'early', 'to_shift': 'late',
        }, status=200)
        self.assertEqual(replay['transfer_id'], transfer['transfer_id'])

    def test_machine_keeps_working_while_the_desk_is_down(self):
        transfer = self.request('/pickup-transfers', {
            'request_id': 'c', 'from_shift': 'early', 'to_shift': 'late',
        }, status=202)
        machine = self.machine()
        paper = [self.request('/pickup-tickets', {
            'request_id': name, 'shift_id': 'early',
            'edition_id': self.edition_id, 'entrance': entrance,
        }, status=201)['items'] for name, entrance in (('cover', 'main'), ('detail', 'detail'))]
        for items in paper:
            for item in items:
                machine.request('/pickup-exchange', {'item': item}, status=200)
        self.stop()
        for item in transfer['items']:
            machine.request('/pickup-exchange', {'item': item}, status=200)
        detail_pickup = machine.request('/pickups', {'ticket_id': self.detail}, status=201)
        self.assertEqual(detail_pickup['receipt']['shift_id'], 'late')
        self.start()
        for outbound in detail_pickup['items']:
            self.request('/pickup-exchange', {'item': outbound}, status=200)
        self.assertEqual(self.request(f'/pickup-tickets/{self.detail}'),
                         {'ticket_id': self.detail, 'receipt': detail_pickup['receipt']})
        self.restart()
        self.assertEqual(self.request(f'/pickup-tickets/{self.detail}'),
                         {'ticket_id': self.detail, 'receipt': detail_pickup['receipt']})
        self.assertEqual(machine.request('/pickups', {'ticket_id': self.detail}, status=201)
                         ['receipt'], detail_pickup['receipt'])

    def test_queries_do_not_deliver(self):
        machine = self.machine()
        paper = self.request('/pickup-tickets', {
            'request_id': 'cover', 'shift_id': 'early',
            'edition_id': self.edition_id, 'entrance': 'main',
        }, status=201)['items']
        for item in paper:
            machine.request('/pickup-exchange', {'item': item}, status=200)
        self.assertEqual(machine.request(f'/pickups/{self.cover}', status=202),
                         {'ticket_id': self.cover})
        self.assertEqual(self.request(f'/pickup-tickets/{self.cover}', status=202),
                         {'ticket_id': self.cover})
        self.assertEqual(machine.request('/pickups', {'ticket_id': self.cover}, status=201)
                         ['receipt']['shift_id'], 'early')

    def test_crossed_items_and_unknown_references(self):
        machine = self.machine()
        paper = [self.request('/pickup-tickets', {
            'request_id': name, 'shift_id': 'early',
            'edition_id': self.edition_id, 'entrance': entrance,
        }, status=201)['items'][0] for name, entrance in (('cover', 'main'), ('detail', 'detail'))]
        machine.request('/pickup-exchange', {'item': paper[0]}, status=200)
        tampered = {**paper[0], 'page': paper[1]['page']}
        machine.request('/pickup-exchange', {'item': tampered}, status=409)
        swapped = {**paper[0], 'range': {'first': 2, 'last': 4}}
        machine.request('/pickup-exchange', {'item': swapped}, status=409)
        unknown = {**paper[0], 'ticket_id': 99}
        machine.request('/pickup-exchange', {'item': unknown}, status=200)
        machine.request('/pickup-exchange', {'item': {'kind': 'pickup-evidence',
                                                     'receipt': {'ticket_id': 99}}}, status=409)
        machine.request('/pickup-exchange', {'item': {'kind': 'sideways'}}, status=409)
        machine.request('/pickup-exchange', {'item': []}, status=422)

    def test_desk_rejects_evidence_for_another_page(self):
        machine = self.machine()
        paper = [self.request('/pickup-tickets', {
            'request_id': name, 'shift_id': 'early',
            'edition_id': self.edition_id, 'entrance': entrance,
        }, status=201)['items'][0] for name, entrance in (('cover', 'main'), ('detail', 'detail'))]
        for item in paper:
            machine.request('/pickup-exchange', {'item': item}, status=200)
        pickup = machine.request('/pickups', {'ticket_id': self.cover}, status=201)
        receipt = pickup['receipt']
        forged = {**receipt, 'page': paper[1]['page'], 'range': paper[1]['range']}
        self.request('/pickup-exchange', {
            'item': {'kind': 'pickup-evidence', 'receipt': forged}}, status=409)
        self.request('/pickup-exchange', {
            'item': {'kind': 'pickup-evidence', 'receipt': {**receipt, 'ticket_id': 99}}},
            status=404)
        self.request('/pickup-exchange', {'item': {'kind': 'pickup-transfer'}}, status=409)
        for outbound in pickup['items']:
            self.request('/pickup-exchange', {'item': outbound}, status=200)
        self.assertEqual(self.request(f'/pickup-tickets/{self.cover}')['receipt'], receipt)

    def test_both_ends_keep_their_records_across_reopen(self):
        self.restart()
        machine = self.machine()
        paper = [self.request('/pickup-tickets', {
            'request_id': name, 'shift_id': 'early',
            'edition_id': self.edition_id, 'entrance': entrance,
        }, status=201)['items'] for name, entrance in (('cover', 'main'), ('detail', 'detail'))]
        for items in paper:
            for item in items:
                machine.request('/pickup-exchange', {'item': item}, status=200)
        pickup = machine.request('/pickups', {'ticket_id': self.cover}, status=201)
        for outbound in pickup['items']:
            self.request('/pickup-exchange', {'item': outbound}, status=200)
        machine.stop()
        self.restart()
        machine2 = self.machine()
        self.assertEqual(machine2.request('/pickups', {'ticket_id': self.cover}, status=201)
                         ['receipt'], pickup['receipt'])
        self.assertEqual(self.sql_value('SELECT COUNT(*) FROM pickup_resolutions WHERE receipt IS NOT NULL'), 1)

    def test_late_picks_by_original_ticket_after_early_seals(self):
        transfer = self.request('/pickup-transfers', {
            'request_id': 'c', 'from_shift': 'early', 'to_shift': 'late',
        }, status=202)
        paper = [self.request('/pickup-tickets', {
            'request_id': name, 'shift_id': 'early',
            'edition_id': self.edition_id, 'entrance': entrance,
        }, status=201)['items'] for name, entrance in (('cover', 'main'), ('detail', 'detail'))]
        machine = self.machine()
        for items in paper:
            for item in items:
                machine.request('/pickup-exchange', {'item': item}, status=200)
        for item in transfer['items']:
            reply = machine.request('/pickup-exchange', {'item': item}, status=200)
            for outbound in reply['items']:
                self.request('/pickup-exchange', {'item': outbound}, status=200)
        early = self.request('/handovers', {'shift_id': 'early'})
        self.assertEqual((early['count'], early['entries']), (0, []))
        # Early is sealed; the machine keeps working and late still redeems its ticket.
        self.request('/pickup-tickets', {
            'request_id': 'fresh', 'shift_id': 'early',
            'edition_id': self.edition_id, 'entrance': 'main',
        }, status=409)
        pickup = machine.request('/pickups', {'ticket_id': self.cover}, status=201)
        self.assertEqual(pickup['receipt']['shift_id'], 'late')
        for outbound in pickup['items']:
            self.request('/pickup-exchange', {'item': outbound}, status=200)
        self.restart()
        self.assertEqual(machine.request('/pickups', {'ticket_id': self.cover}, status=201)
                         ['receipt'], pickup['receipt'])
        detail_pickup = machine.request('/pickups', {'ticket_id': self.detail}, status=201)
        self.assertEqual(detail_pickup['receipt']['shift_id'], 'late')
        for outbound in detail_pickup['items']:
            self.request('/pickup-exchange', {'item': outbound}, status=200)
        late = self.request('/handovers', {'shift_id': 'late'})
        self.assertEqual(late['count'], 2)
        self.assertEqual([entry['page_id'] for entry in late['entries']], ['A', 'B'])
        self.restart()
        self.assertEqual(self.request('/handovers', {'shift_id': 'late'}), late)
        self.assertEqual(self.request('/handovers', {'shift_id': 'early'}), early)

    def test_new_transfers_are_rejected_after_early_is_sealed(self):
        self.request('/pickup-transfers', {
            'request_id': 'c', 'from_shift': 'early', 'to_shift': 'late',
        }, status=202)
        self.request('/pickup-transfers', {
            'request_id': 'd', 'from_shift': 'early', 'to_shift': 'late',
        }, status=409)

    def test_early_waits_for_unattributed_tickets_but_seals_after_attribution(self):
        transfer = self.request('/pickup-transfers', {
            'request_id': 'c', 'from_shift': 'early', 'to_shift': 'late',
        }, status=202)
        self.assertEqual(self.request('/handovers', {'shift_id': 'early'}, status=202),
                         {'shift_id': 'early', 'missing': [self.cover, self.detail]})
        machine = self.machine()
        for item in transfer['items']:
            reply = machine.request('/pickup-exchange', {'item': item}, status=200)
            for outbound in reply['items']:
                self.request('/pickup-exchange', {'item': outbound}, status=200)
        self.assertEqual(self.request('/handovers', {'shift_id': 'early'})['count'], 0)

    def test_early_counts_a_withheld_delivery_as_its_own(self):
        paper = [self.request('/pickup-tickets', {
            'request_id': name, 'shift_id': 'early',
            'edition_id': self.edition_id, 'entrance': entrance,
        }, status=201)['items'] for name, entrance in (('cover', 'main'), ('detail', 'detail'))]
        transfer = self.request('/pickup-transfers', {
            'request_id': 'c', 'from_shift': 'early', 'to_shift': 'late',
        }, status=202)
        machine = self.machine()
        for items in paper:
            for item in items:
                machine.request('/pickup-exchange', {'item': item}, status=200)
        early_pickup = machine.request('/pickups', {'ticket_id': self.cover}, status=201)
        # A first delivery already on the machine stays with the early shift.
        self.assertEqual(early_pickup['receipt']['shift_id'], 'early')
        self.assertIsNone(early_pickup['receipt']['transfer_id'])
        self.assertEqual(self.request('/handovers', {'shift_id': 'early'}, status=202),
                         {'shift_id': 'early', 'missing': [self.cover, self.detail]})
        for outbound in early_pickup['items']:
            self.request('/pickup-exchange', {'item': outbound}, status=200)
        for item in transfer['items']:
            reply = machine.request('/pickup-exchange', {'item': item}, status=200)
            for outbound in reply['items']:
                self.request('/pickup-exchange', {'item': outbound}, status=200)
        report = self.request('/handovers', {'shift_id': 'early'})
        self.assertEqual([entry['page_id'] for entry in report['entries']], ['A'])
        self.assertEqual(report['entries'][0]['source'], {
            'kind': 'pickup', 'ticket_id': self.cover,
            'device_issue_id': early_pickup['receipt']['device_issue_id'],
            'transfer_id': None,
        })
        late = self.request('/handovers', {'shift_id': 'late'}, status=202)
        self.assertEqual(late['missing'], [self.detail])
        late_pickup = machine.request('/pickups', {'ticket_id': self.detail}, status=201)
        self.assertEqual(late_pickup['receipt']['shift_id'], 'late')
        for pickup in (early_pickup, late_pickup):
            for outbound in pickup['items']:
                self.request('/pickup-exchange', {'item': outbound}, status=200)
        late = self.request('/handovers', {'shift_id': 'late'})
        self.assertEqual(late['count'], 1)
        self.assertEqual(late['entries'][0]['source']['ticket_id'], self.detail)
        self.assertEqual(late['entries'][0]['source']['transfer_id'], transfer['transfer_id'])
