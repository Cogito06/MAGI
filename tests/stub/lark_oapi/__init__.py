"""测试用的假 lark_oapi：长连接「连上」两秒后，送来一条私聊，好让向导的第 2 步验证通过。"""
import json
import time
import types


class LogLevel:
    ERROR = WARNING = INFO = 0


class _Builder:
    def __init__(self):
        self.on_message = None

    def register_p2_im_message_receive_v1(self, f):
        self.on_message = f
        return self

    def register_p2_card_action_trigger(self, f):
        return self

    def build(self):
        return self


class EventDispatcherHandler:
    @staticmethod
    def builder(*_):
        return _Builder()


class _Client:
    def __init__(self, app_id, app_secret, event_handler=None, log_level=None, domain=""):
        self.handler = event_handler

    def start(self):
        time.sleep(2)
        msg = types.SimpleNamespace(content=json.dumps({"text": "在吗"}))
        self.handler.on_message(types.SimpleNamespace(event=types.SimpleNamespace(message=msg)))
        while True:
            time.sleep(60)


ws = types.SimpleNamespace(Client=_Client)
