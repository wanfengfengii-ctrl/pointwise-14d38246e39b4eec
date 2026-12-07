"""验样两端网页渲染。"""
from proof.layout import PEEL_COLOR_LABELS
from web_support import esc, hidden, page

PERMISSION_LABELS = {'locked': '锁定检查计划', 'self': '工位逐步自选安全点', 'both': '两种许可同时开放'}


def render_issue_page(result):
    material = result['material']
    rows = ''.join(
        '<tr><th>{}</th>{}</tr>'.format(
            esc(candidate['name']),
            ''.join(f'<td>{PEEL_COLOR_LABELS[color]}</td>' for color in candidate['colors']))
        for candidate in material['candidates'])
    header = ''.join(f'<th>{point} mm</th>' for point in material['points'])
    body = [f'<section id="peel-issue" data-inspection="{esc(material["inspection_id"])}">'
            f'<p>发行号 {esc(material["inspection_id"])}　班次 {esc(material["class_id"])}　'
            f'原纸 {esc(material["sheet_id"])}　纸宽 {material["width"]} mm</p>'
            f'<p>当次许可：<strong id="permission">{PERMISSION_LABELS[material["permission"]]}</strong></p>'
            f'<table><thead><tr><th>候选印况</th>{header}</tr></thead><tbody>{rows}</tbody></table>']
    if material['plan'] is not None:
        body.append('<section><h2>锁定检查计划</h2>' + _render_plan(material['plan']) + '</section>')
    body.append('</section>')
    if result.get('receipt'):
        receipt = result['receipt']
        body.append(f'<section id="peel-receipt" data-receipt="{esc(receipt["receipt_id"])}">'
                    f'<h2>核收原执</h2><p>{esc(receipt["receipt_id"])}　{esc(receipt["batch_id"])}</p></section>')
    return page('揭点验样发行', ''.join(body))


def _render_plan(node, level=0):
    if 'confirm' in node:
        confirm = node['confirm']
        return ('<ul><li>确认点对：红 '
                f'{confirm["red_mm"]} mm　蓝 {confirm["blue_mm"]} mm</li></ul>')
    branches = ''.join(
        f'<li>读到{PEEL_COLOR_LABELS[color]}：{_render_plan(child, level + 1)}</li>'
        for color, child in sorted(node['branches'].items()))
    return f'<p>揭 {node["point_mm"]} mm</p><ul>{branches}</ul>'


def render_station_peel(view, notice=None):
    body = [f'<section id="peel" data-inspection="{esc(view["inspection_id"])}" '
            f'data-permission="{esc(view["permission"])}" '
            f'data-pending="{esc(view["pending_point"])}">'
            f'<p>发行号 {esc(view["inspection_id"])}　班次 {esc(view["class_id"])}　'
            f'原纸 {esc(view["sheet_id"])}　纸宽 {view["width"]} mm</p>'
            f'<p>当次许可：<strong id="permission">{PERMISSION_LABELS[view["permission"]]}</strong></p>']
    if notice:
        body.append(f'<p role="alert">{esc(notice)}</p>')
    point_cells = ''.join(
        f'<th>{point} mm</th>' for point in view['points'])
    rows = ''.join(
        '<tr><th>{}</th>{}</tr>'.format(
            esc(candidate['name']),
            ''.join(f'<td>{PEEL_COLOR_LABELS[color]}</td>' for color in candidate['colors']))
        for candidate in view['candidates'])
    body.append(f'<table><thead><tr><th>具名候选印况</th>{point_cells}</tr></thead>'
                f'<tbody>{rows}</tbody></table>')
    body.append('<section><h2>办理进度</h2>'
                f'<p>已揭点：{esc("、".join(f"{p} mm" for p in view["peeled_points"]) or "无")}</p>'
                f'<p>待报点：<span id="pending-point">{esc(view["pending_point"])}</span></p>'
                '<p>实读顺序：</p><ol id="observations">'
                + ''.join(f'<li>{item["point_mm"]} mm：{PEEL_COLOR_LABELS[item["observed"]]}</li>'
                          for item in view['observations'])
                + '</ol>'
                f'<p>当前相容印况：{esc("、".join(view["compatible_candidates"]))}</p>'
                f'<p>当前安全点：{esc("、".join(f"{p} mm" for p in view["safe_points"]) or "无")}</p>'
                f'<p>可办动作：{esc("、".join(view["actions"]))}</p></section>')
    scope = {'inspection_id': view['inspection_id']}
    if view['pending_point'] is None:
        options = ''.join(f'<option value="{point}">{point} mm</option>'
                          for point in view['allowed_points'])
        body.append(f'<form id="peel-select" method="post" action="/peel/select">{hidden(scope)}'
                    f'<label>选点 <select name="point_mm">{options}</select></label>'
                    '<button>受理揭贴</button></form>')
    else:
        body.append(f'<form id="peel-report" method="post" action="/peel/report">'
                    f'{hidden({**scope, "point_mm": view["pending_point"]})}'
                    '<label>实读 <select name="observed">'
                    '<option value="red">红</option><option value="blue">蓝</option>'
                    '<option value="blank">空</option></select></label>'
                    '<button>报读</button></form>')
    if view['can_confirm']:
        point_options = ''.join(f'<option value="{point}">{point} mm</option>' for point in view['points'])
        body.append('<form id="peel-confirm" method="post" action="/peel/confirm">'
                    f'{hidden(scope)}<label>红色标 <select name="red_mm">{point_options}</select></label>'
                    f'<label>蓝色标 <select name="blue_mm">{point_options}</select></label>'
                    '<button>确认点对</button></form>')
    if view['confirmed_pair'] is not None:
        pair = view['confirmed_pair']
        body.append(f'<p id="confirmed-pair" data-red="{pair["red_mm"]}" data-blue="{pair["blue_mm"]}">'
                    f'已确认：红 {pair["red_mm"]} mm　蓝 {pair["blue_mm"]} mm</p>')
        body.append(f'<form id="peel-handoff" method="post" action="/peel/handoff">{hidden(scope)}'
                    '<button>回交验样批</button></form>')
    if view['receipt']:
        receipt = view['receipt']
        body.append(f'<section id="peel-receipt" data-receipt="{esc(receipt["receipt_id"])}">'
                    f'<h2>核收原执</h2><p>{esc(receipt["receipt_id"])}　{esc(receipt["batch_id"])}</p>'
                    '</section>')
    body.append('</section>')
    return page('工位揭点验样', ''.join(body))


def render_peel_error(message):
    return page('验样办理未完成', f'<p role="alert">{esc(message)}</p>')
