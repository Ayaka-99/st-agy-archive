# 【扩展+本地工具】st-agy-archive（黑曜石档案馆）｜基于本地 Antigravity CLI 的零 RPM 剧情增量总结与世界书同步（兼容 ACU / RUBY 格式）

## 写在前面：做这个工具的初衷

平时玩酒馆时用过数据库类的自动总结扩展，功能很强，但因为每次总结要连续发起多次 API 请求，在我这边动不动就撞上 RPM 限流，聊到兴头上经常被卡住。

后来想着既然我酒馆本身就部署在 VPS 上，干脆基于现有的数据库世界书规范（`TavernDB-ACU-*`）和 RUBY 的边界接口，自己写了一套**完全不走酒馆 API、0 RPM 消耗**的后台增量总结方案：平时用纯 Python 在 VPS 上常驻监听聊天记录（待机 0 Token），聊满设定楼层后直接调用同机上的 Antigravity CLI (`agy`) 跑独立总结并写回世界书，再配一个轻量的酒馆前端扩展，自动清缓存重载世界书，并且专门针对手机远程游玩做了悬浮球与底部抽屉面板。

**先说个环境前提**：我这套是「**把酒馆和 `agy` 一起部署在 Linux VPS 上、平时用手机远程连上去玩**」的玩法，跟大家常见的电脑本地或手机 Termux 环境相比确实比较小众；不过只要你的酒馆和 `agy` 在同一台能访问本地文件的机器上（VPS、Linux/macOS 本机或 Windows WSL2）都能照常用。核心世界书读写脚本和前端 UI 也按 MIT 协议完整开源，用其他 CLI 的佬友把 watcher 里调用命令的那十来行换掉就能接上。

---

## ⚠️ 合规与安全披露（按版规置于首楼）

- **完整源码公开**：本项目前后端所有代码（JS / CSS / Python / Shell）均**完整无混淆公开**，欢迎任意审计核查安全风险。
  - 仓库地址：https://github.com/Ayaka-99/st-agy-archive
- **第三方请求域名披露**：
  - **前端扩展（`extension/`）无任何不在白名单内的第三方外部请求域名（0 外部网络请求）**。前端仅请求本机酒馆同源路径下的静态状态文件（`sync-state.json`、`dashboard-state.json`），以及调用酒馆原生设置保存接口写入开关配置。
  - **本地后台脚本（`skill/scripts/`）**不连接任何自建后端，仅在满足触发条件时调用你本机已配置的 `agy` CLI。
- **信息收集说明**：**零信息收集、零遥测、零统计埋点**，所有聊天与世界书数据全程留在你的本地硬盘。
- **开源协议**：**MIT License**（前端面板底部与代码文件头均附有协议声明）。

---

## 核心特性

1. **0 酒馆 API / 0 RPM 消耗，待机 0 Token**
   - 后台监听脚本纯 Python 轮询本地 `chats/*/*.jsonl` 文件，不消耗任何模型额度。
   - 默认策略为「**每新增 5 楼触发，尾部留 1 楼缓冲**」（方便你继续刷回复/reroll 不锁死最新楼），并自带 30 秒静置防抖与写入前自动备份（`.agy-backups/`）。
2. **开箱即用 + 兼容现有数据库与 RUBY 格式**
   - 没装其他数据库扩展也能直接用：内置一套原创的 MIT 4 表精简模板（`当前局势与核心设定`、`人物档案`、`关键物品与约定`、`剧情编年史`）。
   - 如果你本机已有自己配置好的模板、聊天内既有 `TavernDB-ACU-*` 世界书，或同时在用 RUBY Analyzer，会自动沿用你的表结构、同步写入 `TavernDB_ACU_AgySync` 边界标记，且**原封不动保留非 ACU 条目**（不会覆盖 RUBY 剧情分析或其他手写设定）。
   - 自动识别聊天简繁语种，简中聊天机械拦截繁体字混入。
3. **前端无痛缓存同步 + 黑曜石档案馆 UI（适配手机端）**
   - 发送消息前自动拦截 `GENERATION_STARTED`，清除过期的 `worldInfoCache` 并热重载最新世界书，不用手动刷新网页。
   - 后台开始总结 / 完成同步 / 报错时弹出原生 `toastr` 轻提示。
   - 左侧可拖拽贴边的黑曜石环形进度悬浮球，点开是暗黑流沙金风格的底部抽屉面板：
     - **本局档案**：查看当前局势、折叠角色卡、最新优先的剧情编年史时间轴，支持一键「立即总结本局」。
     - **全部聊天**：总览各角色覆盖进度，按需手动补完。
     - **控制与记录**：在线暂停/恢复后台自动监听、实时调节「每 N 留 K」门槛，查看最近执行记录。

---

## 运行环境要求

- 部署在 Linux VPS（推荐搭配 `pm2` 常驻）或本机 Linux / macOS / Windows WSL2 的 SillyTavern（脚本需能直接读写酒馆 `data/` 目录）
- Python 3.10+（仅用标准库，无需 `pip install` 第三方依赖）
- 与酒馆同机安装并已登录的 Antigravity CLI（`agy`）；若使用其他 CLI，请按 MIT 协议自行修改 `skill/scripts/st_memory_watcher.py` 中的 `trigger_agy_summary()` 调用命令

---

## 快速安装

1. 克隆仓库并在根目录执行安装脚本（把路径换成你自己的酒馆目录）：
   ```bash
   git clone https://github.com/Ayaka-99/st-agy-archive.git
   cd st-agy-archive
   chmod +x install.sh
   ./install.sh --st-root /你的/SillyTavern路径
   ```
2. 刷新 SillyTavern，在扩展列表中确认 **`AGY 记忆世界书同步（黑曜石档案馆）`** 已启用。
3. 启动 0 Token 后台监听（可用 `pm2`、`systemd` 或 `tmux` 常驻）：
   ```bash
   python3 ~/.gemini/config/skills/st-memory-summarizer/scripts/st_memory_watcher.py \
     --st-root /你的/SillyTavern路径 \
     --every 5 \
     --keep-tail 1 \
     --model gemini-4-neon-low
   ```
   > 首次启动只记录现有聊天的当前楼层基线，不会把历史旧聊天全部重跑一遍；后续继续聊天满门槛或手动点击「补完」才会触发。

---

## 致谢与版权边界说明

- 本项目所有前后端代码与内置 4 表默认模板均为 **100% 原创**，以 **MIT License** 开源。
- 感谢 **《龙血玄黄·数据库》** 社区生态确立的 `TavernDB-ACU-*` 世界书条目结构规范，以及 **《RUBY Analyzer》** 提供的 `shujuku` 边界读取接口；本项目仅做格式层面的互操作兼容，**未包含、搬运或二改任何上述项目的源码与内置预设文本**。
- 同时感谢 **`Tavern-In-AGY`** 带来的本地 Agent 与酒馆联动思路启发。

欢迎试用、审计代码，也欢迎用其他 CLI 工具的佬友基于 MIT 协议魔改适配，有 bug 直接在帖内反馈即可。
