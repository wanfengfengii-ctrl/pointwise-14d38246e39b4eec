"""工位验样办理：领取、断联选点报读、确认与回交。"""
from peel.engine import PeelEngine
from peel.station_store import (batch_receipt, has_material, load_batch, load_state, read_material,
                                save_batch, save_batch_receipt, save_state, store_material)
from web_support import Problem


def _engine(material):
    return PeelEngine(material['width'], material['points'], material['candidates'])


def claim(db, inspection_id, fetch_material):
    material = fetch_material(inspection_id)
    if material['inspection_id'] != inspection_id:
        raise ValueError('冻结材料与发行号不符')
    store_material(db, material)
    return material


def view_inspection(db, inspection_id):
    material = read_material(db, inspection_id)
    engine = _engine(material)
    state = load_state(db, inspection_id)
    compatible, peeled = engine.state(state['observations'])
    if not compatible:
        raise Problem(409, '已有实读与候选印况不相容')
    safe_points = engine.safe_points(compatible, peeled)
    direct_pair = engine.has_pair(compatible, peeled)
    confirmed = None
    if state['red_mm'] is not None:
        confirmed = {'red_mm': state['red_mm'], 'blue_mm': state['blue_mm']}
    allowed = _allowed_points(material, engine, state, compatible, peeled, safe_points)
    return {
        'inspection_id': inspection_id, 'class_id': material['class_id'],
        'sheet_id': material['sheet_id'], 'width': material['width'],
        'permission': material['permission'], 'points': list(material['points']),
        'candidates': material['candidates'],
        'allowed_points': allowed, 'pending_point': state['pending_point'],
        'peeled_points': list(state['peeled']),
        'observations': list(state['observations']),
        'compatible_candidates': engine.compatible_names(compatible),
        'safe_points': safe_points, 'confirmed_pair': confirmed,
        'can_confirm': direct_pair is not None and state['pending_point'] is None,
        'actions': _available_actions(state, safe_points, direct_pair),
        'receipt': batch_receipt(db, inspection_id),
        'plan': material.get('plan'),
    }


def _allowed_points(material, engine, state, compatible, peeled, safe_points):
    if state['pending_point'] is not None:
        return []
    if engine.has_pair(compatible, peeled) is not None:
        return []
    permission = material['permission']
    if permission == 'locked':
        planned = engine.plan_point(material['plan'], state['observations'])
        return [planned] if planned is not None else []
    if permission == 'self':
        return safe_points
    planned = engine.plan_point(material['plan'], state['observations'])
    return sorted(set(safe_points) | ({planned} if planned is not None else set()))


def _available_actions(state, safe_points, direct_pair):
    if state['pending_point'] is not None:
        return ['report']
    actions = []
    if direct_pair is None:
        actions.append('select')
    if direct_pair is not None:
        actions.append('confirm')
    if state['red_mm'] is not None:
        actions.append('handoff')
    return actions


def select_point(db, inspection_id, point_mm):
    material = read_material(db, inspection_id)
    engine = _engine(material)
    state = load_state(db, inspection_id)
    if state['pending_point'] is not None:
        raise Problem(409, '有待报点，请先报读；结果未报前不得换点')
    if state['red_mm'] is not None:
        raise Problem(409, '已确认点对，不能再揭点')
    compatible, peeled = engine.state(state['observations'])
    try:
        idx = engine.index(point_mm)
    except LookupError as exc:
        raise Problem(409, str(exc)) from exc
    if idx in peeled:
        raise Problem(409, '已揭点不能再揭')
    allowed = _allowed_points(material, engine, state, compatible, peeled,
                              engine.safe_points(compatible, peeled))
    if engine.points[idx] not in allowed:
        raise Problem(409, '该点不在当次许可的安全点范围内')
    state['pending_point'] = engine.points[idx]
    save_state(db, inspection_id, state)
    return view_inspection(db, inspection_id)


def report_reading(db, inspection_id, point_mm, observed):
    material = read_material(db, inspection_id)
    engine = _engine(material)
    state = load_state(db, inspection_id)
    pending = state['pending_point']
    if pending is None:
        raise Problem(409, '没有待报点，请先在网页受理后揭贴')
    try:
        idx = engine.index(point_mm)
    except LookupError as exc:
        raise Problem(409, str(exc)) from exc
    if engine.points[idx] != pending:
        raise Problem(409, '报读点与待报点不符，待报点保留')
    if observed not in ('red', 'blue', 'blank'):
        raise Problem(409, '实读只能是 red、blue 或 blank')
    trial = [*state['observations'], {'point_mm': pending, 'observed': observed}]
    compatible, peeled = engine.state(trial)
    if pending not in [engine.points[i] for i in peeled] or not compatible:
        raise Problem(409, '该读数与候选印况不相容，待报点保留')
    state['observations'] = trial
    state['peeled'].append(pending)
    state['pending_point'] = None
    save_state(db, inspection_id, state)
    return view_inspection(db, inspection_id)


def confirm_pair(db, inspection_id, red_mm, blue_mm):
    material = read_material(db, inspection_id)
    engine = _engine(material)
    state = load_state(db, inspection_id)
    if state['pending_point'] is not None:
        raise Problem(409, '有待报点未报，不能确认点对')
    compatible, peeled = engine.state(state['observations'])
    if engine.has_pair(compatible, peeled) is None:
        raise Problem(409, '当前相容印况没有共同的留存红蓝点对')
    try:
        red_idx, blue_idx = engine.pair(compatible, red_mm, blue_mm)
    except (LookupError, ValueError) as exc:
        raise Problem(409, '确认点对失格：' + str(exc)) from exc
    if red_idx in peeled or blue_idx in peeled:
        raise Problem(409, '已揭点不能作为留存色标')
    state['red_mm'] = engine.points[red_idx]
    state['blue_mm'] = engine.points[blue_idx]
    save_state(db, inspection_id, state)
    return view_inspection(db, inspection_id)


def prepare_peel_batch(db, inspection_id):
    material = read_material(db, inspection_id)
    state = load_state(db, inspection_id)
    if state['red_mm'] is None:
        raise Problem(409, '尚未确认红蓝点对，不能回交')
    existing = load_batch(db, inspection_id)
    if existing is not None:
        return existing['payload']
    payload = {
        'inspection_id': inspection_id, 'class_id': material['class_id'],
        'sheet_id': material['sheet_id'], 'batch_id': f'peel-batch-{inspection_id}',
        'observations': list(state['observations']),
        'red_mm': state['red_mm'], 'blue_mm': state['blue_mm'],
    }
    save_batch(db, inspection_id, payload['batch_id'], payload)
    return payload


def record_peel_receipt(db, inspection_id, receipt):
    batch = load_batch(db, inspection_id)
    if batch is None or receipt.get('batch_id') != batch['batch_id']:
        raise ValueError('回交回执与验样批不符')
    save_batch_receipt(db, batch['batch_id'], receipt)


def claimed(db, inspection_id):
    return has_material(db, inspection_id)
