"""所有配置都从这里读：先看环境变量，再看 secrets.env（KEY=VALUE，一行一个，建议权限 600）。

secrets.env 默认放在本目录，也可以用环境变量 MAGI_CONFIG 指到别处。
每一项的含义见 config.example.env。
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
_FILE = Path(os.environ.get("MAGI_CONFIG") or ROOT / "secrets.env")
_cache = {}


def _file_values():
    if "values" not in _cache:
        out = {}
        if _FILE.is_file():
            for line in _FILE.read_text(encoding="utf-8-sig").splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    k, v = line.split("=", 1)
                    out[k.strip()] = v.strip().strip("\"'")
        _cache["values"] = out
    return _cache["values"]


def get(name, default=""):
    v = os.environ.get(name) or _file_values().get(name) or ""
    return v.strip() or default


def get_int(name, default):
    try:
        return int(get(name) or default)
    except ValueError:
        return default


def get_cmd(name, default=""):
    """命令类的配置：写 none 表示不跑这一步。"""
    v = get(name, default)
    return "" if v.lower() in ("none", "off", "-") else v


def get_list(name, default=""):
    return [x.strip() for x in (get(name) or default).split(",") if x.strip()]


# ---------- 运行时文件 ----------
# 日志、状态、锁、代码副本都放这里。默认就是本目录；Docker 里是挂出来的 /data，代码目录保持只读也行
DATA = Path(get("MAGI_DATA") or ROOT)
DATA.mkdir(parents=True, exist_ok=True)

# ---------- 项目 ----------
PROJECT_NAME = get("PROJECT_NAME", "我们的网站")            # 给模型和群消息看的项目名
PROJECT_DESC = get("PROJECT_DESC", "")                    # 一句话介绍这个项目是做什么的
SITE_URL = get("SITE_URL").rstrip("/")                    # 线上网站地址，巡检和看图时用；没有就空
FIX_NAME = get("FIX_BOT_NAME", "MAGI")                    # 修 Bug 那个机器人在飞书里的名字
DIGEST_NAME = get("DIGEST_BOT_NAME", "EVA-02")            # 汇报意见那个机器人在飞书里的名字
OTHER_BOTS = get_list("OTHER_BOTS")                       # 群里别的机器人的显示名（不是这套系统的）
PERSONA_DIR = Path(get("PERSONA_DIR") or ROOT / "personas" / "eva")  # 两个机器人的人设和能力清单；不要角色用 personas/plain
if not PERSONA_DIR.is_absolute():
    PERSONA_DIR = ROOT / PERSONA_DIR


def persona_field(file, key, default=""):
    """人设文档里「key：值」这一行（行首就是 key）。没有就用 default。"""
    try:
        for line in (PERSONA_DIR / file).read_text(encoding="utf-8").splitlines():
            if line.startswith(key + "："):
                return line.split("：", 1)[1].strip() or default
    except OSError:
        pass
    return default


# 人设里的角色名：卡片、状态和两个机器人互相称呼时用，比如「交给明日香」。人设文档里没写「角色名：」就用飞书里的名字
FIX_CHAR = persona_field("fixer.md", "角色名", FIX_NAME)
DIGEST_CHAR = persona_field("digest.md", "角色名", DIGEST_NAME)


def called(name, char, role=""):
    """飞书名加上角色名和职责，比如 EVA-02（明日香，管舆情汇报）；角色名和飞书名一样就不重复。"""
    inner = "，".join(x for x in (char if char != name else "", role) if x)
    return f"{name}（{inner}）" if inner else name


def about():
    """给模型看的一句话项目介绍。"""
    extra = "，".join(x for x in (SITE_URL, PROJECT_DESC) if x)
    return PROJECT_NAME + (f"（{extra}）" if extra else "")


# ---------- 飞书 ----------
FEISHU_API = get("FEISHU_API", "https://open.feishu.cn/open-apis")
FEISHU_WEB = get("FEISHU_WEB").rstrip("/")                # 你们租户的网页地址，如 https://xxx.feishu.cn，用来拼记录链接
FEISHU_BASE = get("FEISHU_BASE")                          # 多维表格的 app_token
FEEDBACK_TABLE = get("FEEDBACK_TABLE")                    # 「用户反馈」表
JOURNAL_TABLE = get("JOURNAL_TABLE")                      # 「工作日志」表
SCREENSHOT_TABLE = get("SCREENSHOT_TABLE")                # 「微信群截图」表（不用舆情线可以空着）
SCREENSHOT_FORM_URL = get("SCREENSHOT_FORM_URL")          # 截图表的上传表单链接，提醒卡片上的按钮用
CHAT_ID = get("FEISHU_CHAT_ID")                           # 运维群的 chat_id（oc_ 开头）
OWNER_OPEN_ID = get("MAGI_OWNER_OPEN_ID")                 # 转人工时 @ 的负责人


def record_link(table, rid):
    if not FEISHU_WEB:
        return ""
    return f"{FEISHU_WEB}/base/{FEISHU_BASE}?table={table}&record={rid}"


# ---------- 模型（OpenAI 协议的网关） ----------
INTAKE_MODEL = get("INTAKE_MODEL", "gpt-4o-mini")          # 情报部分拣，便宜快的就行
CHAT_MODEL = get("CHAT_MODEL", "gpt-4o")                   # 对话、去重、判断回复
VISION_MODEL = get("VISION_MODEL", "gpt-4o")               # 看截图
STRONG_MODEL = get("STRONG_MODEL", "gpt-4o")               # 整理长文本成 JSON 等兜底
DIGEST_MODELS = get_list("DIGEST_MODELS", INTAKE_MODEL + "," + STRONG_MODEL)  # 舆情汇总：先便宜的，不行换强的
OCR_MODELS = get_list("OCR_MODELS", VISION_MODEL)          # 读微信群截图，按顺序试
DIGEST_CHAT_MODEL = get("DIGEST_CHAT_MODEL", INTAKE_MODEL)

# ---------- 代码仓库和三台 ----------
TARGET_REPO = get("TARGET_REPO")                          # GitHub 上的 owner/name
REPO_GIT_URL = get("REPO_GIT_URL") or (f"https://github.com/{TARGET_REPO}.git" if TARGET_REPO else "")
BASE_BRANCH = get("BASE_BRANCH", "main")                  # 修复分支从这里切，PR 往这里开
GIT_AUTHOR_NAME = get("GIT_AUTHOR_NAME", "MAGI")
GIT_AUTHOR_EMAIL = get("GIT_AUTHOR_EMAIL", "magi@example.com")
HOME = Path(get("MAGI_HOME") or DATA / "work")             # 代码副本、任务记录都放这里
CODEX_BIN = get("CODEX_BIN", "codex")
CODEX_SANDBOX = get("CODEX_SANDBOX")                      # 空 = 按每一步的默认沙箱；容器里填 danger-full-access（容器本身就是隔离）
CODEX_PRIVATE_TMP = get("CODEX_PRIVATE_TMP") == "1"        # 系统盘满时，让 Codex 的 /tmp 换到数据盘（要 unshare）
NODE_BIN = get("NODE_BIN")                                # node 不在 PATH 里时，填它所在的目录
SETUP_CMD = get_cmd("SETUP_CMD", "npm ci --no-audit --no-fund")  # 装依赖；DEPS_FILES 变了才重跑
DEPS_FILES = get_list("DEPS_FILES", "package-lock.json")
CLEAN_KEEP = get_list("CLEAN_KEEP", "node_modules,.venv")  # 每单清工作区时留着不删的目录（装好的依赖）
PREPARE_HOOK = get("PREPARE_HOOK")                        # 每单开工前跑一次（比如确保测试库开着），可空
SLOT_HOOK = get("SLOT_HOOK")                              # 新搭一个工位时跑一次（比如建这个工位的测试库），可空
TYPECHECK_CMD = get_cmd("TYPECHECK_CMD", "npm run typecheck")  # none = 不做类型检查
TEST_CMD = get("TEST_CMD", "npm test --")                 # 后面接测试文件路径
FULL_TEST_CMD = get_cmd("FULL_TEST_CMD", "npm test")          # review 要求跑全套时用
# 哪些路径算测试（改动大小不算它们）；其中哪些是能直接交给 TEST_CMD 跑的测试文件
TEST_FILE_REGEX = get("TEST_FILE_REGEX", r"(^|/)(test|tests|__tests__)/|\.(test|spec)\.[cm]?[jt]sx?$|(^|/)test_[^/]*\.py$|_test\.(py|go)$")
TEST_RUN_REGEX = get("TEST_RUN_REGEX", r"\.(test|spec)\.[cm]?[jt]sx?$|(^|/)test_[^/]*\.py$|_test\.(py|go)$")
OFF_LIMITS = get_list("OFF_LIMITS", "package.json,package-lock.json,deploy/")  # 改到这些就转人工
REPO_NOTES = get("REPO_NOTES", "先读仓库里的 README、AGENTS.md、CLAUDE.md 等开发约定。")
TEST_NOTES = get("TEST_NOTES", "")                        # 测试库、慢测试之类要提醒三台的话
RUN_NOTES = get("RUN_NOTES", "怎么起看 README / AGENTS.md")  # 截修复前后对比图时用
SCREENSHOTS = get("SCREENSHOTS", "1") == "1"
PR_LANGUAGE = get("PR_LANGUAGE", "英文")

MODELS = {k: get("MAGI_MODEL_" + k.upper()) for k in ("melchior", "balthasar", "casper")}  # 空 = Codex 默认模型
MAX_FILES = get_int("MAGI_MAX_FILES", 40)
MAX_LINES = get_int("MAGI_MAX_LINES", 4000)
BUILD_MIN = get_int("MAGI_BUILD_MINUTES", 60)
ROUNDS = get_int("MAGI_ROUNDS", 8)
SLOTS = get_int("MAGI_SLOTS", 1)
WATCH_MINUTES = get_int("MAGI_WATCH_MINUTES", 30)

# ---------- 舆情线 ----------
DIGEST_APP_ID = get("DIGEST_APP_ID")                      # 舆情机器人自己的飞书应用；没有就由修复机器人代发
DIGEST_APP_SECRET = get("DIGEST_APP_SECRET")
TZ_HOURS = get_int("TZ_HOURS", 8)                         # 提醒和汇报按哪个时区算
REMIND_TIMES = get_list("REMIND_TIMES", "07:55,19:55")    # 每天提醒交截图的时间


def missing(*names):
    """没配的必填项。"""
    return [n for n in names if not get(n)]


def config_file():
    return _FILE


def save(values):
    """把 {名字: 值} 写进配置文件：已有的行原地改，没有的加在末尾，注释和顺序不动。"""
    lines = _FILE.read_text(encoding="utf-8-sig").splitlines() if _FILE.is_file() else []
    left = dict(values)
    for i, line in enumerate(lines):
        k = line.split("=", 1)[0].strip()
        if "=" in line and not line.lstrip().startswith("#") and k in left:
            lines[i] = f"{k}={left.pop(k)}"
    lines += [f"{k}={v}" for k, v in left.items()]
    _FILE.parent.mkdir(parents=True, exist_ok=True)
    _FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        _FILE.chmod(0o600)
        if hasattr(os, "geteuid") and os.geteuid() == 0:  # 容器里是 root 写的：交还给目录的主人，宿主机上不用 sudo 也能改
            st = _FILE.parent.stat()
            if st.st_uid:
                os.chown(_FILE, st.st_uid, st.st_gid)
    except OSError:
        pass
    _cache.clear()


# corepack（pnpm / yarn）第一次用时会停下来问要不要下载，无人值守时别让它问
os.environ.setdefault("COREPACK_ENABLE_DOWNLOAD_PROMPT", "0")

# gh 和 git 推分支、开 PR 要从环境变量里拿 GitHub 令牌：配置文件里写了就带给子进程
for _k in ("GH_TOKEN", "GITHUB_TOKEN"):
    if not os.environ.get(_k) and _file_values().get(_k):
        os.environ[_k] = _file_values()[_k]
