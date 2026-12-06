"""Decide between auto-paste and the result window (pure logic)."""
from collections import namedtuple
from delivery_policy import can_auto_paste

Outcome = namedtuple("Outcome", "action reason", defaults=(None,))


def classify_uia_control(kind, *, password=False, read_only=None, text_edit=False):
    """A document or selectable web page alone is not an editable caret."""
    if password:
        return "password"
    if read_only is True:
        return "readonly"
    if kind in {"edit", "combo"}:
        return "editable"
    if kind == "document" and (read_only is False or text_edit):
        return "editable"
    return "none"


def before_paste(focus):
    if focus == "password":
        return Outcome("window", "密碼欄位不自動貼上")
    if focus == "none":
        return Outcome("window", "目前沒有可編輯的輸入欄位")
    if focus == "readonly":
        return Outcome("window", "目前輸入框是唯讀欄位")
    if can_auto_paste(focus):
        return Outcome("paste")
    return Outcome("window", "無法確認可編輯欄位")


def after_paste(ok):
    if ok:
        return Outcome("done")
    return Outcome("window", "自動貼上未成功")
