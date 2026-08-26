# auto-jizhang 自动记账

把**微信支付 / 支付宝**每月寄到邮箱的账单，自动 **AI 分类**后写入**飞书多维表格**——全自动个人记账，支持在 AI Agent 中一键安装使用。

```
账单邮件（微信/支付宝每月导出）
        │
        ▼
  自动下载 zip ──► 解压 ──► LLM 逐条分类（DeepSeek-V3）
        │                        │
        ▼                        ▼
  断点续传记录 ◄──────── 写入飞书多维表格
（config.json）          （交易分类/商品说明/金额…）
```

## ✨ 功能特性

- 📧 **全自动**：从邮箱拉取微信 / 支付宝官方账单邮件，无需手动导出文件
- 🤖 **AI 分类**：每笔交易自动归类到 23 个消费分类，并生成一句话商品说明
- 📊 **飞书落地**：写入你自己的飞书多维表格，数据完全归你所有
- 🛡 **三层防重**：断点续传 + 按交易单号查重（写入前查表、重叠账单也不会重复录入）+ 写后读回对账（汇报条数与金额合计）
- 🧪 **零副作用验证**：`--check` 只读自检配置；`--dry-run` 不写表、不调 AI，只读预览查重
- 🤵 **Agent 友好**：CLI 实时输出进度、支持环境变量传密码、提供技能封装与一句话安装文档

## 🚀 快速开始

### 方式一：一句话让任何 AI Agent 安装（推荐）

对 Claude Code、ZCode、Cursor、Codex 等任何能执行命令的 AI Agent 说：

```
帮我安装 auto-jizhang：https://github.com/Guogeda/auto-jizhang/blob/main/INSTALL.md
```

Agent 会按照 [INSTALL.md](INSTALL.md) 自动完成克隆、依赖安装、配置引导和连接自检。

### 方式二：在支持插件市场的 Agent 中一键安装

适用于 Claude Code、ZCode 等：

```
/plugin marketplace add Guogeda/auto-jizhang
/plugin install auto-jizhang@auto-jizhang
```

安装后对 agent 说「帮我录入这个月的账单」即可。

### 方式三：手动运行

```bash
git clone https://github.com/Guogeda/auto-jizhang.git
cd auto-jizhang

python3 -m venv venv
venv/bin/pip install -r requirements.txt

cp config.example.json config.json
# 编辑 config.json，填入你自己的密钥（见下方配置说明）

# 配置自检：只读验证飞书凭据与权限
venv/bin/python run.py --check

# 再用验证模式跑一遍（不写飞书、不调 AI，只读查重预览）
WECHAT_ZIP_PWD=你的账单zip密码 venv/bin/python run.py --dry-run

# 正式录入
WECHAT_ZIP_PWD=你的账单zip密码 venv/bin/python run.py
```

也可以运行图形界面：`venv/bin/python main.py`

## ⚙️ 配置说明（config.json）

| 键 | 说明 | 获取方式 |
|---|---|---|
| `app_id` / `app_secret` | 飞书自建应用凭证 | [飞书开放平台](https://open.feishu.cn/app) 创建应用，开通多维表格 / 电子表格读写权限 |
| `app_token` / `table_id` | 多维表格（主写入目标） | 打开[官方模板](https://my.feishu.cn/wiki/LKd8w2DOYilk2ak8b3bc6RaZncg)→ 右上角「…」→「复制创建副本」，副本 URL 中 `base/` 后字符串 / `table=` 后的 ID |
| `spreadsheet_token` / `sheet_id` | 电子表格（兼容通道） | URL 中 `spreadsheets/` 后字符串 / 工作表 ID |
| `table_colums` | 表头列名映射 | 保持默认；建表需 8 个文本列：交易分类/交易时间/商品说明/支付方式/收\/支/金额/收支说明/交易单号 |
| `siliconflow_api_key` | AI 分类主力通道 | [SiliconFlow](https://siliconflow.cn) 注册获取，默认模型 DeepSeek-V3 |
| `ARK_API_KEY` / `volcengine_model` | AI 分类备用通道 | [火山方舟](https://www.volcengine.com/product/ark)，可留空 |
| `88mail_name` / `88mail_password` | 接收账单的邮箱 | 默认 88 邮箱（imap.88.com）；其他邮箱需改 `core/email_handler.py` |

> `wechat_last_row` / `alipay_last_row` 是运行时自动维护的断点记录，无需手动填写。

**前置动作**：在微信支付 / 支付宝的「账单 → 邮件导出」中，把每月账单寄送到你配置的邮箱；账单 zip 的解压密码见邮件正文。

**飞书权限提示**：应用创建后需发布版本，并把应用（机器人）添加为目标多维表格的协作者，否则写入会报 91403。

## 🔒 隐私与安全

- 账单文件、配置、断点全部保留在本地，`.gitignore` 已排除所有个人数据
- 交易数据只流向两处：**你自己的飞书表格** 和 **你配置的 LLM API**（用于分类），无任何第三方上报
- 解压密码建议用环境变量传入（`WECHAT_ZIP_PWD` / `ALIPAY_ZIP_PWD`），避免留在 shell 历史

## 📁 项目结构

```
run.py                  # CLI 入口（agent / 终端调用）
INSTALL.md              # 一句话安装文档（给任何 AI Agent 执行）
main.py                 # GUI 入口（tkinter）
core/
  email_handler.py      # IMAP 拉取账单邮件
  file_processor.py     # zip 解压（支持加密压缩包）
  bill_processor.py     # 账单解析 + LLM 分类 + 写入
  feishu_api.py         # 飞书开放 API 封装
gui/                    # 图形界面
skills/auto-jizhang/    # Agent 技能封装（SKILL.md）
.claude-plugin/         # 插件市场清单（一键安装）
```

## ❓ FAQ

**Q：为什么要用邮箱收账单？**
微信和支付宝都官方支持把月度账单以加密 zip 发到指定邮箱，这是唯一无需爬虫、合规稳定的自动化获取方式。

**Q：AI 分类会花多少钱？**
一条账单一次调用，DeepSeek-V3 价格下每月几百条账单通常不到几分钱。

**Q：中断了怎么办？**
直接重跑。断点记录了已录入的最后一行，会自动跳过。

**Q：支持其他 LLM 吗？**
代码走 OpenAI 兼容协议，改 `model_config.model` 和 `base_url` 即可（见 `core/bill_processor.py`）。

## 📄 License

[MIT](LICENSE)
