"""AppConfig for the winupdate extension."""

import logging

from django.apps import AppConfig

logger = logging.getLogger("extensions.winupdate")


class WinupdateConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "extensions.winupdate"
    verbose_name = "WinUpdate"
