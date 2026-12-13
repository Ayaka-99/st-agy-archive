<!-- 建议标题（发帖时直接填标题栏） -->
<!-- 🔥【0 RPM 外部增量归档】告别总结撞限流和 PVP！⚡后台 AGY 自动写剧情表格进世界书｜💤待机 0 Token + 兼容龙血/RUBY + 可视化前端✨ -->
<!-- 建议 TAG：仅勾选「酒馆扩展」（请勿勾选「原创」，遵守龙血生态边界） -->

# 🤯 总结剧情表格动不动撞 RPM、高峰期疯狂 PVP？把总结搬出酒馆，用外部 AGY 后台静默增量归档！

> **先说结论**：这是一套 **零酒馆 API 的外部后台增量总结工具 + 手机端可视化前端**（**黑曜石档案馆 `st-agy-archive`**，MIT 开源，**非数据库本体或魔改版**）。如果你把 SillyTavern 部署在 **Linux VPS**（或本机 Linux / macOS / WSL2）上、同机装了 **Antigravity CLI (`agy`)**、平时拿手机远程玩——它能帮你自动整理人物/局势/编年史表格并写进世界书，兼容既有龙血 ACU 与 RUBY 格式，彻底告别总结撞 RPM 和高峰期 PVP 卡死聊天。

---

## 🩹 我自己踩过的几个痛点

- 装了数据库类自动总结插件，功能很顶，但每次总结都要连续发好几轮 API 请求：轻则直接撞上 **RPM 限流**，碰上高峰期还要跟全网 **PVP 抢模型额度**，聊到高潮直接被总结卡死
- 平时是 **VPS 架酒馆 + 手机远程玩**，不想为了总结专门切回电脑手动折腾，也不想后台挂着一个每分钟都在空烧 Token 的 Agent
- 手机端切进世界书翻长篇剧情太麻烦，更怕后台改了世界书文件后，酒馆前端还吃着旧缓存没生效

后来干脆按照社区既有的世界书表格规范（`TavernDB-ACU-*`）和 RUBY 边界读取接口，自己写了一套 **外部后台增量归档工具 + 可视化前端**：用 **0 Token 纯 Python 后台监听 + 本地 `agy` 异步总结写表（完全不走酒馆 API、不卡主对话）+ 酒馆前端缓存热重载与手机端黑曜石抽屉 UI**，不修改任何现有插件本体。

> **说个大实话（环境前提）**  
> 我这套原本就是针对 **「把酒馆和 `agy` 一起部署在 Linux VPS 上、手机远程连过去玩」** 这种偏小众的云端自托管环境写的；不过只要你的酒馆和 `agy` 在同一台能直接访问本地硬盘的机器上（VPS、Linux/macOS 本机、Windows WSL2）都能照常用。  
> 核心世界书脚本和前端 UI 与具体 CLI 解耦，全仓库 **MIT 开源**，用 Claude Code / Codex / Gemini CLI 的佬友把 watcher 里调用命令的那十来行换掉就能接上，欢迎随便二改。

---

## ⚠️ 合规、安全与隐私披露（按版规置于首楼）

- **完整源码无混淆公开**：前后端所有 JS / CSS / Python / Shell 源码全部公开，欢迎任意审计核查。
  - GitHub 仓库：https://github.com/Ayaka-99/st-agy-archive
- **第三方请求域名披露**：
  - **前端扩展（`extension/`）无任何不在白名单内的第三方外部请求域名（0 外部网络请求）**。仅通过相对路径读取本机同源的 `sync-state.json`、`dashboard-state.json`（兼容 Nginx / Caddy 子路径反代），以及调用酒馆原生设置接口保存开关配置。
  - **后台脚本（`skill/scripts/`）**不连接任何自建后端，仅在聊满触发条件时调用你同机已登录的 `agy` CLI。
- **信息收集说明**：**零信息收集、零遥测、零埋点**，聊天与世界书全程只在你自己的服务器/硬盘流转。
- **公网 VPS 隐私提醒**：
  - 如果你的 VPS 酒馆直接裸露在公网、只靠酒馆自带登录页保护（没套 Tailscale / VPN / Nginx Basic Auth / Cloudflare Access），启动后台监听时请务必加上 **`--no-dashboard-summaries`** 参数，避免静态目录里的 `dashboard-state.json` 暴露摘要正文（仅保留楼层进度数字，正文直接在酒馆世界书看）。
- **开源协议**：**MIT License**（前端抽屉底部与各源码文件头均有明确声明）。
- **关于 AGY 账号安全、权限与风控说明（完整披露）**：
  - **非反代、非逆向、非抓包**：本项目**不会**把 AGY 封装成 OpenAI 反代接口，也不触碰任何登录凭证或私有协议，只是调用官方本地命令行 `agy -p` 读写本地文件，和你自己在终端里让 AGY 整理文档一致。
  - **低频单线程，不刷高并发**：待机时 0 请求、0 Token；默认聊满 5 楼且静置 30 秒才串行触发 1 次（同一时间最多只跑 1 个任务，绝不并发轰炸），不会因高频请求触发反代类风控。
  - **⚠️ CLI 自动执行权限披露（重要）**：后台脚本 `st_memory_watcher.py` 在无人值守调用 `agy -p` 时会传入 **`--dangerously-skip-permissions`** 以便非交互式写回临时总结文件与调用 `st_memory_tool.py`。因为输入包含 RP 聊天记录，理论上存在 Prompt Injection 风险——**仅建议用于个人信任的角色卡与聊天，请勿用于来路不明的外部角色卡**；如需更高隔离度，可自行在容器/受限用户下运行。
- **⚠️ 与龙血数据库共存提醒（必读）**：
  - 本工具会只读方式读取你 `settings.json` 中已保存的 `shujuku_v120` 表格模板配置，并在写入世界书时**原地更新该聊天的 `TavernDB-ACU-*` 条目**（每次写入前自动备份至 `worlds/.agy-backups/`，且保留所有非 ACU 条目不动）。
  - **请勿在同一聊天内同时开启龙血数据库的自动总结与本工具**，以免双方互相覆盖世界书与楼层标记。

---

## ✨ 核心功能

> **零酒馆 API / 零 RPM，待机零 Token**
- 后台守护进程用纯 Python 轮询 `chats/*/*.jsonl`，不聊天或未满楼层时 **0 Token 消耗**
- 默认策略 **「每新增 5 楼触发，尾部留 1 楼缓冲」**（方便你刷回复 / reroll 不锁死最新楼），自带 **30 秒静置防抖**，每次写世界书前自动备份到 `worlds/.agy-backups/`
- 首次启动只记录现有聊天的当前楼层基线，**不会把你以前的旧存档全部自动重跑一遍**

> **开箱即用 + 无缝兼容龙血数据库格式 & RUBY**
- 没装其他数据库扩展也能直接跑：内置一套 **独立编写的 MIT 4 表精简模板**（`当前局势与核心设定`、`人物档案`、`关键物品与约定`、`剧情编年史`）
- 如果你本机已经有自己配好的数据库模板、既有的 `TavernDB-ACU-*` 世界书，或者同时在用 **RUBY**，会自动沿用你的表结构并同步写入 `TavernDB_ACU_AgySync` 边界标记，且**原封不动保留非 ACU 条目**（不会覆盖 RUBY 剧情分析或你的手写设定）
- 自动识别聊天简繁语种，简中聊天机械拦截繁体字混入

> **黑曜石档案馆 UI（专为手机远程游玩打磨）**
- **无痛热重载缓存**：发下一条消息前自动拦截 `GENERATION_STARTED`，清除过期的 `worldInfoCache` 并重载最新世界书，不用刷新网页
- **原生 `toastr` 轻提示**：后台开始总结 / 完成同步 / 出错时在页面右上角轻提示，随时知道进度
- **左侧可贴边拖拽的环形进度悬浮球**，点开是暗黑流沙金底部抽屉：
  - **本局档案**：快速预览当前局势、折叠式角色卡、最新优先的剧情编年史时间轴，支持一键 **「立即总结本局」**
  - **全部聊天**：总览各角色覆盖进度，点一下「补完」即可手动补齐
  - **控制与记录**：手机上直接暂停/恢复后台自动监听、实时调节「每 N 留 K」门槛，查看最近执行耗时与报错记录

---

## 🛠️ 环境要求与安装教程

> **⚠️ 注意：请不要把 GitHub 链接直接贴进酒馆的「安装扩展」输入框！**  
> 本项目包含前端扩展（在 `extension/` 子目录）和后台 Python 监听脚本，需要在 VPS / 本机终端跑一遍 `./install.sh` 才完整。

### 环境要求
- 部署在 Linux VPS 或本机 Linux / macOS / Windows WSL2 的 SillyTavern（原生 Node 部署开箱即用；Docker 部署需自行把 `data/` 与 `public/scripts/extensions/third-party/` 挂载到宿主机）
- Python 3.10+（纯标准库，**不需要 `pip install` 任何依赖**）
- 同机已安装并登录的 Antigravity CLI（`agy`）

### 方式一（推荐）：直接叫你的 AGY / Agent 一键代装

既然你已经在用 `agy`（或其他终端 Agent），根本不用自己敲命令——把下面这段话直接发给你的 Agent，让它帮你自动识别路径、安装并挂后台：

```text
帮我安装并配置 https://github.com/Ayaka-99/st-agy-archive ：
1. 自动确认我这台机器上 SillyTavern 的根目录路径，以及 data/ 下的用户目录名（如果开了多账号登录，注意传入 --user-dir）。
2. 克隆仓库并运行 ./install.sh --st-root <酒馆路径>。
3. 检查 agy 可用模型，用 pm2（或 tmux/systemd）把 st_memory_watcher.py 常驻跑起来（默认 --every 5 --keep-tail 1；如果我的酒馆直接暴露公网且没套 VPN/Basic Auth，顺便加上 --no-dashboard-summaries）。
4. 装完后帮我确认服务在线，并告诉我刷新酒馆后的检查步骤。
```

### 方式二：手动三步安装

1. **克隆仓库并运行一键安装脚本**（把路径换成你自己的酒馆目录）：
   ```bash
   git clone https://github.com/Ayaka-99/st-agy-archive.git
   cd st-agy-archive
   chmod +x install.sh
   ./install.sh --st-root /你的/SillyTavern路径
   ```
2. **刷新 SillyTavern**，在扩展列表确认 **`AGY 记忆世界书同步（黑曜石档案馆）`** 已启用。
3. **启动 0 Token 后台监听**（推荐在 VPS 上用 `pm2` 或 `tmux` 常驻）：
   ```bash
   # 基础启动（默认使用你本机 agy 的默认模型）
   python3 ~/.gemini/config/skills/st-memory-summarizer/scripts/st_memory_watcher.py \
     --st-root /你的/SillyTavern路径 \
     --every 5 \
     --keep-tail 1
   ```
   如果你的 VPS 酒馆**开了多账号登录**，或想用 `pm2` 常驻 + 指定轻量模型 + 开启公网隐私保护：
   ```bash
   # 可先用 agy models 查看你账号支持哪些轻量模型名
   pm2 start python3 --name st-memory-watcher -- \
     ~/.gemini/config/skills/st-memory-summarizer/scripts/st_memory_watcher.py \
     --st-root /你的/SillyTavern路径 \
     --user-dir 你的酒馆账号名 \
     --every 5 \
     --keep-tail 1 \
     --no-dashboard-summaries
   pm2 save
   ```

### 常见排坑速查
- **开了多账号登录却一直找不到聊天**：补上 `--user-dir <你的账号名>`（对照 `SillyTavern/data/` 下的文件夹名，默认是 `default-user`）
- **提示找不到 `agy`**：先跑 `which agy` 看绝对路径，再用 `--agy-bin /你的路径/agy` 传入
- **套了 Nginx / Caddy 子路径反代（如 `/st/`）**：v1.0.1 起前端已全面改用相对路径，子路径反代开箱即用

---

## 👍 致谢、来源与边界说明

- **定位与代码边界**：本项目全部前后端源码与内置 4 表默认模板均为独立编写，采用 **MIT License** 开源；世界书表格规范与互操作架构**借鉴并兼容《龙血玄黄·数据库》生态**，明确定位为其**外部增量插件 + 可视化前端**，**并非任何数据库本体、也不是魔改或定制本体**，与龙血数据库及 RUBY 原作者均**无从属关系**，未包含或搬运任何第三方扩展的源码与内置预设文本。
- **答疑边界提醒（重要）**：使用本工具遇到任何问题请**直接在本帖或 GitHub Issue 反馈**，**请勿前往龙血数据库原帖或 RUBY 原帖提问**，避免给原作者与义务答疑人员增加负担！
- **社区生态致谢与来源标注**：
  - **《龙血玄黄·数据库》**（`AlbusKen/shujuku`，本工具遵循作者关于「外部增量插件、可视化前端可自由发挥」的二创边界，仅做 `TavernDB-ACU-*` 世界书条目格式互操作兼容）：https://discord.com/channels/1134557553011998840/1429151492362862683 ｜ https://github.com/AlbusKen/shujuku
  - **《RUBY 插件》**（原作者 **@xm212**，原项目协议 `CC BY-NC-SA 4.0`；本工具仅做 `shujuku` 边界标记互操作，未搬运或修改其代码）：https://discord.com/channels/1134557553011998840/1460535888814805270
  - **Tavern-In-AGY**（本地 Agent 与酒馆联动思路启发）：https://github.com/FACK-ANTHROPEEC/Tavern-In-AGY

欢迎同样在 VPS 上折腾酒馆的佬友试用、审代码或基于 MIT 协议魔改适配其他 CLI，遇到问题直接在帖里回我就行。
