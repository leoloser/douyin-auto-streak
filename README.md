# 抖音续火花脚本

一个用于抖音网页版私信的自动化脚本，面向 Microsoft Edge。

维护记录见 [CHANGELOG.md](CHANGELOG.md)。

## 每日成功记录与失败补跑

脚本在启动或清理浏览器前读取本地配置，按当前名单检查两张表：

| 文件 | 保存内容 | 用途 |
| --- | --- | --- |
| `friend_daily_progress.csv` | 日期、搜索名、确认名、状态、结果说明 | 每人一行，记录当天是否已确认成功 |
| `last_completed_date.csv` | 一个日期 | 仅在当前名单全部确认成功后更新 |

逐人状态为 `pending`（待处理）、`success`（已确认成功）、`failed`（失败或未确认）。每完成一人就立即保存，失败者不会影响其他人的成功记录。后续运行只补跑当天未成功的人；全部成功时直接结束，不启动浏览器。搜索名和确认名共同识别目标，完全重复的目标只处理一次。

发送动作完成不会直接判定成功。脚本从消息行读取服务器编号和明确的我方标记，获得本次新增且无失败/发送中状态的编号后，重新加载聊天列表并打开同一目标会话；核对同一编号、发送方及消息内容均一致，才记录成功。编号始终按字符串比较，避免长整数精度丢失。

验证不比较刷新前后的可见气泡数量，也不会假设刷新后仍停留在原聊天窗口，避免历史消息移出视口、列表只加载部分消息或会话关闭造成误判。检测到今天已有我方消息时，同样重新进入该目标会话核对服务器编号后跳过发送。对方消息、左侧时间或旧的同文消息不能单独作为本次发送成功的依据。

增加或修改目标后会补查新目标；删除目标后只要求剩余目标通过。总日期即使是今天，也不能绕过缺失或未通过的逐人记录。升级前只有日期、没有逐人凭据时，会重新核实当前名单，不从旧日期或运行摘要推断成功。

自测不会写入两张表；中断或异常时保留已落盘的逐人成功记录。跨午夜时停止本轮，不把前一天的结果算到新一天；下次按新日期重新核实所有人。只要有人未确认，正常运行退出码为 `1`，运行摘要也会标记为未成功。空结果和自测结果均不算整轮成功。

两张表固定放在脚本旁边，使用临时文件替换保存，写入失败会报错并保留旧文件。仅删除总日期不会清除逐人成功记录；需要重新检查时，可在脚本停止后删除逐人表（已有今日消息仍会被核实并跳过）。两张表和真实名单仅保留在本机，不提交 GitHub。

成功依据是重新加载并打开对应会话后，仍存在同一服务器编号的今日我方消息；这不等同于对方已读、回复或火花图标状态。网页结构改变、消息状态不明确时，脚本保留为未确认，便于再次检查。

离线回归测试不会打开浏览器或发送消息：

```powershell
python -m unittest discover -s tests -v
```

## 核对实际运行的版本

更新仓库后，还需确认桌面快捷方式及 Windows 任务计划指向的目录已经更新。多个副本各自读取旁边的 `config.local.json` 和 `last_completed_date.csv`；更新一个目录不会自动修改另一个目录。

启动时控制台显示“运行源码”和“每日完成检查”，列出实际脚本路径、今天、上次成功日期及记录表路径；读取名单后显示目标总数、今日已确认成功数和待处理数。全部目标已确认时不启动浏览器。

如需检查任务计划，在 PowerShell 运行：

```powershell
(Get-ScheduledTask -TaskName "抖音续火花脚本").Actions |
    Select-Object Execute, Arguments, WorkingDirectory
```

以实际启动目录为准核对源码及私有名单，并在该目录验证；不要仅凭其他副本或 GitHub 上的提交判断本机运行版本。

## 你要改的地方

- `douyin_keep_streak.py` 顶部的 `TARGET_FRIENDS`，这里填写聊天列表能搜到的昵称
- 或复制 `config.example.json` 为 `config.local.json`，在本地私有配置里填写好友名单
- `MESSAGE_TO_SEND`
- `message_candidates`（可选，写在 `config.local.json` 里；非空时每个好友随机选一条发送）
- `SKIP_IF_TODAY_ALREADY_ACTIVE`
- `CLEAN_STALE_AUTOMATION_EDGE_ON_START`
- `CLOSE_STARTED_EDGE_ON_EXIT`
- `DAILY_RUN_AT`
- `EDGE_PROFILE_DIRECTORY`
- `log_dir`
- `failure_screenshot_dir`
- `run_report_path`

## 运行

```bash
pip install -r requirements.txt
python douyin_keep_streak.py
```

更推荐双击桌面快捷方式，桌面快捷方式会运行 `launch_douyin_keep_streak.py` 并保留日志窗口。

手动双击默认会在当前桌面运行，方便你人工观察和调试。

只测试“搜索好友并打开聊天框”、不发送表情：

```powershell
$env:DOUYIN_DRY_RUN='1'
python douyin_keep_streak.py
```

如果想用随机文案池，可以在 `config.local.json` 里加入：

```json
{
  "message_candidates": ["1", "今天续一下", "火花保持"]
}
```

`message_candidates` 留空时仍使用 `message_to_send`，默认行为不变。

如果要放进 Windows 任务计划程序，程序/脚本指向你的 Python 可执行文件，参数填写：

```text
launch_douyin_keep_streak.py
```

推荐直接在 PowerShell 里运行仓库自带的配置脚本：

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_scheduled_task.ps1 `
  -PythonPath "C:\ProgramData\anaconda3\python.exe"
```

它会按项目当前所在目录创建或更新“抖音续火花脚本”任务，并设置每天
`01:00`、`14:00`、`23:00` 执行。以后移动项目目录后，在新目录重新运行一次即可，
避免任务计划仍指向旧路径。

只验证定时启动和页面操作、不实际发送消息：

```powershell
python launch_douyin_keep_streak.py --dry-run
```

## 说明

- 不包含登录逻辑
- 默认打开真实聊天页 `https://www.douyin.com/chat?isPopup=1`
- 使用自动化专用 Edge 配置目录 `%LOCALAPPDATA%\DouyinKeepStreakEdgeProfile`
- 这是为了保证 Selenium 能稳定接管 Edge；你这台机器的默认 Edge 用户目录无法稳定开放控制端口
- 首次使用时如果出现 Edge 欢迎/设置弹窗，脚本会尝试自动点掉；抖音账号仍需要你在该专用窗口里手动登录一次
- 登录后的 Cookie 会保存在这个专用目录里，后续不用每天重复登录
- 默认会先检测今天是否已经有聊天消息/视频活动；如果有，就跳过该好友，避免重复发送
- 默认每次启动前会清理程序自己残留的旧自动化 Edge，避免同时打开两个自动化 Edge
- 默认在本次任务结束前，只关闭脚本本次启动的自动化 Edge，不关闭你手动打开的其他 Edge
- 默认把运行日志写到 `logs/`，把失败截图写到 `screenshots/`
- 默认每次运行结束后写入 `last_run_summary.json`，便于任务计划无人值守时快速查看成功/失败数量
- 定时任务和手动测试均使用 `launch_douyin_keep_streak.py`
- 公开仓库里不包含真实好友名单，请在本地 `config.local.json` 或 `TARGET_FRIENDS` 里自行填写
- 如果页面结构更新，可能需要微调选择器
- 想真正接管“当前正在运行”的 Edge，请先用远程调试端口启动它，然后保持 `REMOTE_DEBUGGING_PORT = 9222`

## 参考过的开源项目

- [MOUMAN888/douyin-spark-auto-renew](https://github.com/MOUMAN888/douyin-spark-auto-renew)：对照了抖音续火花项目常见的配置项、随机文案、异常提醒和 FAQ 写法
- [harshitsidhwa/WhatsApp-bot-selenium](https://github.com/harshitsidhwa/WhatsApp-bot-selenium)：对照了网页版 IM 自动化的联系人列表、发送间隔和失败统计
- [SohanRaidev/WhatsApp-Automation-Studio](https://github.com/SohanRaidev/WhatsApp-Automation-Studio)：对照了消息池、模拟人工节奏、日志面板/可观测性相关设计

## 风险提示

自动化操作第三方网页存在账号风控、限流甚至封号风险，仅作技术演示。
