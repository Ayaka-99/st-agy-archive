# st-agy-archive（黑曜石档案馆）

> 基于本机 / VPS **Antigravity CLI (`agy`)** 的 SillyTavern 后台剧情增量总结与世界书同步方案。  
> **完全不走酒馆 API（0 RPM 消耗）**｜待机 0 Token｜兼容 `TavernDB-ACU-*` 与 `RUBY` 边界规范｜适配手机端远程游玩与子路径反代｜**MIT 开源**。

---

## 做这个项目的初衷

很多玩家用过酒馆里的数据库自动总结扩展，功能很强，但在总结阶段往往要连续发起多次模型 API 请求，很容易撞上 API 的 RPM 限流。

本项目把「剧情总结」从酒馆浏览器里彻底剥离出来：

1. **0 Token 纯 Python 监听守护进程**（`st_memory_watcher.py`）：在部署酒馆的 VPS / 本机后台静默轮询 `chats/*/*.jsonl`，待机不消耗任何模型额度。
2. **独立 CLI 总结写入**（`st_memory_tool.py` + `agy`）：聊满设定楼层（默认每 5 楼、尾部留 1 楼防 reroll）且静置 30 秒后，调用同机的 `agy` 生成结构化世界书并原子写回磁盘（写入前自动备份至 `worlds/.agy-backups/`）。
3. **轻量酒馆前端扩展（黑曜石档案馆 UI）**（`extension/`）：发送下一条消息前自动清理 `worldInfoCache` 并热重载最新世界书，同时提供可贴边拖拽的悬浮进度球与手机端底部抽屉面板。

---

## 环境前提（请先确认）

本方案最初面向**「把 SillyTavern 和 Antigravity CLI (`agy`) 一起部署在 Linux VPS 上、平时用手机远程连上去玩」**的玩家；如果你的酒馆部署在本机 Linux / macOS / Windows WSL2 上，同样完全适用：

1. **SillyTavern（原生部署优先）**：脚本需要直接读写酒馆的 `data/` 与 `public/scripts/extensions/third-party/` 目录。
   - 若使用 **Docker** 部署酒馆，需把上述两个目录挂载到宿主机，并在宿主机指向映射后的根目录运行。
   - 若开启了多账号登录（`enableUserAccounts: true`），启动监听时请务必加上 `--user-dir <你的账号名>`（默认 `default-user`）。
2. **Python 3.10+**（仅使用标准库，无需 `pip install` 任何第三方包）。
3. **Antigravity CLI (`agy`)**：与酒馆在同一台 VPS / 主机上完成登录，可在终端直接执行 `agy -p ...`。
   > **使用其他 CLI（如 Claude Code / Codex / Gemini CLI）的玩家**：核心世界书读写逻辑（`st_memory_tool.py`）与前端扩展（`extension/`）均不绑定特定 CLI。本项目采用 MIT 协议，只需替换 `skill/scripts/st_memory_watcher.py` 中 `trigger_agy_summary()` 的命令即可适配。

---

## 网络安全、隐私与公网 VPS 说明

- **前端零外部请求**：`extension/` 内所有代码**不向任何第三方外部域名发请求**，仅通过相对路径（兼容 Nginx/Caddy 子路径反代）读取同源的 `sync-state.json`、`dashboard-state.json`，并调用酒馆原生设置保存接口写入开关配置。
- **零遥测 / 零数据收集**：无埋点、无统计上报、无自建后端。
- **⚠️ CLI 自动执行权限披露**：`st_memory_watcher.py` 无人值守调用 `agy -p` 时会传入 `--dangerously-skip-permissions` 以完成非交互式文件写入。由于输入包含 RP 聊天记录，理论上存在 Prompt Injection 风险，**请仅用于你信任的角色卡与聊天**（必要时在独立低权限用户或容器内运行）。
- **⚠️ 与既有龙血数据库共存说明**：本工具只读方式读取 `settings.json` 内的 `shujuku_v120` 模板配置，并原地替换该聊天世界书的 `TavernDB-ACU-*` 条目（写入前自动备份至 `worlds/.agy-backups/`）。**请勿在同一聊天中同时开启龙血数据库自动总结与本监听脚本**，以免互相覆盖。
- **⚠️ 公网裸奔 VPS 隐私提醒**：
  SillyTavern 默认将 `public/` 目录作为静态资源提供。如果你的 VPS 酒馆直接暴露在公网、且**仅靠酒馆自带登录页保护（未套 Tailscale / VPN / Nginx Basic Auth / Cloudflare Access）**，强烈建议：
  1. 为你的 VPS 酒馆加上 VPN / Tailscale / Nginx Basic Auth / Cloudflare Access；**或者**
  2. 启动后台监听时加上 **`--no-dashboard-summaries`** 参数——开启后摘要正文不会写入静态 `dashboard-state.json`（仅保留楼层进度数字），完整剧情请直接在酒馆世界书中查看。

---

## 核心特性

- **0 酒馆 API / 0 RPM 消耗，待机 0 Token**：监听阶段不调用任何大模型。
- **开箱即用 + 无缝兼容既有数据库与 RUBY**：
  - 未安装其他数据库扩展时，自动启用本项目独立编写的 **4 表精简档案模板**（`当前局势与核心设定`、`人物档案`、`关键物品与约定`、`剧情编年史`）。
  - 若你的酒馆中已有自己保存的数据库模板、`TavernDB-ACU-*` 世界书条目或同时使用 **RUBY Analyzer**，会自动沿用你的表结构、同步写入 `TavernDB_ACU_AgySync` 边界标记，且**原封不动保留非 ACU 条目**。
- **简繁语种机械锁定**：自动识别聊天语种，简体中文聊天在写入前强制校验并拦截繁体混入。
- **手机端黑曜石档案馆 UI + 子路径反代兼容**：
  - `GENERATION_STARTED` 发送前自动清缓存并重载世界书，无需刷新网页。
  - 原生 `toastr` 轻提示播报后台任务开始 / 完成 / 失败。
  - 悬浮球支持贴边拖拽；底部抽屉含「本局档案」「全部聊天」「控制与记录」三页，支持一键手动总结、在线暂停/恢复监听、实时调整「每 N 留 K」阈值。

---

## 快速安装

> **⚠️ 请勿直接把本仓库链接粘贴到 SillyTavern 的「安装扩展」输入框！**  
> 本项目包含前端扩展（位于 `extension/` 子目录）与后台 Python 工具，请在 VPS / 本机终端使用下方脚本一键安装。

### 方式一（推荐）：直接交给你的 AGY / Agent 一键代装

把下面这段提示词直接发给同机的 `agy`（或其他终端 Agent）即可全自动完成部署：

```text
帮我安装并配置 https://github.com/Ayaka-99/st-agy-archive ：
1. 自动确认我这台机器上 SillyTavern 的根目录路径，以及 data/ 下的用户目录名（若为多账号，注意传入 --user-dir）。
2. 克隆仓库并运行 ./install.sh --st-root <酒馆路径>。
3. 检查 agy 可用模型，用 pm2（或 tmux/systemd）把 st_memory_watcher.py 常驻跑起来（默认 --every 5 --keep-tail 1；若酒馆直接暴露公网且未套 VPN/Basic Auth，加上 --no-dashboard-summaries）。
4. 装完后确认服务在线，并告诉我刷新酒馆后的检查步骤。
```

### 方式二：手动安装

#### 1. 克隆并运行安装脚本

```bash
git clone https://github.com/Ayaka-99/st-agy-archive.git
cd st-agy-archive
chmod +x install.sh
./install.sh --st-root /你的/SillyTavern路径
```

安装脚本会自动完成两件事（不触碰你的聊天记录与世界书）：
1. 复制前端扩展到 `<st-root>/public/scripts/extensions/third-party/agy-memory-sync/`（保留已有的状态文件）。
2. 复制 Python 工具、单元测试与 Skill 到 `~/.gemini/config/skills/st-memory-summarizer/`。

### 2. 启用前端扩展

刷新 SillyTavern 页面，在扩展列表中确认 **`AGY 记忆世界书同步（黑曜石档案馆）`** 已启用。

### 3. 启动 0 Token 后台监听

单账号默认启动（自动使用你本机 `agy` 的默认模型）：

```bash
python3 ~/.gemini/config/skills/st-memory-summarizer/scripts/st_memory_watcher.py \
  --st-root /你的/SillyTavern路径 \
  --every 5 \
  --keep-tail 1
```

多账号 VPS + 指定轻量模型 + 公网隐私模式示例：

```bash
# 先查看你的 agy 支持哪些模型名：
agy models

# 搭配 pm2 在 VPS 后台长期常驻：
pm2 start python3 --name st-memory-watcher -- \
  ~/.gemini/config/skills/st-memory-summarizer/scripts/st_memory_watcher.py \
  --st-root /你的/SillyTavern路径 \
  --user-dir 你的酒馆账号名 \
  --every 5 \
  --keep-tail 1 \
  --model 你的轻量模型名 \
  --no-dashboard-summaries
pm2 save
```

> **首次启动安全基线**：watcher 启动时先做目录与 `agy` 路径自检，只记录现有聊天的当前楼层基线，**不会把历史旧聊天全部自动重跑一遍**；后续继续聊天满门槛或手动点击「立即总结本局」才会触发。

---

## 常见问题排查

1. **启动报错 `Chats directory not found`**：检查 `--st-root` 是否指向酒馆根目录；如果开启了酒馆账号登录，需补上 `--user-dir <你的账号名>`（对照 `data/` 下实际文件夹名）。
2. **启动报错 `Antigravity CLI binary not found`**：运行 `which agy` 查出绝对路径，通过 `--agy-bin /实际/路径/agy` 传入。
3. **触发总结时提示模型不存在**：去掉 `--model` 参数使用默认模型，或先运行 `agy models` 确认你账号可用的准确模型 ID。
4. **更新扩展后手机浏览器还是旧界面**：SillyTavern 默认对静态 JS/CSS 缓存 1 小时，请在手机浏览器强制刷新或清理该站点缓存后重进。

---

## 仓库结构

```text
st-agy-archive/
├── LICENSE                       # MIT License
├── README.md                     # 本说明文档
├── DISCORD_POST.md               # 社区发布贴文稿
├── install.sh                    # 一键安装脚本
├── extension/                    # SillyTavern 前端扩展（完整无混淆源码）
│   ├── manifest.json
│   ├── index.js                  # GENERATION_STARTED 缓存同步与 toastr 监听
│   ├── ui.js                     # 黑曜石档案馆悬浮球与手机端底部抽屉
│   ├── style.css                 # 暗黑流沙金主题样式
│   ├── sync-state.json           # 初始空状态占位
│   └── dashboard-state.json      # 初始空面板占位
└── skill/                        # Antigravity Skill 与 Python 本地工具
    ├── SKILL.md
    └── scripts/
        ├── st_memory_tool.py     # 世界书读写、自动备份、简繁校验、ACU/RUBY 互操作
        ├── st_memory_watcher.py  # 0 Token 后台守护进程与设置控制通道
        ├── test_st_memory_tool.py
        └── test_st_memory_watcher.py
```

## 运行单元测试

```bash
python3 -m unittest discover -s skill/scripts -p "test_*.py" -v
```

---

## 致谢与版权边界声明

- 本项目全部前后端源码与内置 4 表默认模板均为独立编写，以 **MIT License** 开源；世界书表格规范与互操作架构**借鉴并兼容《龙血玄黄·数据库》生态**，定位为其**外部增量插件 + 可视化前端**，**并非任何数据库本体或魔改版**，与龙血数据库及 RUBY 原作者无从属关系，未包含、搬运或二改任何第三方扩展的源码与内置预设文本。
- 使用本工具遇到任何问题请在 [本仓库 Issues](https://github.com/Ayaka-99/st-agy-archive/issues) 反馈，请勿前往其他插件原帖提问。
- 感谢 [**《龙血玄黄·数据库》**](https://github.com/AlbusKen/shujuku) 生态确立的 `TavernDB-ACU-*` 世界书条目规范与允许「外部增量插件、可视化前端自由发挥」的开放边界，以及 **@xm212** 的 **《RUBY Analyzer》**（原项目协议 `CC BY-NC-SA 4.0`）提供的边界读取接口；本项目仅做格式层面的互操作兼容。
- 感谢 [**Tavern-In-AGY**](https://github.com/FACK-ANTHROPEEC/Tavern-In-AGY) 带来的本地 Agent 与酒馆联动思路启发。
