"""Shared Python auto-paste permission; native adapters classify the caret."""


def can_auto_paste(focus):
    return focus == "editable"
