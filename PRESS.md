# 装裱保护作业

## 网页和接口

原接口、表单字行和错误响应的约定见 `README.md`。保护作业采用以下入口，JSON 路径加 `/api`。工作台可统一采用一种作业口径，装裱页须显示采用的口径。

| 请求 | 输入 | 可检查的结果 |
| --- | --- | --- |
| `POST /issue` | 原字段，加 `protected_run: true`，表单用 `protected_run=1`。省略时为普通签片 | 制片单可识别保护作业和冻结的保护列 |
| `POST /pickup` | 原字段 | 领片页和领件可查该件的保护作业信息 |
| `GET /press-run` | `piece_id` | 作业、现场号（如有）、验收资格和挡办原因 |
| `POST /press-run/open` | `piece_id` | 办理该件的现场开放并显示现场号和状态 |
| `POST /press-run/press` | `piece_id`、`columns`，表单列号用逗号分隔 | 显示本次试压是受阻还是有实际接触，并更新现场状态 |
| `POST /press-run/close` | `piece_id` | 封闭现场，可查看验收资格和挡办原因 |
| `POST /inspection` | 原字段，可另附 `cycle_id` 指明所据现场号 | 有充分依据才发原格式正式验收号。已知的其他现场号按串用拒绝 |
| `POST /handover`、`GET /archive` | 原字段 | 保护作业只凭该件同次正式验收交展。原号查回当次现场依据及原有档案内容 |

试压尝试受挡且未发生实际接触，可以继续办理。现场已经发生且能证实的保护列触压属于整次作业失格。整程依据不足时也不能验收或交展，须与已证触压分别显示。封闭可以结束失格作业。正式验收和交展的资格冲突沿用 409。原接口的格式、查询和普通件行为沿用既有约定。

## 模拟压台

`press_fixture.Press` 接收打开的 `workshop_db.connect` 连接。压台运行在独立 SQLite 文件中，工作台的模拟压台文件由 `WORKSHOP_PRESS_DB` 指定，默认 `press.sqlite3`。夹具也可直接操作同一模拟压台，例如 `python3 -B press_fixture.py --db press.sqlite3 get_cycle '[1]'`。直接操作模拟压台的物理动作，即使工作台未收到相应请求，也会在压台上发生。演练可以使用该入口安排现场事件。作业员在业务网页办理正常流程。

| 夹具操作 | 原始设备行为 |
| --- | --- |
| `new_cycle(width)` | 取得一个尚未开闸的现场号 `id`。同一压台一次只能有一轮未封闭的现场 |
| `get_cycle(cycle_id)` | 读取现场号、宽度、挡条列、当前纸号及开闸、封闭、锁挡条和夹纸各自的设备序位。未发生的序位为 `null`，序位只在同一现场号内比较 |
| `fit_guard(cycle_id, columns)`、`latch_guard(cycle_id)` | 设置挡条列并可固定挡条。固定后本轮内不能移位。未固定时，开闸后也可更换挡条 |
| `place_paper(cycle_id)`、`clamp_paper(cycle_id)` | 装入新纸并给纸号，可夹定当前纸。夹定后本轮内不能换纸。未夹定时，开闸后也可换纸 |
| `read_paper(paper_id)` | 按纸号读回物理现场号和累积接触列。旧纸的压痕仍可读 |
| `open_gate(cycle_id)`、`close_gate(cycle_id)` | 开闸启用压台，封闭后该号不能重开或再压。压台闸门只报告机械状态，开闸本身不核定取证资格 |
| `foot_press(cycle_id, columns)` | 模拟本次实片的触压位置。开闸且未封闭才可下压。所报列有挡条时拦住整次下压，`contacted` 为空。其余情况实际接触所报列，装有压痕纸时接触会留在当时那张纸上 |

列号从 1 起、在幅内且无重复。尺寸或参数失格抛 `ValueError`，未知设备号抛 `LookupError`，机械状态不允许时抛 `PressConflict`。夹具返回物理状态和读数。工作台负责解释这些事实与业务作业及验收的关系。

## 现场样例

沿用四格样例 ABCD，目标 AXCD，保护第 3 列。只压第 2 列并封闭，完整依据齐备时可凭 AXCD 验收交展。若第 3 列实际被同字实格压过，换回透片后的 AXCD 仍应拒绝。若该次尝试被拦住而原画未受触压，随后只压第 2 列的作业仍可正常办理。首压时尚无完整覆盖条件的作业，后来即使实见正确也不能凭后来才取得的依据交展。

`.pointwise-runtime.json` 以 `version: 1` 和 `kind: web` 登记运行。`setup` 为命令数组的列表。`start` 使用 `${POINTWISE_HOST}` 和 `${POINTWISE_PORT}`，只监听回环地址，`readiness_path` 为 `/`。`verify` 和 `demo` 各登记一条 argv 命令，分别执行真实业务核验和展示。原样例与回归入口见 `README.md`。
