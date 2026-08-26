# auto-jizhang 安装指南（供 AI Agent 执行）

> **本文档的用途**：用户对 AI Agent 说「帮我安装 auto-jizhang」并附上本链接时，Agent 按本文档完成安装与配置。
> 执行约定：能自动完成的步骤直接做；需要用户提供信息时，把「第 3 步」的清单**一次性**发给用户集中收集；遇到本文档未覆盖的报错，先查「常见失败」再向用户反馈。

## 项目是什么

[auto-jizhang](https://github.com/Guogeda/auto-jizhang)：把微信支付 / 支付宝每月寄到邮箱的账单，自动 AI 分类后写入用户自己的飞书多维表格。核心入口是 CLI（`run.py`），安装完成后用户可以说「帮我录入账单」让你执行它。

## 第 1 步：克隆仓库并安装依赖

```bash
git clone https://github.com/Guogeda/auto-jizhang.git
cd auto-jizhang
python3 -m venv venv
venv/bin/pip install -r requirements.txt
```

- 需要 Python ≥ 3.9（`python3 --version` 检查）
- 克隆位置默认当前目录；用户指定过位置则用用户的
- pip 慢/超时时可追加国内镜像：`-i https://pypi.tuna.tsinghua.edu.cn/simple`

## 第 2 步：生成配置文件

```bash
cp config.example.json config.json
```

`config.json` 是唯一的本地配置（已被 `.gitignore` 排除，绝不提交、不外传、不向用户以外的人展示）。

## 第 3 步：向用户收集凭据（一次性集中询问）

向用户发送下面这份清单，请用户按项回复（可直接粘贴值，也可以让用户自己编辑 `config.json`）：

```
请提供以下 5 项信息完成 auto-jizhang 配置：

1. 飞书 app_id / app_secret
   获取：https://open.feishu.cn/app 创建「企业自建应用」，
   在 凭证与基础信息 页可看到（同时请在该应用开通「多维表格」「电子表格」读写权限并创建版本发布）

2. 多维表格 app_token / table_id
   获取：打开官方模板（需登录飞书账号）：
   https://my.feishu.cn/wiki/LKd8w2DOYilk2ak8b3bc6RaZncg
   点击页面上的「使用该模板」按钮，一键保存到自己的飞书；
   打开后把浏览器地址栏链接发给 Agent，
   由 Agent 解析出 base/ 后的 app_token 和 table= 后的 table_id

3. SiliconFlow API Key（用于 AI 分类）
   获取：https://siliconflow.cn 注册后在 API 密钥页创建（火山方舟 Key 为备用，可不填）

4. 接收账单的邮箱账号与密码/授权码（88mail_name / 88mail_password）
   注意：默认使用 88 邮箱（imap.88.com）；用其他邮箱需要改 core/email_handler.py 中的 IMAP 服务器地址

5. （可选）飞书电子表格 spreadsheet_token / sheet_id（兼容写入通道，可不填）
```

同时提醒用户两件事：

- **建表**：推荐直接点击上面模板页的「使用该模板」按钮，模板已建好全部 8 列与视图，开箱即用；若不用模板手动建表，需 8 个文本列（顺序一致）：`交易分类、交易时间、商品说明、支付方式、收/支、金额、收支说明、交易单号`
- **授权应用**：把创建的飞书应用（机器人）添加为该多维表格的**协作者**（表格右上角「…」→ 添加文档应用），否则写入会报 91403
- **账单订阅**：在微信支付 / 支付宝的「账单 → 邮件导出」中设置把月度账单寄送到第 4 项的邮箱

用户回复后，把各项填入 `config.json` 对应键（`table_colums`、`model_config` 保持模板默认即可）。

## 第 4 步：配置自检（验收标准）

```bash
venv/bin/python run.py --check
```

- 输出 `[check] ✓ 飞书连接正常：表中共 N 条记录...` → 安装成功，进入第 5 步
- 报错 → 按「常见失败」排查，修复后重跑本步

## 第 5 步：验证录入链路（有账单文件时）

若用户邮箱里已有账单邮件或本地已有账单 zip：

```bash
WECHAT_ZIP_PWD=解压密码 venv/bin/python run.py
```

dry-run 可零副作用预览（不写表、不调 AI，但会只读查重）：

```bash
WECHAT_ZIP_PWD=1 venv/bin/python run.py --dry-run
```

没有账单文件也没关系——`--check` 通过即视为安装完成，等月初账单邮件到达后首次运行。

## 第 6 步：告知用户日常用法

安装完成后，向用户发送：

```
✅ auto-jizhang 安装完成！
日常记账只需对我说「帮我录入账单」，或自己运行：
  WECHAT_ZIP_PWD=微信账单zip密码 venv/bin/python run.py          # 只录微信
  WECHAT_ZIP_PWD=xx ALIPAY_ZIP_PWD=xx venv/bin/python run.py    # 微信+支付宝
支持断点续传、按交易单号查重、写后读回对账，重复运行不会重复记账。
账单 zip 解压密码在账单邮件正文中查看。
```

之后用户说「录入账单」时：在项目目录执行上面的命令（密码通过环境变量传，**不要**写进命令行历史），把 `[进度]` 和最后的对账结果汇报给用户。

## 安全红线

- `config.json` 含全部密钥：不提交、不粘贴到任何外部服务、不整文件输出给第三方
- 账单 zip 解压密码用环境变量传入（`WECHAT_ZIP_PWD` / `ALIPAY_ZIP_PWD`）
- 对用户的飞书表格只做**追加写入**，绝不删除或修改已有记录

## 常见失败

| 现象 | 原因与处理 |
|---|---|
| `--check` 报 91403 / 无权限 | 应用未加为表格协作者，或未发布版本 |
| `--check` 报 token/99991663 反复失败 | app_id/app_secret 有误，或应用未开通 bitable 权限 |
| 邮箱登录失败 | IMAP 密码应为授权码而非登录密码；非 88 邮箱需改 `core/email_handler.py` 的 IMAP 地址 |
| `未找到微信账单 xlsx 文件` | 本地 `微信账单/` 目录还没有解压出的账单，属正常（等账单邮件到达） |
| pip 安装失败 | Python 版本过低（需 ≥3.9）或网络问题，换国内镜像 |
| AI 分类超时 | 直接重跑，断点会跳过已录入记录 |
