from proof.archive import save_sealed_proof
from proof.eligibility import assess_seal
from proof.layout import build_peel_layout, build_proof_layout
from peel.desk_store import find_sheet_inspection, load_admission, load_inspection_row, inspection_payload
from web_support import Problem


def seal_proof(db, class_id, sheet_id):
    with db:
        db.execute('BEGIN IMMEDIATE')
        open_inspection = find_sheet_inspection(db, class_id, sheet_id)
        if open_inspection is not None:
            raise Problem(409, f'原纸存在未核收的验样发行 {open_inspection}，签样入口不得绕过验样')
        peel_row = db.execute(
            'SELECT a.inspection_id FROM peel_admissions a '
            'JOIN peel_inspections i ON i.number=a.inspection_number '
            'WHERE i.class_id=? AND i.sheet_id=? '
            'ORDER BY a.receipt_number DESC LIMIT 1', (class_id, sheet_id)).fetchone()
        if peel_row is not None:
            inspection_id = peel_row[0]
            payload = inspection_payload(load_inspection_row(db, inspection_id))
            admission = load_admission(db, inspection_id)
            return save_sealed_proof(db, build_peel_layout(payload, admission))
        assessment = assess_seal(db, class_id, sheet_id)
        if assessment.missing:
            return {'status': 'pending', 'class_id': class_id, 'sheet_id': sheet_id,
                    'missing': list(assessment.missing)}
        return save_sealed_proof(db, build_proof_layout(assessment))
