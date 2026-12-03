# 松风书画勘误作业台

装裱室通过这个本机工作台把手工转录、更正单和现场回报连到同一个交展号。需要 Python 3.11 标准库。

## 运行

```sh
python3 -B -m exhibit.workbench --db ./workshop.sqlite3 --port 8000
```

打开浏览器访问 `http://127.0.0.1:8000/`。启动会补建 SQLite 账本，已有数据保留。可给同一命令加 `--init-only` 只初始化。数据库所在目录须已存在，服务绑定本机回环地址。

完整回归由控制台物化的入口执行。

```sh
python3 -B check_project.py
```

五个测试模块也可由 `python3 -B -m unittest discover -v` 发现。演示使用独立临时库和系统分配的本机端口，实际提交网页表单，办理交展，发布同画新版并重开服务查原号。

```sh
python3 -B -m unittest -v tests.test_http.HttpTests.test_http_archive
```

## 办理顺序

1. 登记画名和原画逐列转录，取得原画号与当前稿号。
2. 在改稿页按所见稿号保存改动，或提交完整字行冻结修订。发布增加修订，当前稿仍可供下一次编辑。
3. 在校样页选择冻结修订，输入等宽目标、保护列、固定起列和连续片格。
4. 查看整行投影与问题列。保存修改会更新同一校样的所见版本，只有当前合格草案可以确认。
5. 按确认页显示的状态签片。凭制片号领片，制作单按片内格号和画幅落列标示字格及透格。
6. 按制作单正放后，填报从现场逐列读到的字。完整且与冻结应有整行一致才出验收号。
7. 输入该制片号及自己的验收号，签出交展号。状态页可查已验和欠验。
8. 凭原交展号查当时的原画修订、实片和实覆。后续改稿和重开服务后仍按原号取件。

网页字行每行填一个 `列号:字值`。列从 1 起，字值保留原样，不能为空。字段内可用冒号，首个冒号分隔列号。保护列用半角逗号分开。片格从左到右逐行填 `字:值` 或 `透`，包括片头片尾的透格。整张片须在画幅内，末列允许恰好落在画幅尾列。透格和片外显示底字，实格即使覆上相同字也视为覆盖。保护冲突和整行目标差异分别回显。同一列可以同时有两种问题。

样例 `samples/single_piece.json` 用四格 `A B C D`，保护第 3 列，目标 `A X C D`，从第 2 列放 `X`、透。第 2 列有实格，第 3 列透出 `C`。现场须上报全部四列。

## JSON HTTP 接口

在下表路径前加 `/api` 即得到 JSON 路由。POST 使用 `Content-Type: application/json`，正文为对象，GET 使用查询参数。`row`、`target`、`observed` 使用 `[[1,"A"],[2,"X"]]` 形式的显式列号和值。`protected` 是列号数组，`cells` 是片字或 `null` 的数组。ID、版本、起列均为正整数。响应中的字行对象以 `cells` 数组表达按原列号排列的字值。

| 请求 | 输入 | 主要结果 |
| --- | --- | --- |
| POST `/artwork` | `name`, `row` | `artwork`, `draft` |
| GET `/draft` | `artwork_id` | `artwork`, `draft` |
| POST `/draft` | `artwork_id`, `seen_version`, `row` | 更新后的 `draft` |
| POST `/publish` | `artwork_id`, `seen_version`, `row` | `revision` |
| GET `/revision` | `revision_id` | 冻结 `revision` |
| GET `/proof` | `proof_id` 或 `revision_id` | 当前 `draft` 及其修订，或所选修订 |
| POST `/proof/preview` | `revision_id`, `target`, `protected`, `start`, `cells`。修改时另送 `proof_id`, `seen_version` | `draft`, `projection`, `eligible` |
| POST `/proof/confirm` | `proof_id`, `seen_version` | `confirmation` |
| GET `/issue` | `confirmation_id` | `confirmation` |
| POST `/issue` | `confirmation_id`, `seen_version` | `ticket`，含 `piece` 和各片格落列 |
| POST `/pickup` | `piece_id` | `pickup`, `ticket`。重复领取返回原领取记录 |
| GET `/inspection` | `piece_id` | `piece` |
| POST `/inspection` | `piece_id`, `observed` | 本次合格 `inspection` |
| GET `/status` | `piece_id` | `status`，含 `qualified` 和合格 `inspections` |
| POST `/handover` | `piece_id`, `inspection_id` | `handover`，含冻结 `snapshot` |
| GET `/archive` | `handover_id` | 同一 `handover` 及其原始快照 |

冻结件及其他新办记录通常返回 201，读取、预检和领片返回 200。结构错误和缺失现场列返回 422，过期、实覆错误、欠验及验收归属错误返回 409，未知查询号返回 404。合法但有业务冲突的校样草案仍可保留和修改，预检返回 200 并标为不可确认。JSON 错误含 `error`、`message` 和 `details`。请求正文上限 1 MiB。
