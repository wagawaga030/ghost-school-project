"""假的 gradio：只用來在沒有安裝 gradio 的環境裡檢查 app.py 的按鈕「接線」有沒有接對。

它只模仿 app.py 用到的那幾個元件，並記錄每個按鈕的 click 事件。
"""
from contextlib import contextmanager

CLICK_EVENTS = []


def update(**kwargs):
    return dict(kwargs, __update__=True)


class _Component:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.value = args[0] if args else kwargs.get("value")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Blocks(_Component):
    pass


class State(_Component):
    pass


class Group(_Component):
    pass


class Row(_Component):
    pass


class Column(_Component):
    pass


class Accordion(_Component):
    pass


class Markdown(_Component):
    pass


class Chatbot(_Component):
    pass


class HTML(_Component):
    pass


class CheckboxGroup(_Component):
    pass


class Textbox(_Component):
    def submit(self, fn=None, inputs=None, outputs=None, **kw):
        pass


class Button(_Component):
    def click(self, fn=None, inputs=None, outputs=None, **kw):
        CLICK_EVENTS.append({"button": self, "fn": fn, "inputs": inputs or [], "outputs": outputs or []})
