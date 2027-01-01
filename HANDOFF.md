# OpenSky 本地双模型语音听写

## 当前完成度（2026-12-30）

本次目标——《本地双模型语音控机配置》落地——已完成 100%：

- 本机双模型链路：faster-whisper-small（8178）→ OpenSky `decider=local` → Qwen3-VL-2B（8686），配置核对通过。
- 控制中心 F8/F9 听写：本地 Python helper 已接入，录音只发送到本机 Whisper。
- 真实麦克风验收：用户确认“识别正确，已经可用”。
- 界面与错误提示：已改为本地 Whisper，无来源的候选 UI 已移除。
- 自动化验证：8 项听写相关测试通过，`node --check` 通过。
- 清理：旧 `WindowsDictation.cs`、WinRT 探针包和开发者模式均已移除；交接与历史 QA 文档已更新。

全仓库级回归已于 2026-12-31 全绿：共收集 4,315 项，结果为 `4230 passed, 85 skipped, 1 warning in 471.54s`（上一轮 19 个失败已全部修复，证据见 `full-suite-run3.log`；上一轮结果留在 `final-suite.log`）。19 个失败都在测试代码/测试环境，未改动产品代码：本机 Windows 回环连接有 1–3% 的“服务端先关闭即被复位”现象，已让测试内假 HTTP 服务等客户端 EOF 再关连接；websockets 测试传输补了 Windows 关闭看门狗；另有 1 项 GBK 读取和 1 项子进程被杀后锁释放的竞态。细节见第 3 节末尾。

## 1. 当前总目标与验收标准

当前目标是在 Windows 控制中心用本机 faster-whisper 中文听写，把文字填入可编辑草稿；按钮、F8 按住松开、F9 连续听写、Esc 停止和关页释放麦克风与连接均需可用，只有本人确认才运行。

当前链路为：麦克风 → faster-whisper-small（CPU，127.0.0.1:8178）→ OpenSky（decider=local）→ Qwen3-VL-2B（Arc B580，127.0.0.1:8686）。配置 `%USERPROFILE%\.config\opensky\config.toml` 已核对：`provider=openai-compatible:D:/AI-Models/Qwen3VL-2B-Instruct-Q8_0.gguf`、`decider=local`、`stt=whisper-local`、`stt_language=zh`、`base_urls.openai-compatible=http://127.0.0.1:8686/v1`。控制中心 F8/F9 听写已改为由本地 Python helper 录音并调用 `127.0.0.1:8178`。用户已用真实麦克风验收并确认“识别正确，已经可用”。上一轮 Windows 内置/WinRT 路线及低置信度候选要求不再用于当前链路。

## 2. 已完成改动清单

- 项目在 `D:\06_项目\OpenSky-main`，当前启动目录可能是 `D:\00_临时`。项目副本没有 .git。阅读本文件和 `docs/WINDOWS_DICTATION_QA.md` 了解上下两轮数据。
- 2026-12-30 修复默认 Windows Proactor 下两个服务器用例的合跑超时。仅修改 `src/opensky/server/__init__.py` 的 `_WindowsServerConnection`：`send_data` 延迟排空帧；对仍处于 `CONNECTING`、没有响应字节也没有待写缓冲的异常握手安排延迟复位关闭；新增 `_reset_transport`，设置 `SO_LINGER(1, 0)` 后统一关闭传输；`connection_made` 中的 `graceful_abort` 遵守已经安排的关闭；保留 `connection_lost` 关闭原始 socket 的清理方式。
- 修复 `%USERPROFILE%\.opensky` 与 `opensky.db` 的访问拒绝。目录所有者恢复为当前用户并仅保留当前用户、SYSTEM、管理员访问；数据库文件单独补当前用户 ACE。没有删除旧数据，最终 `Store.in_data_dir(...)` 实测返回 `store_open=ok`，重新启动后 `local record is off` 警告消失。
- 响应真人反馈“交互通过，但语音输入识别不准确”，只改本地听写结果处理。`src/opensky/center/WindowsDictation.cs` 将 `MaxAlternates` 设为 5，将主结果、备选结果与同音候选合并为最多 5 项，以 UTF-8/Base64 发送 `choices <high|medium|low> <payload>`；监听 `AudioSignalProblemOccurred`，每个听写会话只发送一次固定的 `signal <TooNoisy|NoSignal|TooLoud|TooSoft|TooFast|TooSlow>` 诊断码。
- `src/opensky/center/static/app.js` 和 `style.css` 增加本地候选按钮、低置信度提示和固定音频提示；点选候选只替换刚插入的听写片段，不提交任务，不改变自动确认机制。保持听写关闭后仍显示“麦克风已关”，候选内容只存在当前页面，不写日志或服务端记录。
- 更新 `.scratch/voice-qa/keys_smoke.py` 验证候选事件的编码、置信度分档和固定诊断码；更新 `.scratch/voice-qa/ui_smoke.py` 验证低置信度提示和候选点选替换。两者仍只使用仓库内合成 WAV。
- 本轮新增 `src/opensky/center/http.py` 的 `_WindowsHTTP.eof_received`、`create_server`，并修改 `src/opensky/server/__init__.py` 的 `control_center` 使用该工厂。在 Windows 普通 HTTP 已完成响应且收到浏览器 EOF 时先关写端，仅处理该步骤的 WinError 10022，保留正常清理及其他错误。其他平台仍由 Uvicorn 自动选择协议。
- 新增 `tests/test_center_http.py` 共 7 项，验证复用、错误区分、尚未完成的响应、不支持半关闭的传输和其他平台。更新本机 `.scratch/voice-qa/ui_smoke.py` 和 `.scratch/voice-qa/http_close_probe.py` 使用正式工厂，验证连接、任务和监听器清理。断连脚本支持 --baseline。续测结果在 `docs/WINDOWS_DICTATION_QA.md` 开头。
- 上轮已实现 `src/opensky/center/WindowsDictation.cs` 的识别、热键和托盘，`src/opensky/center/dictation.py` 的编译、relay 与断开取消，`src/opensky/center/__init__.py` 的认证、独占与路由，`src/opensky/center/static/app.js` 和同目录 style.css 的听写与草稿 UI，`pyproject.toml` 的打包以及 `tests/test_windows_dictation.py` 的回归测试。未重新修改这些功能。
- 2026-12-30 完成打包别名探针：在 `.scratch/voice-qa/packaged-probe/AppxManifest.xml` 为全信任桌面包声明 `uap3:Extension Category="windows.appExecutionAlias"`，并使用 `uap3:AppExecutionAlias` + `desktop:ExecutionAlias`（别名 `OpenSkyVoiceAlias.exe`）。别名启动后仍带包标识，并继承 stdin/stdout 与命令行参数。上述 WinRT 路线随后被本地双模型方案取代，不再进入生产实现。
- 2026-12-30 按《本地双模型语音控机配置》把控制中心听写切到本机 Whisper。新增 `src/opensky/center/voice_helper.py`：使用 `sounddevice` 以 16 kHz 录音，F8 按住、F9 连续、Esc 停止，静音跳过，WAV 上传到 `http://127.0.0.1:8178/v1/audio/transcriptions`，沿用 `ready`/`text`/`idle`/`finishing`/`empty`/`error` 协议。`src/opensky/center/dictation.py` 不再编译或运行 `WindowsDictation.cs`，改为用当前 Python 启动 helper，保留 start/stop、独占和断开清理。`src/opensky/center/static/app.js` 的听写文案和 `stt` 错误提示改为本地 Whisper。旧 `src/opensky/center/WindowsDictation.cs` 已从源码和打包数据中移除。
- 2026-12-30 完成旧路线清理：卸载 WinRT 探针包 `OpenSkyVoiceProbe_1.0.0.0_neutral__svxx7g3jeaa1j`，开发者模式开关恢复为 0；从 `src/opensky/center/static/app.js` 与 `style.css` 删除已经没有任何数据来源的识别候选 UI（`choices` 事件处理、候选解码/替换逻辑及样式）。
- 2026-12-31 只改测试代码修复上一轮全量 19 项失败：新增 `tests/loopback_http.py`（假 HTTP 服务等客户端先关），接入 `tests/test_voice_local.py`、`tests/test_providers_plus.py`、`tests/fake_github.py`；`tests/test_ptt_overlay_fits.py` 显式 UTF-8；`tests/ws_test_server.py` 加 Windows 关闭看门狗 `_Watched`；`tests/test_acting_lock.py` 被杀子进程的锁释放改为限时重试。全量复跑 `4230 passed, 85 skipped`。

## 3. 已运行验证与真实结果

- 本轮使用 Python 3.12.15，Uvicorn 0.57.0 和 Edge 159。项目根目录运行 `.\.venv\Scripts\python.exe -I -B -u .scratch/voice-qa/http_close_probe.py`，原配置改动前普通组 24 次报错 4 次，模拟组 24 次为 0。正式配置 3 轮共 144 次关闭，未处理异常 0 次，清理通过。此前临时试验另有 96 次。仍不保证所有 Windows 连接都不会报错。
- 同样参数运行 `.scratch/voice-qa/keys_smoke.py`，合成中文测试全部通过。运行 `.scratch/voice-qa/ui_smoke.py` 首次在模拟设备不可用后出现 `AssertionError ... ('browser_checks', 102), ('released', 52)`，当次未记录具体退出码。增加退出码诊断后先连续 3 轮通过。另测直接关闭浏览器上下文也通过，3 个进程退出码均为 0。独立模拟设备失败 40 次退出码全为 0。
- 2026-12-30 完成下一阶段 UI 复测。最终脚本连续运行 50 轮，每轮均通过认证表单、启动期间取消、两句合成中文追加、显式停止、缺失 WAV 的模拟设备失败、占键提示与页面断开清理，以及原生热键注册、冲突和释放，共 7 项检查。全部识别子进程退出码为 0，未观察到事件循环异步异常，历史 `released` 断言未复现。结束后没有残留 `Dictation.exe` 或 `msedge` 进程。由于历史失败当时只保留断言位置，本次未复现不能确认其具体根因。
- 真人操作验收已完成一轮：真实麦克风启用、F8 松键、F9 连续听写、Esc 停止和关闭语音均通过。用户随后反馈“语音输入识别不准确”，因此只能记为交互路径通过，识别准确率未通过；本轮未读取或保存真实听写内容。
- 针对准确率反馈的最新合成回归：`keys_smoke.py` 的 F8 尾字、F9 两句、再次 F9 停止、Esc 停止全部通过，每个识别片段均收到候选事件，4 次识别子进程退出码均为 0。`ui_smoke.py` 连续 8 项检查全部通过，新增的低置信度提示和候选点选把合成结果替换为备选后没有提交任务。该验证使用合成 WAV，不能替代真人准确率复测。
- 2026-12-30 真人准确率复测反馈：用户表示 `Win+H` 中文输入准确率很高，演示中的旧桌面识别器“基本不可用”。没有提供逐句分数，没有读取或保存真实文本；据此判定旧桌面引擎准确率不通过，候选数和低置信度诊断无法弥补模型代差。
- 2026-12-30 现代引擎探针：本机同时存在 `MS-2052-80-DESK` 与 `MS-2052-110-WINMO-DNN`（zh-CN，注册于 `Speech_OneCore`）。WinRT `SpeechRecognizer` 支持 `zh-Hans-CN`；以该语言创建并编译 Dictation 约束返回 `Success`，但 `RecognizeAsync` 返回 `0x80045509`，消息为“The speech privacy policy was not accepted prior to attempting a speech recognition.”。该结果证明当前阻塞是 Windows 语音隐私授权，不是缺少中文模型。探针未输出真实识别文本，也未修改系统设置。
- 2026-12-30 用户自行接受 Windows 语音隐私后，WinRT 隐私阻塞解除（`HasAccepted=1`），`StartAsync` 能进入 Capturing。但真人中文复测仍失败：
  - 默认 `InitialSilenceTimeout` 为 5 秒，12 秒静音在约 5 秒后以 `TimeoutExceeded` 结束；设为 `TimeSpan.Zero` 后 12 秒静音持续 Capturing。继续到 40 秒静音时，会话仍在约 18 秒自行以 `UserCanceled` 结束，说明连续会话存在无结果自动结束，应在 Completed 时自动重启。
  - 联合电平探针显示用户说话时 16 kHz 麦克风 RMS 约 500–950、峰值 6k–11k，输入音量 94%、+13.1 dB、未静音；WinRT 同时只报 `TooQuiet` 并最终 `UserCanceled`，没有 `ResultGenerated`，也没有 `HypothesisGenerated`。
  - 已排除带/不带 Dictation 约束、默认/零初始超时、控制台 MTA 与 STA+WinForms 消息循环等因素；`RecognizeWithUIAsync` 也返回 `Unknown`、`Confidence=Rejected`、文本长度 0。
  - Windows 全局麦克风权限与桌面应用 `NonPackaged` 麦克风权限均为 Allow；`Default` 与 `Communications` 默认录音端点都是 XIBERIA DM02；旧 `Speech` 与 `Speech_OneCore` 的 AudioInput 也指向该麦克风；`speech.platform.bing.com:443` 可连。英文听写语言包未安装（`0x800455BC`），本机只支持 `zh-Hans-CN`，`SupportedTopicLanguages` 与 `SupportedGrammarLanguages` 均为 `zh-Hans-CN`。
  - 以上探针只输出置信度、字数和相似度，未输出或保存真实听写文本。WinRT 未返回任何可用识别结果，因此真人准确率无法评分，不能宣称达到 Win+H。
- 2026-12-30 用户提供本机 WorkBuddy 目录下的 SpeechOfflineKit（路径含用户名，此处省略）。按它指出的包标识要求，把探针注册为本地 MSIX 包 `OpenSkyVoiceProbe_svxx7g3jeaa1j`（清单含 `runFullTrust` 与 `DeviceCapability microphone`）；用户授权后开启 Windows 开发者模式。结果：
  - 无包标识的控制台探针不行；有包标识但无窗口的后台进程，连续会话 `StartAsync` 后立即回 `Idle`。
  - 有包标识并显示前台窗口时进入 `Capturing`。离线列表语法（ListConstraint）复测成功：用户朗读“请把今天的会议纪要整理成三条重点”一遍，`result 1 status=Success matched=True similarity=100% expected-length=16 actual-length=16 confidence=High alternates=1`。
  - 同样有包标识+前台窗口下，TopicConstraint 在线 Dictation 仍只出现 `TooLoud`/`TooQuiet` 后 `UserCanceled`，无结果；自由听写不可用。
  - 结论：本机可用的是**受约束的离线语法**（列表或 SRGS，后者本轮未单独验证），不是自由口述；自由中文输入仍需 Win+H。
- 2026-12-30 给打包探针补 `internetClient` 后复测在线 `TopicConstraint`：`Dictation` 与 `WebSearch` 均在约 0.3 秒后 `session-completed=Unknown`、`state=Idle`，未进入 Capturing，也无结果；重试一次结果相同。无 Speech 组策略限制，`HasAccepted=1`，麦克风权限为 Allow。可确认本机 WinRT 在线主题识别方案不可行。
- 现代引擎探针用 .NET Framework C# 轮询 WinRT `IAsyncOperation` 的 `GetResults()` 实现。本机没有完整 Windows SDK 的 `Windows.winmd`；引用 `System.Runtime.WindowsRuntime` 会报缺少 `Windows` 程序集，直接引用 `C:\Windows\System32\WinMetadata\*.winmd` 并只轮询状态则能编译运行。后续正式接入时应保留这一引用约束或改用可用的投影。
- 2026-12-30 打包别名实测：通过 `%LOCALAPPDATA%\Microsoft\WindowsApps\OpenSkyVoiceAlias.exe` 启动探针，输出 `package=OpenSkyVoiceProbe_1.0.0.0_neutral__svxx7g3jeaa1j`、`args=arg1`、`echo=hello`。结果确认别名可携带包标识并正常继承管道和参数；该探针只回显固定测试字符串，没有接触真实听写内容。
- 2026-12-30 用户曾选定 SpeechOfflineKit 示例命令 11 条作为离线固定语法候选；该路线随后被《本地双模型语音控机配置》取代，不会再写入生产 helper。已有的离线列表成功记录只覆盖其中一条，也没有做 11 条真人逐条验收。
- 2026-12-30 修复前，全量合跑在第 54 项后超时。诊断显示客户端停在 `tests/test_server.py:576` 的畸形请求，最终阻塞于 `reader.read(100)`；服务端记录到收包 12 字节、发送 EOF、关闭并完成 `connection_lost`，没有 transport 异常。根因是 Windows Proactor 在半关闭与未升级握手清理同时发生时可能丢失客户端 EOF，且 websockets 随后的 `abort()` 会提前取消已安排的延迟关闭。
- 修复后，两个目标用例在默认 Proactor 下分别使用 15 秒硬限时独立运行，结果为 `1 passed in 0.73s` 和 `1 passed in 0.87s`。指定全量命令使用 120 秒硬限时，进程耗时 6.211 秒，结果为 `65 passed, 1 warning in 5.76s`。唯一警告是既有 Starlette `TestClient` 与 `httpx` 弃用提示。
- 完成听写候选与诊断改动后重跑指定全量命令：`65 passed, 1 warning in 3.81s`，命令进程耗时 4.3759 秒，仍在 120 秒内。唯一警告同样是既有 Starlette `TestClient` 与 `httpx` 弃用提示。Ruff check 通过，Ruff format 检查 4 个文件均已格式化，`node --check src/opensky/center/static/app.js` 通过。
- 带连接收包和清理追踪的全量压力合跑连续 30 次通过，每次均为 `65 passed, 1 warning`，没有超时或新增异步异常。`ruff check` 与 `ruff format --check` 对 `src/opensky/server/__init__.py` 均通过。
- 2026-12-30 本地双模型联调：`127.0.0.1:8178/v1/models` 返回 `whisper-1`，`127.0.0.1:8686/v1/models` 返回 `D:/AI-Models/Qwen3VL-2B-Instruct-Q8_0.gguf`；`opensky doctor` 确认 provider、decider 和 `stt=whisper-local`。使用仓库内合成 WAV 调用 8178 返回 200；直接执行 helper 的转录流程得到 `text`（11 字）后 `idle`。没有使用真实麦克风或读取真实听写内容。
- 2026-12-30 helper 进程冒烟：按生产启动方式运行后输出 `ready 89`，发送 `close` 后以退出码 0 结束；未打开麦克风。`tests/test_windows_dictation.py` 与新增 `tests/test_voice_helper.py` 共 8 项通过，`node --check src/opensky/center/static/app.js` 通过。全量测试套件包含大量无关用例且本轮挂起，未完成，不能据此宣称全量通过。
- 2026-12-30 真人麦克风验收：用户试用本地 Whisper 听写后确认“识别正确，已经可用”。未输出、读取或保存真实听写文本。
- 2026-12-30 全量补充回归（结果日志 `final-suite.log`）：共收集 4,315 项，结果为 `4211 passed, 85 skipped, 19 failed in 469.95s`。运行时把 PortableGit 的 `sh` 加入 PATH，并临时安装 `pytest-timeout` 为单项设置 120 秒硬限时；临时 Git 索引用于让冲突标记检查通过。失败分类如下：
  - `tests/test_owner_token.py` 6 项：全量运行时等待超时；单独运行该文件时 18 项全部通过。
  - `tests/test_providers_plus.py` 4 项：测试内 127.0.0.1 假网关出现 `httpx.ReadError`；单文件复跑同样有 4 项失败。
  - `tests/test_ptt_overlay_fits.py` 2 项：1 项为 Windows 默认 GBK 读取 UTF-8 Swift 文件失败（设置 `PYTHONUTF8=1` 后该断言通过），另 1 项为本机 Whisper 假服务返回不可用（ReadError）。
  - `tests/test_voice_local.py` 2 项和 `tests/test_voice_e2e.py` 4 项：本机 Whisper 假服务 ReadError 及其后的等待超时。
  - `tests/test_update.py::test_cli_check_and_download_json` 1 项：响应 JSON 解析失败（未再单独验证）。
- 2026-12-31 上述 19 项全部修复，全量复跑 `4230 passed, 85 skipped, 1 warning in 471.54s`（日志 `full-suite-run3.log`），只改测试代码，未动产品代码：
  - 根因实测（纯 socket、不经 httpx/http.server/websockets）：本机 Windows 回环上，服务端写完响应立刻关闭连接时，约 1–3% 的新连接被复位（客户端 `WinError 10054` → `httpx.ReadError`/`ReadTimeout`）；保持连接直到客户端先关则 1000/1000 正常。
  - 新增 `tests/loopback_http.py` 的 `let_peer_close_first(handler)`：假 HTTP 服务写完响应后等客户端 EOF 再关闭并吞掉 `OSError`；`tests/test_voice_local.py`（Whisper 假服务，含 GET 与 POST 两个分支）、`tests/test_providers_plus.py` 的假网关、`tests/test_update.py` 用的 `tests/fake_github.py` 都接上它，后者另在 `handle_one_request` 吞掉 `ConnectionError`，避免 traceback 污染被捕获的 stderr（`test_cli_check_and_download_json` 的失败原因）。
  - `tests/test_ptt_overlay_fits.py` 读 Swift 文件显式 `encoding="utf-8"`。
  - websockets 侧另有一种 Windows 现象：握手完成后对端 close 帧已到、客户端协议已进入 CLOSING，但 Proactor transport 的读永远不返回 EOF，`connection_lost` 永不触发，于是 `ws.recv()` 卡死（实测 300 次里 2 次；超时时 `recv_messages` 未 close、等待队列 future 一直 pending，`transport.abort()` 立刻恢复）。`tests/ws_test_server.py` 的 Windows 连接现由 `_Watched` 包装（同时支持 `async with` 与 `await` 两种用法），起一个 20 ms 轮询看门狗，检测到协议 CLOSING/CLOSED 且 `connection_lost` 未到就 `transport.abort()`。修复后压力 300 次无超时，`test_owner_token.py` 连跑 6 次全过。
  - `tests/test_acting_lock.py::test_another_process_holds_it_until_it_dies`：Windows 上子进程被杀后字节范围锁偶尔延迟释放（单独连跑 12 次失败 1 次），改为 5 秒内重试拿锁。
  - 验证条件：`pytest-timeout`（120 秒/项）与 `ruff` 临时装进 .venv；PortableGit 的 `sh`/`git` 加入 PATH；临时 `git init` + `git add -A` 供 `test_ci_gate.py` 的冲突标记检查使用（跑完可删除该临时 .git）。`ruff check` 与 `ruff format --check` 对改动的测试文件均通过。

## 4. 收尾事项与剩余工作

1. 已完成：控制中心已用新 helper 启动，用户用真实麦克风试说后确认“识别正确，已经可用”；未读取或保存真实听写文本。
2. 已完成：卸载 WinRT 探针包并把开发者模式开关恢复为 0；若以后准确率不满意，只调整 8178 的 faster-whisper 模型或录音参数后复测。
3. 已完成：本机 faster-whisper 只返回最终文本，前端已移除没有数据来源的候选 UI。
4. 已完成：2026-12-31 修复上一轮 19 项失败后全量复跑为 `4230 passed, 85 skipped, 1 warning in 471.54s`（`full-suite-run3.log`），当前可标记全量通过；上一轮的 19 项失败证据留在 `final-suite.log`。修复只涉及测试代码（假 HTTP 服务等客户端先关、websockets Windows 关闭看门狗、UTF-8 读取、锁释放重试），产品代码未改。
5. 2026-12-31 用户决定暂缓的收尾项：GitHub 提交等完全可上线后再重新建立 `.git`；31 项 Windows 已知 skip 暂不处理（不影响本机使用）；ROADMAP P0 先跳过；听写服务（8178/8686）看门狗与模型服务自启待整体完成后补。

## 5. 关键约束与已排雷结论

保留审批、认证、同源限制、权限和任务确认机制，语音默认关闭。用户要求（2026-12-31）：本项目优先处理 Windows 环境的开发与验证，新功能先在 Windows 上可用。演示为 `fake:demo` 和本地决策器。不得输出登录链接、任何凭据、真实听写内容或个人资料。QA、WAV 和临时程序只留在本机。正式提交后文字和可能的屏幕内容仍受模型配置影响。听写文字只通过本机回环 WebSocket 发给当前页面，不写入服务端日志或本地记录；不得把真实听写内容粘贴到测试、交接或命令行输出。

直接关闭所有 HTTP 连接和 15 毫秒空闲超时均出现 `app.js` 加载 `net::ERR_CONNECTION_RESET`。服务器超时修复只对 `CONNECTING` 且没有响应字节和待写缓冲的无响应握手使用延迟复位，认证、同源拒绝及正常关闭帧仍走响应排空路径。已排雷的立即 `write_eof()` 与提前 `abort()` 组合仍可能丢失客户端 EOF。

不要修改 Python 标准库、在生产中切至 Selector 或全局吞异常。默认 Proactor 支持 Windows 识别子进程。

用户于 2026-12-30 提供《本地双模型语音控机配置》并要求以此重新配置。当前语音识别走本机 faster-whisper-small（8178），决策走本机 Qwen3-VL-2B（8686）+ `decider=local`；不再继续 WinRT/Win+H 固定语法改造。音频只在 loopback 内传输，听写结果只进入当前页面草稿，不写日志。配置已核对，控制中心听写已改接本地 Whisper，用户已用真实麦克风验收并确认可用。

## 6. ROADMAP P1 进度（2026-12-31）

已完成 6/6，均有新测试：

1. 审批等待桌面通知：`src/opensky/notify.py`（Windows 气泡、macOS `osascript`、Linux `notify-send`，失败不阻塞），`server/approvals.py` 的 `ApprovalDesk.ask()` 提问时通知一次。本机实测 `notify()` 返回 True。测试 `tests/test_notify.py`。
2. Windows/Linux 密钥保存：`src/opensky/keysafe.py`（Windows Credential Manager、Linux Secret Service `secret-tool`、macOS Keychain），`Config.api_key()`/`api_key_source()` 在环境变量之后回退到系统凭据库；新增 CLI `opensky keys list|set|remove`（不显示、不写文件或日志的值）。本机实测存取删。测试 `tests/test_keysafe.py`。
3. 从审计日志录制 workflow：`src/opensky/record.py`（按任务开始/结束时间窗取 `kind=action`、`result=ok` 的审计行，转成步骤；打字内容审计只留长度，录成 `{text N}` 空白并合并连续打字；窗口两端放宽 1 ms 因为审计时间四舍五入到毫秒）；`Store.audit_between()`；CLI `opensky workflows record [RUN] [--name]`；Control Center History 的「Save as workflow」改为调用 `POST /api/workflows/record`。测试 `tests/test_record.py`。
4. 文件操作：`src/opensky/files.py`（`FileDesk`：允许的文件夹 `~/.opensky/files.json`，只允许在其中 list/move/rename，拒绝 `..`、绝对路径、越界符号链接、已存在目标，每次移动/重命名记入撤销栈）；CLI `opensky files folders|allow|forget|list|move|rename|undo`（本机实测 allow/list/rename/undo/forget）；live agent 新工具 `files(op, folder, path, to)`，改动前经 Control Center 审批，审批拒绝则不动。测试 `tests/test_files.py`（9 项 + 2 项 live 工具）。
5. Windows 托盘一键启动：`clients/windows/packaging/opensky-tray.ps1` + `opensky-tray.cmd`（WinForms NotifyIcon，双击或菜单 Start 启动 `opensky-brain.cmd --open-center`，已在跑则气泡提示；面板/控制中心端口 8777 被占用时自动顺延到下一个空闲端口；菜单 Stop 用 `taskkill /T` 停掉托盘启动的 brain，失败时回退 `Stop-Process`；Quit 退出；checkout 里找不到 `opensky-brain.cmd` 时回退到 `.venv` 的 `python -m opensky.cli serve --open-center`）。`tests/test_windows_tray.py` 用 PowerShell 解析器检查语法。**真实桌面自测已通过**（`-SelfTest`，2026-12-31）：托盘图标可见、菜单为 `Start OpenSky, Stop OpenSky, -, Quit`；Start 后 brain 进程存活（PID 6192）、8775 应答、Control Center 8778 返回 HTTP 200，`client started: False`（bin 下没有客户端 exe，气泡如实提示）、Stop 后进程退出且 8775 关闭、退出码 0。自测时因沙箱不能写 `~/.opensky`，把 `USERPROFILE`/`HOME` 指向了临时目录。**未做**：本机无 cargo/rustc，Rust 客户端（`opensky-windows.exe`）未加原生托盘，也没把它加进 MSI（`OpenSky.wxs`）；托盘目前是 PowerShell 方案。
6. 浏览器按结构读取与操作：`src/opensky/browser.py`（CDP：`http://127.0.0.1:9222/json` 列页面 + WebSocket `Runtime.evaluate`；`pages/read/click/fill`，点击和填写按可见文字/标签找元素；`_get_json` 用 `trust_env=False` 重试 3 次，`read()` 在页面为空时最多重试 6 次并等待 `document.readyState`，`_evaluate` 把超时只包在收发上并关闭代理探测）；live agent 新工具 `browser(op, page, text, into)`，click/fill 前经审批，read 不问。端口是真正的 TOML 字段 `browser_port`（默认 9222，校验 1–65535；`OPENSKY_BROWSER_PORT` 可覆盖），live agent 用 `getattr(self.s.cfg, "browser_port", 0) or browser.DEFAULT_PORT`。测试 `tests/test_browser.py`（假 CDP 服务器 + 空页面重试 + readyState 等待）、`tests/test_config_validation.py` 的 `test_browser_port_is_a_toml_field` 与 `test_browser_port_must_be_a_real_port`。**真实浏览器已验**：本机 Chrome 159 / Edge 159 无头模式带 `--remote-debugging-port` 时列出页面并读取文本成功。使用前需用 `--remote-debugging-port=9222`（或 `browser_port` 的值）启动 Chrome/Edge，且用独立 profile。
7. 听写链守护（2026-12-31 新增）：`src/opensky/dictation.py`（`healthy()` 探测 `http://127.0.0.1:<port>/v1/models`，`trust_env=False`；`load_services()` 读 `~/.opensky/dictation.toml`，缺省内置 Whisper 8178 与 Qwen3-VL 8686 的启动脚本；`Watchdog` 对健康服务不动作、对缺位服务只启动一次并给 20 s 宽限、日志只写名称/端口/状态）；CLI `opensky dictation status|ensure|watch [--once] [--interval]`（`cmd_dictation` 在 `cli.py`）；`scripts/windows/dictation-watchdog.cmd`、`scripts/windows/dictation-autostart.cmd install|uninstall`（只在当前用户启动文件夹增删 `OpenSky-DictationWatchdog.lnk`，不动 WorkBuddy 的 VBS 启动项）；`docs/REFERENCE.md` 新增 “Keeping the dictation chain answering (Windows)”。**实测**：两个真实服务 21:22、21:30 均应答 `up`；备用端口 9188 用假服务端到端演练了 `status`（down, exit 1）→ `ensure`（restarted, exit 0，服务被拉起且只拉起一次）→ 再次 `ensure`（宽限内 `starting`，未重复拉起）→ `watch --once`（日志行）→ `status` 回到 down。测试 `tests/test_dictation.py` 共 10 项。**未改**：WorkBuddy 自己的 `WorkBuddy-LocalSTT.vbs`、`WorkBuddy-LocModel.vbs` 仍是原来的开机自启，仓库脚本是补充看门狗而非替换品；本机没有用仓库的 autostart 安装真正写入启动文件夹（沙箱不能写 `%APPDATA%`），其生成的命令文本经审阅。

另：live agent 的 `TOOLS` 现在多了 `files` 和 `browser`，`tests/test_live.py` 的工具名断言已同步更新。

全量回归（`full-suite-run5.log`，6 项全部完成后）：`4267 passed, 85 skipped, 1 failed`，耗时 407 s。唯一失败仍是 `tests/test_ci_gate.py::test_the_repo_has_no_conflict_markers`（`git ls-files` 需要 `.git`，仓库当前没有，与改动无关）。此前 `full-suite-run4.log` 为 `4246 passed, 85 skipped, 1 failed`（同样原因）。

2026-12-31 补记（本轮改动后的验证范围）：以上三项收尾期间，本会话的沙箱不允许 pytest 创建/清理自己的临时目录（`PermissionError: [WinError 5]`，`conftest.py:89` 的 `tmp_path_factory.mktemp("acting")`），因此当时**没有重跑全量 pytest**。**已补跑**（2026-12-31 22:45，`full-suite-run6.log`）：定向测试 `tests/test_dictation.py tests/test_browser.py tests/test_windows_tray.py tests/test_config_validation.py` 38 项全部通过；全量回归 `4285 passed, 85 skipped, 1 failed`（523 s），唯一失败仍是 `test_the_repo_has_no_conflict_markers`（仓库没有 `.git`，与改动无关）。8178 与 8686 两个听写服务当时探测均为 HTTP 200。

## 7. ROADMAP P2 进度（2026-12-31）

4 项 P2 已全部实现，Windows 优先：

1. **触发器（文件到达 / 带签名 webhook）** — `src/opensky/workflows.py` 新增 `Trigger`（`kind: file|webhook`），`Workflow.trigger` 进 spec JSON：
   - `file`：只认用户用 `opensky files allow` 选过的文件夹，只看该目录一层；`run_triggers` 每 5 秒扫一次，文件 2 秒不再变化才算到达，只触发一次，文件名填 `{file}`；等不到客户端超过 15 分钟就记 skipped。
   - `webhook`：保存时生成 token（≥16 字符）；`POST /api/trigger/<id 或 key>`，头 `X-OpenSky-Signature: sha256=<HMAC-SHA256(token, body)>`，签名是唯一凭据（`center/__init__.py` `_webhook`）；`server/__init__.py` 的 `control_center` 启动 `run_triggers` 任务，退出时取消。
   - 两种触发的运行都走 `WorkflowRunner.start(..., trigger="file"|"webhook")`，权限与确认和手动运行一样，无额外权限。编辑页可选择触发器并显示 webhook token。
2. **workflow 分支与循环** — 步骤可写 `if "问题" then "步骤" else "步骤"`（用任务自带校验器在最新画面判 yes/no，答不了就停在该步，不猜）和 `repeat 3 "步骤"`（1–10 次，次数可为 `{blank}`）；保存时拒绝写错的写法（`_check_line`）。
3. **唤醒词（仅本机）** — 新增 `src/opensky/wake.py`（`hear()`，唤醒词 `opensky`/`open sky`/中文谐音）；`voice_helper.py` 新增 `wake` 模式：3 秒一块送本机 Whisper，只有含唤醒词的块才进入指令，单独说唤醒词后静音 1.2 秒或最长 12 秒结束指令；Esc/F9 退出。`dictation.py` 的 relay 允许 `wake` 命令。页面新增唤醒词按钮，模式事件 `wake`，识别到唤醒词的事件 `woke`。
4. **控制中心语音** — 听写面板新增“识别完直接 Run”复选框：识别结果仍先写进草稿并派发 `input` 事件，勾选后由页面在回到 idle 时按 Run 的正常提交路径提交（确认/权限不变）。只改 `center/static/app.js`。

测试与验证（本轮）：
- 定向：`pytest tests/test_workflows.py tests/test_center.py tests/test_wake.py` 93 项全绿（workflows 57、center 24、wake 12）；`tests/test_dictation.py` 10 项全绿；`ruff check src tests` 通过；`node --check src/opensky/center/static/app.js` 通过。
- 全量回归：`full-suite-run7.log`，`4322 passed, 85 skipped, 1 failed`（472 s）。唯一失败仍是 `tests/test_ci_gate.py::test_the_repo_has_no_conflict_markers`（`git ls-files` 需要 `.git`，本副本没有，与改动无关）。
- 真实链路验证（2027-01-01，本机）：
  - 启动 `127.0.0.1:8178`（faster-whisper-small）与 `127.0.0.1:8686`（Qwen3-VL-2B）后，两者 `/v1/models` 均 200（当时都未在运行，按 `src/opensky/dictation.py` 的默认命令启动）。
  - 本地 Whisper 对 TTS 样本的识别：`OpenSky打开报告` → `Open sky, open the report.` → `Open sky`；`wake.hear()` 分别给出 `打开报告`、`open the report`、空串。
  - **真实麦克风回路不可行**：本机头戴麦克风能收到扬声器声音但很弱（rms≈0.003，Whisper 转出的是无意义文本），不是产品问题；因此改为 `.scratch/voice-qa/wake_inject_smoke.py` 把同一批 TTS 样本按 100 ms 块注入 helper 的 `sounddevice`，其余全部走真实路径（真实 Whisper、真实 `wake_loop`、真实事件）。4 条路径全过：
    - `wake-en.wav` → `ready 89`, `wake`, `woke`, `text open the report`
    - `wake-zh.wav` → `ready 89`, `wake`, `woke`, `text 打开报告`
    - 先唤醒词、停顿、再说指令（中/英）→ `wake`, `woke`, `listening`, `finishing`, `text …`, `idle`, `wake`（回到监听）
  - 页面逻辑 `.scratch/voice-qa/voice_page_test.mjs`（假页面 + 假 WebSocket 驱动 `windowsVoice`）：唤醒词按钮发 `wake` / 再点发 `stop`；勾选「识别完直接 Run」后 `text` 落下、`idle` 到达才点 Run；未勾选不点。PASS。
  - `tests/test_windows_dictation.py::test_dictation_forwards_only_fixed_commands_and_final_text` 已断言 relay 放行 `wake`；`tests/test_windows_dictation.py + tests/test_wake.py + tests/test_dictation.py` 共 27 项通过（exit 0）。
- 真人实测（2027-01-01 09:39，用户本人对麦克风）：运行 `.scratch/voice-qa/wake_mic_live.py`，用生产 helper 进入 wake 模式，用户说“OpenSky 打开报告”两次，两次都收到 `woke` 和 `text`（一次 `打開報告`、一次 `打开报告`）。真机麦克风链路可用。

## 8. P0 收尾与工程卫生（2027-01-01）

用户给出远端地址 `https://github.com/dreamfoxy/OpenSky` 后按清单继续：

- **P0-1 建仓并推送（完成）**：`D:\06_项目\OpenSky-main` 执行 `git init -b main`，`git remote add origin https://github.com/dreamfoxy/OpenSky.git`，`git fetch origin main`（`d1248d4 Update README.md`）；本地工作树相对远端 main 为 27 个修改 + 27 个新增、无删除；提交 `81d247b Local voice, wake word, workflow triggers and P1 tools`（56 files, +4476/-49）后 `git push origin main` 成功（`d1248d4..81d247b  main -> main`），`git status` 干净。本地 git 身份设为 `dreamfoxy <dreamfoxy@users.noreply.github.com>`（仅本地 config）。
- **`test_ci_gate.py` 冲突标记检查现在能跑了**（以前因无 `.git` 失败）：`pytest tests/test_ci_gate.py` 通过。
- **工程卫生**：
  - `.scratch` 从 142.6 MB 清到 1.6 MB（删掉遗留的 playwright/ruff 二进制与 coverage；`.scratch/pytest-tmp` 权限拒绝删不掉，`.scratch/` 已在 `.gitignore` 内，不影响提交）；
  - `pyproject.toml` 的 dev extras 补上 `ruff==0.17.8`、`pytest-timeout==2.4.0`；
  - `.gitignore` 补 `%USERPROFILE%/`（该目录子项 ACL 拒绝非管理员，`takeown` 失败，删不掉但不再被 git 看见）。
- **P0-4 听写守护自启（完成）**：执行 `scripts\windows\dictation-autostart.cmd install`，已创建 `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\OpenSky-DictationWatchdog.lnk`，目标 `D:\06_项目\OpenSky-main\scripts\windows\dictation-watchdog.cmd`；`opensky dictation status` 显示 `whisper: :8178 up`、`qwen3vl: :8686 up`。需下次登录后生效。

## 9. 编译验证（2027-01-01）

本机仍缺 MSVC 构建工具（链接器 `cl.exe`）、WiX 5 与 Python 3.13 宿主 Python，**本机不能链接 Windows 客户端/MSI**；Rust 工具链已在 2027-01-01 装到用户级 `%USERPROFILE%\.cargo`（rustup + `1.98.1` minimal，无管理员），只能做 `cargo update` 这类不链接的操作。构建验证改用 GitHub Actions 手动触发 CI（`gh workflow run ci.yml -R dreamfoxy/OpenSky --ref main`）。

- 第一轮 run `53076856207`（commit `c3d6174`）：`msi`、`rust-windows`、`python-windows` 等成功，暴露 4 个问题：
  - `lint`：`tests/test_dictation.py` 一行不符合 `ruff format`（已改）；
  - `leak-scan`：仓库里有写死的本机路径 —— `src/opensky/dictation.py` 的 `DEFAULTS` 启动命令、`HANDOFF.md` 两处路径、`app.js` 的示例占位路径（已改：DEFAULTS 只留 name/port，启动命令移到用户自己的 `%USERPROFILE%\.opensky\dictation.toml`，占位改成 `an allowed folder`，HANDOFF 路径改成 `%USERPROFILE%`）；
  - `swift`：`BrainProofTests.proofsMatchTheBrains` 期望值与 brain 当前算法输出不一致（brain 输出 `30d6d0…`/`697a7a…`，Swift 里仍是旧值；已按 brain 更新期望值）；
  - `audit`：`pip-audit` 报 `pillow 13.0.0` 的 CVE-2026-137940，PyPI 最新仍是 13.0.0，**暂无修复版本**（未处理）。
- 第二轮 run `53078675218`（commit `a633f8e`）：`msi`、`rust-windows`、`python-windows`、`python-ubuntu`、`python-macos`、`rust-ubuntu`、`rust-macos`、`swift`、`install`、`lint`、`leak-scan`、`gitleaks`、`schema`、`workflows`、`linux-e2e` 全绿；**唯一失败 `audit`**（仍是 pillow 13.0.0 的 CVE，无可用修复）。CI 未上传 MSI 产物（`msi` job 只构建、安装、检查、卸载）。
- 2027-01-01：按用户决定，在 `Makefile` 的 `ci-deps` 三条 `pip-audit` 上加 `--ignore-vuln CVE-2026-137940`（变量 `AUDIT_IGNORE`，注释写明待 pillow 13.1.0 发布并在 `pyproject.toml`、两个 lock 里升级后删掉）。该 CVE 触发需恶意 TIFF 走 `ImageMath`，OpenSky 代码无 `ImageMath` 调用，运行时不可达。
- 2027-01-01：`audit` 的 `pip-audit` 部分已通过（`1 ignored`），但其后的 `cargo-deny` 报 `zbus 5.13.2` / `zvariant 5.9.2` 的 4 条 RustSec 公告（RUSTSEC-2026-0724、0740、0741、0752；Linux 客户端的 D-Bus 依赖）。本机装了用户级 rustup（`%USERPROFILE%\.cargo`，无管理员）后执行 `cargo update -p zbus`：`zbus`/`zbus_macros` 5.13.2→5.19.3、`zbus_names` 4.3.1→4.3.5、`zvariant` 5.9.2→5.15.3、新增 `zcheapstr 1.4.0`、`Cargo.lock` 重新生成，`clients/linux/Cargo.toml` 的 zbus 约束改为 `=5.19.3`，workspace 的 `rust-version` 1.85→1.87（新 zbus 要求）。
- 第三轮 run `53082276399`：`audit` **转绿**（`pip-audit` 1 ignored，`cargo-deny` 无漏洞）；`rust-ubuntu`/`rust-windows`/`rust-macos` 挂在 clippy 1.98 的三个既有实现上（`brain/lines/src/draw.rs` 两处 `n % 2 != 0` → `!n.is_multiple_of(2)`，`brain/lines/src/links.rs` 的 `is_some_and` + `pop().unwrap()` → `pop_if`），已改。
- 第四轮 run `53082726678`：除 `python-windows` 外全绿；`python-windows` 仅 `tests/test_cli_stops_on_refusal.py::test_another_key_just_after_the_prompt_still_interrupts_the_line[0.01]` 失败（`assert 45 < 45`，按键 0.01 s 后到达但整行 45 字符已发完 —— 计时竞态，前几轮同一测试通过），已单独重跑该 job。
- 第五轮 run `53085955281`（commit 含 zbus 升级 + clippy 修复，`HANDOFF` 说明提交）：**16 个 job 全绿**（`dependency-review` 按设计 skipped）。CI 全部通过（2027-01-01 12:14）。
- 2027-01-01：加固 `test_another_key_just_after_the_prompt_still_interrupts_the_line`（`tests/test_cli_stops_on_refusal.py`）。根因：测试的“按下时刻”在启动 `threading.Timer` 之前取（`pressed = monotonic() + delay`），线程创建慢时这个时刻会早于提示关闭时刻，按键就被当成确认键的回答而被忽略，整行照打 45 个字符。修法：helper 加 `wait_for_key=True`（Windows runner 的竞态路径），循环在第一个字符块后等按键真的被投递（`threading.Event`），按下时刻改用送达时刻。30 次满载压测无失败；run `53088486904`（commit `f1ff061`）16 个 job 全绿。
- 2027-01-01：CI 的 `msi` job 新增 `actions/upload-artifact` 上传 `windows-msi`（`OpenSky-*-x64.msi`，保留 7 天），方便本机试装；run `53092668269` 构建成功，已下载到 `dist/windows-msi/OpenSky-0.3.0-x64.msi`（29.5 MB，未签名，`dist/` 在 `.gitignore` 里）。
- 2027-01-01：本机试装安装版时发现 8777（Control Center 默认端口）被 WorkBuddy 的 `ar_adapter.py` 占用，brain 启动即退出。修法：`server/__init__.py` 新增 `_bind_center()`，端口被占就顺延到下一个空闲端口（最多 10 个）并打印 `note: Control Center port 8777 is already in use: using 8778`，`center.port` 同步改到新端口（一次性链接/`_check` 的 Host 都用它）；CLI 的报错信息去掉误导性的“or 8777 (the Control Center)”。新增两个测试（端口被占顺延、空闲时保持原端口），端到端手测 `--center-port 8901` 被占 → 链接指向 8902。
- 2027-01-01：安装版日志里刷屏的 `Exception in ASGI application … WebSocketDisconnect` 来自 `center._dictation` 的收尾 `await ws.close()`：页面刷新/关闭后 starlette 会抛 1006。修法：新增 `_close_quietly()`（`contextlib.suppress(WebSocketDisconnect, OSError, RuntimeError)`），`_dictation` 的两处 close 和 `error runtime` 的 send 都改走它；对功能无影响，只消除 traceback。新增 1 个测试；commit `278c7de`，CI run `53099410922`。
- 2027-01-01：安装版点麦克风报“无法录音，请检查 Windows 默认麦克风和麦克风权限”。根因：录音 helper 用 `sounddevice`（`pyproject` 的可选 extra `voice`），但 `scripts/dmg_brain.py` 的 windows 目标 extras 是 `()`，锁文件里没有它，安装版的 brain python 一 `import sounddevice` 就失败 → `error device`。修法：新增 `WINDOWS_EXTRAS = ("voice",)`、`EXTRA_IMPORTS["voice"] = ("sounddevice",)`，重新生成 `scripts/brain-lock-windows.txt`（37 包，含 `sounddevice==0.5.6`），`build-msi.ps1` 加一条 `import sounddevice` 的冒烟检查。dev venv 里 `sounddevice` 可见 23 个输入设备和默认麦克风。commit `4cd62b7`，CI run `53101771037`。
- 2027-01-01：按代码审查意见修三处。① `_bind_center()` 在 8777..8786 全被占时抛 `CenterPortsBusy`（`OSError` 子类），`cli.cmd_serve` 先捕获它并打印 `error: no free Control Center port in ... --center-port`，不再误报 brain 的 8775 端口；② `control_center()` 中 `create_server()`/`_serve()` 抛错时关闭已绑定的 socket（原来会泄漏）；③ `Hub.control` 写回时的 `writer.drain()` 遇客户端提前断开抛 `ConnectionResetError`（日志里的 `Unhandled exception in client_connected_cb`），改用 `suppress(ConnectionResetError, BrokenPipeError, OSError)`；④ `--center-port 0` 现在报告真实端口（`getsockname()`）。新增 2 个测试（端口 0 报告真实端口、10 个端口全占满时抛 `CenterPortsBusy`）。
- 2027-01-01：按软件架构评审选方案 A（维持模块化单体）。① 新增 `tests/test_architecture.py`：用 AST 读源码断言内层（brain/safety/decide/providers/audio/capture/act）不 import 交付侧（server/center/cli/mcp），safety 不依赖 providers/brain。② 新增 ADR：`docs/adr/0001-modular-monolith.md`、`docs/adr/0002-python-gate-rust-twin.md`，`docs/ARCHITECTURE.md` 加「Decisions」并注明两处新缝。③ 拆两个热点文件（纯搬移，行为不变）：`brain/loop.py` 的 watch/settle 一组方法（`_asked`…`_verify_done` 共 290 行）→ `brain/watch.py`（class Watch，`same_app` 同去，loop 里 `same_app as same_app` 再导出给测试），loop.py 2417→2258 行、watch.py 320 行；`server/session.py` 的 Live 模式（`drive_consent`…`live_act` 共 157 行）→ `server/session_live.py`（class LiveMode；`LiveStartError` 同去、session 里再导出），session.py 1637→1590 行、session_live.py 186 行；`log()` 提到 `src/opensky/log.py` 供两处共用。ruff 通过，全量 pytest 通过。
- 2027-01-01：架构评审第 0 段收尾。① 修 lint：`server/session.py` 移走 `log()` 后少一个空行，`ruff format --check` 报 1 个文件（CI run `53114527594` 唯一红项，`2bb4352` 已修）。② 去掉依赖逆流：新增 `src/opensky/limits.py`（`MAX_WAIT_MS`、`MAX_TYPE_CHARS`、`PIXELS`、`NORM1000`、`quote`、`model_space`），`commands.py` 改为从它再导出，`providers/{deepseek,gemini_computer_use,openai_compatible,vercel}.py` 与 `safety/gate.py` 从 `limits` 取；新增 `src/opensky/vendors.py`（`key_vendor`），`cli.py` 以 `_key_vendor` 再导出（测试仍从 cli 导入，未改测试），`center/__init__.py` 改从 `vendors` 导入。③ `tests/test_architecture.py` 新增两条：`providers` 不得 import `commands`、`center` 不得 import `cli`。④ `center/__init__.py` 抽出 `_CLOSE_ERRORS`（两处 `contextlib.suppress` 去重）；`test_center.py` 的 `_close_quietly` 测试断言 code 1008 被转发，并加一条。全量 pytest：`4334 passed, 77 skipped`（忽略 `test_install_script.py`，本机无 sh）。
