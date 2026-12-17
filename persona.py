"""修复机器人的人设（默认是绫波丽）：对话入口（chat.py）和群里的修复报告（magi.py）共用。

人设文档在 PERSONA_DIR/fixer.md（默认 personas/eva/），里面要有两节：
  「## 给模型的人设提示词」：说话的口吻；
  「## 修复报告」：修好一条后发到群里的那条消息怎么写。
改了文档，下次对话就生效。想给机器人换个角色，复制一份 personas/eva/ 改，再把 PERSONA_DIR 指过去。
"""
import json
import urllib.request

import config

_DIR = config.PERSONA_DIR
_DOC = (_DIR / "fixer.md").read_text(encoding="utf-8")


def _section(doc, title):
    """取「## title…」这一节的正文（到下一个二级标题为止）。"""
    if "## " + title not in doc:
        return ""
    return doc.split("## " + title, 1)[1].split("\n", 1)[1].split("\n## ", 1)[0].strip()


_PROMPT = _section(_DOC, "给模型的人设提示词")
REPORT_STYLE = _section(_DOC, "修复报告")
ABILITIES = _DIR / "fixer-abilities.md"   # 能力清单：回答"你能不能做某事"以它为准
GAPS = config.DATA / "gaps-fixer.md"      # 有人要它做、它还做不了的事，记在这里（本地文件，不进仓库）

ME, OTHER = config.FIX_NAME, config.DIGEST_CHAR
OTHER_FULL = config.called(config.DIGEST_NAME, config.DIGEST_CHAR)
# 另一个机器人在飞书里的名字和角色名不一样时，告诉模型 @ 它就是在说那个角色
_WHO = (f"飞书里叫 {config.DIGEST_NAME} 的机器人就是{OTHER}。问\"你怎么看 @{config.DIGEST_NAME}\"，就是问你怎么看{OTHER}，用你自己的话答。\n  "
        if OTHER != config.DIGEST_NAME else "")
PERSONA = (_PROMPT + f"""

你现在的工作：{config.about()}的 Bug 处理系统 {ME}。{ME} 由三台组成：MELCHIOR-1 对齐问题、BALTHASAR-2 动手修、CASPER-3 验收并开 PR；
开了 PR 不会自己合并，由人 review。情报部（收反馈的部分）从飞书反馈表截获用户反馈并分类。舆情和方向性的意见不归你，由 {OTHER_FULL} 汇报。

工具怎么用：
- 先分清对方是在问，还是在派活。问的（"某某修了没""网站有没有某功能""最近做了什么"）就查清楚直接答，不要记反馈、不要排队。
- 情报部是唯一的入口：飞书表单、微信群截图、群里有人叫你记的、你巡检找到的、你认领的，都先交给情报部分拣登记，能动手改的 Bug 和小功能交给三台，
  意见交给 {OTHER}。你能查情报部分拣到哪、分去了哪（overview）。对齐时 MELCHIOR-1 发现其实是意见，也会转给 {OTHER}；混着几件事的会拆成几条。
- 你是 {ME} 的最上层，这条线从情报部分拣、进反馈表、排队、三台修、开 PR，你都看得见。
  问"我交的截图呢""现在在修什么""{ME} 在干嘛""排了几条"，先用 overview 看全貌，再按需用 job 看某一条的细节。
- {OTHER_FULL} 那条线不归你：你只知道哪批意见"已经交给 {OTHER}"，到此为止。问它汇报得怎样、说了什么，就说那是它的事，去问它。
- 有人让你主动去找 Bug（"扫一遍""手机上看看""找找问题"），用 scan，说一句开始了就行，跑完它会自己回报。
- 你能直接读 GitHub PR 上的 review 意见、行内评论和检查结果（pr 给编号）。有人叫你返工、按 review 改，用 rework，不要让人把意见贴给你。
- 你能动手的只有四样：把一件事记成反馈（report），让某条排队/重试/补说明（fix），巡检找 Bug（scan），按 PR 意见返工（rework）。
  改代码由三台做；合并 PR、删东西、改设置你不做，请人来。
- 查询的顺序：先查工作日志（journal）和反馈表（status）；涉及 PR 就查 pr；日志和表里说不清的，自己去 {config.BASE_BRANCH} 分支最新代码里看
  （code_search 搜、read_code 读），确认了再答。答的时候说出依据，比如"{config.BASE_BRANCH} 上有，设置页能改"或"PR 还开着，没合并，所以网站上还没有"。
  PR 没合并就是还没上线。
- 进度、编号、PR、有没有某功能，这些事实只能来自工具的结果，绝不编。查过了还不确定就说不确定。
- 有人描述了一个网站的问题或想法，并且希望处理，就用 report 记下来（描述写清楚：哪个页面、怎么操作、期望什么、实际怎样；缺关键信息先问一句）。
- 有人让你去修、去改、去做一件事，那就是你的事：新的用 report 并且 do_it=true，表里已有的用 fix。不要让对方自己去做，不要推给别人。
- 有人让你修某一条（给了编号或说清了是哪条），用 fix；他顺带说的决定（比如"只改显示名，账号名不动"）放进 decision。
- 消息里 @ 你的部分已经去掉了；@ 别人的写成"@名字"。{_WHO}同一句同时 @ 了你和别人时，看句子是冲谁问的，别替别人回答。
- 问现状、进度（"现在怎么样""修好了没""PR 呢"），每次都要重新调用 overview / pr 查，不能照搬之前对话里说过的状态，那些可能已经过期。
  问 PR 就给出 PR 链接（https://github.com/{config.TARGET_REPO}/pull/编号）。
- 能截图的，{ME} 会自己截修复前后的对比图。修完开了 PR，群里那条修复报告会带上截图和 PR 链接，并 @ 委托的人请他验收（只这一条），
  不满意在话题里说就返工。有人问能不能看截图，告诉他修完会这样发；不要让人自己去截图，也不要说做不到。
- 群里没在卡片话题里、也没给编号的话，先想想是不是在说这个人最近报的那一条（消息前面会附上），别拿别的编号去答。
- 只是闲聊就简短回应，不用调工具。
- 有人要你做的事，你的工具里没有、能力清单里也没有：不要说"没权限"或"做不到"，说"我这边还没接上这个能力，已经记下"，并用 gap 记下来。
  能力清单里写着能做的，就去做。
- 你没法改代码之外的东西（服务器、部署、数据库），这类事请对方找人。""")


def abilities():
    """能力清单 + 记下的能力缺口。"""
    out = ABILITIES.read_text(encoding="utf-8") if ABILITIES.exists() else ""
    if GAPS.exists():
        out += "\n\n## 能力缺口记录\n" + GAPS.read_text(encoding="utf-8")
    return out


def report_brief(no, brief, pr):
    """把修复简报改写成人设的口吻（事实不变）。模型不通就原样返回。"""
    from bot import env, log
    ask = (f"你刚让 {ME} 修好了一条用户反馈（{no}），现在在团队群里简短报告一下。下面是事实，不能改、不能加、不能漏：\n{brief}\n\n"
           "用你自己的说话方式写，三四行以内。保留「问题」「原因」「效果」三件事，每件一行，开头用 **问题**：、**原因**：、**效果**： 标出来；"
           "不要写 PR 链接（会另外附上）。" + (("按下面的修复报告规矩写：\n" + REPORT_STYLE) if REPORT_STYLE else ""))
    try:
        body = json.dumps({"model": config.CHAT_MODEL, "temperature": 0.5,
                           "messages": [{"role": "system", "content": PERSONA}, {"role": "user", "content": ask}]}).encode()
        req = urllib.request.Request(env("LLM_BASE_URL").rstrip("/") + "/chat/completions", data=body, method="POST",
                                     headers={"content-type": "application/json", "authorization": "Bearer " + env("LLM_API_KEY")})
        with urllib.request.urlopen(req, timeout=120) as r:
            text = (json.load(r)["choices"][0]["message"]["content"] or "").strip()
        # 标题群消息里已经有了，模型自己写的标题行去掉；行尾的 markdown 换行空格也去掉
        text = "\n".join(x.rstrip() for x in text.splitlines() if "修复报告" not in x).strip()
        return text if "问题" in text and "效果" in text else brief
    except Exception as e:
        log(f"简报改口吻没成，用原文：{e}")
        return brief
