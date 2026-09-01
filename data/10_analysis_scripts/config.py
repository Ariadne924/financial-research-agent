# -*- coding: utf-8 -*-
"""Tushare exploratory-script configuration loaded from the environment."""
import os


TOKEN = os.environ.get("TUSHARE_TOKEN", "")
HTTP_URL = os.environ.get("TUSHARE_HTTP_URL", "")
