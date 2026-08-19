# AI 早报（微信碎片 → Obsidian 深挖）

每天 **10:00** 从 GitHub / HN / RSS / HuggingFace / 实验室抽最多 **10 条**（7 新闻 + 3 GitHub 热榜），写成**一条**微信消息。你回 `深挖 3` / `弃 2` / `留 1`，电脑把深挖页写进 Obsidian。

不够 10 条就少推，不凑数。某源没更新就空着。arXiv 默认关着（周末常没稿），要开把 `sources.arxiv` 改成 `true`。

## 你需要做的

1. **DeepSeek Key**  
   编辑 `config.yaml` 的 `llm.api_key`，或设环境变量 `DEEPSEEK_API_KEY`。不填也能跑，早报用原文摘要，深挖笔记会留下占位。

2. **Wechatian**  
   在 `D:\Obsidian\Vault` 里装 [Wechatian](https://community.obsidian.md/plugins/wechatian)，扫码，通讯录出现 AI 好友后**先给它发一句「在」**。Obsidian 开机自启并打开这个库。

3. **定时**（已挂任务计划 `AI-HEADLINE-daily`）  
   每天 10:00 跑 `run_daily.ps1`（插电睡眠可唤醒；错过则开机补跑）。听回复会在后台另开 `watch.py`。手动救活监听用 `run_watch.ps1`。

## 目录

| 路径 | 内容 |
| --- | --- |
| `D:\Obsidian\Vault\AI-HEADLINE\雷达\YYYY-MM-DD.md` | 当日清单 |
| `D:\Obsidian\Vault\AI-HEADLINE\深挖\` | 一页一条深挖 |
| `D:\Obsidian\Vault\Wechatian\outbox\` | 要发给微信的文件 |
| `D:\Obsidian\Vault\Wechatian\YYYY-MM-DD.md` | 插件写入的对话（你来回的指令） |

## 本地跑一次

```powershell
cd D:\AI-HEADLINE
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py --dry-run
```

`--dry-run`：写雷达，不往微信发件箱丢文件。确认文案后再去掉这个参数。今天已推过还要再发，加 `--force`。

监听回复：

```powershell
python watch.py --once      # 扫一轮
python watch.py             # 盯到 23:59
```

微信回复格式：`深挖 3 关注本地部署` / `弃 2` / `留 1`。没回的编号视为留。

## 采集

时间窗是最近 48 小时，不是「发布日等于今天」。官方 changelog（Cursor 等）放宽到 72 小时。GitHub 热榜要命中关注词且今日 star ≥ 400；连续 3 天霸榜会降权。头条按热度，其余按发布时间从新到旧编号。
