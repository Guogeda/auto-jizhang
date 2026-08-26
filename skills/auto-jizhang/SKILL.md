---
name: auto-jizhang
description: 微信/支付宝账单自动记账。当用户提到记账、录入账单、同步微信或支付宝账单到飞书、导入消费记录、处理账单邮件时使用。流程：从邮箱下载账单 -> AI 分类 -> 写入飞书多维表格，支持断点续传。
---

# auto-jizhang 自动记账

把微信支付 / 支付宝每月寄送到邮箱的账单，自动 AI 分类后写入飞书多维表格（Bitable），实现全自动个人记账。

- **入口 CLI**：项目根目录的 `run.py`（无 GUI，专为终端 / agent 调用设计）
- **三层防重**：断点续传（`wechat_last_row` / `alipay_last_row`）+ 写入前按交易单号查重（重叠账单也不会重复录入）+ 写后读回对账（汇报条数与金额合计）
- **验证模式**：`--check` 只读自检飞书凭据；`--dry-run` 不写表、不调 AI，只读查重预览

## 首次配置（必做）

按顺序引导用户完成，全程只写入本地 `config.json`：

1. **检查环境**：确认项目根目录存在 `config.json`。不存在则从 `config.example.json` 复制一份再填写。
2. **安装依赖**：`python3 -m venv venv && venv/bin/pip install -r requirements.txt`
3. **创建飞书自建应用**：到 [开放平台](https://open.feishu.cn/app) 创建企业自建应用，拿到 `app_id` / `app_secret`，并开通「多维表格」「电子表格」读写权限（bitable:app、sheets:wps）。
4. **创建目标表格**：
   - 引导用户打开官方模板 https://my.feishu.cn/wiki/LKd8w2DOYilk2ak8b3bc6RaZncg（需登录飞书），点击页面上的「使用该模板」按钮一键保存到自己的飞书。模板已建好全部 8 列（含交易单号，用于全局查重），开箱即用
   - 让用户把生成表格的浏览器地址栏链接发回来，解析出 `base/` 后的 `app_token` 和 `table=` 后的 `table_id` 填入 config.json（用户坚持手动建表时，按 `table_colums` 建 8 个同名文本列，顺序一致）
   - 再建一个**电子表格**（可选通道），URL 中 `spreadsheets/` 后面的字符串填 `spreadsheet_token`，工作表 ID 填 `sheet_id`
   - 把飞书应用（机器人）添加为该多维表格**协作者**，并发布应用版本，否则写入报 91403
5. **AI 分类通道**：注册 [SiliconFlow](https://siliconflow.cn) 获取 API Key 填入 `siliconflow_api_key`（主力，默认用 DeepSeek-V3）；火山方舟 Key 为备用，可留空。
6. **收件邮箱**：`88mail_name` / `88mail_password` 填接收账单邮件的邮箱（默认 imap.88.com，用其他邮箱需改 `core/email_handler.py` 中的 IMAP 地址）。用户需在微信支付 / 支付宝中申请「邮件账单」寄送到该邮箱。
7. **验证配置**：运行 dry-run 确认链路正常（见下），通过后让用户真实跑一次。

## 日常使用

账单 zip 解压密码通过环境变量传入，避免出现在命令行历史：

```bash
WECHAT_ZIP_PWD=解压密码 venv/bin/python run.py                # 只处理微信
WECHAT_ZIP_PWD=123456 ALIPAY_ZIP_PWD=654321 venv/bin/python run.py   # 双平台
venv/bin/python run.py --wechat-pwd 123456 --skip-download    # 本地已有 zip
```

**首次配置完成或配置变更后，必须先自检再 dry-run：**

```bash
venv/bin/python run.py --check                     # 只读验证飞书凭据与权限
WECHAT_ZIP_PWD=1 venv/bin/python run.py --dry-run  # 零写入预览（含只读查重）
```

`--check` 通过即视为配置有效；dry-run 会清空断点做全量模拟（不写飞书、不调 AI、不影响真实进度），用于验证解析与列映射。

## 注意事项

- 解压密码：微信账单 zip 密码见账单邮件正文（身份证后缀等），支付宝同理；永远不要把密码写进命令行参数或 shell 历史，优先环境变量
- `config.json` 含全部密钥，已列入 `.gitignore`，绝不能提交或粘贴到任何外部位置
- 输出中的 `[进度]` 行是节流进度（每 10%），`[dry-run]` 行是模拟结果
- 若飞书写入报权限错误：检查应用是否已发布版本、是否已加入多维表格的协作者（需把应用以机器人身份添加为文档协作者）
- 常见失败：邮箱连不上（IMAP 授权码错误）、飞书 91403（应用无表格权限）、AI 分类超时（重跑即可，断点会跳过已录入记录）
