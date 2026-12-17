"""在一个空的飞书多维表格里建好三张表：用户反馈、工作日志、微信群截图。建完表 ID 会自动写回配置。

先做好：
  1. 飞书开放平台建一个自建应用（修复机器人），开通多维表格、消息相关权限，拿到 FEISHU_APP_ID / FEISHU_APP_SECRET；
  2. 新建一个多维表格，把这个应用加为协作者（可编辑），从网址里拿到 app_token 填进 FEISHU_BASE。
用法：python3 cli.py tables [--no-screenshot]（也可以直接跑这个脚本）
  --no-screenshot：不用舆情线，就不建「微信群截图」表。
建表接口有时不支持某些字段类型（比如自动编号做首列）；哪张表建不成，照 docs/tables.md 在网页上手动建也一样。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bot  # noqa: E402
import config  # noqa: E402

TEXT, SELECT, DATE, CHECK, USER, URL, FILES, CREATED, AUTONUM = 1, 3, 5, 7, 11, 15, 17, 1001, 1005


def select(*names):
    return {"options": [{"name": n} for n in names]}


TIME = {"date_formatter": "yyyy/MM/dd HH:mm"}

TABLES = {
    "用户反馈": ("FEEDBACK_TABLE", [  # 第一列是首列
        ("具体说说", TEXT, None),
        ("你遇到的是？", SELECT, select("🐞 遇到了 Bug", "💡 有个建议", "🙋 不会用，想求助")),
        ("截个图？", FILES, None),
        ("在哪个页面？", TEXT, None),
        ("怎么联系你？", TEXT, None),
        ("编号", AUTONUM, {"auto_serial": {"type": "custom", "options": [
            {"type": "fixed_text", "value": "FB-"}, {"type": "system_number", "value": "4"}]}}),
        ("提交时间", CREATED, TIME),
        ("处理状态", SELECT, select("待处理", "已转发", "已修复", "无效", "重复", "不处理")),
        ("AI 分类", SELECT, select("Bug", "意见", "求助", "无效")),
        ("AI 摘要", TEXT, None),
        ("MAGI 进度", TEXT, None),
        ("PR 链接", URL, None),
        ("群消息ID", TEXT, None),
        ("人的决定", TEXT, None),
    ]),
    "工作日志": ("JOURNAL_TABLE", [
        ("做了什么", TEXT, None),
        ("时间", DATE, {**TIME, "auto_fill": False}),
        ("谁", SELECT, select(config.FIX_NAME, config.DIGEST_NAME)),
        ("相关编号", TEXT, None),
        ("链接", URL, None),
    ]),
    "微信群截图": ("SCREENSHOT_TABLE", [
        ("编号", AUTONUM, {"auto_serial": {"type": "auto_increment_number"}}),
        ("截图", FILES, None),
        ("粘贴的文字", TEXT, None),
        ("群名", TEXT, None),
        ("状态", SELECT, select("待处理", "处理中", "已完成", "出错")),
        ("汇总", TEXT, None),
        ("写入的反馈", TEXT, None),
        ("处理时间", DATE, TIME),
        ("提交时间", CREATED, TIME),
    ]),
}


def main(no_screenshot=False):
    """建表，返回 {配置名: 表 ID}（已有的同名表也算上）。"""
    lack = config.missing("FEISHU_APP_ID", "FEISHU_APP_SECRET", "FEISHU_BASE")
    if lack:
        sys.exit("先在配置里填上：" + "、".join(lack))
    base = config.FEISHU_BASE
    have = {t["name"]: t["table_id"] for t in bot.feishu("GET", f"/bitable/v1/apps/{base}/tables?page_size=100").get("items", [])}
    out = {}
    for name, (key, fields) in TABLES.items():
        if name == "微信群截图" and no_screenshot:
            continue
        if name in have:
            print(f"「{name}」已经有了，跳过")
            out[key] = have[name]
            continue
        body = {"table": {"name": name, "default_view_name": "全部", "fields": [
            {"field_name": f, "type": t, **({"property": p} if p else {})} for f, t, p in fields]}}
        try:
            tid = bot.feishu("POST", f"/bitable/v1/apps/{base}/tables", body)["table_id"]
        except Exception as e:
            print(f"「{name}」没建成：{e}\n  照 docs/tables.md 在网页上手动建，再把表 ID 填进 {key}")
            continue
        print(f"建好了「{name}」")
        out[key] = tid
    return out


if __name__ == "__main__":
    found = main(no_screenshot="--no-screenshot" in sys.argv)
    if found:
        config.save(found)
        print("表 ID 已经写回配置：" + "、".join(f"{k}={v}" for k, v in found.items()))
