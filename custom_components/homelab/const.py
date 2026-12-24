"""Constants for HomeLab."""

from datetime import timedelta

DOMAIN = "homelab"

CONF_SOURCE = "source"
CONF_ADDRESS = "address"
CONF_KEY = "key"
CONF_BOARDS = "boards"

ADSB = "adsb"
WEATHER = "weather"
TAILWIND = "tailwind"
SOURCES = [ADSB, WEATHER, TAILWIND]
TITLES = {ADSB: "ADS-B receiver", WEATHER: "Weather station", TAILWIND: "Tailwind"}

INTERVALS = {ADSB: timedelta(seconds=15), WEATHER: timedelta(minutes=1), TAILWIND: timedelta(minutes=1)}
# The weather station's highs and lows move slowly.
DAILY_EVERY = timedelta(minutes=10)
WEATHER_MAX_AGE = timedelta(minutes=15)
ADSB_MAX_AGE = 60
