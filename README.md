# Any Router 多账号自动签到

推荐搭配使用[Auo](https://github.com/millylee/auo)，支持任意 Claude Code Token 切换的工具。

**维护开源不易，如果本项目帮助到了你，请帮忙点个 Star，谢谢!**

用于 Claude Code 中转站 Any Router 多账号每日签到，一次 $25，限时注册即送 100 美金，[点击这里注册](https://anyrouter.top/register?aff=gSsN)。业界良心，支持 Claude Code 百万上下文（使用 `/model sonnet[1m]` 开启），`gemini-2.5-pro` 模型。

## 功能特性

- ✅ 单个/多账号自动签到
- ✅ 多种机器人通知（可选）
- ✅ 支持面板访问令牌（`nap_`）

## 使用方法

### 1. Fork 本仓库

点击右上角的 "Fork" 按钮，将本仓库 fork 到你的账户。

### 2. 创建面板访问令牌

登录 AnyRouter，在「安全与访问 → 访问令牌」创建以 `nap_` 开头的令牌。勾选「钱包 → 查看、编辑」用于查询签到状态和提交签到。需要在通知里显示余额时，再勾选「个人资料 → 查看」。

### 3. 设置 GitHub Environment Secret

1. 在你 fork 的仓库中，点击 "Settings" 选项卡
2. 在左侧菜单中找到 "Environments" -> "New environment"
3. 新建一个名为 `production` 的环境
4. 点击新建的 `production` 环境进入环境配置页
5. 单账号添加 `ANYROUTER_ACCESS_TOKEN`，值为完整的 `nap_` 令牌。配置后 Action 使用该账号签到。
6. 如需 Bark 通知，在同一环境设置 `BARK_URL`，填入完整推送地址。

### 4. 多账号配置格式

多账号将以下 JSON 写入 `ANYROUTER_ACCOUNTS`，并留空 `ANYROUTER_ACCESS_TOKEN`。

```json
[
  {
    "access_token": "nap_example1"
  },
  {
    "access_token": "nap_example2"
  }
]
```

兼容已有 Cookie 配置。旧版账号可继续在 `ANYROUTER_ACCOUNTS` 中配置 `cookies` 和 `api_user`，已有 `new_api_refresh` 配置也可以继续使用。

### 5. 启用 GitHub Actions

1. 在你的仓库中，点击 "Actions" 选项卡
2. 如果提示启用 Actions，请点击启用
3. 找到 "AnyRouter 自动签到" workflow
4. 点击 "Enable workflow"

### 6. 测试运行

你可以手动触发一次签到来测试：

1. 在 "Actions" 选项卡中，点击 "AnyRouter 自动签到"
2. 点击 "Run workflow" 按钮
3. 确认运行

![运行结果](./assets/check-in.png)

## 执行时间

- 脚本每6小时执行一次（1. action 无法准确触发，基本延时 1~1.5h；2. 目前观测到 anyrouter 的签到是每 24h 而不是零点就可签到）
- 你也可以随时手动触发签到

## 注意事项

- 可以在 Actions 页面查看详细的运行日志
- 支持部分账号失败，只要有账号成功签到，整个任务就不会失败
- 使用面板令牌时，今日已签到会计为成功，脚本会跳过提交并发送结果通知。
- 请求 200，但出现 Error 1040（08004）：Too many connections，官方数据库问题，目前已修复，但遇到几次了，详见 [#7](https://github.com/millylee/anyrouter-check-in/issues/7)

## 开启通知

脚本支持多种通知方式，可以通过配置以下环境变量开启，如果 `webhook` 有要求安全设置，例如钉钉，可以在新建机器人时选择自定义关键词，填写 `AnyRouter`。

### Bark 通知
- `BARK_URL`: Bark App 中复制的完整推送地址，例如 `https://api.day.app/your_key`

### 邮箱通知（仅保留实现）
签到主流程不再调用邮箱通知，以下配置仅供单独调用 `send_email` 时使用：

- `EMAIL_USER`: 发件人邮箱地址
- `EMAIL_PASS`: 发件人邮箱密码/授权码
- `EMAIL_TO`: 收件人邮箱地址

### 钉钉机器人
- `DINGDING_WEBHOOK`: 钉钉机器人的 Webhook 地址

### 飞书机器人
- `FEISHU_WEBHOOK`: 飞书机器人的 Webhook 地址

### 企业微信机器人
- `WEIXIN_WEBHOOK`: 企业微信机器人的 Webhook 地址

### PushPlus 推送
- `PUSHPLUS_TOKEN`: PushPlus 的 Token

### Server酱
- `SERVERPUSHKEY`: Server酱的 SendKey

配置步骤：
1. 在仓库的 Settings -> Environments -> production -> Environment secrets 中添加上述环境变量
2. 每个通知方式都是独立的，可以只配置你需要的推送方式
3. 如果某个通知方式配置不正确或未配置，脚本会自动跳过该通知方式

## 故障排除

- `HTTP 401` 通常表示凭据无效或已过期，检查当前配置的令牌或 Cookie。
- `HTTP 403` 时核对令牌的权限。若只有余额不可用，确认是否授予「个人资料 → 查看」。
- 收到 HTML 或边缘层错误时，查看 Actions 日志确认请求结果。HTTP 200 的 HTML 响应不会计入成功。

## 本地开发环境设置

如果你需要在本地测试或开发，请按照以下步骤设置：

```bash
# 安装所有依赖
uv sync --dev

# 使用 Cookie 配置时安装 Playwright 浏览器
playwright install chromium

# 激活uv环境
source .venv/bin/activate
# 按 .env.example 创建 .env
uv run checkin.py
```

## 测试

```bash
uv sync --dev

# 运行测试
uv run pytest tests/
```

## 免责声明

本脚本仅用于学习和研究目的，使用前请确保遵守相关网站的使用条款.
