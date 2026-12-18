# 本机围棋实验

在项目根目录使用 Python 3.13。裁判只依赖标准库。每次命令输出 JSON，错误退出码为 1。两个本机客户端共享 SQLite 文件，ID 用于定位对局，没有身份认证。

```powershell
$game = python cli.py new --size 19 | ConvertFrom-Json
python cli.py play $game.id B Q16 --ply 0
python cli.py show $game.id
python cli.py play $game.id W D4 --ply 1
python cli.py sgf $game.id
python cli.py watch $game.id
```

观战地址 http://127.0.0.1:18765/ ，一次只服务一局。支持 9、13、19 路，A1 为左下，跳过 I。客户端应传入刚读取的 ply，冲突后重新读盘。PASS 停着，RESIGN 认输。禁止自杀及全局同形。两次连续停着后按盘面活子和单方围住的空点数子，白贴 7.5，死子须在停着前提净。

## 自动对局

自动对局依赖本地工具，仓库不包含 agent-discuss、模型账号或认证数据。手动下棋、观战和规则测试无需这些依赖。请先配置 Windows 的 agent.cmd、CodeMaker Hub、Codex 和 Claude Code，并确认所选模型可用。调用模型会消耗额度。

### Codex 对 Claude Code

在项目根目录运行以下 PowerShell 命令。请记下输出的 ID，在其他终端用同一个 ID 观战或分析。

```powershell
$id = (python cli.py new | ConvertFrom-Json).id
$id
python match.py $id --white-backend claude --black low --white low
```

### 可选的 DSH 白棋


依赖当前 Windows 用户的 agent.cmd、agent-discuss、CodeMaker Hub 和已登录的 DSH Web 梁神预设。黑白各有独立会话，每手由调度器传递相同格式的棋盘并提交答案。模型收到禁用工具的指令，梁神预设自身仍带工具权限。仅启动一个调度器，避免重复计费。

本机官方 Flash 只支持 low、high、max、off。medium 会在检查时退出。选好白棋档位后，在空闲的 13080 端口启动专用 DSH，另开终端运行 match.py，两个命令传相同档位。示例中的 high 仅供演示。

```powershell
python boot.py high
# 另一个终端
$game = python cli.py new | ConvertFrom-Json
python match.py $game.id --white high
```

boot.py 用进程级覆盖文件 flash.yml，登录文件位于用户目录 .dsh/web-launch-token。请勿覆盖已有实例。默认最多推进 500 手，到上限不判胜。--limit 2 可只走两手。新建空文件 <ID>.pause 可在下一手前停止，移走后用原命令继续。失败先检查 agent status 和本机回执，避免重复请求。每手保存数据库和 <ID>.sgf。运行 python -m unittest 验证规则。

## KataGo 观战分析

从 [KataGo 发布页](https://github.com/lightvector/KataGo/releases/tag/v1.19.0) 下载 Windows x64 OpenCL 版本，解压到 kata/，保留 arena.cfg。将 [20 层模型](https://github.com/lightvector/KataGo/releases/download/v1.4.5/g170e-b20c256x2-s5303129600-d1228401921.bin.gz) 保存为 kata/model.bin.gz，无需解压。首次启动会调优显卡。

当前配置为本机 kata/katago.exe OpenCL 1.19.0，g170e 20 层权重，arena.cfg 指定黑方视角、64 次访问预算。实际访问数可能略高。观战页从同局的 <ID>.analysis.json 读取，不向棋手传递分析。每局只启动一个分析进程，重新启动时自动从磁盘缓存末尾补算。终局自动退出。放置 <ID>.analysis.stop 可在补算后退出，再次启动前移走。

```powershell
# 在新终端先设置 $id 为刚才输出的对局 ID
python analyze.py $id
# 另开终端启动观战服务
python cli.py watch $id --port 18766
# 仅当调度器已退出且已移走暂停文件时运行，limit 指本次新增手数
python match.py $id --white-backend claude --black low --white low --limit 500
```

胜率和目差是浅搜索估计。目损按落子方视角比较相邻局面的预计目差，负值按零计，认输不计，单手损失至少 5 目计为失误。推荐点来自落子前一手的分析。地盘基于所选手的归属估计。
