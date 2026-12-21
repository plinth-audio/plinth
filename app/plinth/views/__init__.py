"""Views (widgets). For your own views this is enough:

    from plinth.views import View, ViewContext, Frame, Setting

Guide: docs/extend/widgets.md
"""
from ..analysis import Frame
from ..palettes import Palette
from ..settings import Setting
from .base import API_VERSION, View, ViewContext

Widget = View   # new name, same class

__all__ = ["API_VERSION", "Frame", "Palette", "Setting", "View", "ViewContext", "Widget"]
