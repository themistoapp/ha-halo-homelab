"""Constants for HomeLab."""

from datetime import timedelta

DOMAIN = "homelab"

CONF_SOURCE = "source"
CONF_ADDRESS = "address"
CONF_KEY = "key"
CONF_EMAIL = "email"
CONF_PASSWORD = "password"
CONF_RATE = "rate"
CONF_STANDING = "standing"

ADSB = "adsb"
CONF_FR24 = "fr24"
WEATHER = "weather"
TAILWIND = "tailwind"
GLOW = "glow"
SOURCES = [ADSB, WEATHER, TAILWIND, GLOW]
TITLES = {ADSB: "ADS-B receiver", WEATHER: "Weather station", TAILWIND: "Tailwind", GLOW: "Gas meter"}

INTERVALS = {ADSB: timedelta(seconds=15), WEATHER: timedelta(minutes=1), TAILWIND: timedelta(minutes=1), GLOW: timedelta(minutes=30)}
# The weather station's highs and lows move slowly.
DAILY_EVERY = timedelta(minutes=10)
WEATHER_MAX_AGE = timedelta(minutes=15)
ADSB_MAX_AGE = 60
