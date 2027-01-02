# OpenSky 上手指南（新手版）

OpenSky 是一个会**看你的屏幕、点鼠标、敲键盘**的 AI 桌面代理。你用大白话（打字或说话）说任务，
它截图、操作、检查结果；在发送、删除、付款、往不确定的输入框打字之前，它会停下来问你。

这份指南只做一件事：**让你在 10 分钟内跑起来**。按你的情况选一条路线，不用全看。

| 路线 | 适合 | 需要什么 | 它会不会真的点你的电脑 |
|---|---|---|---|
| [A. 双击试跑](#a-双击试跑windows30-秒最省事) | 只想看看 OpenSky 长什么样 | 只装 Python 3.11+ | **不会**（假模型、只演示） |
| [B. 安装包](#b-安装包windowsmsi) | 想用开始菜单启动 | 一个 `.msi` | **不会**（预览版只规划） |
| [C. 真跑](#c-真跑windows接真模型真点击) | 想让它真的帮你干活 | Python + 一个模型 key（或本地模型） | **会**，每一步都要你确认 |

> 三条路线的区别：**A/B 是「看」，C 是「用」**。OpenSky 的安全设计是「不确定就问」，
> 所以即使选了 C，第一次用也会经常弹确认，这是正常的。

---

## A. 双击试跑（Windows，30 秒，最省事）

> 前提：装了 Python 3.11 或更新版本（[python.org](https://www.python.org/downloads/) 下载，安装时勾选
> **Add python.exe to PATH**）。没装也能先看 [docs/images](images/) 里的截图。

1. 把仓库代码下到本地（`git clone` 或 GitHub 的 Code → Download ZIP 解压）。
2. 双击仓库根目录的 **`try-opensky.cmd`**。
3. 第一次它会自己建 `.venv` 并安装依赖（几分钟），然后**浏览器自动打开 Control Center**（`http://127.0.0.1:8777`）。
4. 在页面里输入一句任务，点运行，看它一步步规划。

**这一步不会点、不会打字**：它用的是脚本化的演示模型（`--provider fake:demo --decider local`），
不需要任何 key，也不需要联网调模型。

模糊说明：

- 终端窗口就是 brain（大脑）。**关掉这个窗口 OpenSky 就停了**。
- 页面链接是**一次性登录**的：同一个链接刷新没事，但如果在别的浏览器/无痕窗口打开没用。
  想再要一个链接：在终端里按回车。
- 想撤销这次试跑：删掉仓库里的 `.venv` 文件夹即可，其它什么都没改。

---

## B. 安装包（Windows，MSI）

1. 到 [Releases](https://github.com/dreamfoxy/OpenSky/releases) 或 `dist/windows-msi/` 拿 `OpenSky-*-x64.msi`。
2. 双击安装。**安装包没有签名，Windows SmartScreen 会拦一次**：
   点「更多信息」→「仍要运行」。
3. 装完从**开始菜单**点 **OpenSky**。它会：
   - 在后台窗口启动 brain；
   - 打开一个黑色终端窗口，反复问 `What should OpenSky do?`；
   - 在那里面输入任务，回车运行。
4. 关掉那个终端窗口 = 停止 OpenSky。

装在哪：`C:\Program Files\OpenSky`。里面 `opensky-windows.exe` 是客户端（真正点屏幕的那一半），
`opensky.cmd` 是开始菜单入口。

> **注意**：这个开始菜单入口用的是**预览模式**（dry-run）——它只规划、告诉你「打算怎么做」，
> **不会真的点**。想让它真的动手，走 [路线 C](#c-真跑windows接真模型真点击)。
> 卸装：Windows 设置 → 应用 → 已安装的应用 → OpenSky。

---

## C. 真跑（Windows：接真模型 + 真点击）

这是唯一一条「它真的会动你的电脑」的路线。需要三样东西：**模型**、**brain**、**客户端**。

### C1. 装 brain（只需要做一次）

在仓库根目录打开 PowerShell：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

> 如果 `py -3.12` 不存在，把 `py -3.12` 换成 `python`。
> 仓库自带 `.venv` 的话可以跳过这步（但别把 `.venv` 提交进 git）。

### C2. 给一个模型

有两条路，选一条：

**① 用云模型（最快）**：把 key 存进 Windows 凭据管理器，不落成明文文件：

```powershell
.\.venv\Scripts\opensky.exe keys set openai      # 会要你输入 key（输入时不显示）
```

（也可以只设环境变量：`$env:OPENAI_API_KEY = "..."`。）

**② 用本地模型（免费、不出本机）**：装 [Ollama](https://ollama.com)，拉一个**能看图**的模型，
然后代码里用 `ollama:<模型名>`。不需要 key。

### C3. 先体检

```powershell
.\.venv\Scripts\opensky.exe doctor
```

看三件事：

- `Provider keys` 里你要用的那家是不是有值（只显示名字，不打印 key）；
- `Displays` 显示你的屏幕和缩放是否识别到了；
- 结尾是不是 `All good`，或列出了「还要修什么」。

可以只查不打模型：不带 `--ping` 就是离线检查。

### C4. 起 brain + Control Center

```powershell
.\.venv\Scripts\opensky.exe start --provider openai:<模型名> --decider local
```

- `--decider local`：风险判断用**离线规则**，不额外调模型（推荐；也可以让另一个模型来判定，
  比如 `--decider openai:gpt-6-luna`，但那就多一次模型调用、也多花一份钱）。
- 终端会打印 Control Center 链接，浏览器自动打开并登录。
- 换端口：`--center-port 8778`；不想自动开浏览器：`--no-open`（只打印链接）。

**先别急着打字**：没有客户端连接时，页面里的任务只是「brain 自己屏幕上的演练」（dry run）。

### C5. 启动客户端（真正点屏幕的那一半）

开**另一个**终端窗口，启动 `opensky-windows.exe`：

```powershell
# 安装包版：
& "C:\Program Files\OpenSky\bin\opensky-windows.exe" --stay --mode background --private Notepad

# 或者自己编译的：
.\clients\target\x86_64-pc-windows-gnu\debug\opensky-windows.exe --stay --mode background --private Notepad
```

参数含义（第一次照抄即可）：

- `--stay`：一直连着，不干完一件事就退出；
- `--mode background`：**你的鼠标归你**，OpenSky 在后台操作指定应用，不抢你的光标；
- `--private Notepad`：只截/只看记事本，其它应用它看不到。

回到 Control Center 页面，应该显示**客户端已连接**。然后在页面里输入任务（比如
「在记事本里写 hello 123」）。

### C6. 确认弹窗

它会停下来问你：

- 点了「发送 / 删除 / 付款」之类有后果的按钮；
- 往一个**它认不出焦点在哪**的输入框里打字。

弹窗里会显示截图和要点的位置，你点**允许**或**拒绝**。
**60 秒不回答 = 拒绝**。这是设计，不是卡住。

### C7. 停止

- 页面上的 **Stop**；
- 或按 **Esc 两次**；
- 或关掉客户端/终端窗口。

---

## 常用命令

| 想做什么 | 命令 |
|---|---|
| 看有哪些能力/命令 | `opensky --help` |
| 体检 + 列出要修的事 | `opensky doctor` |
| 保存/查看/删除 API key | `opensky keys set openai`、`opensky keys list`、`opensky keys remove openai` |
| 启动控制中心 | `opensky start --provider openai:<model> --decider local` |
| 不打开浏览器，只打印链接 | `opensky start --no-open ...` |
| 看历史任务 | `opensky history` |
| 看/改某个应用的规则 | `opensky rules` |
| 看审计日志 | `opensky audit` |
| 听写（语音输入）相关 | `opensky dictation status` |

> 在仓库里跑不到 `opensky` 命令时，用 `.\.venv\Scripts\opensky.exe ...`；
> 再不行用 `.\.venv\Scripts\python.exe -m opensky ...`。

---

## 安全须知（一定要看）

- **不确定就问**：焦点不清楚、要输入密码、要发送/删除/付款时，它都会停下来等你。
  不回答就是「不」。
- **后台模式读不到焦点是正常的**：Windows 不给后台应用焦点信息，所以后台模式下 `type` 常常会先问一次，
  批准即可。要少弹窗，把目标应用切到前台再操作。
- **被屏蔽的应用看不到**：在 Permissions 里把某应用设为 blocked 后，它在前台时 OpenSky 不截屏、不学习。
- **你打的字不存进日志**：审计日志只记动作，不记输入内容。
- **数据在本机**：`%USERPROFILE%\.opensky\`（数据库、设置）和 `%USERPROFILE%\.config\opensky\config.toml`。
  没有遥测。
- 用本地模型 + `--decider local` 时，**屏幕内容、音频都不出你的电脑**。
  用云模型时，屏幕截图只发给你选的那一家。

---

## 常见问题

**`'opensky' 不是内部或外部命令`**
你还没装进 PATH。在仓库里用 `.\.venv\Scripts\opensky.exe`，或先跑一遍 `pip install -e .`。

**页面打不开 / 端口被占**
看终端：它会说 `Control Center port 8777 is already in use: using 8778`，按新链接打开即可；
或显式加 `--center-port 8778`。

**页面显示没有客户端 / 任务只规划不动**
那说明 C5 还没做：客户端没连上时，OpenSky 只在 brain 自己的屏幕上演练，不会动你的窗口。
Windows 和 macOS 可以这样演练；Linux 必须连客户端。

**为什么一直弹「the focused element is unknown」？**
因为后台模式下 Windows 不告诉它焦点在哪个输入框，它按「未知」处理，先问你。批准后就落字。
把目标应用切到前台后，这个确认会消失。

**MSI 双击没反应 / 被 SmartScreen 拦**
安装包没签名，是正常的：点「更多信息 → 仍要运行」。也可以用 `msiexec /i OpenSky-*-x64.msi` 手动装。

**关掉窗口后进程还在？**
关掉 brain 的窗口会结束它；如果还有残留，任务管理器里结束 `opensky-windows.exe` 和 `python.exe`。

**想从头再来**
删掉 `.venv`（仓库里的虚拟环境）和 `%USERPROFILE%\.opensky\`（数据），再按 C1 重新装。
`%USERPROFILE%\.config\opensky\config.toml` 里存着 provider / decider / stt 的选择，想换模型改这个文件或重新跑 `opensky start --provider ...`。

---

## 更深的资料

- [README](../README.md)：功能、支持哪些模型、安全与隐私
- [Control Center](CONTROL_CENTER.md)：页面、审批、工作流、权限规则
- [架构](ARCHITECTURE.md)：brain / 客户端 / 协议怎么分工
- [Windows 真机验收](WINDOWS_QA.md)：Windows 上已知的小毛病与修复记录
- [安全说明](../SECURITY.md)：边界与它**不能**保护你什么
