"""带班台验样发行、冻结材料与独立核收。"""
from web_support import Problem
from handoff.receipts import canonical
from paper.sheets import get_sheet
from peel.desk_store import (find_admission_by_batch, inspection_id, inspection_payload,
                             load_admission, load_inspection_row, next_receipt_number,
                             normalize_permission, save_admission, save_inspection)
from peel.engine import PeelEngine, parse_candidates, parse_points


def _engine(payload):
    return PeelEngine(payload['width'], payload['points'], payload['candidates'])


def issue_inspection(db, fields):
    class_id = fields.get('class_id')
    sheet_id = fields.get('sheet_id')
    with db:
        db.execute('BEGIN IMMEDIATE')
        sheet = get_sheet(db, class_id, sheet_id)
        points = parse_points(sheet.width, fields.get('points'))
        candidates = parse_candidates(points, fields.get('candidates'))
        permission = normalize_permission(fields.get('permission'))
        engine = PeelEngine(sheet.width, points, candidates)
        if not engine.winnable(set(range(len(candidates))), set()):
            raise Problem(409, engine.dead_end_reason())
        plan = engine.build_plan()
        number = save_inspection(db, sheet.class_id, sheet.sheet_id, sheet.width,
                                 points, candidates, permission, plan)
    return {'inspection_id': inspection_id(number), 'permission': permission}


def frozen_material(db, inspection_id):
    return inspection_payload(load_inspection_row(db, inspection_id))


def _check_observations(engine, observations):
    if not isinstance(observations, list):
        raise Problem(409, '实读须为有序对象数组')
    cleaned = []
    for observation in observations:
        if not isinstance(observation, dict) or set(observation) != {'point_mm', 'observed'}:
            raise Problem(409, '每条实读须为含 point_mm 和 observed 的对象')
        point_mm = observation['point_mm']
        observed = observation['observed']
        try:
            idx = engine.index(point_mm)
        except LookupError as exc:
            raise Problem(409, str(exc)) from exc
        if observed not in ('red', 'blue', 'blank'):
            raise Problem(409, '实读只能是 red、blue 或 blank')
        cleaned.append({'point_mm': engine.points[idx], 'observed': observed})
    return cleaned


def admit_peel_batch(db, batch):
    required = ('inspection_id', 'class_id', 'sheet_id', 'batch_id', 'observations',
                'red_mm', 'blue_mm')
    if not isinstance(batch, dict) or any(key not in batch for key in required):
        raise Problem(409, '验样批字段不完整')
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = load_inspection_row(db, batch['inspection_id'])
        payload = inspection_payload(row)
        if (batch['class_id'], batch['sheet_id']) != (payload['class_id'], payload['sheet_id']):
            raise Problem(409, '验样批与发行的班次或原纸不符')
        engine = _engine(payload)
        observations = _check_observations(engine, batch['observations'])
        peeled = set()
        for observation in observations:
            idx = engine.index(observation['point_mm'])
            if idx in peeled:
                raise Problem(409, '同一点位重复揭点')
            peeled.add(idx)
        compatible, peeled_check = engine.state(observations)
        if peeled_check != peeled or not compatible:
            raise Problem(409, '实读与候选印况不相容')
        permission = payload['permission']
        if permission in ('locked', 'both'):
            try:
                planned = engine.plan_point(payload['plan'], observations)
            except ValueError as exc:
                raise Problem(409, '实读顺序越过锁定检查计划') from exc
            if planned is not None:
                raise Problem(409, '锁定计划尚有应揭点，不能确认点对')
        if permission in ('self', 'both'):
            safe = engine.safe_points(compatible, peeled)
            if engine.has_pair(compatible, peeled) is None and safe:
                raise Problem(409, '仍有安全点可揭，不能提前确认')
        red_mm, blue_mm = batch['red_mm'], batch['blue_mm']
        try:
            red_idx, blue_idx = engine.pair(compatible, red_mm, blue_mm)
        except (LookupError, ValueError) as exc:
            raise Problem(409, '确认点对失格：' + str(exc)) from exc
        if red_idx in peeled or blue_idx in peeled:
            raise Problem(409, '已揭点不能作为留存色标')
        existing = load_admission(db, payload['inspection_id'])
        if existing is not None:
            if canonical(batch) != canonical(existing['request']):
                raise Problem(409, '该验样批已受理，改动内容拒绝复领')
            return {**existing['result'], 'batch_id': existing['batch_id'],
                    'receipt_id': f"peel-receipt-{existing['receipt_number']}"}
        by_batch = find_admission_by_batch(db, batch['batch_id'])
        if by_batch is not None:
            raise Problem(409, '批次号已用于其他验样批')
        receipt_number = next_receipt_number(db)
        result = {
            'inspection_id': payload['inspection_id'], 'class_id': payload['class_id'],
            'sheet_id': payload['sheet_id'], 'width': payload['width'],
            'observations': observations,
            'lines': [
                {'color': 'red', 'paper_mm': engine.points[red_idx]},
                {'color': 'blue', 'paper_mm': engine.points[blue_idx]},
            ],
        }
        save_admission(db, payload['inspection_id'], batch['batch_id'],
                       receipt_number, batch, result)
    return {**result, 'batch_id': batch['batch_id'],
            'receipt_id': f'peel-receipt-{receipt_number}'}


def read_admission(db, inspection_id):
    payload = inspection_payload(load_inspection_row(db, inspection_id))
    admission = load_admission(db, inspection_id)
    if admission is None:
        return None
    return {**admission['result'], 'batch_id': admission['batch_id'],
            'receipt_id': f"peel-receipt-{admission['receipt_number']}"}
