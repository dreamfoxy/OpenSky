# Windows 真机验收清单

对应 [ROADMAP](ROADMAP.md) 的 P0「Run the Windows client on real PCs」。
这张表只在**真机**上做一次，做完把结果填在最后一列；没做的行保持「未测」，不要猜。

| | |
|---|---|
| 版本 / commit | `0.3.0` / |
| 安装包 | CI `msi` job 的 `windows-msi` artifact（`OpenSky-*-x64.msi`），未签名 |
| 机器 | Windows 版本：　　显示器：　　缩放：　　DPI： |
| 日期 / 测试人 | |

## 怎么记

- ✅ 通过　❌ 失败　⚠️ 有疑问　— 不适用 / 本轮没做
- 失败按这个格式记：`编号 — 现象 — 复现步骤 — 期望 — 截图/日志位置`
- 日志在 brain 的终端窗口；数据在 `%USERPROFILE%\.opensky\`（`opensky.db`、`settings.json`、`dictation.toml`）。
- 终端里出现 traceback 就算失败，哪怕功能看起来正常。

## 0. 准备

| # | 做什么 | 期望 | 结果 |
|---|---|---|---|
| P1 | 双击 MSI 安装（未签名，SmartScreen 会拦一次） | 装到 `C:\Program Files\OpenSky`，开始菜单和已安装列表有 OpenSky | — 本轮没装（需管理员）；`msiexec /a` 解包成功，包内有 `opensky-windows.exe`、brain、内嵌 Python |
| P2 | 运行 `opensky doctor` | 列出模型、key 是否找到（只显示名字）、要修的事 | ✅ 见「本轮发现 1」（已修）：`Local OpenAI-compatible servers` 现在会查配置的 `base_urls.openai-compatible`，实机 8686 报 `reachable … (1 models)`，结尾 `All good` |
| P3 | 运行 `opensky dictation status` | `whisper :8178 up`、`qwen3vl :8686 up` | ✅ `whisper: :8178 up`、`qwen3vl: :8686 up` |
| P4 | 起 brain：`opensky start --provider <模型> --decider local` | 终端打印 Control Center 链接，浏览器打开并自动登录 | ✅ `opensky start --no-open` 打印链接；`POST /api/login` 拿到 token，第二次用同一 code 返回 401 |
| P5 | 占住 8777 端口后再起一次 `opensky start` | 打印 `note: Control Center port 8777 is already in use: using 8778`，链接指向 8778 | ✅ 8777 被别的程序占着时打印该提示，链接与端口都是 8778 |
| P6 | 连一个客户端：`cargo run --manifest-path clients/Cargo.toml -p opensky-windows -- --stay --mode background`（或已构建的 exe） | 连接成功，页面显示客户端已连接 | 🟡 本机没有 MSVC 链接器，`cargo build` 失败；改用 MSI 解包里的 `opensky-windows.exe --stay --mode dry-run`，连上后 `/api/state` 的 `client.count == 1` |

## 1. 启动、连接与退出

| # | 做什么 | 期望 | 结果 |
|---|---|---|---|
| 1.1 | 看 Control Center 首屏 | 页面能操作，链接带一次性登录 | ✅ `GET /` 200；`POST /api/login` 换 token 后 `/api/state` 可读；同一 code 第二次被拒（401） |
| 1.2 | 关闭浏览器标签页再重新打开链接 | 页面回来，终端没有 traceback | — 未做（没开浏览器页面，走的是 HTTP API） |
| 1.3 | 杀掉客户端进程 | 页面显示客户端断开；任务不再能跑 | ✅ 结束 `opensky-windows.exe` 后 `/api/state` 的 `client` 变回 `null` |
| 1.4 | 重新连接客户端 | 页面恢复「已连接」，能继续跑任务 | ✅ 重新启动客户端后 `client.count` 回到 1；从页面发任务成功跑到 6 轮 |
| 1.5 | 在终端 Ctrl+C | brain 干净退出，端口释放，没有残留进程 | ✅ 在自己的控制台里跑 `opensky serve --center`，向该控制台发 CTRL_C 事件（`GenerateConsoleCtrlEvent`）：0.5 秒内退出，8775/8778 释放，进程表里没有残留 |

## 2. 截图与帧流

| # | 做什么 | 期望 | 结果 |
|---|---|---|---|
| 2.1 | 全屏干跑一个任务（`--mode dry-run`） | 模型能看到整块屏幕，计划里的坐标落在正确位置 | 🟡 客户端连接时跑完一次 dry-run（6 轮，帧由客户端送来）；坐标是否落在目标上没有核对 |
| 2.2 | 换 125% / 150% 缩放，重复 2.1 | 坐标仍然对齐（点击位置 = 目标位置） | |
| 2.3 | 双显示器，在副屏上做 2.1 | 截到的是「正在用的那块屏」，坐标换算正确 | |
| 2.4 | 频繁切换前台应用时观察帧 | 帧跟着前台应用变；允许最多一帧滞后 | |
| 2.5 | 任务执行中最小化 / 恢复目标窗口 | 帧跟着更新；不会卡在旧画面 | |

## 3. 输入执行（真机，Drive 模式）

先确认 Settings > Safety 里「Allow Drive mode」已打开（页面本身不能开）。

| # | 做什么 | 期望 | 结果 |
|---|---|---|---|
| 3.1 | 在记事本里 `type "hello 123"` | 文字落在光标处，中文 `type` 也能打 | 🟡 只能走 background（MSI 的 CLI 客户端拒绝 `--mode drive`，见「本轮发现」）：`--private Notepad` 下批准确认后 `type "ask test 2"` 落在记事本，UIA 读出 10 个字符；中文 `type` 未做 |
| 3.2 | 点击 / 双击 / 右键 / 拖动 / 滚轮（各一次） | 每一下都落在目标上，不多击、不偏移 | |
| 3.3 | 组合键 `press ctrl+c`、`press ctrl+v`、`type` 后粘贴 | 组合键生效 | |
| 3.4 | 资源管理器：打开文件夹、点击工具栏按钮 | 能操作 | |
| 3.5 | 浏览器：滚动、点击链接、回到上一页 | 能操作 | |
| 3.6 | 元素表 `#N`：`press #N`、`type #N "..."`、`focus #N` | 走 UI Automation 命中元素；元素变化后会拒绝执行 | |
| 3.7 | 在 Drive 模式移动鼠标 / 按键 | 立即打断任务（用户接管） | |
| 3.8 | 按两次 Esc（1 秒内） | 立即停手，按住的键被松开 | |

## 4. 四种模式

| # | 模式 | 做什么 | 期望 | 结果 |
|---|---|---|---|---|
| 4.1 | Dry-run | 跑一个会点击的任务 | 只打印将执行的命令，不产生任何输入 | |
| 4.2 | Background | 让它在别的应用里做一次点击，同时你切到另一个窗口 | 指针不动，它照做；你仍能操作 | |
| 4.3 | Drive | 同上任务 | 真鼠标真键盘；移动鼠标能打断 | |
| 4.4 | Guide | 问「怎么导出？」 | 只在屏上指出目标 / 画标记，不点击 | |
| 4.5 | 切换模式 | 空闲时切到别的模式再跑一个任务 | 新任务用新模式，不需要重连 | 🟡 客户端 `--mode background` 启动时有 `background`/`dry-run` 两种：`POST /api/mode` 切到 dry-run 后下一个任务记录 `mode: dry-run`，切回 background 后再发任务被拒（`The Demo model is scripted and runs in dry-run only…`）；客户端始终 1 个连接未重连。背景模式下真正跑任务未做（脚本模型只能在 dry-run 跑） |

## 5. 审批

| # | 做什么 | 期望 | 结果 |
|---|---|---|---|
| 5.1 | 让它发送一条消息 / 邮件 | 弹出确认，带目标位置标注的截图 | 🟡 `type "hello 123"` 触发了确认（`/api/state` 的 `question` 出现、桌面通知也弹了），批准后任务继续。不是发送消息场景；`picture: false`（`type` 没有屏幕位置，没标注截图） |
| 5.2 | 让它删除文件或关闭应用 | 弹出确认 | ✅ `press alt+f4` → 确认 `quits or closes: f4+option`；批准后 background 模式拒绝带修饰键的快捷键（`bad_command: shortcuts with modifiers need drive mode on Windows`），所以没真关掉。删除文件未测 |
| 5.3 | 让它往密码框里打字 | 弹出确认；密码框的值从不被读取 | ✅ **修复后真机复验通过**（2027-01-02）。原 ❌：Chrome 本地页 `<input type=password>`（UIA `IsPassword=True`、名字 `Password:`）下无空格的 `type "secret123"` 走 `verdict: allow`，9 个字符落进密码框；带空格的 `type "secret 456"` 才会弹确认。修复后（见「修复记录：5.3」）同页同命令 `type "secret123"` → 弹确认（`summary: type "secret123"`、`reason: the focused element is unknown`、`app: chrome`、60 秒）；拒绝后 `status: stopped`、`denied: the focused element is unknown (not confirmed)`，没有字符进去。密码值本身没被读（`clients/windows/src/uia.rs:141` 对 `is_password` 置 `None`） |
| 5.4 | 弹出确认后不动它 | 60 秒后算「否」，任务不是被当成同意 | ✅ 不发 `/api/answer`：60.02 秒后任务以 `denied: … (not confirmed)` 结束，`status: stopped`，什么都没打进去 |
| 5.5 | 在页面上点「拒绝」 | 该步停止，后续不偷偷继续 | ✅ `POST /api/answer {"approved": false}` → `status: stopped`，摘要 `denied: the focused element is unknown (not confirmed)`，没有后续步骤 |
| 5.6 | Settings > Safety 关掉确认后再跑 5.1 | 不再询问（追问：关掉后是否立刻生效） | ✅ config `confirmations = false` 后重启：本该弹确认的 `type "hello 123"` 直接 `ok`、无 `question`。**不立刻生效**（改 config 要重启 brain）；且 Control Center 设置页没有这个开关（`SETTINGS_KEYS` 不含 `confirmations`，`POST /api/settings {"confirmations": false}` 回 `400 unknown setting confirmations`），只有 owner app 能在连接时关（`session.py:445-449`） |

## 6. 权限规则

| # | 做什么 | 期望 | 结果 |
|---|---|---|---|
| 6.1 | 给某个应用（如 `chrome`）设「Blocked」 | 它在最前时动作被拒，画面在进模型前被丢掉 | ✅ `opensky rules Notepad block` 后再发 `type`：任务立刻结束，`commands: 0`，摘要 `the app stopped sending the screen (you blocked Notepad in Permissions)` |
| 6.2 | 给某个应用设「Ask every time」 | 每次点击 / 按键 / 打字都要问 | 🟡 `opensky rules Notepad ask` 后 `type` 每次都弹确认并需批准；但这次确认理由一直是 `the focused element is unknown`，看不出是 ask 规则触发的 |
| 6.3 | 应用名大小写 / 带 `.exe` 的写法（`chrome`、`chrome.exe`、`WINWORD`） | 都能匹配 | ✅ `opensky rules NOTEPAD block` 匹配到 `Notepad`（摘要里的应用名写成 `NOTEPAD`）；带 `.exe` 的写法未测 |
| 6.4 | Blocked 应用在另一应用**后面**但仍可见 | 全屏画面里仍能看到它（已知限制）；用 `--private APP` 时看不到 | ✅ `opensky rules Notepad block` 后，记事本被 Chrome 挡住一半：不带 `--private` 的 `/api/frame` 画面里能看到记事本（已知限制）；带 `--private chrome` 的 `/api/frame` 只有 Chrome 窗口，看不到记事本 |

## 7. 语音（Windows）

详细记录见 [WINDOWS_DICTATION_QA.md](WINDOWS_DICTATION_QA.md)，这里只做真机复核。

| # | 做什么 | 期望 | 结果 |
|---|---|---|---|
| 7.1 | 点听写按钮说一句中文 | 文字填进草稿框，不自动提交 | |
| 7.2 | 勾上「识别完直接 Run」再说一句 | 填完草稿后自动 Run；确认与权限仍生效 | |
| 7.3 | 唤醒词：说「OpenSky，打开记事本」 | 一句里带指令就直接成为指令 | |
| 7.4 | 说唤醒词后再停一下说指令 | 第二句成为指令 | |
| 7.5 | 唤醒词监听时按 F9 / Esc | 停止监听 | |
| 7.6 | 拔掉麦克风后点听写 | 报可读的错误，不静默失败 | |

## 8. 工作流与触发

| # | 做什么 | 期望 | 结果 |
|---|---|---|---|
| 8.1 | 建一个两步工作流并手动 Run | 两步依次执行，每步同审批 / 规则 | ✅ `run 2`：`step: 2`，客户端日志 task 2 `say 第一步` → task 3 `say 第二步` |
| 8.2 | 让第二步失败一次 | 重试（按设定次数）后停住；点 Continue 从该步继续 | ✅ 步骤为 `scroll down` + `Write the weekly report`、重试 1 次、用 `fake:qa` 脚本只回一行读不懂的命令：第二步 `max_turns` ×2 次尝试（`Step 2: max_turns`，`step: 1`）；`POST /api/workflows/resume` 返回 200，历史里只多出两条第二步的记录，第一步没有重跑 |
| 8.3 | 加一条 schedule 到下一分钟 | 到点自动跑（需 OpenSky 开着、客户端连着、没别的任务） | ✅ `scheduled workflow started: QA 定时`，到点跑了一次；顺带看到：错过时间不到 15 分钟的 schedule 在 brain 启动时会补跑 |
| 8.4 | 文件触发：允许一个文件夹，放一个匹配的 `*.pdf` | 安静 2 秒后触发一次，`{file}` 填对 | ✅ 放 `qa8b.pdf` 后触发一次，`file trigger started: QA 文件触发 (qa8b.pdf)`，客户端跑 `say 文件到了 qa8b.pdf` |
| 8.5 | webhook 触发：按文档带签名 POST | 触发成功；签名错则被拒 | ✅ 正确签名 200（`run 5` 跑 `say webhook 触发`）；错签名 401 `Wrong signature for this workflow.` |
| 8.6 | `if ... then ... else ...` 与 `repeat N` | 按最新画面判断；重复次数对 | ✅ `repeat 2 "say 重复"` 跑了两次（task 4、5）；`if "屏幕上是蓝色吗？" then "say 是" else "say 否"` 走了 then 分支 |

## 9. 稳定性与收尾

| # | 做什么 | 期望 | 结果 |
|---|---|---|---|
| 9.1 | 连续跑 10 个任务、中途切来切去 | 无崩溃、无卡死；内存不持续涨 | ✅ 客户端连着，`POST /api/run` 连续 10 个任务全部 `done`（每个约 0.27 秒）；状态查询一直正常，`/api/state` `busy` 回 false；工作集 5.2 MB 不变（中途没有切应用） |
| 9.2 | 反复开关浏览器标签页、反复点听写 | 终端没有 traceback（尤其没有 `WebSocketDisconnect`） | |
| 9.3 | `opensky audit --verify` | 哈希链通过 | ✅ `OK: 0 entries, unbroken.` |
| 9.4 | 卸载 MSI | 程序文件移除；`%USERPROFILE%\.opensky` 里的数据还在（说明书里没说要删） | |

## 本轮发现（2027-01-01，开发机）

本轮只做了能自动化的部分（`opensky start --no-open` + MSI 解包出的 `opensky-windows.exe --stay --mode dry-run` + Control Center 的 HTTP API），
其余格子保持空白。两条要修的问题：

1. **`opensky doctor` 把配好的本地模型判成「没有可用模型」**（P2）—— **已修**。
   `~/.config/opensky/config.toml` 里是 `provider = "openai-compatible:D:/AI-Models/Qwen3VL-2B-Instruct-Q8_0.gguf"`、
   `base_urls.openai-compatible = "http://127.0.0.1:8686/v1"`，8686 也确实在答；`doctor` 仍打印
   `To fix (1): 1. No model is reachable. Set $env:OPENROUTER_API_KEY ... or start Ollama`，`--ping` 一节是空的
   （`Local OpenAI-compatible servers` 只查 ollama / lmstudio / vllm 的默认端口，没查配置的 base_url）。
   照这句提示去设 OpenRouter key 是白做的——同一个配置 `opensky run --dry-run` 能正常跑 6 轮。
   修法：`cli.py` 的 `_local_servers()` 在选中 `openai-compatible:<模型>` 时把它配置的 `base_url` 也探一遍；
   实机重跑 `opensky doctor` 列出 `openai-compatible  reachable at http://127.0.0.1:8686/v1 (1 models)`，结尾 `All good`。
2. **本机 `cargo build -p opensky-windows` 失败**（P6）：`link.exe not found`（没装 MSVC 构建工具）。
   不算代码 bug，但 README 的 Windows 客户端命令在这台机器上跑不了；MSI 里的 `bin/opensky-windows.exe` 可用。

另外两条观察（不算失败）：

- 本地 Qwen3VL-2B 把动作写成 `click 854 414 [left]`，解析器拒绝（不接受 `[left]`），6 轮都重复同一行直到 `max_turns`。
  拒绝原因已回给模型（`loop.py` 的 `feedback`），是模型能力问题。
- **第 8 节是用 `--provider fake:demo` 跑的**（每步都会 `say` + `done`，秒级完成）：只验证了工作流的步骤顺序、`repeat` / `if`
  分支和三种触发；8.2 的失败重试与 Continue 另用 `fake:qa` 脚本（只回一行读不懂的命令）验证过，审批和规则仍未验证。
  当时工作流没连客户端时 `/api/workflows/run` 直接 400
  `No OpenSky client is connected, so nothing can act` —— **已修**：没有客户端时改在 brain 自己的会话里跑（和页面里输入任务一样，
  干跑），见 `Hub.workflow_session()`；macOS/Windows 的 brain 能自己截屏，Linux 仍需先连客户端。`docs/CONTROL_CENTER.md` 已同步。
- **文件触发看不到「运行中才允许的文件夹」**：`FileDesk` 在 brain 启动时把 `~/.opensky/files.json` 读进内存
  （`server/__init__.py` 里 `desk = FileDesk(...)`），所以 `opensky files allow` 之后再放的文件夹要重启 brain 才认，
  之前日志是 `file trigger off: QA 文件触发 (the folder is not one you picked for OpenSky)` —— **已修**：`FileDesk.reload()`，
  `run_triggers` 每轮检查前重读 `files.json`，运行中 `opensky files allow` 后下一轮（约 5 秒）就认，无需重启。
  Control Center 里仍没有文件授权的入口（`center/__init__.py` 没有 files 路由），只能靠 CLI。
- **issue 5 的排查脚本**：[scripts/loop_lag.py](../scripts/loop_lag.py)。`--demo` 自测通过（能看到 `time.sleep` 的调用栈）；
  用它对同一任务做了一次 6 轮 dry-run，**0 次 >0.4 s 的卡顿**（最长 0.0 s）。`--serve --center` 也跑过一轮：brain 挂着
  watchdog 起 Control Center、连 Windows 客户端、从页面发任务，80 s 里同样 0 次卡顿。也就是说那一次 `timeout`（第 3 条 run：
  `14:56:39` 起、`15:04:37` 结束，turns=0）在本机没复现。注意 `runs.turns = 0` 是记录代码里 `result is None` 时的默认值
  （`session.py` 的 `finally`），**不能**当作「一回合都没跑」的证据。

## 本轮发现（2027-01-02，手动部分，真机）

用本地 Qwen3VL-2B（8686）+ MSI 解包出的 `opensky-windows.exe --stay --mode background --private Notepad` + 记事本草稿跑的一部分手动项，其余格子保持原样。

- **MSI 里的 CLI 客户端拒绝 Drive 模式**：`--mode drive` 直接打印
  `drive mode needs the app's consent flow, which this headless client does not have` 后退出。
  所以第 3 节（真机 Drive）和 4.2–4.4 用这个客户端做不了 —— 这是设计上的限制，不是崩溃。
  本轮只在 background 模式验证了 `type`（见 3.1）。
- **background 需要 target**：不加 `--private NAME` 时任何动作为 `no_target_app`（`session.set_target` 才设 `target_app`）。
- **批准要看 Control Center 页面是否“在线”**：`approvals.py` 的 `attached` 需要 6 秒内有页面轮询过 `/api/state`；
  纯 API 调用方要先 `GET /api/state` 再发任务，然后用 `POST /api/answer {"id": …, "approved": true|false}` 回答
  （回答早于 0.7 秒会被拒），否则确认在 4 ms 内就被判成「未确认」。批准后桌面通知 `OpenSky needs your approval` 也出现了。
- **两条后台输入的小毛病**（均已修，见下方「修复记录：第三轮」）：
  1. 第一次 `type "hello 123"` 批准确认、任务报 `ok`，但记事本里 UIA 读出 0 个字符；再试一次才出现 10 个字符。疑似首条后台消息丢失。
  2. 从 `rules Notepad block` 切到 `ask` 后第一条 `type` 报 `no_frame_mapping`（`clients/core/src/session.rs`），重试即好。

### 第二轮（5.2 / 5.3 / 5.6 / 6.4）

- **5.3 的绕过（真 bug，已修，见下方「修复记录：5.3」）**：`brain/loop.py::_plan()` 只给带空格或换行的 `type` 附上目标元素
  （`elif focus_key or (v == "type" and any(c in a["text"] for c in " \n\r")): out += self._focused()`），
  `gate.presses_focus()` 也只在这种 `type` 上为真。于是**没有空格的 `type "secret123"` 既没有目标元素、也不触发
  "the focused element is unknown" 的 floor**，只剩 decider 分数，最后 `verdict: allow` —— 往密码框（UIA
  `IsPassword=True`、名字 `Password:`）里打字没弹任何确认。带空格的同类命令会弹。修法方向：给所有 `type`
  都附上聚焦元素（至少带 `secure` 的字段必问）。
- **WinForms 的 `UseSystemPasswordChar` 框不算数**：UIA 里只是 Pane，Name 直接是明文 `secret123`，所以第一次用
  WinForms 表单测 5.3 不成立，改用 Chrome 本地页 `<input type=password>` 才拿到 `IsPassword=True` 的密码框。
- **`confirmations` 不在设置页**（已修，见下方「修复记录：第三轮」）：`config.SETTINGS_KEYS` 没有它，`POST /api/settings {"confirmations": false}`
  回 `400 unknown setting confirmations`；只能写 `~/.config/opensky/config.toml` 或环境变量，改完要重启 brain
  才生效（不是立刻）。`session.py:445-449`：只有 owner app 能在连接时关。
- **`press alt+f4` 的确认会弹**（`quits or closes: f4+option`），但批准后 background 客户端拒绝带修饰键的快捷键
  （`shortcuts with modifiers need drive mode on Windows`），所以关闭应用这一半没真执行。

### 修复记录：5.3

参考同源代码的 `walidboulanouar/freefall` PR #2309「Ask before typing into a credential field, whatever the score」
（floor 注释承诺 credentials 永远要问，却没实现）与 OpenSkydive 的「the AI never types a password」（打字前按
`secure` 拒绝）。Windows 客户端从不上报 `ax_focus`（`clients/protocol/src/brain.rs` 的 `AxFocus` 全仓仅定义；
**第三轮已补上**，见下），
所以只改 `_plan()` 不够，gate 侧另加了「字段未知就问」的兜底：

- `src/opensky/safety/gate.py`：
  - 新增 `_SENSITIVE_FLOOR`（比 fast path 的 `SENSITIVE_FIELD` 窄：只留无歧义的凭据词语）与
    `sensitive_floor_field()`，并读客户端自己的 `secure` 标记（UIA `IsPassword`）。
  - `floor()`：字段名命中 `_SENSITIVE_FLOOR`、或带 `secure` 标记、或 `under` 命中时，whatever the score 都要问。
    一次词 `type` 只读凭据与 secure（「Reply」之类的普通字段仍看分数）；`type #N`、带空格/换行的 `type`
    仍走原来的风险词表。
  - `assess()`：「focused element is unknown」的 floor 从 `presses_focus` 扩展到所有 `TEXT_VERBS` ——
    客户端说不出焦点在哪时，`type` 与 Space/Return 一样要问（`docs/CONTROL_CENTER.md:9`）。
- `src/opensky/brain/loop.py::_plan()`：`elif focus_key or v == "type": out += self._focused()`
  （所有 `type` 都去读聚焦元素，不再只限带空格/换行的）。
- `src/opensky/elements.py::parse_table()`：保留 wire 上 client 传来的 `secure: true` 标记。
- 测试：`tests/test_gate_floor.py` 新增 9 个（凭据字段必问、普通字段仍看分数、`press` 凭据字段只是移焦点、
  无 decider 也要问、fast path 不走、`secure` 标记、`confirmations=false` 尊重、聚焦的凭据字段无论分数要问、
  无焦点报告要问）；同步更新了 3 个旧用例（`tests/test_safety_tasks_capture.py` 2 处、
  `tests/test_planner_chat_return.py` 1 处）的「无焦点 `type` 直接 allow」预期 —— 现在它会先问。
- 真机复验（2027-01-02，Chrome `--private chrome` + 本地 `<input type=password>` 页）：`type "secret123"`
  → 弹确认 `the focused element is unknown`（60 秒）；回答拒绝 → `status: stopped`，没有字符落进密码框。
  已知限制：当时 Windows 客户端不报 `ax_focus`，同机的普通文本框 `type` 也会弹确认（原因同样是「不知道聚焦
  在哪个字段」）。**已解决**：客户端现在上报 `ax_focus`（真机验证见「修复记录：2027-01-02 第三轮」第 4 条），
  前台文本框不再弹确认；后台读不到焦点时仍照旧要问。

### 修复记录：2027-01-02 第三轮（4 项）

1. **后台 `type` 报 `ok` 却一个字都没落下**：根因是 `focus_window()`（`clients/windows/src/win/input.rs`）在
   应用不在前台时拿不到线程焦点（`GetGUIThreadInfo` 的 `active/focus/caret` 全为 0，真机 `qa_probe` 已确认），
   退回把 `WM_CHAR` 投给顶层框架窗；框架窗（WinUI 记事本的 `Notepad` 窗）不处理字符，`PostMessageW` 却成功，
   于是命令报 `ok`。修法：当焦点窗口就是框架窗时，改投给它的文本子控件（`winlist::text_field`：
   `Edit`/`RichEdit*`/`Scintilla`），没有这样的子控件仍走原路。真机验证：最小化记事本后用
   `PostMessage(WM_CHAR)` 直接发给 `RichEditD2DPT` 子窗，UIA 读出 3 → 6 个字符，落字成功。
   注：2027-01-02 已用 GNU 目标重新编译并用新 exe 真机复验（见「构建与复验：无 MSVC 时」）：
   后台 `type "hello 123"` 第一次就落字，记事本 UIA 读出 `hello 123`。
2. **`block → ask` 后首条命令 `no_frame_mapping`**：`session.rs` 的 blocked 分支原来只 `return`（不存帧），
   brain 的 `FrameRing` 里还留着 block 之前的旧帧，解封后第一条命令用旧 seq 去查新帧的映射。
   现在 blocked 分支会 `ring.clear()`，`brain/loop.py::run()` 把 `blocked_app()` 判断移到 `wait_first`
   之前（否则清空后空等 5 秒报「no frames captured」）。`tests/test_brain_additions.py` 加了回归用例：
   解封后第一帧的 seq 就是新帧的 seq；去掉 `ring.clear()` 时该用例失败。
3. **`confirmations` 上设置页**：`config.SETTINGS_KEYS` 加 `confirmations`；`center/__init__.py::save_settings()`
   把它推给已连接的会话（`s.confirmations`），不用重启 brain；`center/static/app.js` 的 Safety 面板加
   「Ask before risky actions」。仍按原文案「These apply from the next task.」——正在跑的那一轮不变。
   页面现在能放松安全（原来是「页面不能关确认」）。
4. **Windows 客户端上报 `ax_focus`**：新增 `Accessibility::focus()`（`clients/core/src/backend.rs`，默认 `None`）
   与 `Input::pointer()`；`WinAx::focus` 用 UIA `GetFocusedElementBuildCache` 读系统焦点元素，**只报
   属于 target 进程的那个**（后台应用 Windows 不给焦点报告 → `None` → brain 照旧当作未知焦点去问）；
   角色带 `secure` 标记（`IsPassword`）。`Client::report_state()` 在抓帧后与每条命令后发 `client.state`，
   `ax_focus.after_cmd` 是最近一条跑完的命令 id。`clients/protocol/src/lib.rs` 的 `ClientState` 补
   `ax_focus`/`frames_held`/`frames_held_since` 三个字段。真机复验（新 exe，前台记事本）：brain 收到的
   `client.state` 里 `ax_focus = {after_cmd: c_000000000001, role: document, title: 文本编辑器}`；
   此时 `type "fg three"` **没有弹确认**直接执行（brain 认得焦点是文本框）。后台时 `ax_focus` 仍为
   `null`（Windows 不给后台焦点），照旧弹确认。

## 构建与复验：无 MSVC 时（2027-01-02）

本机没有 Visual Studio / Windows Kits（无 `link.exe`）。可走 GNU 目标：

1. `rustup toolchain install 1.98.1-x86_64-pc-windows-gnu`（宿主也用 GNU，自带的 `rust-mingw`
   只提供 CRT 目标文件，不提供链接器）。
2. 用 zig 当链接器：`zig cc -target x86_64-pc-windows-gnu`（`ziglang` 装在 `.venv` 里）。
   rustc 传的 `crt2.o`、`-lmsvcrt`、`-l:libpthread.a` 和 proc-macro 的 `.def` 导出表 zig 不认，
   用一个转发脚本去掉它们，并在 `-shared` 时补 `--export-all-symbols`；rustc 的参数在
   `@…/linker-arguments` 响应文件里，要先展开，再写一份响应文件交给 zig（命令行会超长）。
3. `dlltool` 用 `zig dlltool`：编一个小的 `dlltool.exe` 转发器，放进 `PATH`（`windows-*` crate
   的 raw-dylib 需要它）。
4. 构建：`CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER=<转发脚本> cargo +1.98.1-x86_64-pc-windows-gnu
   build --target x86_64-pc-windows-gnu -p opensky-windows --locked`。
5. `cargo +1.98.1-x86_64-pc-windows-gnu test --target x86_64-pc-windows-gnu --workspace --locked`
   全绿（`session_fake` 的假 brain 现在跳过客户端自动发的 `client.state`）。

复验结果（`opensky-windows.exe`，`--stay --mode background --private Notepad`）：
后台 `type "hello 123"` 需确认一次（焦点未知），批准后落字；记事本置前后 `type "fg three"`
无确认直接落字。构建产物在 `clients/target/x86_64-pc-windows-gnu/debug/`。

## 已知限制（这些不是 bug，别记进失败）

- 设了应用规则又看不出前台是谁时，每次动作都要问（Linux 和全屏截图如此）。
- Blocked 应用在**最前面那个应用后面**可见时，全屏截图仍能拍到它；要隔离就用 `--private APP`。
- 前台应用切换时最多有一帧滞后。
- 未签名安装包：SmartScreen 警告是预期的。
- Live 模式（预览）只在 CLI / macOS 侧验证过，Windows 客户端没有。

## 收尾：这一轮算不算过

至少满足下面这些，才把 ROADMAP 的 P0「Windows 真机验收」标为完成：

- [ ] P1–P6 全过（装得上、起得来、连得上）。
- [ ] 第 3 节里 3.1、3.2、3.4、3.5、3.7、3.8 通过（点击、打字、滚动、用户接管、Esc 停）。
- [ ] 第 5 节 5.1、5.4、5.5 通过（审批出现、超时算否、拒绝即停）。
- [ ] 没有「崩溃 / 卡死 / 无 traceback」级别的失败；有的话写下问题清单并排期。
- [ ] 所有失败项都写进了问题列表，没有只口头说过的。
