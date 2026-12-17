"""假的飞书开放平台 + 模型网关 + GitHub API，给配置向导和体检做端到端测试用。

只实现 init / doctor / tables 会调到的接口，数据都在内存里。
"""
import base64
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APP_ID, APP_SECRET = "cli_test123", "secret"
BASE = "bascnTEST12345"
MODELS = ["m-big", "m-small"]
# 故意缺一个权限：体检应该把飞书给的开通链接转告出来
SCOPE_ERR = {"code": 99991672, "msg": (
    "Access denied. One of the following scopes is required: [im:message.group_msg]. "
    "应用尚未开通所需的应用身份权限：[im:message.group_msg]，点击链接申请并开通任一权限即可："
    f"https://open.feishu.cn/app/{APP_ID}/auth?q=im:message.group_msg&op_from=openapi&token_type=tenant")}
PACKAGE_JSON = {"scripts": {"test": "vitest run", "typecheck": "tsc --noEmit"}}


class State:
    def __init__(self):
        self.tables = [{"table_id": "tblDefault", "name": "数据表"}]
        self.fields = {}


class Handler(BaseHTTPRequestHandler):
    state = State()

    def log_message(self, *a):
        pass

    def send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        n = int(self.headers.get("content-length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        p, st = self.path.split("?")[0], self.state
        if p == "/open-apis/bot/v3/info":
            return self.send({"code": 0, "bot": {"app_name": "MAGI", "open_id": "ou_bot"}})
        if p == "/open-apis/im/v1/chats":
            return self.send({"code": 0, "data": {"items": [{"chat_id": "oc_ops", "name": "运维群"}, {"chat_id": "oc_chat", "name": "闲聊"}]}})
        if p == "/open-apis/im/v1/chats/oc_ops/members":
            return self.send({"code": 0, "data": {"items": [{"member_id": "ou_a", "name": "张三"}, {"member_id": "ou_b", "name": "李四"}]}})
        if p == "/open-apis/im/v1/messages":
            return self.send(SCOPE_ERR, 400)
        m = re.fullmatch(r"/open-apis/bitable/v1/apps/(\w+)/tables", p)
        if m:
            if m.group(1) != BASE:
                return self.send({"code": 91402, "msg": "NOTEXIST"}, 400)
            return self.send({"code": 0, "data": {"items": st.tables}})
        m = re.fullmatch(r"/open-apis/bitable/v1/apps/\w+/tables/(\w+)/fields", p)
        if m:
            return self.send({"code": 0, "data": {"items": [{"field_name": f} for f in st.fields.get(m.group(1), [])]}})
        if p == "/v1/models":
            return self.send({"data": [{"id": x} for x in MODELS]})
        if p == "/gh/repos/acme/site":
            return self.send({"permissions": {"push": True}, "default_branch": "main", "description": "一个演示网站", "homepage": ""})
        if p == "/gh/repos/acme/site/contents/":
            return self.send([{"name": "package.json"}, {"name": "src"}, {"name": "pnpm-lock.yaml"}])
        if p == "/gh/repos/acme/site/contents/package.json":
            return self.send({"content": base64.b64encode(json.dumps(PACKAGE_JSON).encode()).decode()})
        self.send({"code": 404, "msg": "no route " + p}, 404)

    def do_POST(self):
        p, b, st = self.path.split("?")[0], self.body(), self.state
        if p == "/open-apis/auth/v3/tenant_access_token/internal":
            if b.get("app_id") == APP_ID and b.get("app_secret") == APP_SECRET:
                return self.send({"code": 0, "tenant_access_token": "t-ok", "expire": 7200})
            return self.send({"code": 10014, "msg": "app secret invalid"})
        if re.fullmatch(r"/open-apis/bitable/v1/apps/\w+/tables", p):
            t = b["table"]
            tid = f"tblFake{len(st.tables)}"
            st.tables.append({"table_id": tid, "name": t["name"]})
            st.fields[tid] = [f["field_name"] for f in t["fields"]]
            return self.send({"code": 0, "data": {"table_id": tid}})
        if p == "/v1/chat/completions":
            if b.get("model") in MODELS:
                return self.send({"choices": [{"message": {"role": "assistant", "content": "ok"}}]})
            return self.send({"error": {"message": f"model {b.get('model')} not found"}}, 404)
        self.send({"code": 404, "msg": "no route " + p}, 404)


def start():
    """在后台起服务，返回端口。"""
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv.server_address[1]
