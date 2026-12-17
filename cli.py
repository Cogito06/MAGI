#!/usr/bin/env python3
"""MAGI 的总开关。

  init     配置向导：一步步带你接好飞书、多维表格、模型、GitHub、Codex，每一步当场验证
  doctor   体检：逐项检查，没过的告诉你怎么改
  run      常驻运行（Docker 里就是 docker compose up -d）
  on/off   打开 / 关掉三台（关掉时照常分拣、发卡片，只是不动手修）
  tables   在多维表格里建好三张表（init 里已经包含）
  try      试跑一次分拣：只打印，不发消息、不写表

不用 Docker：python3 cli.py init。用 Docker：docker compose run --rm magi init。
"""
import getpass
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import config  # noqa: E402

PY = sys.executable
ON = config.DATA / "magi.on"
IN_DOCKER = Path("/.dockerenv").exists()
CMD = "docker compose run --rm magi" if IN_DOCKER else "python3 cli.py"
CODEX_LOGIN = ("docker compose run --rm magi " if IN_DOCKER else "") + "codex login --device-auth"

# 修复机器人要开的飞书权限（应用身份）。飞书后台「权限管理 → 批量导入」可以直接粘贴下面打印出来的 JSON
SCOPES = [
    "im:message",                        # 收发单聊、群聊消息
    "im:message:send_as_bot",            # 以机器人身份发消息
    "im:message:readonly",               # 读消息（看卡片下面大家说了什么）
    "im:message:update",                 # 更新卡片上的进度
    "im:message.p2p_msg:readonly",       # 收到私聊
    "im:message.group_at_msg:readonly",  # 收到群里 @ 它的消息
    "im:message.group_msg",              # 读群里所有消息（发现没人认领的 Bug）。敏感权限，要管理员审批
    "im:resource",                       # 上传、下载消息里的图片
    "im:chat:readonly",                  # 看自己在哪些群、群里有谁
    "bitable:app",                       # 读写多维表格，含表里的截图附件
]
# 舆情机器人（可选的第二个应用）只要收发消息
DIGEST_SCOPES = ["im:message", "im:message:send_as_bot", "im:message.p2p_msg:readonly",
                 "im:message.group_at_msg:readonly", "im:resource"]


# ================================================================ 输出

COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
if COLOR and os.name == "nt":
    os.system("")  # 让 Windows 终端认 ANSI 颜色


def paint(code, s):
    return f"\033[{code}m{s}\033[0m" if COLOR else s


ORANGE, GREEN, RED, GREY, BOLD = "38;5;208", "32", "31", "90", "1"


def say(msg=""):
    print(msg, flush=True)


def good(s):
    say(f"  {paint(GREEN, '✓')} {s}")


def bad(s, fix=""):
    say(f"  {paint(RED, '✗')} {s}" + (f"\n      {paint(GREY, '→')} {fix}" if fix else ""))


def warn(s, fix=""):
    say(f"  {paint(ORANGE, '!')} {s}" + (f"\n      {paint(GREY, '→')} {fix}" if fix else ""))


def step(n, total, title, why=""):
    say("\n" + paint(ORANGE, f"━━ {n}/{total} ") + paint(BOLD, title))
    if why:
        say(paint(GREY, "   " + why))


def banner():
    say(paint(ORANGE, "\n  ▲ MAGI") + paint(GREY, "  MELCHIOR-1 · BALTHASAR-2 · CASPER-3"))
    say(paint(ORANGE, "  ▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚▚"))


def ask(prompt, default="", secret=False, required=False, check=None):
    """问一句。回车用默认值；secret 的不回显。check(v) 返回错误说明就重问。"""
    shown = ("已填，回车不改" if default else "") if secret else default
    while True:
        q = f"  {prompt}" + (paint(GREY, f" [{shown}]") if shown else "") + "："
        v = ((getpass.getpass(q) if secret else input(q)).strip()) or default
        if not v and required:
            say(paint(RED, "    这一项必填。"))
            continue
        err = check(v) if (check and v) else ""
        if err:
            say(paint(RED, f"    {err}"))
            continue
        return v


def yes(prompt, default=True):
    v = input(f"  {prompt} " + paint(GREY, "[Y/n]" if default else "[y/N]") + "：").strip().lower()
    return default if not v else v in ("y", "yes", "是", "好", "要")


def pick(items, label, allow_skip=True):
    """列出来让人选一个，返回选中的那项；回车跳过返回 None。"""
    for i, (name, _) in enumerate(items, 1):
        say(f"    {paint(ORANGE, str(i))}. {name}")
    while True:
        v = input(f"  {label}（填编号" + ("，回车跳过" if allow_skip else "") + "）：").strip()
        if not v and allow_skip:
            return None
        if v.isdigit() and 1 <= int(v) <= len(items):
            return items[int(v) - 1][1]
        say(paint(RED, "    填上面的编号。"))


# ================================================================ 各种连接（init 和 doctor 共用）

def http_json(method, url, body=None, headers=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"content-type": "application/json", "user-agent": "magi-cli", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


class FeishuError(Exception):
    """飞书返回的错误。缺权限时飞书会给一个申请链接，这里把它拿出来。"""

    def __init__(self, code, msg):
        self.code, self.msg = code, msg or ""
        m = re.search(r"https://open\.(?:feishu\.cn|larksuite\.com)/app/[^\s，。)）\]]+", self.msg)
        self.link = m.group(0) if m else ""
        s = re.search(r"\[([a-z][a-z:._, \-]+)\]", self.msg)
        self.scopes = s.group(1) if s else ""
        super().__init__(f"{code} {self.msg[:200]}")

    def hint(self):
        if self.link:
            return f"应用还没开通权限（{self.scopes}）。打开这个链接开通，再发布一个新版本：{self.link}"
        if self.code in (91402, 1254040, 1254004, 1254005):
            return "这个多维表格找不到，检查链接"
        if self.code in (91403, 1254302, 1254303, 1254006):
            return "应用还没加进这个多维表格：表格右上角「…」→「更多」→「添加文档应用」，选你的应用，给「可编辑」"
        if self.code in (10003, 10014, 99991663, 99991664):
            return "App ID 或 App Secret 不对，到飞书开放平台「凭证与基础信息」里复制"
        return f"飞书说：{self.msg[:200]}"


class Feishu:
    def __init__(self, api, app_id, secret):
        self.api = api.rstrip("/")
        r = self.call("POST", "/auth/v3/tenant_access_token/internal", {"app_id": app_id, "app_secret": secret})
        self.token = r["tenant_access_token"]

    def call(self, method, path, body=None):
        headers = {"Authorization": "Bearer " + self.token} if getattr(self, "token", "") else {}
        try:
            r = http_json(method, self.api + path, body, headers)
        except urllib.error.HTTPError as e:
            try:
                r = json.loads(e.read().decode() or "{}")
            except ValueError:
                raise FeishuError(e.code, f"HTTP {e.code}")
        if r.get("code"):
            raise FeishuError(r.get("code"), r.get("msg", ""))
        return r

    def get(self, path):
        return self.call("GET", path).get("data") or {}

    def bot_name(self):
        """应用在飞书里的名字；没开机器人能力会报错。"""
        return (self.call("GET", "/bot/v3/info").get("bot") or {}).get("app_name", "")

    def chats(self):
        return self.get("/im/v1/chats?page_size=100").get("items", [])

    def members(self, chat_id):
        return self.get(f"/im/v1/chats/{chat_id}/members?page_size=100").get("items", [])

    def tables(self, base):
        return self.get(f"/bitable/v1/apps/{base}/tables?page_size=100").get("items", [])

    def fields(self, base, table):
        return [f["field_name"] for f in self.get(f"/bitable/v1/apps/{base}/tables/{table}/fields?page_size=100").get("items", [])]


def parse_base(s):
    """多维表格的链接或 app_token → (租户网址, app_token)。"""
    s = s.strip()
    m = re.match(r"(https?://[^/\s]+)/base/([A-Za-z0-9]+)", s)
    if m:
        return m.group(1), m.group(2)
    if re.fullmatch(r"[A-Za-z0-9]{10,}", s):
        return "", s
    return None


def parse_repo(s):
    s = s.strip()
    m = (re.search(r"github\.com[:/]([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", s)
         or re.fullmatch(r"([\w.-]+)/([\w.-]+)", s))
    return f"{m.group(1)}/{m.group(2)}" if m else ""


def llm_error(e):
    if isinstance(e, urllib.error.HTTPError):
        try:
            body = json.loads(e.read().decode() or "{}")
            msg = (body.get("error") or {}).get("message") or body.get("message") or ""
        except ValueError:
            msg = ""
        why = {401: "钥匙不对", 403: "钥匙没有这个模型的权限", 404: "地址不对，或者网关上没有这个模型",
               429: "被限流或余额不够"}.get(e.code, "")
        return f"HTTP {e.code} {why} {msg[:160]}".strip()
    if isinstance(e, urllib.error.URLError):
        return f"连不上：{e.reason}"
    return f"{type(e).__name__} {str(e)[:160]}"


def llm_models(url, key):
    try:
        r = http_json("GET", url.rstrip("/") + "/models", headers={"authorization": "Bearer " + key}, timeout=20)
        return sorted(x.get("id", "") for x in r.get("data", []) if x.get("id"))
    except Exception:
        return []


def llm_ping(url, key, model):
    """调一次最小的对话，能用返回空，不能用返回原因。"""
    try:
        r = http_json("POST", url.rstrip("/") + "/chat/completions",
                      {"model": model, "max_tokens": 5, "messages": [{"role": "user", "content": "回复 ok"}]},
                      {"authorization": "Bearer " + key}, timeout=90)
        r["choices"][0]["message"]
        return ""
    except Exception as e:
        return llm_error(e)


def github(path, token=""):
    """GitHub API：有令牌用令牌，没有就借 gh 登录的账号。"""
    if not token and not shutil.which("gh"):
        raise RuntimeError("没填令牌，这台机器上也没有 gh。填一个令牌就行")
    if token:
        return http_json("GET", os.environ.get("MAGI_GITHUB_API", "https://api.github.com").rstrip("/") + "/" + path,
                         headers={"authorization": "Bearer " + token, "accept": "application/vnd.github+json"})
    r = _run(["gh", "api", path])
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[:200])
    return json.loads(r.stdout or "{}")


def token_url(repo):
    """预先填好权限的 GitHub 细粒度令牌页面。"""
    q = urllib.parse.urlencode({
        "name": f"MAGI {repo}"[:40], "description": "MAGI: push magi/FB-* branches and open pull requests",
        "target_name": repo.split("/")[0], "contents": "write", "pull_requests": "write",
        "checks": "read", "statuses": "read"})
    return "https://github.com/settings/personal-access-tokens/new?" + q


def repo_profile(repo, token, branch):
    """看一眼仓库根目录，猜出装依赖、类型检查、跑测试的命令。返回 (类型, 命令, 说明)；看不出来返回 ("", {}, "")。"""
    import base64
    try:
        names = {x.get("name") for x in github(f"repos/{repo}/contents/?ref={branch}", token)}
    except Exception:
        return "", {}, ""
    if "package.json" in names:
        try:
            pkg = json.loads(base64.b64decode(github(f"repos/{repo}/contents/package.json?ref={branch}", token)["content"]))
            scripts = pkg.get("scripts") or {}
        except Exception:
            scripts = {}
        if "pnpm-lock.yaml" in names:
            pm, setup, lock, test = "pnpm", "corepack pnpm install --frozen-lockfile", "pnpm-lock.yaml", "corepack pnpm test"
        elif "yarn.lock" in names:
            pm, setup, lock, test = "yarn", "corepack yarn install", "yarn.lock", "corepack yarn test"
        else:
            pm, setup, lock, test = "npm", "npm ci --no-audit --no-fund", "package-lock.json", "npm test --"
        run = {"npm": "npm run", "pnpm": "corepack pnpm run", "yarn": "corepack yarn run"}[pm]
        tc = next((f"{run} {k}" for k in ("typecheck", "type-check", "check-types", "tsc") if k in scripts), "")
        if not tc and "tsconfig.json" in names:
            tc = "npx --no-install tsc --noEmit"
        cmds = {"SETUP_CMD": setup, "DEPS_FILES": lock, "TYPECHECK_CMD": tc or "none", "TEST_CMD": test,
                "FULL_TEST_CMD": test.removesuffix(" --"), "OFF_LIMITS": f"package.json,{lock},deploy/", "CLEAN_KEEP": "node_modules"}
        note = f"Node 项目，用 {pm}" + ("，有类型检查" if tc else "，没找到类型检查") + ("" if "test" in scripts else
                                                                                   "。注意：package.json 里没有 test 脚本，三台没法跑测试验证修复")
        return "node", cmds, note
    if names & {"pyproject.toml", "requirements.txt", "setup.py"}:
        req = "-r requirements.txt" if "requirements.txt" in names else "-e ."
        dep = "requirements.txt" if "requirements.txt" in names else "pyproject.toml"
        cmds = {"SETUP_CMD": f"python3 -m pip install -q {req} pytest", "DEPS_FILES": dep, "TYPECHECK_CMD": "none",
                "TEST_CMD": "python3 -m pytest -q", "FULL_TEST_CMD": "python3 -m pytest -q",
                "OFF_LIMITS": f"{dep},deploy/", "CLEAN_KEEP": ".venv"}
        return "python", cmds, "Python 项目，用 pytest 跑测试"
    return "", {}, ""


def _run(cmd, timeout=60, **kw):
    cmd = [shutil.which(cmd[0]) or cmd[0], *cmd[1:]]  # Windows 上 codex 之类是 .cmd，要用全路径
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace", **kw)


def codex_ok():
    try:
        return _run([config.CODEX_BIN, "login", "status"]).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def listen(api, app_id, secret):
    """临时连上飞书长连接：飞书后台保存「长连接」订阅时要检查到有连接；顺便等一条私聊，验证事件真的能收到。
    返回 (收到消息的 Event, 存消息内容的 dict)；没装 lark-oapi 返回 (None, None)。"""
    try:
        import logging
        import lark_oapi as lark
    except ImportError:
        return None, None
    got, ev = {}, threading.Event()

    def on_msg(data):
        try:
            got["text"] = json.loads(data.event.message.content).get("text", "（一条消息）")
        except Exception:
            got["text"] = "（一条消息）"
        ev.set()

    handler = (lark.EventDispatcherHandler.builder("", "").register_p2_im_message_receive_v1(on_msg)
               .register_p2_card_action_trigger(lambda data: None).build())
    logging.getLogger("Lark").setLevel(logging.CRITICAL)
    client = lark.ws.Client(app_id, secret, event_handler=handler, log_level=lark.LogLevel.ERROR,
                            domain=api.replace("/open-apis", ""))
    threading.Thread(target=client.start, daemon=True).start()
    return ev, got


def wait_enter_or(ev, prompt, on_event):
    """等人按回车，或者 ev 先发生。ev 先发生就调 on_event()，再等那一下回车。返回 ev 有没有发生。"""
    done = threading.Event()

    def read():
        try:
            input(prompt)
        except EOFError:
            pass
        done.set()

    threading.Thread(target=read, daemon=True).start()
    while not done.is_set() and not ev.is_set():
        time.sleep(0.3)
    if ev.is_set():
        on_event()
        done.wait()
        return True
    return False


# ================================================================ init

TOTAL = 8


def save(**values):
    config.save({k: v for k, v in values.items() if v is not None})


def cmd_init(_args):
    path = config.config_file()
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text((ROOT / "config.example.env").read_text(encoding="utf-8"), encoding="utf-8")
        config.save({})
    banner()
    say(f"""
  MAGI 收用户反馈，把真 Bug 交给「三台」：三个轮流干活的 Codex，一个对齐、一个修、一个验收，
  都点头了才开 PR。下面一步步接好它，每一步都当场验证，大约 15 分钟。手边准备好：
    · 飞书开放平台的管理权限（要建一个自建应用）
    · 一个模型网关的地址和钥匙（OpenAI 协议）
    · 要修的 GitHub 仓库
  回车用方括号里的值。随时可以 Ctrl+C，答过的都已经存进 {path}，下次接着来。""")
    g = config.get

    # ---------------- 1. 飞书应用
    step(1, TOTAL, "飞书应用", "修复机器人就是一个飞书自建应用。还没建的话，照 docs/feishu.md 建一个，五分钟。")
    api = g("FEISHU_API")
    if not api or "open.feishu.cn" in api or "open.larksuite.com" in api:  # 私有化部署的飞书就别问了
        lark = ask("飞书还是 Lark（国际版）？feishu / lark", "lark" if "larksuite" in api else "feishu").lower()
        api = "https://open.larksuite.com/open-apis" if lark.startswith("l") else "https://open.feishu.cn/open-apis"
    console = api.replace("/open-apis", "/app")
    say(paint(GREY, f"   在 {console} 打开你的应用，「凭证与基础信息」里有 App ID 和 App Secret。"))
    if yes("要我把需要开通的权限打印出来吗（可以在「权限管理 → 批量导入」里一次粘贴）", not g("FEISHU_APP_ID")):
        say(json.dumps({"scopes": {"tenant": SCOPES, "user": []}}, indent=2))
        say(paint(GREY, "   导入后点「申请开通」，再到「版本管理与发布」发布一个版本，权限才会生效。"))
    while True:
        app_id = ask("App ID（cli_ 开头）", g("FEISHU_APP_ID"), required=True)
        secret = ask("App Secret", g("FEISHU_APP_SECRET"), secret=True, required=True)
        try:
            fs = Feishu(api, app_id, secret)
            good("应用能登录")
            save(FEISHU_API=api, FEISHU_APP_ID=app_id, FEISHU_APP_SECRET=secret)
        except FeishuError as e:
            bad("登录不上", e.hint())
            continue
        except Exception as e:
            bad("连不上飞书", str(e)[:200])
            continue
        try:
            name = fs.bot_name()
            good(f"机器人能力开着，它在飞书里叫「{name}」")
            save(FIX_BOT_NAME=name)
            break
        except FeishuError as e:
            bad("这个应用还没有机器人能力", "开放平台里打开应用 →「添加应用能力」→「机器人」，再发布一个版本")
            if not yes("开好了吗？我再查一次", True):
                break

    # ---------------- 2. 事件订阅
    step(2, TOTAL, "让机器人收得到消息", "飞书用长连接把消息推给 MAGI，不需要公网地址。")
    ev, got = listen(api, app_id, secret)
    if ev is None:
        warn("这台机器没装 lark-oapi，没法在这一步帮你验证", "先 pip install -r requirements.txt；或者跳过，装好后用 run 起来再配")
    else:
        say(f"""   我已经替你的应用连上了飞书（飞书要检查到有连接才让你保存）。现在打开
   {console}/{app_id} →「事件与回调」：
     · 事件配置：订阅方式选「使用长连接接收事件」，添加事件「接收消息」
     · 回调配置：订阅方式同样选长连接，添加「卡片回传交互」
   保存后到「版本管理与发布」再发布一个版本。
   都弄好了，在飞书里{paint(BOLD, '私聊这个机器人随便说一句')}，我收到就算通了。""")
        if wait_enter_or(ev, "  （等你发消息；想跳过就按回车）\n",
                         lambda: good(f"收到了：「{got.get('text', '')[:40]}」。事件订阅和消息权限都通了。按回车继续")):
            pass
        else:
            warn("这次没收到", f"不影响往下走。配好之后跑 {CMD} doctor，再私聊机器人试试")

    # ---------------- 3. 运维群和负责人
    step(3, TOTAL, "运维群", "反馈卡片、修复报告都发在这个群里。")
    chat_id = g("FEISHU_CHAT_ID")
    while True:
        try:
            chats = fs.chats()
        except FeishuError as e:
            bad("看不到机器人在哪些群", e.hint())
            chats = []
        if chats:
            chosen = pick([(f"{c.get('name') or '（没名字的群）'}" + ("  ← 现在用的" if c.get("chat_id") == chat_id else ""),
                            c.get("chat_id")) for c in chats], "选运维群")
            chat_id = chosen or chat_id
            break
        say("   机器人还不在任何群里。在运维群里：群设置 →「群机器人」→「添加机器人」，选你的应用。")
        if not yes("加好了吗？我再看一次", True):
            break
    if chat_id:
        save(FEISHU_CHAT_ID=chat_id)
        good("运维群选好了")
        try:
            people = [(m.get("name") or m.get("member_id"), m.get("member_id")) for m in fs.members(chat_id)]
        except FeishuError as e:
            people = []
            warn("看不到群成员", e.hint())
        if people:
            say(paint(GREY, "   三台拿不准、要人拍板的时候 @ 谁？"))
            owner = pick(people, "选负责人")
            if owner:
                save(MAGI_OWNER_OPEN_ID=owner)
                good("负责人选好了")

    # ---------------- 4. 多维表格
    step(4, TOTAL, "多维表格", "反馈、进度、工作日志都记在一个多维表格里。新建一个空的就行（别建在知识库里）。")
    say(paint(GREY, "   先把应用加进表格：表格右上角「…」→「更多」→「添加文档应用」，选你的应用，给「可编辑」。"))
    cur = (g("FEISHU_WEB") + "/base/" + g("FEISHU_BASE")) if g("FEISHU_BASE") and g("FEISHU_WEB") else g("FEISHU_BASE")
    while True:
        link = ask("把浏览器地址栏里的表格链接粘过来", cur, required=True,
                   check=lambda v: "" if parse_base(v) else ("这是知识库里的表格，在知识库外新建一个" if "/wiki/" in v
                                                            else "不像多维表格的链接，应该长这样：https://xxx.feishu.cn/base/……"))
        web, base = parse_base(link)
        try:
            tables = fs.tables(base)
            good(f"能读写这个表格（现在有 {len(tables)} 张表）")
            break
        except FeishuError as e:
            bad("读不了这个表格", e.hint())
    save(FEISHU_WEB=web or g("FEISHU_WEB"), FEISHU_BASE=base)
    names = {t.get("name") for t in tables}
    if not g("FEEDBACK_TABLE") or not {"用户反馈", "工作日志"} <= names:
        say(paint(GREY, "   要建三张表：用户反馈、工作日志、微信群截图（读用户群截图用，不用可以不建）。"))
        shots = yes("「微信群截图」也建吗", True)
        subprocess.call([PY, str(ROOT / "cli.py"), "tables"] + ([] if shots else ["--no-screenshot"]))
        config.save({})  # 表 ID 是子进程写的，这里重新读一遍

    # ---------------- 5. 模型网关
    step(5, TOTAL, "模型网关", "分拣、聊天、看截图都走它。OpenAI、Azure、各家兼容网关都行，要支持 /chat/completions。")
    while True:
        url = ask("网关地址", g("LLM_BASE_URL") or "https://api.openai.com/v1", required=True)
        key = ask("钥匙", g("LLM_API_KEY"), secret=True, required=True)
        models = llm_models(url, key)
        if models:
            good(f"连上了，网关上有 {len(models)} 个模型")
            break
        err = llm_ping(url, key, g("INTAKE_MODEL") or "gpt-4o-mini")
        if not err or "404" in err:  # 有的网关不给列模型，下面按模型名逐个试
            break
        bad("调不通", err)
    numbered = 0 < len(models) <= 30
    if numbered:
        for i, m in enumerate(models, 1):
            say(f"    {paint(ORANGE, str(i).rjust(2))}. {m}")
    elif models:
        say(paint(GREY, "   比如：" + "、".join(models[:12]) + "……"))
    small = ("mini", "flash", "haiku", "small", "lite", "nano", "turbo")

    def default_model(k):
        if not models or g(k) in models:
            return g(k) or {"INTAKE_MODEL": "gpt-4o-mini"}.get(k, chosen.get("CHAT_MODEL", "gpt-4o"))
        if k == "VISION_MODEL" and chosen.get("CHAT_MODEL"):
            return chosen["CHAT_MODEL"]
        fit = [m for m in models if any(w in m.lower() for w in small)]
        rest = [m for m in models if m not in fit]
        return (fit or models)[0] if k == "INTAKE_MODEL" else (rest or models)[0]

    chosen = {}
    for k, label in (("INTAKE_MODEL", "分拣用的模型（便宜快的就行）"), ("CHAT_MODEL", "聊天用的模型（要聪明一点）"),
                     ("VISION_MODEL", "看图用的模型（要能看图）")):
        while True:
            m = ask(label + ("，填编号或名字" if numbered else ""), default_model(k), required=True)
            if numbered and m.isdigit() and 1 <= int(m) <= len(models):
                m = models[int(m) - 1]
            err = llm_ping(url, key, m)
            if not err:
                good(f"{m} 能用")
                chosen[k] = m
                break
            bad(f"{m} 调不通", err)
    save(LLM_BASE_URL=url, LLM_API_KEY=key, **chosen)
    if llm_ping(url, key, g("STRONG_MODEL") or "gpt-4o"):  # 兜底用的强模型：默认的不能用就跟聊天模型一样
        save(STRONG_MODEL=chosen["CHAT_MODEL"])

    # ---------------- 6. 代码仓库
    step(6, TOTAL, "要修的代码仓库", "三台在仓库的副本里改代码，推 magi/FB-xxxx 分支、开 PR，从不合并。")
    while True:
        repo = parse_repo(ask("GitHub 仓库（链接或 owner/name）", g("TARGET_REPO"), required=True,
                              check=lambda v: "" if parse_repo(v) else "应该像 acme/site 或 https://github.com/acme/site"))
        say(paint(GREY, "   要一个能推分支、开 PR 的令牌。这个链接已经把要勾的权限填好了，有效期选长一点：\n   ") + token_url(repo))
        token = ask("GitHub 令牌（已经 gh auth login 过的可以留空）", g("GH_TOKEN"), secret=True)
        try:
            info = github(f"repos/{repo}", token)
            if (info.get("permissions") or {}).get("push") is False:
                bad("这个账号对仓库没有写权限", "换一个有写权限的令牌")
                continue
            good(f"能访问 {repo}")
            break
        except Exception as e:
            bad(f"访问不了 {repo}", llm_error(e) if isinstance(e, urllib.error.URLError) else str(e)[:200])
    branch = ask("PR 往哪个分支开", (g("BASE_BRANCH") if g("TARGET_REPO") == repo else "") or info.get("default_branch") or "main")
    save(TARGET_REPO=repo, GH_TOKEN=token, BASE_BRANCH=branch)
    kind, cmds, note = repo_profile(repo, token, branch)
    if cmds:
        say(f"   看了一眼仓库：{note}。三台会这样跑：")
        for k, label in (("SETUP_CMD", "装依赖"), ("TYPECHECK_CMD", "类型检查"), ("TEST_CMD", "测某个文件"), ("FULL_TEST_CMD", "全部测试")):
            say(f"     {label.ljust(5, '　')} " + paint(ORANGE, cmds[k] + (" <文件>" if k == "TEST_CMD" else "")))
    if not cmds or not yes("就这样？", True):
        say(paint(GREY, "   逐项填一下（none 表示没有这一步）："))
        for k, label in (("SETUP_CMD", "装依赖的命令"), ("TYPECHECK_CMD", "类型检查的命令"),
                         ("TEST_CMD", "跑某个测试文件的命令（后面会接上文件路径）"), ("FULL_TEST_CMD", "跑全部测试的命令")):
            cmds[k] = ask(label, cmds.get(k) or g(k), required=True)
    save(**cmds)

    # ---------------- 7. 项目介绍
    step(7, TOTAL, "介绍一下你们的项目", "模型分拣、对齐、看截图时都会读到这几句。")
    save(PROJECT_NAME=ask("项目名", g("PROJECT_NAME") or repo.split("/")[1], required=True),
         PROJECT_DESC=ask("一句话说它是做什么的", g("PROJECT_DESC") or info.get("description") or ""),
         SITE_URL=ask("线上网址（截修复前后对比图用，没有就空着）", g("SITE_URL") or info.get("homepage") or ""))

    # ---------------- 8. Codex、人设、舆情线
    step(8, TOTAL, "三台的引擎和两个机器人的性格")
    if codex_ok():
        good("Codex 已登录")
    else:
        say("   三台用 Codex CLI 干活，要先登录：1 用 ChatGPT 账号（会给一个网址和验证码）  2 用 OpenAI API key  3 先跳过")
        how = input("  选 1 / 2 / 3：").strip()
        if how == "1":
            subprocess.call([shutil.which(config.CODEX_BIN) or config.CODEX_BIN, "login", "--device-auth"])
        elif how == "2":
            k = getpass.getpass("  OpenAI API key：").strip()
            if k:
                subprocess.run([shutil.which(config.CODEX_BIN) or config.CODEX_BIN, "login", "--with-api-key"], input=k, text=True)
        (good if codex_ok() else warn)("Codex 已登录" if codex_ok() else "Codex 还没登录", "" if codex_ok() else "之后跑 " + CODEX_LOGIN)
    eva = yes("用 EVA 人设吗？绫波丽管修 Bug、明日香管汇报。选 n 就是不带角色的中性口吻", "plain" not in g("PERSONA_DIR"))
    save(PERSONA_DIR="" if eva else "personas/plain")
    if yes("要用舆情线吗？（大家把用户微信群的截图交上来，它整理成按人数排的意见汇报）", bool(g("DIGEST_APP_ID") or g("SCREENSHOT_TABLE"))):
        say(paint(GREY, "   舆情机器人最好单独建一个应用：机器人能力、「接收消息」事件（同样走长连接），权限导入这段：\n")
            + json.dumps({"scopes": {"tenant": DIGEST_SCOPES, "user": []}}, ensure_ascii=False)
            + paint(GREY, "\n   不建也行：汇报和提醒由修复机器人代发，只是没法跟它聊。详细步骤见 docs/feishu.md 最后一节。"))
        did = ask("舆情机器人的 App ID（没有就空着）", g("DIGEST_APP_ID"))
        if did:
            while True:
                dsec = ask("它的 App Secret", g("DIGEST_APP_SECRET"), secret=True, required=True)
                try:
                    dname = Feishu(api, did, dsec).bot_name()
                    good(f"舆情机器人能登录，叫「{dname}」")
                    save(DIGEST_APP_ID=did, DIGEST_APP_SECRET=dsec, DIGEST_BOT_NAME=dname)
                    break
                except FeishuError as e:
                    bad("登录不上", e.hint())
        say(paint(GREY, "   在多维表格的「微信群截图」表里点「表单」，新建一个表单，分享链接贴在这里，提醒大家交截图时会附上。"))
        save(SCREENSHOT_FORM_URL=ask("表单链接（可以之后再填）", g("SCREENSHOT_FORM_URL")))

    # ---------------- 收尾
    say("\n" + paint(ORANGE, "━━ 体检"))
    ok = subprocess.call([PY, str(ROOT / "cli.py"), "doctor", "--brief"]) == 0
    if not ON.exists():
        if yes("让三台开始修 Bug 吗？选 n 的话只分拣、发卡片，之后用 on 打开", True):
            ON.touch()
            good("三台已打开" + ("" if ok else "（体检里没过的几项改好之前，修复可能会失败）"))
    say("\n" + paint(ORANGE, "  ▲ 配好了。") + "最后一步，让它常驻运行："
        + paint(BOLD, "docker compose up -d" if IN_DOCKER else "python3 cli.py run") + paint(GREY, "（不用 Docker 的话也可以装成 systemd 服务，见 README）" if not IN_DOCKER else ""))
    say(paint(GREY, "  之后在飞书里私聊机器人或在群里 @ 它，问它在修什么。改设置就重跑 init，或者直接改 " + str(path)))


# ================================================================ tables

def cmd_tables(args):
    import importlib.util
    spec = importlib.util.spec_from_file_location("setup_tables", ROOT / "scripts" / "setup_tables.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    try:
        found = mod.main(no_screenshot="--no-screenshot" in args)
    except Exception as e:
        say(f"建表没成：{str(e)[:300]}\n先跑 doctor 看看飞书应用和多维表格能不能连上。")
        return 1
    if found:
        config.save(found)
        good("表 ID 已经写回配置")


# ================================================================ doctor

def cmd_doctor(args):
    brief = "--brief" in args
    fails = []

    def no(what, fix=""):
        fails.append(what)
        bad(what, fix)

    if not brief:
        banner()
        say(paint(GREY, f"  配置文件 {config.config_file()}{'' if config.config_file().is_file() else '（还没有，先跑 init）'}"))
        say(paint(GREY, f"  数据目录 {config.DATA}"))

    say("\n" + paint(BOLD, "配置"))
    lack = config.missing("FEISHU_APP_ID", "FEISHU_APP_SECRET", "FEISHU_BASE", "FEEDBACK_TABLE", "JOURNAL_TABLE",
                          "FEISHU_CHAT_ID", "LLM_BASE_URL", "LLM_API_KEY", "TARGET_REPO")
    if lack:
        no("还没填：" + "、".join(lack), f"跑 {CMD} init")
    else:
        good("该填的都填了")
    try:
        probe = config.DATA / ".write-test"
        probe.write_text("ok")
        probe.unlink()
    except OSError as e:
        no("数据目录写不了", f"{e}；检查挂载和权限")
    if all((config.PERSONA_DIR / f).is_file() for f in ("fixer.md", "fixer-abilities.md", "digest.md", "digest-abilities.md")):
        good(f"人设：{config.PERSONA_DIR.name}（{config.FIX_CHAR} / {config.DIGEST_CHAR}）")
    else:
        no("人设文档不全", f"PERSONA_DIR 指向 {config.PERSONA_DIR}，里面要有 fixer.md、digest.md 和两份能力清单")

    say("\n" + paint(BOLD, "模型网关"))
    if config.get("LLM_BASE_URL"):
        for m in dict.fromkeys((config.INTAKE_MODEL, config.CHAT_MODEL, config.VISION_MODEL, config.STRONG_MODEL)):
            err = llm_ping(config.get("LLM_BASE_URL"), config.get("LLM_API_KEY"), m)
            good(f"{m} 能用") if not err else no(f"{m} 调不通：{err}", "检查网关地址、钥匙和模型名")

    say("\n" + paint(BOLD, "飞书"))
    fs = None
    if config.get("FEISHU_APP_ID") and config.get("FEISHU_APP_SECRET"):
        try:
            fs = Feishu(config.FEISHU_API, config.get("FEISHU_APP_ID"), config.get("FEISHU_APP_SECRET"))
            good("修复机器人的应用能登录")
        except FeishuError as e:
            no("应用登录不上", e.hint())
        except Exception as e:
            no("连不上飞书", str(e)[:200])
    if fs and config.FEISHU_BASE:
        try:
            sys.path.insert(0, str(ROOT / "scripts"))
            from setup_tables import TABLES
            ids = {t["table_id"] for t in fs.tables(config.FEISHU_BASE)}
            good("能读写多维表格")
            for name, (key, fields) in TABLES.items():
                tid = config.get(key)
                if not tid:
                    if key != "SCREENSHOT_TABLE":
                        no(f"「{name}」表还没有", f"跑 {CMD} tables")
                elif tid not in ids:
                    no(f"「{name}」的表 ID 在这个多维表格里找不到", f"检查链接，或者跑 {CMD} tables")
                else:
                    lack = [f for f, _, _ in fields if f not in fs.fields(config.FEISHU_BASE, tid)]
                    good(f"「{name}」表字段齐全") if not lack else no(f"「{name}」表缺字段：" + "、".join(lack),
                                                                  "字段名要一字不差，见 docs/tables.md")
        except FeishuError as e:
            no("读不了多维表格", e.hint())
    if fs:
        try:
            chats = fs.chats()
            here = [c for c in chats if c.get("chat_id") == config.CHAT_ID]
            if here:
                good(f"机器人在运维群「{here[0].get('name', '')}」里")
            else:
                no("机器人不在配置的运维群里" if config.CHAT_ID else "还没选运维群",
                   "把机器人拉进群（群设置 →「群机器人」→「添加机器人」），再跑 init 选群")
            if config.CHAT_ID:
                fs.members(config.CHAT_ID)
                fs.get(f"/im/v1/messages?container_id_type=chat&container_id={config.CHAT_ID}&page_size=1")
                good("能看群成员和群消息")
        except FeishuError as e:
            no("看群成员、群消息的权限还没开", e.hint())
    if config.DIGEST_APP_ID:
        try:
            Feishu(config.FEISHU_API, config.DIGEST_APP_ID, config.DIGEST_APP_SECRET)
            good("舆情机器人的应用能登录")
        except Exception as e:
            no("舆情机器人的应用登录不上", e.hint() if isinstance(e, FeishuError) else str(e)[:200])

    say("\n" + paint(BOLD, "GitHub 和三台"))
    missing_tools = [(t, h) for t, h in (("git", "装 git"), ("gh", "装 GitHub CLI：https://cli.github.com/"),
                                         (config.CODEX_BIN, "装 Codex CLI：npm install -g @openai/codex"),
                                         ("node", "装 Node 18 以上")) if not shutil.which(t)]
    for t, h in missing_tools:
        no(f"找不到 {t}", h)
    for k in ("SETUP_CMD", "TYPECHECK_CMD", "TEST_CMD", "FULL_TEST_CMD"):
        cmd = getattr(config, k, "")
        tool = cmd.split()[0] if cmd else ""
        if tool and not shutil.which(tool) and not (ROOT / tool).exists():
            no(f"{k} 要用的 {tool} 找不到", f"装上 {tool}，或者改配置文件里的 {k}（none 表示不跑这一步）")
    if config.TARGET_REPO:
        try:
            info = github(f"repos/{config.TARGET_REPO}", config.get("GH_TOKEN"))
            if (info.get("permissions") or {}).get("push") is False:
                no(f"对 {config.TARGET_REPO} 没有写权限", "换一个能推分支、开 PR 的令牌：" + token_url(config.TARGET_REPO))
            else:
                good(f"能访问 {config.TARGET_REPO}")
        except Exception as e:
            no(f"访问不了 {config.TARGET_REPO}", f"检查 GH_TOKEN（{str(e)[:120]}）")
    if shutil.which("git") and not IN_DOCKER:
        helpers = _run(["git", "config", "--get-regexp", r"credential.*helper"]).stdout
        if "gh" not in helpers and not config.get("GH_TOKEN"):
            warn("git 推分支时可能没有凭据", "跑一次 gh auth setup-git")
    if shutil.which(config.CODEX_BIN):
        good("Codex 已登录") if codex_ok() else no("Codex 还没登录", CODEX_LOGIN)
    if shutil.which("node"):
        r = _run(["node", "--input-type=module", "-e",
                  "import('playwright').then(p => console.log(p.chromium.executablePath()))"], cwd=ROOT)
        exe = r.stdout.strip()
        if r.returncode or not exe or not Path(exe).exists():
            warn("截图用的浏览器没装", "修复报告会没有前后对比图。在代码目录跑 npm install")
        else:
            good("截图用的浏览器装好了")

    say("")
    if fails:
        say(paint(RED, f"  有 {len(fails)} 项没过。") + "照上面的箭头改完，再跑一次 doctor。")
        return 1
    if not brief:
        say(paint(GREEN, "  全部通过。") + ("三台已打开。" if ON.exists() else f"用 {CMD} on 打开三台。")
            + ("然后 docker compose up -d。" if IN_DOCKER else "然后 python3 cli.py run。"))
    else:
        say(paint(GREEN, "  全部通过。"))
    return 0


# ================================================================ run

class Supervisor:
    """把原来 cron + 保活脚本做的事放进一个进程：容器里、systemd 里都只要跑这一个。"""

    def __init__(self):
        self.stop = threading.Event()
        self.kids = {}
        self.lock = threading.Lock()

    def log(self, msg):
        say(time.strftime("%Y-%m-%d %H:%M:%S ") + msg)

    def out(self, name):
        p = config.DATA / f"{name}.out"
        if p.exists() and p.stat().st_size > 5_000_000:  # 输出文件太大就清空
            p.write_text("")
        return open(p, "a", encoding="utf-8")

    def spawn(self, name, args, cwd=ROOT):
        kw = {"start_new_session": True} if os.name == "posix" else {}
        p = subprocess.Popen([PY, *args], cwd=cwd, stdin=subprocess.DEVNULL, stdout=self.out(name),
                             stderr=subprocess.STDOUT, **kw)
        with self.lock:
            self.kids[f"{name}-{p.pid}"] = p
        return p

    def keep(self, name, args, cwd=ROOT):
        """一直在跑的服务：退出了等 10 秒再拉起来。"""
        while not self.stop.is_set():
            p = self.spawn(name, args, cwd)
            self.log(f"{name} 起来了（进程 {p.pid}）")
            while p.poll() is None and not self.stop.is_set():
                time.sleep(2)
            if self.stop.is_set():
                return
            self.log(f"{name} 退出了（{p.returncode}），10 秒后重启。原因看 {config.DATA / (name + '.out')}")
            self.stop.wait(10)

    def every(self, seconds, fn):
        while not self.stop.is_set():
            try:
                fn()
            except Exception as e:
                self.log(f"定时任务出错：{type(e).__name__} {e}")
            self.stop.wait(seconds)

    def intake(self):
        p = self.spawn("bot", ["bot.py"])
        try:
            p.wait(timeout=600)
        except subprocess.TimeoutExpired:
            p.kill()
            self.log("分拣跑了 10 分钟还没完，已停掉")
        if ON.exists():
            self.spawn("magi", ["magi.py"])  # 三台自己有锁：已经在修就直接退出，排着的会接着修

    def digest(self):
        p = self.spawn("digest", ["digest.py", "--tick"], cwd=ROOT / "digest")
        try:
            p.wait(timeout=1500)
        except subprocess.TimeoutExpired:
            p.kill()
            self.log("舆情线跑了 25 分钟还没完，已停掉")

    def reap(self):
        with self.lock:
            for k in [k for k, p in self.kids.items() if p.poll() is not None]:
                del self.kids[k]

    def shutdown(self, *_):
        self.log("收到停止信号，正在收尾")
        self.stop.set()
        with self.lock:
            for p in self.kids.values():
                if p.poll() is None:
                    p.terminate()

    def run(self):
        lack = config.missing("FEISHU_APP_ID", "FEISHU_APP_SECRET", "FEISHU_BASE", "FEEDBACK_TABLE", "FEISHU_CHAT_ID",
                              "LLM_BASE_URL", "LLM_API_KEY")
        if lack:
            say("还缺这些配置：" + "、".join(lack) + f"。先跑 {CMD} init。")
            return 1
        signal.signal(signal.SIGTERM, self.shutdown)
        signal.signal(signal.SIGINT, self.shutdown)
        jobs = [("分拣（每 2 分钟）", lambda: self.every(120, self.intake)),
                ("修复机器人对话", lambda: self.keep("chat", ["chat.py"]))]
        if config.SCREENSHOT_TABLE:
            jobs.append(("舆情线（每 3 分钟）", lambda: self.every(180, self.digest)))
            if config.DIGEST_APP_ID and config.DIGEST_APP_SECRET:
                jobs.append(("舆情机器人对话", lambda: self.keep("digest-chat", ["digest_chat.py"], ROOT / "digest")))
        self.log(f"MAGI 开始运行：{'、'.join(j[0] for j in jobs)}。三台{'已打开' if ON.exists() else '关着（用 on 打开）'}。"
                 f"日志在 {config.DATA}")
        for name, fn in jobs:
            threading.Thread(target=fn, name=name, daemon=True).start()
        while not self.stop.is_set():
            self.reap()
            self.stop.wait(30)
        time.sleep(3)
        return 0


def cmd_run(_args):
    return Supervisor().run()


# ================================================================ 其他

def cmd_on(_args):
    ON.touch()
    say("三台已打开：分拣出来的 Bug 会排队修。")


def cmd_off(_args):
    ON.unlink(missing_ok=True)
    say("三台已关掉：照常分拣、发卡片；正在修的那条修完为止。")


def cmd_try(_args):
    return subprocess.call([PY, "bot.py", "--dry-run"], cwd=ROOT)


COMMANDS = {"init": cmd_init, "doctor": cmd_doctor, "tables": cmd_tables, "run": cmd_run,
            "on": cmd_on, "off": cmd_off, "try": cmd_try}


def main():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    if args and args[0] not in COMMANDS and args[0] not in ("-h", "--help", "help") and shutil.which(args[0]):
        os.execvp(args[0], args)  # 容器里顺手跑别的命令，比如 codex login、gh auth status、bash
    if not args or args[0] not in COMMANDS:
        say(__doc__)
        return 0 if not args or args[0] in ("-h", "--help", "help") else 2
    try:
        return COMMANDS[args[0]](args[1:]) or 0
    except (KeyboardInterrupt, EOFError):
        say("\n  停下了。" + ("答过的已经存好，下次跑 init 会接着用。" if args[0] == "init" else ""))
        return 130


if __name__ == "__main__":
    sys.exit(main())
