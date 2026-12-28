"""Constantes da integração Vivo Easy."""

from __future__ import annotations

from datetime import timedelta
import logging

DOMAIN = "vivo_easy"
LOGGER = logging.getLogger(__package__)

CONF_MSISDN = "msisdn"
CONF_DEVICE_ID = "device_id"
CONF_PASSWORD_HASH = "password_hash"

SCAN_INTERVAL = timedelta(minutes=30)
CATALOG_INTERVAL = timedelta(hours=12)
MESES_ANTERIORES = 5  # o app mostra seis meses, contando o atual
