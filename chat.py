"""MAGI 的对话入口：飞书里私聊它，或在群里 @ 它，它就回话；要干活的（报 Bug、查进度、叫它修某条）也在这里接。

一直挂着，用飞书的长连接收消息（不需要公网地址）。说话的口吻在 PERSONA_DIR/fixer.md 里（默认 personas/eva/）。
它能做的事都是通过下面这些工具，不会凭空编造进度：
  report / fix / scan / rework / gap —— 记反馈、排队重试、巡检、按 PR 意见返工、记能力缺口
  status / overview / job / journal / pr / code_search / read_code —— 查
同一个进程里还挂着两个后台线程：watch.py（群里没人认领的 Bug）和 prwatch.py（盯 PR 的 review 意见和合并）。
用法：python3 chat.py   （scripts/chat-keepalive.sh 看着它，掉了会自动拉起）
"""
import base64
import json
import re
import subprocess
import sys
import threading
import time
import urllib.request
from collections import deque
from pathlib import Path

import lark_oapi as lark
from lark_oapi.api.im.v1 import P2ImMessageReceiveV1
from lark_oapi.event.callback.model.p2_card_action_trigger import P2CardActionTrigger, P2CardActionTriggerResponse

import bot
import config
from bot import env, feishu, first, records, update
from persona import GAPS, PERSONA, abilities
import watch

HERE = Path(__file__).resolve().parent
LOG = config.DATA / "chat.log"
MEMORY = config.DATA / "chat-memory.json"
MODEL = config.CHAT_MODEL
TURNS = 16  # 每个对话记住最近多少句
ME = config.FIX_NAME

TOOLS = [
    {"type": "function", "function": {
        "name": "report", "description": "把一条网站的 Bug 或建议写进用户反馈表，之后会自动分类、发卡片，Bug 由 MAGI 修",
        "parameters": {"type": "object", "properties": {
            "description": {"type": "string", "description": "问题或建议，写清楚页面、操作、期望、实际"},
            "page": {"type": "string", "description": "页面地址或名称，不知道就空"},
            "kind": {"type": "string", "enum": ["bug", "idea", "help"]},
            "do_it": {"type": "boolean", "description": "对方是不是要 MAGI 把它做掉（叫你修、叫你改、叫你干）；只是告诉一声就 false"}},
            "required": ["description", "kind"]}}},
    {"type": "function", "function": {
        "name": "status", "description": "查用户反馈表里的反馈和 MAGI 的进度；给编号就只查那一条",
        "parameters": {"type": "object", "properties": {"number": {"type": "string", "description": "如 FB-0012，可空"}}}}},
    {"type": "function", "function": {
        "name": "overview", "description": "MAGI 整条线此刻的全貌：微信群截图收到没、情报部整理到哪、哪些交给了 MAGI、排队的、三台各自在做哪条做到哪、卡住的、开了 PR 的。"
                                           "问'我刚交的截图呢''现在在修什么''MAGI 在干嘛''排了几条'都用这个",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "scan", "description": "主动巡检网站找 Bug：用浏览器按手机或电脑尺寸打开页面（不登录），截图、查报错和超出屏幕的元素，"
                                       "挑出的问题记进反馈表交给 MAGI。在后台跑，几分钟后在这条消息下面回报。人说'扫一遍''找找 bug''手机上看看有什么问题'就用这个",
        "parameters": {"type": "object", "properties": {
            "urls": {"type": "array", "items": {"type": "string"}, "description": f"要看的页面，路径（如 / 、/about）或完整网址；默认首页。网站默认 {config.SITE_URL or '（没配置，要给完整网址）'}"},
            "device": {"type": "string", "enum": ["mobile", "desktop"], "description": "手机还是电脑尺寸，默认手机"},
            "crawl": {"type": "boolean", "description": "要不要顺着第一页上的链接多看几页（最多 8 页），人说'全站''各个页面'时 true"},
            "focus": {"type": "string", "description": "人特别要看的东西，比如'图标闪不闪''文字截断'，没有就空"}}}}},
    {"type": "function", "function": {
        "name": "gap", "description": "有人要你做一件你还没接上能力的事（你的工具和能力清单里都没有）时，用这个记下来，以后补上。记完回对方：我这边还没接上这个能力，已经记下。",
        "parameters": {"type": "object", "properties": {
            "what": {"type": "string", "description": "对方想让你做的事，一句话"}}, "required": ["what"]}}},
    {"type": "function", "function": {
        "name": "fix", "description": "让 MAGI 修某一条反馈（排进队列，三台会依次处理，最后开 PR）。人说\"继续\"\"重试\"\"再来一次\"也用这个；人补充的说明（截图里是什么、到底想要什么）放进 decision",
        "parameters": {"type": "object", "properties": {
            "number": {"type": "string", "description": "反馈编号，如 FB-0012"},
            "decision": {"type": "string", "description": "人给的决定或范围，没有就空"}},
            "required": ["number"]}}},
    {"type": "function", "function": {
        "name": "job", "description": "看 MAGI 处理某一条反馈的经过：走到哪一步、出没出错、为什么挂了（读它的日志）。问'为什么挂了''卡在哪'就用这个",
        "parameters": {"type": "object", "properties": {"number": {"type": "string", "description": "反馈编号，如 FB-0021"}},
                       "required": ["number"]}}},
    {"type": "function", "function": {
        "name": "journal", "description": f"查 {config.FIX_NAME} 和 {config.DIGEST_NAME} 的工作日志（每件事一行：时间、谁、做了什么、编号、链接）。问'某某修了没''最近做了什么'先查这个",
        "parameters": {"type": "object", "properties": {
            "keyword": {"type": "string", "description": "关键词，可空（空就看最近的）"},
            "days": {"type": "integer", "description": "查最近几天，默认 30"}}}}},
    {"type": "function", "function": {
        "name": "pr", "description": "查 GitHub 上 PR 的状态（开着/已合并/关了、有没有冲突、检查结果），给了 PR 号还会带上 review 意见、行内评论和普通评论的全文。"
                                     "给 PR 号或链接；空则列 MAGI 最近开的 PR",
        "parameters": {"type": "object", "properties": {"number": {"type": "string"}}}}},
    {"type": "function", "function": {
        "name": "rework", "description": "让 MAGI 按某个 PR 上的 review 意见返工：在原分支上改（有冲突先解），推到同一个 PR，在 PR 上逐条回复，改完在这条消息下面回人。"
                                         "人说'返工''按 review 改''PR 有意见去改一下'就用这个，不要让人把意见贴过来，MAGI 自己会去 PR 上读",
        "parameters": {"type": "object", "properties": {
            "number": {"type": "string", "description": "PR 号或链接"},
            "note": {"type": "string", "description": "人额外交代的，没有就空"}}, "required": ["number"]}}},
    {"type": "function", "function": {
        "name": "code_search", "description": f"在代码 {config.BASE_BRANCH} 分支的最新版本里搜（会先拉最新）。问'平台有没有某功能''某个修复上没上'，日志和表里查不清时用这个确认",
        "parameters": {"type": "object", "properties": {
            "pattern": {"type": "string", "description": "要搜的词或正则（不分大小写），比如 display_name、rename、改名"},
            "path": {"type": "string", "description": "只搜某个目录，如 src，可空"}},
            "required": ["pattern"]}}},
    {"type": "function", "function": {
        "name": "read_code", "description": f"读 {config.BASE_BRANCH} 分支最新版本里某个文件的一段",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "start": {"type": "integer", "description": "从第几行开始，默认 1"},
            "lines": {"type": "integer", "description": "读几行，默认 80，最多 200"}},
            "required": ["path"]}}},
]

MIRROR = config.HOME / "mirror.git"  # 只读的代码镜像，跟 MAGI 修 Bug 用的那份代码分开
BRANCH = config.BASE_BRANCH
_fetched = [0.0]


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


# ---------- 工具 ----------

def tool_report(args, who):
    kind = {"bug": "🐞 遇到了 Bug", "idea": "💡 有个建议", "help": "🙋 不会用，想求助"}.get(args.get("kind"), "🐞 遇到了 Bug")
    fields = {"具体说说": f"{args['description'].strip()}\n（{who}在飞书里告诉 MAGI 的）", "你遇到的是？": kind}
    if args.get("page"):
        fields["在哪个页面？"] = args["page"]
    if args.get("do_it"):  # 人点名要做的：发卡片时直接排进 MAGI 的队列，MAGI 不会推回给人
        fields["人的决定"] = f"{who}在飞书里让 MAGI 做这一条"
    shots = _recent_images.pop(getattr(_ctx, "key", ""), [])
    tokens = [t for t in (upload_to_table(p) for p in shots) if t]
    if tokens:
        fields["截个图？"] = [{"file_token": t} for t in tokens]
    rec = feishu("POST", f"/bitable/v1/apps/{bot.BASE}/tables/{bot.TABLE}/records", {"fields": fields})["record"]
    return {"ok": True, "note": "已写进反馈表，2 分钟内会分配编号、发卡片" + ("，已排进 MAGI 的队列，MAGI 会自己做完并开 PR" if args.get("do_it") else ""),
            "record_id": rec["record_id"]}


def tool_status(args, who):
    recs = sorted(records(), key=lambda r: r.get("提交时间") or 0)
    rows = [{"编号": r.get("编号"), "摘要": r.get("AI 摘要") or (r.get("具体说说") or "")[:40], "分类": first(r.get("AI 分类")),
             "处理状态": first(r.get("处理状态")), "MAGI 进度": r.get("MAGI 进度") or "",
             "PR": (r.get("PR 链接") or {}).get("link", "") if isinstance(r.get("PR 链接"), dict) else (r.get("PR 链接") or "")}
            for r in recs]
    n = (args.get("number") or "").strip().upper()
    if n:
        rows = [x for x in rows if x["编号"] == n] or [{"错误": f"没有 {n} 这一条"}]
    return {"反馈": rows[-15:], "提示": "微信群截图收没收到、整理到哪，用 overview 查"}


def _hm(ms):
    return time.strftime("%m-%d %H:%M", time.localtime(int(ms or 0) / 1000)) if ms else ""


def intake(n=5):
    """微信群截图表最近 n 条：收到没、整理到哪、哪些交给了 MAGI。
    意见那部分交给舆情线，这里只说"已交给舆情线"，不读汇报内容。"""
    if not config.SCREENSHOT_TABLE:
        return "没开微信群截图这条入口"
    out = []
    for r in sorted(records(config.SCREENSHOT_TABLE), key=lambda r: int(r.get("提交时间") or 0))[-n:]:
        st = first(r.get("状态")) or "待处理"
        fb = [x.split()[0] for x in str(r.get("写入的反馈") or "").replace("、", "\n").split("\n") if x.strip() and x.strip() != "无"]
        row = {"第几条": r.get("编号"), "提交时间": _hm(r.get("提交时间")), "状态": st,
               "截图张数": len(r.get("截图") or [])}
        if st in ("", "待处理"):
            row["说明"] = "收到了，情报部还没开始整理（每 3 分钟看一次）"
        elif st == "处理中":
            row["说明"] = "情报部正在整理（读截图、去掉真名、挑出 Bug 和意见），一般几分钟"
        elif st == "已完成":
            row["整理完于"] = _hm(r.get("处理时间"))
            row["交给 MAGI 的"] = fb or "没有（这批里没挑出要修的 Bug）"
            row["意见"] = f"已交给 {config.called(config.DIGEST_NAME, config.DIGEST_CHAR)} 汇报。内容和后续不归我"
        else:
            row["说明"] = "情报部整理失败：" + str(r.get("汇总") or "")[:120]
        out.append(row)
    return out


def started_at(no):
    """magi.log 里这一条最近一次"在工位 k 开工"的时间；以前几次跑留下的日志不算这一次。"""
    try:
        lines = (config.DATA / "magi.log").read_text(encoding="utf-8", errors="replace").splitlines()[-3000:]
        for line in reversed(lines):
            if f"{no} 在工位" in line and "开工" in line:
                return time.mktime(time.strptime(line[:19], "%Y-%m-%d %H:%M:%S"))
    except Exception:
        pass
    return 0


def p_lock_time(k):
    """工位 k 的锁文件是什么时候拿的（这一趟开工的时间）。"""
    import magi
    try:
        return magi.slot_lock(k).stat().st_mtime
    except OSError:
        return 0


def tool_overview(args, who):
    """MAGI 整条线此刻的全貌：截图收件 → 反馈表 → 排队 → 三台各自在做什么 → PR。"""
    import magi
    res = {}
    try:
        res["微信群截图（情报部）"] = intake()
    except Exception as e:
        res["微信群截图（情报部）"] = f"读不到：{type(e).__name__}"
    recs = records()
    by_no = {r.get("编号"): r for r in recs}

    def goes(r):
        st, pg = first(r.get("处理状态")) or "待处理", r.get("MAGI 进度") or ""
        if st in ("待处理", ""):
            return "还没分拣（2 分钟内会分）"
        if st in ("无效", "重复"):
            return st + "，不处理"
        if pg in (bot.TO_DIGEST, bot.DIGEST_DONE):
            return f"是意见，交给{config.DIGEST_CHAR}" + ("（已经汇报过）" if pg == bot.DIGEST_DONE else "")
        if pg == "已拆分":
            return "交给 MAGI，对齐时拆成了几条"
        if pg:
            return "交给 MAGI（" + pg + "）"
        return "发到运维群，没交给 MAGI"
    res["情报部分拣（所有入口：飞书表单、微信群截图、群里@我、巡检、认领，最近 8 条）"] = [
        {"编号": r.get("编号"), "分类": first(r.get("AI 分类")), "摘要": (r.get("AI 摘要") or "")[:30], "去向": goes(r)}
        for r in sorted(recs, key=lambda r: r.get("提交时间") or 0)[-8:]]
    slots = []
    # 工位以本机上实际的锁文件为准（返工可能临时开在别的工位），不只看配置的工位数
    ks = {1} | {int(p.stem.replace("magi.slot", "")) for p in HERE.glob("magi.slot*.lock")
                if p.stem.replace("magi.slot", "").isdigit()}
    for k in sorted(ks | set(range(1, magi.SLOTS + 1))):
        no = magi.slot_busy(k)
        if not no:
            if k <= magi.SLOTS:
                slots.append({"工位": k, "在做": "空着"})
            continue
        r = by_no.get(no) or {}
        jobs = magi.JOBS / no
        rework = (jobs / "rework.json").exists()
        names = {"准备中": "刚开工，在拉最新代码、准备环境，还没开始对齐", "对齐中": "MELCHIOR-1 在对齐", "修复中": "BALTHASAR-2 在修", "验收中": "CASPER-3 在验收"}
        logs = sorted(jobs.glob("*.log"), key=lambda p: p.stat().st_mtime) if jobs.exists() else []
        # 锁在 = 正在做。表里的进度可能还没跟上（比如刚从排队中被捡起来），这时按最近在写的那份日志说是哪一步
        step = names.get(r.get("MAGI 进度") or "")
        if not step:
            t0 = max(p_lock_time(k), started_at(no))
            fresh_logs = [x for x in logs if x.stat().st_mtime >= t0]
            who_ = fresh_logs[-1].stem.removeprefix("rework-").split("-")[0] if fresh_logs else ""
            step = {"melchior": names["对齐中"], "balthasar": names["修复中"], "casper": names["验收中"]}.get(
                who_, "刚开工，还没开始对齐：在拉最新代码、准备环境（卡片上还是排队中，这是对的）")
        cur = {"在做": no, "摘要": (r.get("AI 摘要") or "")[:40], "这一步": step, "卡片上的进度": r.get("MAGI 进度") or ""}
        if rework:
            info = json.loads((jobs / "rework.json").read_text(encoding="utf-8"))
            cur["这是返工"] = f"按 PR #{info.get('pr')} 上的 review 意见改（{info.get('who', '')}叫的），改完推到同一个 PR"
        logs = [x for x in logs if x.stat().st_mtime >= max(p_lock_time(k), started_at(no))]  # 只看这一次跑的
        if logs:
            stem = logs[-1].stem
            if stem == "balthasar-merge":
                cur["这一步"] = "BALTHASAR-2 在解和最新代码的冲突"
            elif stem.split("-")[-1].isdigit():
                cur["第几轮"] = stem.split("-")[-1]
            cur["最近一次有动静是几分钟前"] = round((time.time() - logs[-1].stat().st_mtime) / 60)
        slots.append({"工位": k, **cur})
    res["三台此刻（每个工位一条）"] = slots
    doing = {x["在做"] for x in slots}
    waiting = [r for r in recs if (r.get("MAGI 进度") or "") == "排队中" and r.get("编号") not in doing
               and (first(r.get("AI 分类")) == "Bug" or (r.get("人的决定") or "").strip())]
    res["排队等着的（按先后）"] = [{"编号": r.get("编号"), "摘要": (r.get("AI 摘要") or "")[:40]} for r in waiting] or "没有"
    # 卡住的：说清卡在哪、为什么、接下来等谁做什么
    try:
        mlog = (config.DATA / "magi.log").read_text(encoding="utf-8", errors="replace").splitlines()[-3000:]
    except OSError:
        mlog = []
    stuck = []
    for r in recs:
        st = r.get("MAGI 进度") or ""
        if st not in ("出错", "需要人来判"):
            continue
        no = r.get("编号")
        last = next((x for x in reversed(mlog) if no in x and ("→ 出错：" in x or "→ 需要人来判：" in x)), "")
        why = last.split("：", 1)[1] if "：" in last else ""
        if st == "出错":
            why = magi.explain(RuntimeError(why), "github.com" in why) if why else "原因没记下来"
            nxt = "自动重试的次数用完了。有人点卡片上的「重试 / 继续」，或者跟我说一声，就重新排队"
        else:
            why = why.removeprefix("human：").strip()
            nxt = "MELCHIOR-1 认为这件事要人拍板，已在卡片话题里 @ 了负责人。等人回答怎么定，或者补充信息后跟我说'继续'"
        stuck.append({"编号": no, "进度": st, "摘要": (r.get("AI 摘要") or "")[:40], "为什么": why[:200],
                      "什么时候": last[5:16] if last else "", "接下来": nxt})
    res["卡住要人看的"] = stuck or "没有"
    # PR 以 GitHub 上的实时状态为准
    try:
        import prwatch
        pst = json.loads(prwatch.STATE.read_text(encoding="utf-8")) if prwatch.STATE.exists() else {}
        rows = json.loads(prwatch.gh("pr", "list", "--repo", config.TARGET_REPO, "--state", "all", "--search", "head:magi/",
                                     "--limit", "12", "--json", "number,state,headRefName,isDraft,mergeable"))
        prs = []
        for p in rows:
            no = p["headRefName"].split("/", 1)[-1]
            row = {"PR": f"#{p['number']}", "编号": no}
            if p["state"] == "OPEN":
                row["状态"] = "开着，等合并" + ("（草稿）" if p["isDraft"] else "") + ("，和目标分支有冲突" if p.get("mergeable") == "CONFLICTING" else "")
                if (magi.JOBS / no / "rework.json").exists():
                    row["状态"] += "；正在按 review 意见返工"
            elif p["state"] == "MERGED":
                row["状态"] = "已合并"
            else:
                how = (pst.get(str(p["number"])) or {}).get("how", "")
                row["状态"] = f"已关闭：{how}" if how else "已关闭，没合并"
            prs.append(row)
        res["MAGI 开的 PR（GitHub 实时）"] = prs or "没有"
    except Exception as e:
        res["MAGI 开的 PR"] = f"GitHub 暂时读不到：{e}"[:200]
    res["说明"] = ("一次同时修几条看工位数。截图→情报部整理→Bug 进反馈表→排队→MELCHIOR-1 对齐→BALTHASAR-2 修→CASPER-3 验收→开 PR→人合并后上线。"
                 f"意见那部分交给{config.DIGEST_CHAR}后就不归你，别人问那条线做得怎样，就说那不归你，去问{config.DIGEST_CHAR}。")
    return res


def tool_scan(args, who):
    """在后台跑 scan.py，跑完它自己在叫它的那条消息下面回报。"""
    args = {**args, "who": who, "reply_to": getattr(_ctx, "message_id", "")}
    subprocess.Popen([sys.executable, str(HERE / "scan.py"), json.dumps(args, ensure_ascii=False)], cwd=HERE,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=open(config.DATA / "scan.out", "a"),
                     start_new_session=True)
    n = len(args.get("urls") or ["/"])
    return {"ok": True, "note": f"巡检已经开始（{n} 页起，{'电脑' if args.get('device') == 'desktop' else '手机'}尺寸），"
                                "大概 3 到 10 分钟，跑完会在这条消息下面回报；找到的问题会记进反馈表交给 MAGI。现在只需简短说一句开始了"}


def tool_gap(args, who):
    what = (args.get("what") or "").strip()[:200]
    if what:
        with GAPS.open("a", encoding="utf-8") as f:
            f.write(f"- {time.strftime('%m-%d %H:%M')} 有人想让我：{what}\n")
        bot.journal(ME, f"能力缺口：{who}想让{config.FIX_CHAR}{what}，还没接上，已记下")
    return {"ok": True, "note": "已记进能力缺口。回对方：我这边还没接上这个能力，已经记下。不要说没权限"}


def tool_fix(args, who):
    n = (args.get("number") or "").strip().upper()
    rec = next((r for r in records() if r.get("编号") == n), None)
    if not rec:
        return {"ok": False, "note": f"没有 {n} 这一条"}
    now = rec.get("MAGI 进度") or ""
    if now in ("准备中", "对齐中", "修复中", "验收中"):
        return {"ok": False, "note": f"{n} 正在处理（{now}），不用再排"}
    decision = (args.get("decision") or "").strip()
    queue(rec, who, decision)
    return {"ok": True, "note": f"{n} 已排进 MAGI 的队列，2 分钟内开始；工位都在忙的话要等前面的。"
                                "之前对齐好的方案如果还能用（没有新的决定），会直接从修复那一步接着做"}


def queue(rec, who, decision="", how="在飞书里让 MAGI 修这一条"):
    """把一条反馈（重新）排进 MAGI 的队列。人补充的说明接在「人的决定」后面，之前的决定不丢。"""
    n, old = rec.get("编号"), (rec.get("人的决定") or "").strip()
    fields = {"MAGI 进度": "排队中"}
    if decision:
        fields["人的决定"] = (old + "；" if old else "") + f"{decision}（{who}在飞书里说的）"
    elif not old:
        fields["人的决定"] = f"{who}{how}"
    update(rec["record_id"], fields)
    if rec.get("群消息ID"):
        bot.update_card(rec["群消息ID"], {**rec, **fields}, "排队中")
        try:  # 话题里说一声；飞书偶尔抽风，说不出去也不耽误排队
            bot.reply_in_thread(rec["群消息ID"], f"{who}让 MAGI 再做一次，已重新排队" + (f"。补充说明：{decision}" if decision else "。"))
        except Exception as e:
            log(f"{n} 话题里没说出去：{e}")
    bot.journal(ME, f"{who}让 MAGI 重做 {n}" + (f"：{decision}" if decision else ""), n)


def tool_job(args, who):
    """一条反馈在 MAGI 那边的处理经过：进度、失败次数、MAGI 日志里关于它的几行、最后一步的记录末尾。"""
    import magi
    n = (args.get("number") or "").strip().upper()
    rec = next((r for r in records() if r.get("编号") == n), None)
    if not rec:
        return {"错误": f"没有 {n} 这一条"}
    jobs = magi.JOBS / n
    lines = []
    try:
        lines = [x[:300] for x in (config.DATA / "magi.log").read_text(encoding="utf-8", errors="replace").splitlines() if n in x][-20:]
    except OSError:
        pass
    logs = sorted((p for p in jobs.glob("*.log")), key=lambda p: p.stat().st_mtime) if jobs.exists() else []
    last = {}
    if logs:
        text = logs[-1].read_text(encoding="utf-8", errors="replace")
        last = {"哪一步": logs[-1].stem, "记录末尾": text[-2500:]}
    fails = (jobs / "fails").read_text().strip() if (jobs / "fails").exists() else "0"
    # 此刻的切片：现在这一步从什么时候开始、跑了多久、最近一次有动静是多久以前
    now_info = {}
    stage_lines = [x for x in lines if "→ " in x]
    if stage_lines:
        try:
            t0 = time.mktime(time.strptime(stage_lines[-1][:19], "%Y-%m-%d %H:%M:%S"))
            now_info["这一步开始于"] = stage_lines[-1][11:16]
            now_info["这一步已经跑了（分钟）"] = round((time.time() - t0) / 60)
        except ValueError:
            pass
    if logs:
        now_info["最近一次有动静是几分钟前"] = round((time.time() - logs[-1].stat().st_mtime) / 60)
    now_info["每步时限（分钟）"] = {"对齐": 60, "修复": magi.BUILD_MIN, "验收": 30}
    # 出错的那几行翻成人话（用 MAGI 自己的翻译），去掉路径、退出码这些人看不懂的东西
    clean = []
    for x in lines:
        m = re.search(r"出错：(.*)$", x)
        if m:
            why = magi.explain(RuntimeError(m.group(1)), "github.com" in x or "unable to access" in x)
            x = x[:m.start()] + "出错：" + why
        clean.append(x.replace(str(config.HOME), ""))
    return {"编号": n, "MAGI 进度": rec.get("MAGI 进度") or "", "人的决定": rec.get("人的决定") or "",
            "PR": (rec.get("PR 链接") or {}).get("link", "") if isinstance(rec.get("PR 链接"), dict) else "",
            "失败次数": fails, "此刻": now_info, "MAGI 日志": clean, "最后一步": last,
            "说明": "melchior=MELCHIOR-1 对齐，balthasar-N=BALTHASAR-2 第 N 轮修复，casper-N=CASPER-3 第 N 轮验收，photo=拍截图。"
                    "回答时用人话说卡在哪一步、为什么、现在怎样。不要说文件路径、退出码、原始报错这些，提问的人看不懂。"}


def tool_journal(args, who):
    kw = (args.get("keyword") or "").strip().lower()
    rows = [{"时间": time.strftime("%m-%d %H:%M", time.localtime((r.get("时间") or 0) / 1000)), "谁": first(r.get("谁")),
             "做了什么": r.get("做了什么") or "", "编号": r.get("相关编号") or "",
             "链接": (r.get("链接") or {}).get("link", "") if isinstance(r.get("链接"), dict) else (r.get("链接") or "")}
            for r in bot.journal_entries(int(args.get("days") or 30))]
    if kw:
        rows = [x for x in rows if kw in json.dumps(x, ensure_ascii=False).lower()]
    return {"日志": rows[-30:] or "没有查到"}


def git(*a, timeout=60):
    return subprocess.run(["git", "--git-dir", str(MIRROR), *a], capture_output=True, text=True, timeout=timeout)


def fresh():
    """镜像没有就先建一个；两分钟内拉过就不再拉。返回最新提交的说明。"""
    if not MIRROR.exists() and config.REPO_GIT_URL:
        MIRROR.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "-q", "--mirror", config.REPO_GIT_URL, str(MIRROR)], capture_output=True, timeout=1800)
    if time.time() - _fetched[0] > 120:
        r = git("fetch", "-q", "origin", timeout=180)
        if r.returncode == 0:
            _fetched[0] = time.time()
    return git("log", "-1", "--format=%h %cd", "--date=format:%m-%d %H:%M", BRANCH).stdout.strip()


def tool_pr(args, who):
    n = (args.get("number") or "").strip().rstrip("/").split("/")[-1].lstrip("#")
    fields = "number,title,state,isDraft,url,createdAt,mergedAt,closedAt,headRefName"
    if n:
        fields += ",baseRefName,mergeable,reviewDecision,statusCheckRollup"
    cmd = ["gh", "pr", "view", n] if n else ["gh", "pr", "list", "--state", "all", "--search", "head:magi/", "--limit", "10"]
    r = subprocess.run(cmd + ["--repo", config.TARGET_REPO, "--json", fields], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        return {"错误": r.stderr[-300:]}
    out = json.loads(r.stdout)
    if n:
        import prwatch
        try:
            texts = prwatch.comments_since(n, "")
            out["review 意见和评论（MAGI 自己发的不算）"] = [f"[{w} · {k} · {t[:16]}] {b[:2500]}" for t, w, k, b in texts][-12:] or "没有"
        except Exception as e:
            out["review 意见和评论"] = f"读取失败：{e}"
        checks = out.pop("statusCheckRollup", None) or []
        out["检查"] = [f"{c.get('name') or c.get('context')}：{c.get('conclusion') or c.get('state')}" for c in checks] or "没有检查"
        out["说明"] = "mergeable=CONFLICTING 表示和目标分支有冲突。PR 被关掉但评论里说通过别的 PR 合进去了，就是已经合入。"
    return out


def tool_rework(args, who):
    """按 PR 上的 review 意见返工：排进 MAGI 的队列，改完 MAGI 会在这条消息下面回复。"""
    import prwatch
    ok, note = prwatch.queue_rework(args.get("number") or "", who, getattr(_ctx, "message_id", ""), (args.get("note") or "").strip())
    return {"ok": ok, "note": note}


def tool_code_search(args, who):
    ver = fresh()
    cmd = ["grep", "-n", "-I", "-i", "-E", "--max-count", "5", args["pattern"], BRANCH]
    if args.get("path"):
        cmd += ["--", args["path"]]
    lines = git(*cmd).stdout.splitlines()
    return {f"{BRANCH} 最新提交": ver, "命中": [x[len(BRANCH) + 1:300] for x in lines[:40]], "总共": len(lines)}


def tool_read_code(args, who):
    ver = fresh()
    text = git("show", f"{BRANCH}:{args['path'].lstrip('/')}").stdout.splitlines()
    start, n = max(1, int(args.get("start") or 1)), min(200, int(args.get("lines") or 80))
    return {f"{BRANCH} 最新提交": ver, "文件": args["path"], "共几行": len(text),
            "内容": "\n".join(f"{i}: {t[:240]}" for i, t in enumerate(text[start - 1:start - 1 + n], start))}


TOOL_FUNCS = {"report": tool_report, "status": tool_status, "fix": tool_fix, "journal": tool_journal,
              "pr": tool_pr, "code_search": tool_code_search, "read_code": tool_read_code, "job": tool_job,
              "overview": tool_overview, "scan": tool_scan, "rework": tool_rework, "gap": tool_gap}
WRITE_TOOLS = ("report", "fix", "scan", "rework", "gap")


# ---------- 对话 ----------

def llm(messages, tools=None):
    tools = TOOLS if tools is None else tools
    body = json.dumps({"model": MODEL, "messages": messages, **({"tools": tools} if tools else {}), "temperature": 0.6}).encode()
    req = urllib.request.Request(env("LLM_BASE_URL").rstrip("/") + "/chat/completions", data=body, method="POST",
                                 headers={"content-type": "application/json", "authorization": "Bearer " + env("LLM_API_KEY")})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)["choices"][0]["message"]


_mem_lock = threading.Lock()


def memory():
    try:
        return json.loads(MEMORY.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


_ctx = threading.local()  # 当前在回哪个对话（工具里要用，比如报反馈时附上这个对话里收到的图）


def answer(key, who, text, remember=True, readonly=False):
    """readonly：别人（比如舆情机器人）替人来问，只查不动手——不给 report / fix 这些，也不记进对话记忆。"""
    _ctx.key = key
    with _mem_lock:
        history = memory().get(key, []) if remember else []
    system = PERSONA + "\n\n下面是你的能力清单，回答'你能不能做某事'以它为准：\n" + abilities()
    if readonly:
        system += (f"\n\n这次是 {config.called(config.DIGEST_NAME, config.DIGEST_CHAR)} 替别人来问你 {ME} 这条线的事。"
                   "只查、只答，不记反馈、不排队。答得短而全，会有人转述。")
    messages = [{"role": "system", "content": system}] + history + [{"role": "user", "content": f"{who}：{text}"}]
    tools = [t for t in TOOLS if t["function"]["name"] not in WRITE_TOOLS] if readonly else TOOLS
    for _ in range(8):  # 最多连着调几次工具（查代码可能要搜几次、读几段）
        msg = llm(messages, tools)
        calls = msg.get("tool_calls") or []
        if not calls:
            reply = (msg.get("content") or "……").strip()
            break
        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        for c in calls:
            name = c["function"]["name"]
            args = {}
            try:
                args = json.loads(c["function"].get("arguments") or "{}")
                if readonly and name in WRITE_TOOLS:
                    raise PermissionError("这次只查不动手")
                out = TOOL_FUNCS[name](args, who)
            except Exception as e:
                out = {"ok": False, "error": str(e)[:300]}
            log(f"{key} 工具 {name} {json.dumps(args, ensure_ascii=False)[:200]} → {json.dumps(out, ensure_ascii=False)[:200]}")
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": json.dumps(out, ensure_ascii=False)})
    else:
        # 工具次数用完了：不调工具，按已经查到的直接回答，别甩一句"做不完"
        messages.append({"role": "user", "content": "（查得够多了，不要再调工具。按上面已经查到的直接回答；没查到的就说没查到。）"})
        try:
            reply = (llm(messages, []).get("content") or "").strip() or "查到一半，没查完。稍后再问我。"
        except Exception:
            reply = "查到一半，没查完。稍后再问我。"
    if not remember:
        return reply
    with _mem_lock:
        m = memory()
        h = m.get(key, []) + [{"role": "user", "content": f"{who}：{text}"}, {"role": "assistant", "content": reply}]
        m[key] = h[-TURNS * 2:]
        MEMORY.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    return reply


# ---------- 飞书 ----------

seen = deque(maxlen=500)  # 长连接偶尔重发同一条

# 群里的机器人是谁（飞书里 @ 的显示名 → 给模型看的说明）
BOTS = {config.DIGEST_NAME: config.called(config.DIGEST_NAME, config.DIGEST_CHAR, "管舆情汇报的那个机器人"), ME: f"{ME}（就是你自己）",
        **{n: f"{n}（群里另一个机器人，不是这套系统的）" for n in config.OTHER_BOTS}}


def text_of(message):
    """取出纯文字，去掉 @ 的占位符。"""
    try:
        content = json.loads(message.content or "{}")
    except json.JSONDecodeError:
        return ""
    if message.message_type == "text":
        text = content.get("text", "")
    elif message.message_type == "post":
        body = content.get("content") or (content.get("zh_cn") or {}).get("content") or []
        text = "".join(seg.get("text", "") for para in body for seg in para if seg.get("tag") in ("text", "md"))
    else:
        return ""
    # @ 的占位符（@_user_1）换成名字：@ 我自己的去掉，@ 别人的写成 @名字，不然模型不知道问的是谁
    try:
        me = my_open_id()
    except Exception:
        me = ""
    for m in message.mentions or []:
        oid = m.id.open_id if m.id else ""
        name = m.name or "某人"
        if oid and oid == me:  # 只 @ 了我：去掉；还 @ 了别人：留着位置，好看出这句是冲谁问的
            label = "" if len(message.mentions) == 1 else f"@{ME}（就是你）"
        else:
            label = "@" + BOTS.get(name, name)
        text = text.replace(m.key, label)
    return text.strip()


def image_keys(message):
    """消息里的图片（单发的图片，或者图文混排里的图）。"""
    try:
        content = json.loads(message.content or "{}")
    except json.JSONDecodeError:
        return []
    if message.message_type == "image":
        return [content.get("image_key")] if content.get("image_key") else []
    if message.message_type == "post":
        body = content.get("content") or (content.get("zh_cn") or {}).get("content") or []
        return [seg["image_key"] for para in body for seg in para if seg.get("tag") == "img" and seg.get("image_key")]
    return []


SHOTS = config.DATA / "chat-images"  # 聊天里收到的图，报反馈时可以附进表里
_recent_images = {}  # 对话 key → 最近收到的图片路径


def upload_to_table(p):
    """把一张图传进反馈多维表格，返回附件 token；传不上返回空。"""
    try:
        data = Path(p).read_bytes()
        b = "----magi" + str(time.time_ns())
        fields = {"file_name": Path(p).name, "parent_type": "bitable_image", "parent_node": bot.BASE, "size": str(len(data))}
        body = b"".join(f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode() for k, v in fields.items())
        body += (f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{Path(p).name}\"\r\n"
                 "Content-Type: image/png\r\n\r\n").encode() + data + f"\r\n--{b}--\r\n".encode()
        token = bot.fresh_token()
        req = urllib.request.Request(bot.FEISHU + "/drive/v1/medias/upload_all", data=body, method="POST",
                                     headers={"authorization": "Bearer " + token, "content-type": "multipart/form-data; boundary=" + b})
        r = json.load(urllib.request.urlopen(req, timeout=60))
        return r["data"]["file_token"] if r.get("code") == 0 else ""
    except Exception as e:
        log(f"图传不进表：{e}")
        return ""


def look(message_id, keys, key):
    """下载图片，让会看图的模型把图里的内容写成文字。返回给对话模型看的文字。"""
    SHOTS.mkdir(exist_ok=True)
    token = bot.fresh_token()
    out = []
    for i, k in enumerate(keys[:4]):
        req = urllib.request.Request(f"{bot.FEISHU}/im/v1/messages/{message_id}/resources/{k}?type=image",
                                     headers={"authorization": "Bearer " + token})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
        p = SHOTS / f"{message_id[-10:]}-{i}.png"
        p.write_bytes(data)
        _recent_images.setdefault(key, []).append(p)
        _recent_images[key] = _recent_images[key][-4:]
        b64 = base64.b64encode(data).decode()
        body = json.dumps({"model": config.VISION_MODEL, "messages": [{"role": "user", "content": [
            {"type": "text", "text": f"这是有人在飞书里发来的截图，多半是{config.about()}的页面或者聊天记录。"
                                     "用中文把图里的内容如实写出来：是什么页面、上面写了什么字、有没有报错或异常的地方。不要猜测和评论。"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}}]}]}).encode()
        req = urllib.request.Request(env("LLM_BASE_URL").rstrip("/") + "/chat/completions", data=body, method="POST",
                                     headers={"content-type": "application/json", "authorization": "Bearer " + env("LLM_API_KEY")})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                out.append(f"[图片 {i + 1} 的内容：{json.load(r)['choices'][0]['message']['content'].strip()}]")
        except Exception as e:
            log(f"看图失败：{e}")
            out.append(f"[图片 {i + 1}：看图的模型没回应，只知道发来了一张图]")
    return "\n".join(out)


_me = [""]


def my_open_id():
    """这个机器人自己的 open_id（用来判断群里 @ 的是不是自己）。"""
    if not _me[0]:
        token = bot.fresh_token()
        r = bot.http("GET", bot.FEISHU + "/bot/v3/info", None, {"authorization": "Bearer " + token})
        _me[0] = (r.get("bot") or {}).get("open_id", "")
        log(f"自己的 open_id：{_me[0]}")
    return _me[0]


def handle(data: P2ImMessageReceiveV1):
    msg, sender = data.event.message, data.event.sender
    if msg.message_id in seen or (sender and sender.sender_type != "user"):
        return
    seen.append(msg.message_id)
    if msg.chat_type == "group":
        # 群里只回 @ 了自己的；@ 别的机器人的不回
        me = my_open_id()
        # 自己卡片的话题里，没 @ 任何人的话也是在跟它说（比如"现在在截图吗"），照样回
        own_thread = bool(msg.root_id) and not (msg.mentions or []) and any(
            r.get("群消息ID") == msg.root_id for r in records())
        if not own_thread and not any(m.id and m.id.open_id == me for m in (msg.mentions or [])):
            # 没 @ 我的：看看是不是有人直接在群里报 Bug，晾久了没人认领再去问
            sid = sender.sender_id.open_id if sender and sender.sender_id else ""
            threading.Thread(target=watch.seen, args=(msg, sid, text_of(msg), image_keys(msg)), daemon=True).start()
            return
    text = text_of(msg)
    keys = image_keys(msg)
    if not text and not keys:
        text = "（发来一条我读不了的消息，比如文件或语音）"
    key = msg.chat_id if msg.chat_type == "p2p" else (msg.root_id or msg.message_id)
    sender_id = sender.sender_id.open_id if sender and sender.sender_id else ""
    name = watch.name_of(sender_id) if sender_id else ""
    who = name if name and name != "群里的同事" else (f"同事（{sender_id[-6:]}）" if sender_id else "同事")

    def work():
        q = text
        if msg.chat_type == "group" and msg.root_id:
            # 在某条反馈卡片的话题里问的：告诉它说的是哪一条
            rec = next((r for r in records() if r.get("群消息ID") == msg.root_id), None)
            if rec:
                q = f"（这段对话在 {rec.get('编号')} 这张反馈卡片的话题里，没说编号时指的就是它）{text}"
            w = watch.load().get(msg.root_id)
            if w and w.get("stage") == "asked":
                q = (f"（这是群里有人报的 Bug「{w['summary']}」，你问过'可以由我来修吗'。后台会看大家的回复，"
                     "同意或没人反对就自动交给 MAGI，所以你不要 report、不要 fix，只简短回应一句。）") + text
        elif msg.chat_type == "group" and name:
            # 不在卡片话题里：附上这个人最近报的几条，免得拿别的编号去答
            mine = [r for r in records() if name in (r.get("具体说说") or "") + (r.get("人的决定") or "")][-3:]
            if mine:
                q = "（" + name + "最近报的：" + "；".join(f"{r.get('编号')} {r.get('AI 摘要') or ''}（{r.get('MAGI 进度') or ''}）" for r in mine) + "）" + text
        if keys:
            try:
                q += ("\n" if q else "") + f"（发来了 {len(keys)} 张图，已经替你看过，内容如下；要报反馈时这些图会自动附上）\n" + look(msg.message_id, keys, key)
            except Exception as e:
                log(f"取图失败：{e}")
                q += "（发来了图，但没取到）"
        _ctx.message_id = msg.message_id  # 巡检跑完要回到这条消息下面
        try:
            reply = answer(key, who, q)
        except Exception as e:
            log(f"回话失败：{e}")
            reply = "MAGI 那边没有回应。稍后再试。"
        try:
            feishu("POST", f"/im/v1/messages/{msg.message_id}/reply",
                   {"msg_type": "text", "content": json.dumps({"text": reply}, ensure_ascii=False),
                    "reply_in_thread": msg.chat_type == "group"})
            log(f"{msg.chat_type} {key[-8:]} 问：{text[:80]} 答：{reply[:80]}")
        except Exception as e:
            log(f"发回复失败：{e}")

    threading.Thread(target=work, daemon=True).start()  # 别卡住长连接的回调


def report_now(record_id, who):
    """「看现状」按钮：查一下这条此刻的情况，在卡片话题里用两三句话报。"""
    try:
        rec = next((r for r in records() if r["record_id"] == record_id), None)
        if not rec or not rec.get("群消息ID"):
            return
        no = rec.get("编号")
        reply = answer(rec["群消息ID"], who, f"（{who}点了卡片上的「看现状」）用 job 查 {no}，用两三句人话报它此刻的情况："
                       "在哪一步、这一步跑了多久、最近在做什么、有没有卡住的迹象（很久没动静就直说）。")
        bot.reply_in_thread(rec["群消息ID"], f"**{no} 现状**\n{reply}")
        log(f"{no} 看现状 → {reply[:80]}")
    except Exception as e:
        log(f"看现状出错：{e}")


def on_card(data: P2CardActionTrigger):
    """卡片上的按钮：「看现状」和「重试 / 继续」，谁都能点。"""
    ev = data.event
    value = (ev.action.value if ev and ev.action else None) or {}
    oid = ev.operator.open_id if ev.operator else ""
    who = f"同事（{oid[-6:]}）" if oid else "同事"
    if value.get("magi") == "status":
        threading.Thread(target=report_now, args=(value.get("record_id"), who), daemon=True).start()
        return P2CardActionTriggerResponse({"toast": {"type": "info", "content": "我去看一下。"}})
    if value.get("magi") != "retry":
        return P2CardActionTriggerResponse({})
    try:
        rec = next((r for r in records() if r["record_id"] == value.get("record_id")), None)
        if not rec:
            return P2CardActionTriggerResponse({"toast": {"type": "error", "content": "找不到这条反馈"}})
        if (rec.get("MAGI 进度") or "") in ("排队中", "准备中", "对齐中", "修复中", "验收中"):
            return P2CardActionTriggerResponse({"toast": {"type": "info", "content": "已经在排队或在修了"}})
        threading.Thread(target=queue, args=(rec, who, "", "点了重试"), daemon=True).start()  # 回调要 3 秒内回，慢活放后台
        log(f"{rec.get('编号')} {who} 点了重试")
        return P2CardActionTriggerResponse({"toast": {"type": "success", "content": "明白了。已重新排队。"}})
    except Exception as e:
        log(f"重试按钮出错：{e}")
        return P2CardActionTriggerResponse({"toast": {"type": "error", "content": "没排上，稍后再试"}})


def main():
    lack = config.missing("FEISHU_APP_ID", "FEISHU_APP_SECRET", "FEISHU_BASE", "FEEDBACK_TABLE", "FEISHU_CHAT_ID",
                          "LLM_BASE_URL", "LLM_API_KEY", "TARGET_REPO")
    if lack:
        print("配置不全，先在 secrets.env 里填上：" + "、".join(lack), file=sys.stderr)
        sys.exit(1)
    handler = (lark.EventDispatcherHandler.builder("", "").register_p2_im_message_receive_v1(handle)
               .register_p2_card_action_trigger(on_card).build())
    client = lark.ws.Client(env("FEISHU_APP_ID"), env("FEISHU_APP_SECRET"), event_handler=handler,
                            log_level=lark.LogLevel.WARNING, domain=config.FEISHU_API.replace("/open-apis", ""))
    log("MAGI 对话入口启动")
    threading.Thread(target=watch.loop, daemon=True).start()  # 群里没人认领的 Bug，到点去问
    import prwatch
    threading.Thread(target=prwatch.loop, daemon=True).start()  # MAGI 的 PR：新的 review 意见自动返工，合并/关掉记一笔
    client.start()


if __name__ == "__main__":
    main()
