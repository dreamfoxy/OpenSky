# Roadmap

Only the first table exists today.

## Done in 0.3.0

Control Center, approvals with pictures, workflows with a schedule, app rules, audit log, memory, model fallback, token limits, clients that stay connected.

## P0: before a first release

| Item | Why | Effort | Risk |
|---|---|---|---|
| Run the Windows client on real PCs ([checklist](WINDOWS_QA.md)) | The Windows capture and input code has only been type-checked. This is OpenSky's most promising platform | Large | Unknown bugs in capture and input |
| Build and test the Mac app as OpenSky | The rename and new colors were made without a Mac | Small | Build errors, permission prompts |
| Signing: update key, Windows certificate, Apple Developer ID | Without them systems warn, and updates stay off | Medium, paid | Losing a key |
| Settle the name | Another open-source desktop agent is already called Opensky | Small now, large later | Confusion, trademark |

## P1: most value next

| Item | What and how | Depends on |
|---|---|---|
| One-click Windows start | Tray icon that starts the brain and client together | Windows tests |
| Browser by structure | Read and act on pages through the browser's own protocol instead of pixels; same gate | A new tool type |
| Files without clicking | List, move and rename inside folders the user picks, with undo | Folder permissions |
| Record a workflow by doing it | Turn the audit log of a finished task into steps | Audit log (done) |
| Notify when an approval waits | Desktop notification; the page must be open today | Tray icon |
| Keys saved safely on Windows and Linux | Credential Manager, Secret Service. Only the Mac has this | - |

## P2: done on 2026-12-31

| Item | How it works now |
|---|---|
| Triggers (a file arrives, a webhook) | A workflow may carry one `trigger`. A file trigger looks only in a folder the user picked for OpenSky (`opensky files allow`), fires once for a new file after 2 s of quiet and fills `{file}`. A webhook is `POST /api/trigger/<workflow or id>` with `X-OpenSky-Signature: sha256=` plus the HMAC-SHA256 of the body with the workflow's token, which is made when the trigger is saved and shown in the editor. A triggered run goes through the same gate and confirmations as any step and gets no extra rights. |
| Branches and loops in workflows | A step may be `if "question" then "step" else "step"`, answered by the same verifier a task's own check uses on the newest screen frame (an answer nobody can give stops the run instead of guessing), or `repeat 3 "step"` (1 to 10 times; the count may be a `{blank}`). |
| Wake word | On this machine only: the Control Center's local helper listens in 3 s chunks, sends them to the local Whisper, and only a phrase with the wake word opens a command. Words after the phrase are already the command. Esc or F9 stops it. |
| Voice in the Control Center | The dictation box has "识别完直接 Run": the transcript fills the draft and, when that box is ticked, presses Run the way you would. Confirmations and permissions still apply. |

## Decided against, for now

- **Several agents at once.** They would fight over one mouse and one screen. The brain allows one acting run on purpose.
- **Built-in Gmail, Slack, Notion and GitHub connectors.** Other agents have them and can call OpenSky over MCP; copying them adds secrets to guard and little value.
- **A shell tool.** The gate blocks dangerous typed commands on purpose. A safe version needs a real sandbox.
- **A drag-and-drop workflow builder.** Plain lines are faster to write and easier to review.
