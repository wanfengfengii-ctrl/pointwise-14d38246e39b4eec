import json
import unittest
from pathlib import Path

from tests.support import WebTest, expect, request
from peel.engine import PeelEngine

PEEL_SAMPLE = json.loads(Path(__file__).resolve().parents[1].joinpath('samples/peel.json')
                         .read_text(encoding='utf-8'))


class PeelEngineTests(unittest.TestCase):
    def _engine(self, key):
        issue = PEEL_SAMPLE[key]['issue']
        return PeelEngine(40, issue['points'], issue['candidates'])

    def test_crossed_two_cannot_be_signed(self):
        engine = self._engine('crossed_two')
        self.assertFalse(engine.winnable({0, 1}, set()))
        self.assertIn('没有可确认的留存红蓝点对', engine.dead_end_reason())

    def test_four_points_winnable_and_plan_covers_branches(self):
        engine = self._engine('four_points')
        self.assertTrue(engine.winnable({0, 1}, set()))
        self.assertEqual([2, 8, 20], engine.safe_points({0, 1}, set()))
        plan = engine.build_plan()
        self.assertEqual(2, plan['point_mm'])
        self.assertEqual({'red', 'blue'}, set(plan['branches']))
        self.assertEqual({'red_mm': 8, 'blue_mm': 12}, plan['branches']['red']['confirm'])
        self.assertEqual({'red_mm': 12, 'blue_mm': 20}, plan['branches']['blue']['confirm'])

    def test_six_points_safe_root_only(self):
        engine = self._engine('six_points')
        self.assertTrue(engine.winnable(set(range(4)), set()))
        self.assertEqual([28], engine.safe_points(set(range(4)), set()))

    def test_peel_removes_ink_and_pair_requires_unanimous_colors(self):
        engine = self._engine('four_points')
        compatible, peeled = engine.state([{'point_mm': 2, 'observed': 'red'}])
        self.assertEqual({0}, compatible)
        self.assertEqual({0}, peeled)
        # 已揭点不能作为色标的规则在工位与带班层执行
        self.assertTrue(engine.has_pair(compatible, peeled) is not None)
        red_idx, blue_idx = engine.pair(compatible, 8, 12)
        self.assertEqual((2, 1), (red_idx, blue_idx))
        with self.assertRaises(ValueError):
            engine.pair({0, 1}, 2, 12)


class PeelWebTests(WebTest):
    def issue_peel(self, key, *, sheet='A', permission=None, status=200):
        body = dict(PEEL_SAMPLE[key]['issue'], sheet_id=sheet)
        if permission is not None:
            body['permission'] = permission
        result = self.day.api('/peel/issue', body=body, status=status)
        return result.get('inspection_id') if status == 200 else result

    def claim(self, inspection_id):
        return expect(200, request(self.day.station, '/peel/claim',
                                   fields={'inspection_id': inspection_id}))

    def peel_view(self, inspection_id):
        return expect(200, request(self.day.station, '/peel/view',
                                   query={'inspection_id': inspection_id}, want_json=True))

    def select(self, inspection_id, point_mm, status=200):
        return expect(status, request(self.day.station, '/peel/select',
                                      fields={'inspection_id': inspection_id,
                                              'point_mm': point_mm}, want_json=True))

    def report(self, inspection_id, point_mm, observed, status=200):
        return expect(status, request(self.day.station, '/peel/report',
                                      fields={'inspection_id': inspection_id,
                                              'point_mm': point_mm, 'observed': observed},
                                      want_json=True))

    def confirm(self, inspection_id, red_mm, blue_mm, status=200):
        return expect(status, request(self.day.station, '/peel/confirm',
                                      fields={'inspection_id': inspection_id,
                                              'red_mm': red_mm, 'blue_mm': blue_mm},
                                      want_json=True))

    def handoff(self, inspection_id, status=200):
        return expect(status, request(self.day.station, '/peel/handoff',
                                      fields={'inspection_id': inspection_id}, want_json=True))

    def test_issue_rejects_dead_end_and_bad_inputs(self):
        day = self.day
        rejected = self.issue_peel('crossed_two', status=409)
        self.assertIn('无路可签', rejected['error'])
        malformed = dict(PEEL_SAMPLE['four_points']['issue'], points=[2, 2])
        self.assertIn('互异', day.api('/peel/issue', body=malformed, status=400)['error'])
        bad_color = dict(PEEL_SAMPLE['four_points']['issue'],
                         candidates=[{'name': '甲', 'colors': ['green', 'blue', 'red', 'blank']},
                                     {'name': '乙', 'colors': ['blue', 'red', 'blank', 'blue']}])
        self.assertIn('red、blue 或 blank',
                      day.api('/peel/issue', body=bad_color, status=400)['error'])
        unknown = dict(PEEL_SAMPLE['four_points']['issue'], sheet_id='Z')
        self.assertEqual(404, day.api('/peel/issue', body=unknown, status=404) and 404)

    def test_full_offline_workflow_replay_and_seal_readback(self):
        day = self.day
        inspection_id = self.issue_peel('four_points')
        frozen = day.api('/peel/issue', query={'inspection_id': inspection_id})
        self.assertEqual('both', frozen['permission'])
        self.assertEqual(2, frozen['plan']['point_mm'])
        page = self.claim(inspection_id)
        self.assertEqual({'peel-select'}, set(page.forms))
        day.link.disconnect()
        view = self.peel_view(inspection_id)
        self.assertEqual([2, 8, 20], view['allowed_points'])
        self.assertIsNone(view['pending_point'])
        pending = self.select(inspection_id, 2)
        self.assertEqual(2, pending['pending_point'])
        self.assertEqual(409, self.select(inspection_id, 8, status=409) and 409)
        self.assertEqual(409, self.report(inspection_id, 2, 'blank', status=409) and 409)
        self.assertEqual(2, self.peel_view(inspection_id)['pending_point'])
        reported = self.report(inspection_id, 2, 'red')
        self.assertEqual([2], reported['peeled_points'])
        self.assertEqual(['甲'], reported['compatible_candidates'])
        day.restart_station()
        reopened = self.peel_view(inspection_id)
        self.assertEqual([2], reopened['peeled_points'])
        self.assertEqual(409, self.confirm(inspection_id, 2, 12, status=409) and 409)
        confirmed = self.confirm(inspection_id, 8, 12)
        self.assertEqual({'red_mm': 8, 'blue_mm': 12}, confirmed['confirmed_pair'])
        self.assertEqual(503, self.handoff(inspection_id, status=503) and 503)
        day.link.reconnect()
        accepted = self.handoff(inspection_id)
        receipt_id = accepted['receipt']['receipt_id']
        replayed = self.handoff(inspection_id)
        self.assertEqual(receipt_id, replayed['receipt']['receipt_id'])
        proof = day.seal('A')
        readback = day.read(proof['proof_id'])
        self.assertEqual(inspection_id, readback['inspection_id'])
        self.assertEqual([{'point_mm': 2, 'observed': 'red'}], readback['observations'])
        self.assertEqual([{'color': 'red', 'paper_mm': 8},
                          {'color': 'blue', 'paper_mm': 12}], readback['lines'])

    def test_locked_permission_rejects_off_plan_points(self):
        inspection_id = self.issue_peel('four_points', permission='locked')
        self.claim(inspection_id)
        self.assertEqual([2], self.peel_view(inspection_id)['allowed_points'])
        self.assertEqual(409, self.select(inspection_id, 8, status=409) and 409)
        self.select(inspection_id, 2)
        self.report(inspection_id, 2, 'red')
        self.assertTrue(self.peel_view(inspection_id)['can_confirm'])
        self.confirm(inspection_id, 8, 12)
        self.handoff(inspection_id)

    def test_self_permission_lists_all_safe_points(self):
        inspection_id = self.issue_peel('four_points', sheet='B', permission='self')
        self.claim(inspection_id)
        self.assertEqual([2, 8, 20], self.peel_view(inspection_id)['allowed_points'])
        self.select(inspection_id, 20)
        self.report(inspection_id, 20, 'blue')
        self.assertEqual(['乙'], self.peel_view(inspection_id)['compatible_candidates'])
        self.confirm(inspection_id, 12, 2)
        self.handoff(inspection_id)

    def test_desk_independent_admission_checks(self):
        day = self.day
        inspection_id = self.issue_peel('four_points')
        self.claim(inspection_id)
        self.select(inspection_id, 2)
        self.report(inspection_id, 2, 'red')
        self.confirm(inspection_id, 8, 12)
        accepted = self.handoff(inspection_id)
        good_batch = {
            'inspection_id': inspection_id, 'class_id': 'saturday', 'sheet_id': 'A',
            'batch_id': accepted['receipt']['batch_id'],
            'observations': [{'point_mm': 2, 'observed': 'red'}],
            'red_mm': 8, 'blue_mm': 12,
        }
        self.assertEqual(accepted['receipt']['receipt_id'],
                         day.api('/peel/handoff', body=good_batch)['receipt_id'])
        wrong_reading = json.loads(json.dumps(good_batch))
        wrong_reading['observations'][0]['observed'] = 'blue'
        self.assertEqual(409, day.api('/peel/handoff', body=wrong_reading, status=409) and 409)
        cross_sheet = json.loads(json.dumps(good_batch))
        cross_sheet['sheet_id'] = 'B'
        self.assertEqual(409, day.api('/peel/handoff', body=cross_sheet, status=409) and 409)
        peeled_mark = json.loads(json.dumps(good_batch))
        peeled_mark['red_mm'] = 2
        self.assertEqual(409, day.api('/peel/handoff', body=peeled_mark, status=409) and 409)
        unknown = dict(good_batch, inspection_id='peel-999')
        self.assertEqual(404, day.api('/peel/handoff', body=unknown, status=404) and 404)

    def test_seal_and_normal_handoff_cannot_bypass_inspection(self):
        day = self.day
        self.issue_peel('four_points', sheet='B')
        self.assertIn('验样', day.seal('B', status=409)['error'])
        issue_id = day.issue('B')
        page = day.view(issue_id)
        page = day.action(page, 'blue', 'pin')
        page = day.action(page, 'red', 'follow')
        self.assertIn('验样', day.submit(page, 'handoff', status=409).text)

    def test_six_point_exercise_rows_drive_to_signature(self):
        for index, row_name in enumerate(PEEL_SAMPLE['six_points']['exercise_rows']):
            sheet = 'A' if index == 0 else 'B'
            inspection_id = self.issue_peel('six_points', sheet=sheet)
            material = self.day.api('/peel/issue', query={'inspection_id': inspection_id})
            row = next(candidate for candidate in material['candidates']
                       if candidate['name'] == row_name)
            self.claim(inspection_id)
            peeled = []
            while not self.peel_view(inspection_id)['can_confirm']:
                point = self.peel_view(inspection_id)['safe_points'][0]
                self.select(inspection_id, point)
                observed = row['colors'][material['points'].index(point)]
                self.report(inspection_id, point, observed)
                peeled.append(point)
            remaining = [point for point in material['points'] if point not in peeled]
            red = next(point for point in remaining
                       if row['colors'][material['points'].index(point)] == 'red')
            blue = next(point for point in remaining
                        if row['colors'][material['points'].index(point)] == 'blue')
            self.confirm(inspection_id, red, blue)
            accepted = self.handoff(inspection_id)
            proof = self.day.seal(sheet)
            readback = self.day.read(proof['proof_id'])
            self.assertEqual(inspection_id, readback['inspection_id'])
            self.assertEqual(accepted['receipt']['receipt_id'],
                                 f'peel-receipt-{proof["proof_id"].split("-")[1]}')
            self.assertEqual([{'color': 'red', 'paper_mm': red},
                              {'color': 'blue', 'paper_mm': blue}], readback['lines'])

    def test_zero_peel_confirmation_and_html_pages(self):
        day = self.day
        day.api('/register', body={'class_id': 'saturday', 'sheet_id': 'D', 'width': 40})
        inspection_id = day.api('/peel/issue', body={
            'class_id': 'saturday', 'sheet_id': 'D', 'points': [2, 12],
            'candidates': [{'name': '甲', 'colors': ['red', 'blue']},
                           {'name': '乙', 'colors': ['red', 'blue']}],
        })['inspection_id']
        self.claim(inspection_id)
        view = self.peel_view(inspection_id)
        self.assertTrue(view['can_confirm'])
        self.assertEqual([], view['observations'])
        self.confirm(inspection_id, 2, 12)
        accepted = self.handoff(inspection_id)
        self.assertEqual([], accepted['receipt']['observations'])
        proof = day.seal('D')
        html = expect(200, request(day.desk, '/read', query={'proof_id': proof['proof_id']}))
        self.assertIn('proof-red', html.text)
        self.assertIn('实读顺序', html.text)
        issue_html = expect(200, request(day.desk, '/peel/issue',
                                         query={'inspection_id': inspection_id}))
        self.assertIn('peel-issue', issue_html.text)
        station_html = expect(200, request(day.station, '/peel/view',
                                           query={'inspection_id': inspection_id}))
        self.assertIn('peel-confirm', station_html.text)
