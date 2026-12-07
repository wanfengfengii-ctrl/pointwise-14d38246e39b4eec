"""带班台验样发行与核收的 SQLite 存储。"""
import json

from design.drafts import label
from handoff.receipts import canonical
from peel.engine import PERMISSIONS


def init_peel(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS peel_inspections (
            number INTEGER PRIMARY KEY, class_id TEXT NOT NULL, sheet_id TEXT NOT NULL,
            width INTEGER NOT NULL, points TEXT NOT NULL, candidates TEXT NOT NULL,
            permission TEXT NOT NULL, plan TEXT,
            FOREIGN KEY (class_id, sheet_id) REFERENCES sheets (class_id, sheet_id)
        );
        CREATE TABLE IF NOT EXISTS peel_admissions (
            inspection_id TEXT PRIMARY KEY, inspection_number INTEGER NOT NULL UNIQUE,
            batch_id TEXT NOT NULL UNIQUE, receipt_number INTEGER NOT NULL,
            request TEXT NOT NULL, result TEXT NOT NULL
        );
    ''')


def inspection_id(number):
    return f'peel-{number}'


def save_inspection(db, class_id, sheet_id, width, points, candidates, permission, plan):
    cursor = db.execute(
        'INSERT INTO peel_inspections (class_id, sheet_id, width, points, candidates, permission, plan) '
        'VALUES (?, ?, ?, ?, ?, ?, ?)',
        (class_id, sheet_id, width, json.dumps(points), json.dumps(candidates, ensure_ascii=False),
         permission, json.dumps(plan, ensure_ascii=False) if plan is not None else None))
    return cursor.lastrowid


def load_inspection_row(db, inspection_id):
    number = label(inspection_id, '发行号')
    if not number.startswith('peel-') or not number[5:].isdigit():
        raise LookupError('找不到验样发行号')
    row = db.execute(
        'SELECT number, class_id, sheet_id, width, points, candidates, permission, plan '
        "FROM peel_inspections WHERE 'peel-' || number=?", (number,)).fetchone()
    if row is None:
        raise LookupError('找不到验样发行号')
    return row


def inspection_payload(row):
    number, class_id, sheet_id, width, points, candidates, permission, plan = row
    return {
        'inspection_id': inspection_id(number), 'class_id': class_id, 'sheet_id': sheet_id,
        'width': width, 'points': json.loads(points), 'candidates': json.loads(candidates),
        'permission': permission,
        'plan': json.loads(plan) if plan is not None else None,
    }


def find_sheet_inspection(db, class_id, sheet_id):
    row = db.execute(
        'SELECT i.number FROM peel_inspections i '
        'WHERE i.class_id=? AND i.sheet_id=? '
        'AND NOT EXISTS (SELECT 1 FROM peel_admissions a WHERE a.inspection_number=i.number) '
        'ORDER BY i.number DESC LIMIT 1', (class_id, sheet_id)).fetchone()
    return inspection_id(row[0]) if row else None


def load_admission(db, inspection_id):
    row = db.execute('SELECT batch_id, receipt_number, request, result FROM peel_admissions '
                     'WHERE inspection_id=?', (inspection_id,)).fetchone()
    if row is None:
        return None
    return {'batch_id': row[0], 'receipt_number': row[1],
            'request': json.loads(row[2]), 'result': json.loads(row[3])}


def find_admission_by_batch(db, batch_id):
    row = db.execute('SELECT inspection_id, batch_id, receipt_number, request, result '
                     'FROM peel_admissions WHERE batch_id=?', (batch_id,)).fetchone()
    if row is None:
        return None
    return {'inspection_id': row[0], 'batch_id': row[1], 'receipt_number': row[2],
            'request': json.loads(row[3]), 'result': json.loads(row[4])}


def save_admission(db, inspection_id, batch_id, receipt_number, request, result):
    number = int(inspection_id.split('-', 1)[1])
    db.execute('INSERT INTO peel_admissions VALUES (?, ?, ?, ?, ?, ?)',
               (inspection_id, number, batch_id, receipt_number,
                canonical(request), canonical(result)))


def next_receipt_number(db):
    numbers = [db.execute('SELECT coalesce(max(number), 0) FROM receipts').fetchone()[0],
               db.execute('SELECT coalesce(max(receipt_number), 0) FROM peel_admissions').fetchone()[0]]
    return max(numbers) + 1


def normalize_permission(raw):
    permission = raw if raw is not None else 'both'
    if permission not in PERMISSIONS:
        raise ValueError('permission 只能是 locked、self 或 both')
    return permission
