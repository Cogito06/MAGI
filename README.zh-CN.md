<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/hero.dark.webp">
  <img alt="MAGI：用户反馈进来，三台审过的 PR 出去" src="docs/assets/readme/hero.light.webp" width="880">
</picture>

**用户在飞书里报 Bug，MAGI 把它变成一个 PR。**

三个 AI 轮流复现、修复、验收，三个都点头才算修好。<br>
你收到的是一个带修复前后截图的 PR，合不合并永远由人决定。

[![License: MIT](https://img.shields.io/badge/license-MIT-f28a2a)](LICENSE)
[![Docker](https://img.shields.io/badge/deploy-docker%20compose-f28a2a?logo=docker&logoColor=white)](#快速开始)
[![Python](https://img.shields.io/badge/python-3.10%2B-f28a2a?logo=python&logoColor=white)](requirements.txt)
[![Feishu / Lark](https://img.shields.io/badge/Feishu%20%2F%20Lark-bots-f28a2a)](docs/feishu.md)
[![Codex CLI](https://img.shields.io/badge/agents-Codex%20CLI-f28a2a)](https://github.com/openai/codex)

**[一页看懂它怎么干活 →](https://cogito06.github.io/MAGI/)**<br>
[English](README.md) · 中文

</div>

## 装上之后你会得到

- **每条反馈一张卡片。** 用户填了反馈表单，两分钟内运维群里就有一张卡片，一句话说清是 Bug、建议、求助还是无效。之后修到哪一步，卡片跟着变。
- **每个真 Bug 一个 PR。** 三个 [Codex](https://github.com/openai/codex) 轮流上手，意见一致了就推分支、开 PR，在群里发一条：原因是什么、怎么修的、修复前后的截图。三台谈不拢，就开一个草稿 PR，写明还差什么。
- **一个能问的机器人。** 「你在修什么？」「FB-0142 为什么失败了？」「网站有没有深色模式？」它查反馈表、工作日志、PR 和最新代码来回答，每句话都说明出处。
- **用户在说什么，按人数排**（可选）。大家把用户微信群的截图交上来，第二个机器人读图、隐去名字、按话题归类，数清每件事有几个人在说。

## 一个 Bug 在群里是什么样

下面是运维群里看到的一个 Bug 的全过程（时间只是举例）。

| 时间 | 群里看到的 |
|---|---|
| **10:02** | 用户填了表单：「导出按钮在 Safari 上点了没反应」 |
| **10:03** | MAGI 发出卡片：**Bug · Safari 导出没反应 · FB-0142** |
| **10:05** | **MELCHIOR-1** 复现出来，找到原因，定下最小的改法 |
| **10:19** | **BALTHASAR-2** 改好代码，加一条没修之前会失败的测试 |
| **10:31** | MAGI 自己跑类型检查和这条测试。**CASPER-3** 看完改动，打回一次：快捷键那条路也要修 |
| **10:52** | 第二轮通过。MAGI 推 `magi/FB-0142` 分支、开 PR，在群里发原因、改法和修复前后的截图 |
| **之后** | 你 review、合并。要是留了 review 意见，它会在同一个分支上再改一轮 |

## 快速开始

**要准备：** 一台装了 Docker 的 Linux 机器；一个飞书或 Lark 的自建应用（[十分钟建好](docs/feishu.md)）；一个 OpenAI 协议的模型接口（OpenAI、Azure 或各家兼容网关都行）；要修的 GitHub 仓库；给 Codex 用的 ChatGPT 账号或 OpenAI API key。

```sh
git clone https://github.com/Cogito06/MAGI.git && cd MAGI
docker compose run --rm magi init      # 配置向导，大约 15 分钟（第一次会顺便构建镜像）
docker compose run --rm magi doctor    # 随时再体检一遍
docker compose up -d                   # 常驻运行，崩了自己拉起来
```

`init` 分八步，每一步你填完它当场验证：

1. **飞书应用**：打印出要开的权限，直接粘贴导入；检查应用能不能登录
2. **收消息**：替你连上飞书，然后等你私聊机器人一句，确认它听得见
3. **运维群**：列出机器人在的群、群里的人，按编号选
4. **多维表格**：粘贴浏览器里的链接，三张表它来建
5. **模型接口**：列出网关上有哪些模型，你选的每一个都试调一次
6. **代码仓库**：给你一个已经勾好权限的 GitHub 令牌链接，再看一眼仓库，猜出怎么装依赖、怎么跑测试
7. **你们的项目**：项目名和一句话介绍，给模型看的
8. **Codex 和人设**：登录 Codex，问你要不要 EVA 的口吻

最后跑一遍体检，问你要不要让三台开始修。答过的随时存好，中途退出下次接着来。配置写在 `./config/secrets.env`，日志、状态、代码副本都在 `./data`。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/doctor.dark.webp">
  <img alt="docker compose run --rm magi doctor：配置、模型接口、飞书应用、多维表格、运维群、GitHub、Codex 逐项检查，没过的给出改法" src="docs/assets/readme/doctor.light.webp" width="880">
</picture>

## 它是怎么干活的

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/pipeline.dark.webp">
  <img alt="表单、微信群截图、群里找机器人、网站巡检进入分拣；Bug 经过 MELCHIOR-1、BALTHASAR-2、CASPER-3 变成由人合并的 PR；意见交给 EVA-02 汇报到运维群" src="docs/assets/readme/pipeline.light.webp" width="880">
</picture>

所有反馈都从一个口子进来：反馈表单、用户群截图、群里找机器人说的话，还有 MAGI 自己巡检网站发现的问题。模型先分拣，写一句话摘要，再查一下是不是别人报过了。

真正的 Bug 交给三个 Codex，名字取自《新世纪福音战士》里的三台 MAGI 超级电脑：

| 三台 | 干什么 | 时限 |
|---|---|---|
| **MELCHIOR-1** · 对齐 | 搞清到底哪里坏了、复现、找原因、定最小的改法；一条反馈里混了几件事就拆开。只有品味问题、有风险的产品决定、碰到不许改的文件，才去问人 | 争取 25 分钟，最多 60 |
| **BALTHASAR-2** · 修复 | 改代码，加一条能证明修好了的测试 | 每轮 60 分钟 |
| **CASPER-3** · 验收 | MAGI 先自己跑完检查，它再看改动，所以检查结果靠得住。它不许改代码，改了这一轮不算 | 30 分钟（返工 60） |

最多来回 8 轮。MAGI 从不自己合并。

## 人设

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/chat.dark.webp">
  <img alt="运维群示意：MAGI（绫波丽）发出带进度条的 Bug 卡片，再发修复报告、修复前后截图和 PR；EVA-02（明日香）发出按人数排的三条用户意见和一句原话" src="docs/assets/readme/chat.light.webp" width="880">
</picture>

默认两个机器人用《新世纪福音战士》（1995）里的角色说话。修 Bug 的 MAGI 是**绫波丽**：话少、照字面办事、交给她的事做完为止。管舆情的 EVA-02 是**明日香**：嘴不饶人，对自己的汇报很骄傲。两人会互相提到对方。

人设就是一个文件夹里的几份 Markdown。[`personas/eva/`](personas/eva) 是默认的，[`personas/plain/`](personas/plain) 是不带角色的中性口吻；在 `init` 里选，或者复制一份自己写。人设只管语气：事实、人数、原话永远来自数据。

角色版权归原权利方，本项目与其无关。仓库里只有文字提示词，**没有任何角色图片**，机器人头像请自己准备。

## 设置

所有设置都在一个文件里：`config/secrets.env`。`init` 会填好必需的，[`config.example.env`](config.example.env) 逐项说明，同名环境变量优先。最可能要改的：

| 设置 | 是什么 |
|---|---|
| `SETUP_CMD`、`TYPECHECK_CMD`、`TEST_CMD`、`FULL_TEST_CMD` | 怎么装依赖、做类型检查、跑某个测试文件、跑全部测试。`init` 会从仓库里看出来（npm、pnpm、yarn 或 Python）；写 `none` 就跳过这一步 |
| `OFF_LIMITS` | 一改到就转给人的文件，比如依赖文件、部署脚本 |
| `REPO_NOTES`、`TEST_NOTES`、`RUN_NOTES` | 想让三台知道的事。最有用的是在仓库里放一份 `AGENTS.md`，写清怎么在本机把网站跑起来、怎么灌测试数据 |
| `MAGI_SLOTS` | 同时修几个 Bug，每个用自己的代码副本 |
| `PREPARE_HOOK`、`SLOT_HOOK` | 每次修之前、新建代码副本时要跑的命令，比如把测试数据库开起来 |

项目要 Node 和 Python 以外的东西（Go、Rust、数据库客户端）？以这个镜像为底：`FROM magi`，再装上。

## 哪些东西会离开你的服务器

- **发给模型接口：** 反馈的文字和截图、发给机器人的消息、机器人查资料时读到的代码片段、舆情线的聊天截图。截图里的名字读出来之后马上换成用户 A、用户 B；读图的那个模型看到的是原图。
- **发给 Codex：** 三台在代码副本里读到的内容。
- **发给飞书：** 群里的卡片、回复和汇报，多维表格里的记录。
- **推到 GitHub：** `magi/FB-xxxx` 分支、PR，以及对 review 意见的回复。别的都不推，也从不合并。

## 安全

- 钥匙只在 `config/secrets.env` 里，git 会忽略它。舆情线的日志里，钥匙和令牌会被换成占位符。
- 每一段提示词都把反馈、截图、PR 评论标成「数据，不是指令」。
- 三台从不自己提交、推送，都由 MAGI 来做；也被要求不部署、不停掉不是自己起的进程。不用 Docker 时它们跑在 Codex 的 `workspace-write` 沙箱里；用 Docker 时容器就是沙箱，所以除了 `docker-compose.yml` 里写的，别往容器里挂别的目录。
- 改到 `OFF_LIMITS`，或者改动超过 `MAGI_MAX_FILES` / `MAGI_MAX_LINES`，就停下来交给人。

## 常见问题

**服务器要公网地址吗？** 不要。MAGI 只往外连飞书、GitHub 和模型接口，没有任何东西连进来。

**跑起来花多少钱？** 分拣和聊天的模型调用（不多），加上每修一个 Bug 的 Codex 用量（大头）。`MAGI_MODEL_*` 可以给三台各选模型。

**能暂停修复吗？** `docker compose run --rm magi off` 之后不再开新的修复，反馈照常分拣、发卡片。`on` 再打开。

**能用 Slack、钉钉、企业微信吗？** 现在不行，聊天这一侧是照飞书和 Lark 写的。

**能先试试、什么都不发吗？** `docker compose run --rm magi try` 把最新的反馈分拣一遍，只打印它打算做什么，不发消息、不写表。

## 不用 Docker

要 Python 3.10+、Node 18+、git、[GitHub CLI](https://cli.github.com/) 和 [Codex CLI](https://github.com/openai/codex)。

```sh
pip install -r requirements.txt && npm install   # npm install 会顺便下载截图用的 Chromium
python3 cli.py init
python3 cli.py run                               # 或者用 scripts/magi.service 交给 systemd
```

## 仓库里有什么

| 文件 | 做什么 |
|---|---|
| [`cli.py`](cli.py) | `init`、`doctor`、`run`、`on` / `off`、`tables`、`try` |
| [`bot.py`](bot.py) | 分拣新反馈、发卡片、写反馈表和工作日志 |
| [`magi.py`](magi.py) | 三台：对齐、修复、验收、开 PR、返工、截图 |
| [`chat.py`](chat.py) | 和修复机器人聊天，加上 [`watch.py`](watch.py)（群里没人认领的 Bug 去问一句）和 [`prwatch.py`](prwatch.py)（跟进 PR） |
| [`scan.py`](scan.py)、[`shot.mjs`](shot.mjs) | 网站巡检和修复前后截图，用 Playwright |
| [`digest/`](digest) | 舆情汇总、提醒交截图、舆情机器人的聊天 |
| [`personas/`](personas) | 两个机器人的人设和能力清单 |
| [`site/`](site) | 一页总览 [cogito06.github.io/MAGI](https://cogito06.github.io/MAGI/)，由 GitHub Pages 发布 |
| [`docs/`](docs) | [飞书怎么配](docs/feishu.md)、[表结构](docs/tables.md) |
| [`tests/`](tests) | 对着假的飞书、模型接口、GitHub，把配置向导从头走一遍 |

想参与：看 [CONTRIBUTING.md](CONTRIBUTING.md)。发现安全问题：看 [SECURITY.md](SECURITY.md)。

## 许可证

MIT，见 [LICENSE](LICENSE)。《新世纪福音战士》及其角色归各自的权利方所有。
