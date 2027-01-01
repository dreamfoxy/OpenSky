# Windows 中文听写异常与改进记录

> 2026-12-30：本文的 Windows `System.Speech` 听写路径已被本地 faster-whisper 双模型方案取代，旧 `WindowsDictation.cs` 已移除。以下结果仅代表历史实现，不代表当前代码；当前状态见 [HANDOFF](../HANDOFF.md)。

## 2026-12-29 续测，Windows 控制中心 HTTP 清理

在同一台 Windows 电脑上，原配置 24 次普通页面关闭发生 4 次未处理的 WinError 10022，分布在第 2、9、12 次，模拟听写 24 次为 0。另一次带浏览器诊断的原配置对照为 2 次和 0 次。报错时 asyncio 已调用协议的 connection_lost，但 shutdown 异常会跳过后面的 socket.close 和服务器计数清理。立即发送 Connection 关闭头和把空闲超时缩短到 15 毫秒的试验均遇到 app.js 加载 ERR_CONNECTION_RESET，未采用。

控制中心通过 `src/opensky/center/http.py` 的 `create_server` 创建服务。仅 Windows 使用 `_WindowsHTTP`。普通 HTTP 响应完成且浏览器先发来 EOF 时，若传输支持半关闭，则先调用 `write_eof()`。仅在这一步处理 10022，其他错误继续上报，最终的 shutdown、close 与连接计数清理由 asyncio 完成。未切换生产事件循环，未修改标准库或全局异常处理。保留 HTTP 连接复用、WebSocket 升级、认证和人工确认。

| 范围 | 本轮结果 |
| --- | --- |
| 临时协议试验 | 普通页面和模拟听写各 48 次。写端关闭分别遇到 8 次、7 次 10022，事件循环未处理异常为 0 |
| 正式配置，保持原先的突然关闭顺序 | 独立执行 3 轮，每轮普通和模拟听写各 24 次，共 144 次。未处理回调错误 0 次。每轮均检查听写释放、服务连接和任务清空、监听器 wait_closed 完成 |
| Edge 和原生识别器 | 首次有 1 次模拟设备失败后子进程退出断言失败，未记录该次退出码。随后增加退出码诊断连续 3 轮通过。另一次直接关闭浏览器上下文也通过，3 个子进程均退出 0。单独模拟输入不可用 40 次，发送和不发送 close 各 20 次，均退出 0。首次失败原因未定 |
| 快捷键 | 合成 WAV 验证 F8 尾字、F9 两句、再次 F9 和 Esc 停止通过。原生注册和释放成功。仍需真人试说 |
| 自动化 | 默认 Proactor 下分组 63 项通过，另两项原有服务器测试在独立 Selector 测试进程中通过。每组各 1 条既有 Starlette 测试客户端弃用提示。Ruff 检查、格式检查和 Node 语法检查通过 |

完整 65 项合跑在 54 项完成后卡住，120 秒限时复跑超时。两项原有服务器测试未启动控制中心。单独诊断时 `test_brain_rejects_browser_origins_and_bad_handshakes` 等待接收消息，`test_port_probes_do_not_log_handshake_tracebacks` 曾出现 StreamReaderProtocol 关闭回调 10022。分组结果不能证明默认循环下 65 项合跑通过。控制中心的缓解措施不覆盖所有 Windows TCP 连接。

### 本轮复核命令

```powershell
.\.venv\Scripts\python.exe -I -B -m pytest tests/test_center_http.py tests/test_center.py tests/test_windows_dictation.py tests/test_server.py -k "not (port_probes or brain_rejects_browser)" --tb=short -o addopts= -q
.\.venv\Scripts\python.exe -I -B -c "import asyncio,pytest,sys;asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy());sys.exit(pytest.main(sys.argv[1:]))" tests/test_center_http.py tests/test_center.py tests/test_windows_dictation.py tests/test_server.py -k "port_probes or brain_rejects_browser" --tb=short -o addopts= -q
.\.venv\Scripts\python.exe -I -B -u .scratch/voice-qa/http_close_probe.py
.\.venv\Scripts\python.exe -I -B -u .scratch/voice-qa/http_close_probe.py --baseline
.\.scratch\voice-qa\lib\bin\ruff.exe check --no-cache src/opensky/center src/opensky/server/__init__.py tests/test_windows_dictation.py tests/test_center_http.py
.\.scratch\voice-qa\lib\bin\ruff.exe format --check --no-cache src/opensky/center src/opensky/server/__init__.py tests/test_windows_dictation.py tests/test_center_http.py
node --check src/opensky/center/static/app.js
```

不加参数运行新的正式配置。加 `--baseline` 仅用于原始 HTTP 配置的对照，可能返回非零。两者均保留浏览器突然关闭的顺序。下方保留上轮的历史数据与故障堆栈。

## 上轮验证记录

2026-12-29 在 Windows 上验证。环境为 Python 3.12.15、Uvicorn 0.57.0、无头 Edge 159.0.4402.78 和 .NET Framework 的 System.Speech 中文识别器。浏览器测试使用本机回环地址、临时数据目录、演示模型和合成中文 WAV。测试没有启用真实麦克风，没有提交桌面任务。

| 问题 | 改进方法 | 验证结果 | 当前状态 |
| --- | --- | --- | --- |
| 关闭浏览器时偶发 `WinError 10022` | 先关页面并确认识别进程退出，再停本地服务，最后销毁浏览器上下文。将异步异常计入测试失败 | 调整后完整听写测试连续 5 次通过。用原关闭顺序做独立复现，48 次关闭仍出现 1 次异常 | 测试退出流程已改进。Windows 上突然断开 HTTP 连接的风险仍存在 |
| 加载期间关闭页面、任务开始或提前发送录音指令，服务端仍等待编译 | 编译、接收指令与任务状态检查并行。等待识别器就绪后才允许写入指令 | 3 个回归用例由全部失败变为全部通过。Edge 取消加载后没有启动识别进程 | 业务代码已修复 |
| 测试依赖提示弃用 | 记录警告，保留项目锁定的依赖版本 | 58 项测试通过，1 条警告 | 依赖升级时复核 |

## 1. 关闭浏览器时的 Windows 套接字异常

### 异常信息与影响

原始堆栈只保留标准库文件名和代码位置。以下为独立复现脚本记录的回调、行号、源码行和系统错误文本。

```text
Exception in callback _ProactorBasePipeTransport._call_connection_lost(None)
  File "events.py", line 88, in _run
    self._context.run(self._callback, *self._args)
  File "proactor_events.py", line 165, in _call_connection_lost
    self._sock.shutdown(socket.SHUT_RDWR)
OSError: [WinError 10022] 提供了一个无效的参数。
```

最初完整测试的 5 次运行中，第 5 次出现该异常。中文回填、无自动提交、进程退出等断言仍通过，进程退出码为 0。异常由事件循环回调报告，原脚本只根据主协程的结果判断成功，可能漏报。

对照测试记录到的传输类型为 `_ProactorSocketTransport`，协议为 `H11Protocol`，请求路径为 `/mark.svg` 或 `/api/state`。没有启用听写的页面也能触发。已定位到 Windows asyncio 关闭普通 HTTP 套接字的调用位置。尚未确定 Windows 拒绝该次 shutdown 的底层原因，未观察到同一异常来自 `/dictation` WebSocket。

### 改进方法

- 原脚本使用 `browser.new_page()`，关闭页面会同时销毁它的独立浏览器上下文。现在由 `.scratch/voice-qa/ui_smoke.py` 的 `browser_checks` 显式创建上下文和页面。
- 先关闭页面，等待 `center.dictating` 复位，并检查所有识别子进程的返回码。这个检查在服务停止之前完成，能发现页面断开后仍占用资源的情况。
- 随后在 `check` 中通知 Uvicorn 正常退出、等待服务完成并关闭 Hub，最后关闭浏览器上下文和 Edge。
- `main` 将异步回调异常的类型、Windows 错误码、函数名和行号纳入失败判定。没有修改 Python 标准库、生产服务的连接策略或全局异常处理。
- 保留独立诊断脚本 `.scratch/voice-qa/http_close_probe.py`。该脚本沿用原关闭顺序，对比普通页面和模拟听写页面，仅记录允许的路径和脱敏堆栈。退出码 1 表示观察到异步错误，2 表示脚本自身失败。间歇性问题单次运行也可能返回 0。

### 实测效果

| 试验 | 普通页面 | 模拟听写页面 | 观察结果 |
| --- | --- | --- | --- |
| 原关闭顺序，首次完整对照 | 24 次关闭，1 次异常 | 24 次关闭，2 次异常 | 3 次均为 HTTP 连接 |
| 先关闭服务端空闲 HTTP 连接，再销毁上下文的对照试验 | 32 次关闭，0 次异常 | 32 次关闭，0 次异常 | 支持调整测试退出顺序 |
| 保留原关闭顺序的独立诊断脚本 | 24 次关闭，0 次异常 | 24 次关闭，1 次异常 | 模拟听写组第 16 次，`/mark.svg`，`H11Protocol`，退出码 1 |

最终的完整 Edge 测试按新顺序运行，包含真实的 System.Speech 识别和子进程清理，连续 5 次全部通过，每次 7 项检查，未记录回调异常。此结果适用于有序退出。用户直接结束浏览器或网络连接时仍可能复现原异常。

## 2. 识别程序启动期间无法及时取消

### 异常信息与原因

`src/opensky/center/dictation.py` 原先在 `relay` 中先等待 `helper()` 编译并启动识别器，再开始读取网页消息和轮询任务状态。若页面在编译中断开，服务端可能继续占用听写名额，甚至在断开后短暂启动识别进程。

在原实现上，`tests/test_windows_dictation.py` 新增的 3 个参数化用例全部失败。下表是单独的内存对照实验。实验还原修改前的 `relay`，替换为延时 2 秒的模拟启动器，给每个用例 1 秒的等待上限。该上限来自测试，生产代码的编译超时为 15 秒。

| 触发条件 | 改进前 | 改进后 |
| --- | --- | --- |
| 加载期间页面断开 `disconnect` | `TimeoutError`，1016 ms | 当次计时读数 0 ms，`WebSocketDisconnect` 交给控制中心正常处理 |
| 加载期间任务开始 `busy` | `TimeoutError`，1000 ms | 203 ms 后正常返回，与 0.2 秒的轮询间隔一致 |
| 就绪前发送 `start` | `TimeoutError`，1000 ms | 当次计时读数 0 ms，拒绝提前启动，没有写入录音指令 |

0 ms 表示低于本次计时分辨率。另一次使用 0.5 秒模拟编译的页面断开实验中，原流程等待 516 ms，模拟识别器启动 1 次。改进后在编译完成前取消，模拟识别器启动 0 次。这些数值用于比较启动取消行为，不代表真实设备的识别速度。

### 改进方法

- `relay` 使用 `AsyncExitStack` 持有识别进程，在结果读取任务中进入 `helper()`。另外两个任务从加载开始就接收浏览器消息和检查任务状态。
- 收到原生程序的 `ready` 事件后才开放标准输入。只允许 `start` 和 `stop` 两条指令。连接失效或任务开始时取消其余任务，再由外层统一释放资源。
- `compile_helper` 在清理时处理编译器恰好已经退出的 `ProcessLookupError`，并等待进程结束。

### 实测效果

3 个新回归用例全部通过。Edge 测试还人为暂停编译，在加载时点击关闭语音，确认编译协程被取消、听写名额释放、Run 恢复可用，识别程序启动次数为 0。随后同一页面可重新启用听写。

## 3. 其他验收结果与限制

| 检查 | 结果 |
| --- | --- |
| 中文回填 | 已有前缀“请”，追加两句后得到“请打开记事本今天天气很好”。观察到 0 次任务提交 |
| F8 尾字 | 临时测试副本模拟松键，先收到 `finishing`，再收到 `text 打开记事本`，最后收到 `idle` |
| F9 和 Esc | 模拟 F9 连续听写得到两句。再次按 F9 或按 Esc 均可停止并保留最后一句 |
| 输入不可用 | 测试进程指定不存在的 WAV 触发与录音设备失败共用的 `error device` 路径。页面提示“无法录音”，保留草稿并恢复 Run。未实际禁用麦克风 |
| 全局快捷键冲突 | 首个原生进程返回 `ready 89`，同时启动第二个返回 `ready --`。退出后第三个恢复 `ready 89`。测试未给这些进程发送开始录音指令 |
| 手动关闭和页面断开 | 识别进程退出码 0，听写名额释放。没有保留常驻服务 |

首次调试时的控制台乱码已通过浏览器读取 Unicode 输入值核对。此前一次测试等待页面和退出时卡住，已改用状态轮询和退出超时。原记录没有保存该次卡住的异常堆栈。

自动化测试中仍有一条既有警告，出现在 `tests/test_windows_dictation.py` 第 7 行。它与 Windows 关闭回调来自不同组件，暂未调整项目的依赖锁定。

```text
StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
```

## 4. 复核命令

在项目根目录的 PowerShell 中运行。下列命令验证项目代码，本次结果是 58 项通过、1 条警告，Ruff 检查、格式检查和 JavaScript 语法检查均通过。

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_center.py tests/test_windows_dictation.py tests/test_server.py --tb=short -o addopts= -q
.\.scratch\voice-qa\lib\bin\ruff.exe check src/opensky/center tests/test_windows_dictation.py
.\.scratch\voice-qa\lib\bin\ruff.exe format --check src/opensky/center tests/test_windows_dictation.py
node --check src/opensky/center/static/app.js
```

下列脚本依赖本机 `.scratch/voice-qa/` 内的 QA 工具和合成 WAV。它们不随产品打包。最后一条有意保留旧行为，用于复现异常。

```powershell
.\.venv\Scripts\python.exe -I -B -u .scratch/voice-qa/ui_smoke.py
.\.venv\Scripts\python.exe -I -B -u .scratch/voice-qa/keys_smoke.py
.\.venv\Scripts\python.exe -I -B -u .scratch/voice-qa/http_close_probe.py
```

真人验收时双击 `try-opensky.cmd`，在首页启用快捷键，按住 F8 说话后松开。再用 F9 连续说两句，按 Esc 停止，检查尾字、草稿和录音状态。需要提交时由用户核对并点击 Run。演示模型不会执行真实桌面操作。
