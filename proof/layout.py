from design.drafts import COLORS
from web_support import COLOR_LABELS, MODE_LABELS, esc, millimetres, page

PEEL_COLOR_LABELS = {'red': '红', 'blue': '蓝', 'blank': '空'}


def build_proof_layout(assessment):
    if assessment.missing:
        raise ValueError('签样落点未齐')
    result = assessment.formal
    return {
        'class_id': result['class_id'], 'sheet_id': result['sheet_id'], 'width': result['width'],
        'sealed_revision': result['revision']['revision_id'],
        'lines': [{'color': color, **result['colors'][color]} for color in COLORS],
    }


def build_peel_layout(payload, admission):
    result = admission['result']
    return {
        'inspection_id': payload['inspection_id'], 'class_id': payload['class_id'],
        'sheet_id': payload['sheet_id'], 'width': payload['width'],
        'observations': list(result['observations']),
        'lines': [dict(line) for line in result['lines']],
    }


def render_peel_proof(proof):
    rows = ''.join(f'<tr id="proof-{esc(line["color"])}"><th>{COLOR_LABELS[line["color"]]}</th>'
                   f'<td>{millimetres(line["paper_mm"])}</td></tr>' for line in proof['lines'])
    observations = ''.join(
        f'<li>{esc(item["point_mm"])} mm：{PEEL_COLOR_LABELS[item["observed"]]}</li>'
        for item in proof['observations']) or '<li>无揭点，直接确认留存点</li>'
    return page('验样签件', f'<p>签样号 {esc(proof["proof_id"])}　验样发行 {esc(proof["inspection_id"])}　'
                f'班次 {esc(proof["class_id"])}</p><p>原纸 {esc(proof["sheet_id"])}　'
                f'纸宽 {proof["width"]} mm</p>'
                '<section><h2>固定双色位置</h2><table><thead><tr><th>色标</th><th>纸坐标</th></tr>'
                f'</thead><tbody>{rows}</tbody></table></section>'
                f'<section><h2>实读顺序</h2><ol>{observations}</ol></section>')


def render_proof(proof):
    if 'inspection_id' in proof:
        return render_peel_proof(proof)
    rows = []
    for line in proof['lines']:
        color = line['color']
        rows.append(f'<tr id="proof-{color}"><th>{COLOR_LABELS[color]}</th>'
                    f'<td>{millimetres(line["paper_mm"])}</td><td>{MODE_LABELS[line["mode"]]}</td>'
                    f'<td>{esc(line["source_revision"])}</td><td>{esc(line["batch_id"])}</td></tr>')
    return page('套印签样', f'<p>签样号 {esc(proof["proof_id"])}　班次 {esc(proof["class_id"])}</p>'
                f'<p>原纸 {esc(proof["sheet_id"])}　纸宽 {proof["width"]} mm　'
                f'签样时现行稿 {esc(proof["sealed_revision"])}</p>'
                '<table><thead><tr><th>色版</th><th>纸坐标</th><th>依据</th><th>来源稿</th>'
                '<th>办理批次</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table>')
