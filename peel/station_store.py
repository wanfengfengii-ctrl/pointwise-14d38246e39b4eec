"""工位验样的本地 SQLite 存储，支持断联续办。"""
import json


def init_peel_station(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS peel_materials (inspection_id TEXT PRIMARY KEY, material TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS peel_states (inspection_id TEXT PRIMARY KEY, state TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS peel_batches (
            inspection_id TEXT PRIMARY KEY, batch_id TEXT NOT NULL UNIQUE,
            payload TEXT NOT NULL, receipt TEXT
        );
    ''')


def _dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def store_material(db, material):
    inspection_id = material['inspection_id']
    snapshot = _dump(material)
    db.execute('INSERT OR IGNORE INTO peel_materials VALUES (?, ?)', (inspection_id, snapshot))
    if _dump(read_material(db, inspection_id)) != snapshot:
        raise ValueError('同一发行号的冻结材料不一致')


def read_material(db, inspection_id):
    row = db.execute('SELECT material FROM peel_materials WHERE inspection_id=?',
                     (inspection_id,)).fetchone()
    if row is None:
        raise LookupError('此工位没有该验样领取资料')
    return json.loads(row[0])


def has_material(db, inspection_id):
    return db.execute('SELECT 1 FROM peel_materials WHERE inspection_id=?',
                      (inspection_id,)).fetchone() is not None


def load_state(db, inspection_id):
    row = db.execute('SELECT state FROM peel_states WHERE inspection_id=?',
                     (inspection_id,)).fetchone()
    if row is None:
        return {'observations': [], 'peeled': [], 'pending_point': None,
                'red_mm': None, 'blue_mm': None}
    return json.loads(row[0])


def save_state(db, inspection_id, state):
    db.execute('INSERT INTO peel_states VALUES (?, ?) ON CONFLICT(inspection_id) '
               'DO UPDATE SET state=excluded.state', (inspection_id, _dump(state)))


def load_batch(db, inspection_id):
    row = db.execute('SELECT batch_id, payload, receipt FROM peel_batches WHERE inspection_id=?',
                     (inspection_id,)).fetchone()
    if row is None:
        return None
    return {'batch_id': row[0], 'payload': json.loads(row[1]),
            'receipt': json.loads(row[2]) if row[1] is not None and row[2] is not None else None}


def save_batch(db, inspection_id, batch_id, payload):
    existing = db.execute('SELECT batch_id FROM peel_batches WHERE inspection_id=?',
                          (inspection_id,)).fetchone()
    if existing is None:
        db.execute('INSERT INTO peel_batches VALUES (?, ?, ?, NULL)',
                   (inspection_id, batch_id, json.dumps(payload, ensure_ascii=False)))
    elif existing[0] != batch_id:
        raise ValueError('验样批次号与本地记录不符')


def save_batch_receipt(db, batch_id, receipt):
    db.execute('UPDATE peel_batches SET receipt=? WHERE batch_id=?',
               (json.dumps(receipt, ensure_ascii=False), batch_id))


def batch_receipt(db, inspection_id):
    row = db.execute('SELECT receipt FROM peel_batches WHERE inspection_id=?',
                     (inspection_id,)).fetchone()
    return json.loads(row[0]) if row and row[0] else None
