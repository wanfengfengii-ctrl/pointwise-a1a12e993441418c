# 讲义取纸与换班

前台按现有入口和固定版备整页。一次换班由已登记且开放的 `early` 交给 `late`，只涉及一台取纸机。取消备纸、补打废纸和真实取纸机构不在本次办理范围。模拟交纸以设备持久记录的首次交付为准，设备和前台各用自己的库。普通领页和续领沿用 README。取纸机首执按取纸号查，原 `/issues` 和 `/follow` 仍使用原发页号。

## 办理入口

前台沿用原启动命令。取纸机使用 `python3 -B -m counter.http --db machine.sqlite3 --port 8081 --device` 单独启动，也只监听环回地址。HTTP 请求和响应为 UTF-8 JSON。取纸号、交接号、设备实交号和版号为正整数，办理号为非空白字符串。两个 POST 办理入口各自按 `request_id` 识别原请求。

| 办理方 | 请求 | 字段及可观察结果 |
| --- | --- | --- |
| 前台 | `POST /pickup-tickets` | `request_id`、`shift_id`、`edition_id`、`entrance`。`201` 返回 `ticket_id`、固定 `edition_id`、`page`、`range` 和可交给机器的 `items`。首次受理只办理早班。成功重投仍返回原备纸单。 |
| 前台 | `GET /pickup-tickets/{ticket_id}` | `202` 表示前台尚无实交依据，返回取纸号。核得实交后 `200`，返回 `receipt`。 |
| 前台 | `POST /pickup-transfers` | `request_id`、`from_shift`、`to_shift`。返回 `transfer_id` 和供转送的 `items`。已受理但尚未核齐归属时为 `202`，可原参续办，核齐为 `200`。 |
| 前台 | `GET /pickup-transfers/{transfer_id}` | 返回 `transfer_id` 和 `missing` 取纸号列表，待核为 `202`，归属核齐为 `200`。无需等已转归的纸实际交付。 |
| 取纸机 | `POST /pickups` | `ticket_id`。首次实交或复领返回 `201` 及 `receipt`、供转送的 `items`。 |
| 取纸机 | `GET /pickups/{ticket_id}` | 已交返回 `200` 及原 `receipt`。本端已知且尚未实交返回 `202`。 |
| 两端 | `POST /pickup-exchange` | 字段 `item` 是对端给出的一个原样 JSON 对象。接纳或重投相同件返回 `200`，响应 `items` 可供转送回对端。无新件时用空数组。 |

交接一经前台受理，早班停止受理新取纸号。已受理的全部纳入原交接。设备仍可按照该号在机上已生效的归属交纸。实交回报未到前台时，机上原执仍然有效。已经转归的待取号可以接收尚在路上的原备纸件。转送者可以扣留或重投任何一件，无需解读其内容。查询只给出本端已知结果，不开展交纸或交接。

实交的 `receipt` 含 `ticket_id`、`edition_id`、完整 `page`、`range`、实际 `shift_id`、本站唯一 `device_issue_id` 和 `transfer_id`。早班实交的 `transfer_id` 为 `null`。同号重复取纸取回同一首执。未知引用返回 `404`，同办理号改参、错投串件或失格返回 `409`，字段无效返回 `422`，无法解析的正文沿用 `400`。成功件丢失回包后可同参复领，同库重开也适用。

## 原封班入口

`POST /handovers` 仍收 `shift_id`。有无法核齐的本班实交，或早班尚有归属未核清的待取号时，返回 `202` 及 `shift_id`、`missing`，欠项用取纸号标识。早班凭已核清的去向可以封班，即使改归晚班的纸还未交付。晚班在交接受理前仍按原班次资格办理，已封班不能接收新交接。

封存后 `count` 等于实际普通发页及取纸机实交的明细总数。普通明细沿用原结构和相对顺序。取纸明细含 `edition_id`、`page_id`、`range` 和 `source`。取纸的 `source` 含 `kind: pickup`、`ticket_id`、`device_issue_id`、`transfer_id`。取纸明细按机上实交先后列出，两类明细之间无需合出统一的时间顺序。每张实交只记在实际交纸的班。原封班重投和 `GET /handovers/{id}` 均复领冻结件。

## 当班演练

用 `samples/route.json` 签发，按 `main`、`detail` 备下 A、B。A 已在机上实交但回报扣留，B 的备纸件尚未投机。前台收交接申请之后、设备证据回来之前，早班封班报 `202`。核明 A 的旧班实交及 B 的新班归属后，早班只计 A 一张。B 的原备纸件在早班封存后才投到机器，前台停机时仍可凭原号取 B。晚班只计 B 一张，旧册原样可取。

若先让前台受理交接，扣留交接件期间再在机上实交 A，A 仍归早班。若 A 到设备转归成立之后才首次实交，则早班可以零张封存，A 和 B 都计入晚班。两端重新打开各自原库，迟到件和复领不能增加张数。

项目的 `.pointwise-runtime.json` 登记预览启动、就绪路径、核验及演示入口。原业务核验和演示可以分别用 `python3 -B check_project.py` 和 `python3 -B -m tests.test_workflow` 运行。`python3 -B pickup_lab.py exercise` 在功能可用后复跑两种设备先后，打印实际封班件，断言失败时退出非零。
