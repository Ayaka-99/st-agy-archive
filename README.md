# st-agy-archive · SillyTavern × Antigravity CLI 零 RPM 剧情总结工具（黑曜石档案馆）

> **开源协议**：MIT License（完整无混淆源码公开，欢迎自由审计与二改适配其他 CLI）  
> **安全与网络隐私声明**：前端扩展 **0 外部网络请求**，不收集任何聊天数据或遥测信息；后端仅在本地读写你自己的 SillyTavern 目录，并调用你本机已配置的 `agy`（Antigravity CLI）。

## 做这个工具的初衷

在 SillyTavern 里使用传统剧情数据库扩展时，每次自动总结往往需要连续发出多次 API 请求，非常容易撞上中转/官方接口的 RPM 限制，打断正常游玩体验。

为了解决这个问题，我基于社区已有的 `TavernDB-ACU-*` 世界书条目格式与 `RUBY Analyzer` 边界协议，从零写了一套**完全不走酒馆 API、0 RPM 消耗**的本地增量总结方案：

- **0 Token 本地监听**：纯 Python 轮询本机 `chats/*/*.jsonl` 文件变化，空闲待机不消耗任何模型额度。
- **独立 Agent 增量总结**：每新增满设定楼层（默认「满 5 留 1」，留出最新 1 楼方便刷回复）自动唤醒本地 Antigravity CLI 总结增量剧情，直接写入世界书并在写入前自动备份。
- **无痛缓存同步 + 黑曜石档案馆 UI**：自带轻量级 SillyTavern 前端扩展，支持发送前自动清缓存重载世界书、原生 `toastr` 进度提醒、移动端友好的可拖拽环形进度悬浮球与底部抽屉面板（查看本局角色/编年史、手动一键补完、在线暂停或调整每 N 留 K 门槛）。
- **开箱即用 + 格式兼容**：
  - 未安装任何其他数据库扩展时，自动启用本仓库原创的 MIT 4 表精简模板（`当前局势与核心设定` / `人物档案` / `关键物品与约定` / `剧情编年史`）。
  - 如果你本机已经有自己配置的模板或兼容 `TavernDB-ACU-*` 的既有聊天世界书，会自动识别并沿用你的表结构，不会破坏既有非 ACU 条目（如 RUBY 剧情分析条目）。
  - 自动检测聊天语言（简中 / 繁中 / 英文），机械拦截简中聊天混入繁体字的问题。

---

## 环境前提（请先确认）

本方案最初是针对**「把 SillyTavern 和 Antigravity CLI (`agy`) 一起部署在 Linux VPS 上、手机远程连过去玩」**这种偏小众的云端自托管环境写的；当然如果你是在本机 Linux / macOS / Windows WSL2 上跑酒馆，同样适用：

1. **SillyTavern**：VPS 或本机磁盘可直接访问的部署环境（Linux / macOS，Windows 建议 WSL2）。
2. **Python 3.10+**（纯标准库，无需额外 `pip install`）。
3. **Antigravity CLI (`agy`)**：与酒馆在同一台 VPS / 主机上完成登录，可在命令行运行 `agy -p ...`。
   > **使用其他 CLI 的玩家**：核心世界书读写逻辑（`st_memory_tool.py`）与前端 UI（`extension/`）完全独立于具体 CLI。本项目采用 MIT 协议，把 `skill/scripts/st_memory_watcher.py` 中 `trigger_agy_summary()` 里的 10 行命令替换成你自己的 CLI 即可快速适配。

---

## 安全核查与第三方域名披露

按社区规范明确披露全部网络与文件行为：

| 模块 | 网络行为 | 本地文件访问范围 |
| :--- | :--- | :--- |
| 前端扩展 (`extension/`) | **无任何第三方外部请求域名**。仅请求本机同源相对路径 `sync-state.json`、`dashboard-state.json`，以及调用酒馆原生 `saveSettingsDebounced()`。 | 无直接磁盘访问，通过酒馆原生设置接口写入 `extension_settings.agy_memory_sync` 控制指令。 |
| 后端脚本 (`skill/scripts/`) | 不连接任何自定义服务器、无遥测/埋点。仅在你设定的触发条件满足时调用本机 `agy` CLI。 | 读写指定 `--st-root` 下的 `data/<user>/chats/`、`worlds/`（含 `.agy-backups/` 备份）、`settings.json`，以及写入扩展目录下的 `sync-state.json` / `dashboard-state.json`。 |

---

## 目录结构

```text
st-agy-archive/
├── LICENSE                             # MIT 开源协议
├── README.md                           # 本说明文档
├── DISCORD_POST.md                     # 社区发帖模板
├── install.sh                          # 一键安装脚本
├── extension/                          # SillyTavern 第三方扩展（完整源码，无混淆）
│   ├── manifest.json
│   ├── index.js                        # 世界书缓存同步 + RUBY 边界写入 + toastr 提醒
│   ├── ui.js                           # 黑曜石档案馆悬浮球 + 底部抽屉面板
│   ├── style.css                       # 暗黑黑曜石与流沙金样式（含移动端适配）
│   ├── sync-state.json                 # 空初始状态
│   └── dashboard-state.json            # 空初始状态
└── skill/                              # Antigravity Skill 与本地 Python 工具链
    ├── SKILL.md
    └── scripts/
        ├── st_memory_tool.py           # 聊天检查、增量写入、原子备份、简繁校验、RUBY 兼容
        ├── st_memory_watcher.py        # 0 Token 后台轮询与面板状态发布器
        ├── test_st_memory_tool.py      # 独立单元测试
        └── test_st_memory_watcher.py   # 后台监控与遥控通道单元测试
```

---

## 快速安装

### 1. 一键安装扩展与 Skill

```bash
git clone https://github.com/Ayaka-99/st-agy-archive.git
cd st-agy-archive
chmod +x install.sh
./install.sh --st-root /你的/SillyTavern路径
```

如果不传 `--st-root`，默认安装到 `~/SillyTavern`（也可通过环境变量 `ST_ROOT` 指定）。

### 2. 在酒馆启用扩展

刷新 SillyTavern 页面，进入「扩展」确认 **`AGY 记忆世界书同步（黑曜石档案馆）`** 已启用。页面左侧会出现黑曜石环形悬浮球（可长按拖拽贴边）。

### 3. 启动 0 Token 后台监控

直接运行（或使用 `pm2` / `systemd` / `tmux` 常驻）：

```bash
# 直接测试运行（默认每新增 5 楼触发、留最后 1 楼不锁死）
python3 ~/.gemini/config/skills/st-memory-summarizer/scripts/st_memory_watcher.py \
  --st-root ~/SillyTavern \
  --every 5 \
  --keep-tail 1 \
  --model gemini-4-neon-low

# 如已安装 pm2，可后台守护运行
pm2 start ~/.gemini/config/skills/st-memory-summarizer/scripts/st_memory_watcher.py \
  --name st-memory-watcher \
  --interpreter python3 -- \
  --st-root ~/SillyTavern --every 5 --keep-tail 1 --model gemini-4-neon-low
pm2 save
```

> **防误触发保护**：首次启动时，Watcher 会自动记录所有既有聊天的当前楼层基线，**不会**把旧聊天全部重跑一遍；只有你之后继续聊的新楼层，或在悬浮球抽屉里主动点击「立即总结本局 / 补完」，才会触发总结。

### 4. 运行自带单元测试（验证环境）

```bash
python3 -m unittest discover -s skill/scripts -p "test_*.py" -v
```

---

## 致谢与版权声明

- 本项目全部前后端代码均为原创，采用 **MIT License** 开源。
- **格式兼容致谢**：感谢《龙血玄黄·数据库》确立的 `TavernDB-ACU-*` 世界书结构规范与《RUBY Analyzer》的 `shujuku` 边界读取接口，本项目在**不含任何其源码与内置预设文本**的前提下，实现了与之互操作的世界书读写兼容；同时感谢 `Tavern-In-AGY` 带来的 Agent 联动思路启发。
