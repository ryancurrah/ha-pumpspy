"""Constants for the PumpSpy integration."""

from datetime import timedelta
import logging

DOMAIN = "pumpspy"
MANUFACTURER = "PumpSpy"
LOGGER = logging.getLogger(__package__)

UPDATE_INTERVAL = timedelta(minutes=5)

# PumpSpy's servers drop connections for up to an hour most evenings. Keep the
# last good readings for this long before marking the entities unavailable.
OUTAGE_GRACE = timedelta(minutes=90)
