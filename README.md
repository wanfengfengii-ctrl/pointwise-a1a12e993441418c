# 槐树里大字讲义发页服务

槐树里社区印刷工坊把人工分行的路线讲义制成可逐页领取的大字印页。编辑保存稿本，校样员核对段落位置和跳读目标，签发员启用具名入口。前台凭固定版号发页，接班员凭冻结交接件核对实际发出的页。

## 运行

在项目根目录使用 Python 3.11，依赖均来自标准库。启动后使用命令中指定的 SQLite 文件，服务监听 `127.0.0.1`。

```sh
python3 -B -m counter.http --db workshop.sqlite3 --port 8080 --shift early --shift late
```

省略 `--shift` 时登记 `early` 和 `late`。重复启动补登记配置中新出现的班次，保留原班次及封存状态。已有稿本、校样、签发版、现行指针、发页首执和交接件可继续使用。

运行完整回归及样例演示。标准回归入口随项目运行环境提供。演示启动临时库和独立环回端口，业务断言失败会返回非零退出码。

```sh
python3 -B check_project.py
python3 -B -m tests.test_workflow
```

## 一个工作日

1. 编辑用 `samples/route.json` 的 `draft` 保存首稿。封面、两处同文提示和备用说明各有出现 ID。
2. 校样员按每页四行生成校样。封面在 A，两处提示填满 B，备用说明在 C。A 的 `read-detail` 指引指向 B 的第二处提示。
3. 校样员可在另一份稿上试排。超容量段落、倒置目标及跨页目标都会被拒绝。已签发的现行版可继续领用。
4. 签发员提交校样号和样例中的入口。新固定版和讲义的现行指针一起保存。`samples/revised-route.json` 可另行签发，同名入口 `main` 在该版指向 B。
5. 前台给出固定版号、入口 `main` 和班号，访客领取 A 及发页号。
6. 访客凭 A 的发页号与 `read-detail` 取得 B 整页及第 3–4 行的实际阅读范围。B 上的 `to-reserve` 可用于后续领取 C。
7. 若早班只实际发出 A 和 B，早班签存的交接件有两条明细。接班员可以逐条核对版页、阅读范围和出处。
8. 重开服务后，晚班可以继续发页。按早班交接号和访客原发页号可取回各自原件。

## HTTP 契约

POST 请求使用 UTF-8 `application/json` 对象，字段如下。记录号为正整数，讲义、出现、入口、指引及班次标识是非空白字符串，按原值比较。页面依稿序命名为 A、B、…、Z、AA。标识的唯一性作用域分别为单稿的出现与指引、单版的入口。

| 方法与路径 | JSON 字段 | 成功响应 |
| --- | --- | --- |
| `POST /drafts` | `book`, `paragraphs`, `references` | `201`，稿号 `draft_id`、讲义内 `revision` 和保存稿 |
| `POST /proofs` | `draft_id`, `lines_per_page` | `201`，`proof_id`、稿本修订、规格、页面与校样指引 |
| `POST /editions` | `proof_id`, `entrances` | `201`，`edition` 和 `current_edition_id` |
| `POST /issues` | `edition_id`, `entrance`, `shift_id` | `201`，整页发页首执 |
| `POST /follow` | `source_issue_id`, `reference_id`, `shift_id` | `201`，同版续领首执 |
| `GET /issues/{id}` | 路径中的发页号 | `200`，原首执 |
| `POST /handovers` | `shift_id` | `200`，交接号、班号、`count`、有序 `entries` |
| `GET /handovers/{id}` | 路径中的交接号 | `200`，冻结交接件 |

段落形如 `{"occurrence_id":"y","lines":["提示","等候"]}`。每段至少一行含可见正文。显式空白行按一行计，正文原样保留。指引形如 `{"reference_id":"read-detail","source":"cover","first":"y","last":"y"}`。允许 `references` 为空数组。排版以每页可印的正整数行数为单位。段落按输入顺序整段排入，行号每页从 1 开始，闭区间使用 `first` 和 `last`。校样指引记录 `source_occurrence_id`、`source_page_id`、`target_page_id`、`target_occurrence_ids` 和 `target_range`。目标按输入顺序取端点之间的所有段落，范围须落在同一页。相同稿本和规格得到相同页序和行区间。

入口形如 `{"name":"main","page_id":"A"}`，每次签发至少指定一个入口。版值包含 `edition_id`、讲义、稿号、修订号、校样号、印页、规格和入口。签发保留原版。领页始终用所提交的具体版号，续领按源首执的版和实际页面解释指引。

发页首执包括 `issue_id`、`sequence`、`edition_id`、整张 `page`、阅读 `range`、`shift_id` 和 `source`。入口出处含 `kind: entrance` 和 `entrance`，续领出处含 `kind: reference`、`source_issue_id` 和 `reference_id`。实际页含完整正文、出现位置和页上指引。复领读回同一首执。交接的每条明细保留发页号、顺序、版页、范围和出处。两次领取同一页按两次实发计。签存时允许空班，重复签存返回原件。同班封存后停止记账，旧首执仍可在另一个开班班次办理续领。

业务拒绝以 `{"error":"具体原因"}` 返回。未知稿号、校样号、版号、入口名、发页号、班号或交接号返回 `404`。无效稿件、排版、入口声明、源页不载有该指引、已封班记账和无效 JSON 字段返回 `422`。无法解析的请求正文返回 `400`。请求提交成功后才返回首执或交接件。失败或复领均不增加实发顺序，失败校样与签发分别保留原校样仓和现行版。

## 源码与回归

`manuscript` 保存稿本与出现身份，`proof` 计算并保存校样，`release` 冻结版内页面与入口，`counter` 处理实发和原号复领，`handover` 用有序实发首执冻结交接。`counter/http.py` 负责环回 HTTP、请求事务与初始化。`tests/test_publication.py` 核对校样和签发，`tests/test_reading.py` 核对固定版发页，`tests/test_handover.py` 核对班次和冻结交接，`tests/test_workflow.py` 核对样例联动及同库重开。
