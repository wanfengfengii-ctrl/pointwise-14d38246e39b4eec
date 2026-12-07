# 揭点验样接口

在带班台登记实纸后可按 `(class_id, sheet_id)` 发行验样。点位沿普通纸坐标，以正面左边为零，使用纸宽范围内的互异整数毫米。每份候选印况有互异的名称，按点位数组顺序给出每处的红 `red`、蓝 `blue` 或空 `blank`。发行固定这张纸的候选表和检查许可。可支持锁定分支计划或工位逐步自选中的任一种，也可支持两种。带班和工位页均显示该次采用的许可。锁定计划的每条可能读数分支都须能完成。自选时列出当前仍能保证各读数分支可完成的全部安全点。签样靠纸上实际留存的点。即使尚有多份相容印况，只要同一对留存点在这些印况里都是指定颜色，便可确认。

## 发行、领取与工位办理

以下为固定的 JSON 调用约定。浏览器表单可使用同一入口，也可使用等效的表单入口。JSON 请求沿原系统使用 `Content-Type: application/json` 和 `Accept: application/json`。

| 端 | 请求 | 输入与结果 |
| --- | --- | --- |
| 带班 | `POST /peel/issue` | `class_id`、`sheet_id`、整数数组 `points`、对象数组 `candidates`。每个候选有 `name` 和 `colors`。成功返回 `inspection_id`。无路可签时拒发并给出原因。 |
| 带班 | `GET /peel/issue` | 凭 `inspection_id` 领冻结材料，含发行号、班次、原纸、纸宽、候选表和当次许可。 |
| 工位 | `POST /peel/claim` | 联机凭 `inspection_id` 领取。重领同一发行不清掉已办记录。 |
| 工位 | `GET /peel/view` | 凭 `inspection_id` 开已领页面。JSON 至少给出 `allowed_points`、`pending_point` 和有序的 `observations`。`pending_point` 未占用时为 `null`。网页还给出当前可办动作。 |
| 工位 | `POST /peel/select` | `inspection_id`、`point_mm`。成功后该点成为待报点。只在网页受理后揭贴。 |
| 工位 | `POST /peel/report` | `inspection_id`、待报的 `point_mm`、揭开后见到的 `observed`。一条实读为 `{"point_mm": 2, "observed": "blue"}` 这样的对象。 |
| 工位 | `POST /peel/confirm` | `inspection_id`、所选 `red_mm` 和 `blue_mm`。确认后可回交固定的实读和点对。待报或点对失格时返回 409。 |

工位选点、报读、确认及开已领页可在带班台不可达时办理。待报期间保留所选点，其他点不能首办。已揭点无论读到哪种值都不能再揭，也不能作为留存色标。失败的报读保留待报点。原纸可在工位重开后按发行号继续办理。

## 回交和签样

工位网页以 `POST /peel/handoff` 回交，表单提交 `inspection_id`。工位向带班台现有 `POST /handoff` 发送验样批。验样批用 `inspection_id` 标明发行，另含 `class_id`、`sheet_id`、`batch_id`、按发生顺序的 `observations`、`red_mm` 和 `blue_mm`。带班成功核收返回 `receipt_id` 和 `batch_id`。同批同内容复领首执，改填同批或串纸、越许可、错读、缺少确认依据均返回 409。网页显示回交结果。联络失答可保留原批后再报。

有验样发行的原纸，普通回交不再产生新的正式办理，已受理的原普通批仍可复领。印制人员沿 `POST /seal` 按班次和原纸签样，验样未核收返回 409。验样签件沿 `GET /read?proof_id=…` 领取。JSON 中两色继续使用 `lines` 内的 `color`、`paper_mm`，另可读 `inspection_id` 和有序 `observations`。网页展示同一份固定内容。其他纸的普通办理和已签旧件沿原约定。

## 本地演练与交付

`samples/peel.json` 的 `issue` 对象可用于发行输入。每个样例从普通班次样例开始，在各自的 A 纸上办理。`exercise_rows` 给演练人员指定模拟实纸的印况名。模拟实读时按该行提供所揭点的读数，发行请求只使用 `issue` 对象。

`python3 -B serve_workshop.py` 启动两端。打开带班首页可进入工位。需要单独停一端时沿 README 的两条启动命令。`.pointwise-runtime.json` 记录启动入口、就绪路径及可独立运行的核验和演示命令。完成验样后，让核验实际断言验样业务并保留普通回归的失败退出码，让演示展示一次真实验样办理及原号查领。
