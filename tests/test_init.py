"""配置向导的端到端测试：对着假的飞书、模型网关、GitHub，从头走一遍 init，再原样重跑一遍，最后跑 doctor。

  python3 tests/test_init.py        （也可以用 pytest 跑）

不需要任何真账号，不连外网。只在 Linux / macOS 上跑：Windows 的 getpass 直接读控制台，喂不进输入。
"""
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import fake_services  # noqa: E402

# 第一次：逐项回答。第 1 段答完要等两秒，假的长连接会送来一条私聊
FIRST_A = ["y", "cli_test123", "wrong", "cli_test123", "secret"]     # 打印权限、App ID 先输错一次 Secret
FIRST_B = ["",                                                       # 收到私聊后按回车
           "1", "2",                                                 # 选运维群、选负责人
           "https://x.feishu.cn/wiki/abc",                           # 知识库里的表格：应该被拦下
           "https://x.feishu.cn/base/bascnNOPE12345",                # 不存在的表格：应该报错重问
           "https://test.feishu.cn/base/bascnTEST12345?table=tbl1",  # 对的
           "y",                                                      # 也建「微信群截图」表
           "{llm}", "key",                                           # 模型网关
           "", "gpt-x", "1", "",                                     # 分拣用默认；聊天先填个不存在的，再按编号选；看图用默认
           "https://github.com/acme/site", "tok", "",                # 仓库、令牌、分支用默认
           "",                                                       # 猜出来的命令：就这样
           "", "", "",                                               # 项目名、介绍、网址都用默认
           "3",                                                      # Codex 先跳过
           "y", "y", "", "",                                         # EVA 人设、用舆情线、不建舆情应用、表单链接先空着
           "n"]                                                      # 先不打开三台
EXPECT = {
    "FEISHU_APP_ID": "cli_test123", "FIX_BOT_NAME": "MAGI", "FEISHU_CHAT_ID": "oc_ops", "MAGI_OWNER_OPEN_ID": "ou_b",
    "FEISHU_BASE": "bascnTEST12345", "FEISHU_WEB": "https://test.feishu.cn",
    "FEEDBACK_TABLE": "tblFake1", "JOURNAL_TABLE": "tblFake2", "SCREENSHOT_TABLE": "tblFake3",
    "INTAKE_MODEL": "m-small", "CHAT_MODEL": "m-big", "VISION_MODEL": "m-big", "STRONG_MODEL": "m-big",
    "TARGET_REPO": "acme/site", "GH_TOKEN": "tok", "BASE_BRANCH": "main",
    "SETUP_CMD": "corepack pnpm install --frozen-lockfile", "DEPS_FILES": "pnpm-lock.yaml",
    "TYPECHECK_CMD": "corepack pnpm run typecheck", "TEST_CMD": "corepack pnpm test",
    "PROJECT_NAME": "site", "PROJECT_DESC": "一个演示网站",
}


def run(cmd, env, chunks, timeout=120):
    """跑一条命令，按段喂输入（段与段之间停几秒），返回 (退出码, 全部输出)。"""
    p = subprocess.Popen([sys.executable, str(ROOT / "cli.py"), *cmd], cwd=ROOT, env=env, text=True, encoding="utf-8",
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)

    def feed():
        try:
            for i, lines in enumerate(chunks):
                if i:
                    time.sleep(4)
                p.stdin.write("".join(x + "\n" for x in lines))
                p.stdin.flush()
            p.stdin.close()
        except BrokenPipeError:
            pass

    threading.Thread(target=feed, daemon=True).start()
    out = p.stdout.read()
    return p.wait(timeout=timeout), out


def values(path):
    out = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            out[k] = v
    return out


def test_init_end_to_end():
    if os.name == "nt":
        print("跳过：Windows 上喂不进 getpass")
        return
    port = fake_services.start()
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "MAGI_CONFIG": f"{tmp}/secrets.env", "MAGI_DATA": f"{tmp}/data", "NO_COLOR": "1",
               "PYTHONPATH": str(HERE / "stub"), "PYTHONDONTWRITEBYTECODE": "1", "CODEX_BIN": "codex-not-installed",
               "FEISHU_API": f"http://127.0.0.1:{port}/open-apis", "MAGI_GITHUB_API": f"http://127.0.0.1:{port}/gh"}
        for k in ("GH_TOKEN", "GITHUB_TOKEN", "LLM_API_KEY"):
            env.pop(k, None)
        llm = f"http://127.0.0.1:{port}/v1"

        code, out = run(["init"], env, [FIRST_A, [x.replace("{llm}", llm) for x in FIRST_B]])
        assert code == 0, out
        for must in ("应用能登录", "它在飞书里叫「MAGI」", "收到了：「在吗」", "这是知识库里的表格", "这个多维表格找不到",
                     "建好了「用户反馈」", "m-small 能用", "gpt-x 调不通", "能访问 acme/site", "用 pnpm，有类型检查"):
            assert must in out, f"向导输出里没有「{must}」：\n{out}"
        got = values(f"{tmp}/secrets.env")
        wrong = {k: (got.get(k), v) for k, v in EXPECT.items() if got.get(k) != v}
        assert not wrong, f"配置不对：{wrong}\n{out}"
        assert (Path(tmp) / "secrets.env").stat().st_mode & 0o077 == 0, "配置文件应该只有自己能读"
        assert not (Path(tmp) / "data" / "magi.on").exists(), "答了 n，不该打开三台"

        # 第二次：一路回车，配置不该变，最后的问题默认是打开三台
        before = (Path(tmp) / "secrets.env").read_text(encoding="utf-8")
        code, out2 = run(["init"], env, [[], [""] * 60])
        assert code == 0, out2
        assert (Path(tmp) / "secrets.env").read_text(encoding="utf-8") == before, f"一路回车不该改配置：\n{out2}"
        assert (Path(tmp) / "data" / "magi.on").exists(), "一路回车应该打开三台"

        # 体检：缺的权限要把飞书给的开通链接转告出来
        code, out3 = run(["doctor"], env, [])
        assert code == 1, out3
        for must in ("「用户反馈」表字段齐全", "机器人在运维群「运维群」里", "auth?q=im:message.group_msg"):
            assert must in out3, f"体检输出里没有「{must}」：\n{out3}"
    print("init / doctor 端到端：通过")


if __name__ == "__main__":
    test_init_end_to_end()
