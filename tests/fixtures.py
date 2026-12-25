"""Answers from each source."""


def plane(i, **more):
    return {
        "hex": f"40{i:04x}", "type": "adsb_icao", "flight": f"TST{i}  ", "r": f"G-T{i}", "t": "A320", "alt_baro": 7000 + i, "baro_rate": -64, "gs": 300.1,
        "track": 10.5, "lat": 51.1, "lon": -1.2, "r_dst": i, "r_dir": 47.6, "squawk": "1000", "emergency": "none", "seen": 0.4, **more,
    }  # fmt: skip


STATS = {
    "last1min": {"start": 100.0, "end": 160.0, "messages_valid": 24000, "position_count_total": 3000, "local": {"signal": -14.2, "noise": -31.0, "accepted": [19000, 1000], "strong_signals": 500, "peak_signal": -2.1}, "cpu": {"demod": 6000, "reader": 1200, "background": 1200}},
    "gain_db": 42.1, "estimated_ppm": -1.3, "last15min": {"max_distance": 231500, "local": {"samples_processed": 99000, "samples_dropped": 1000, "samples_lost": 0}}, "total": {"start": 1798000000.0, "max_distance": 372000},
}  # fmt: skip
WEATHER = {
    "time": "2026-12-24T16:57:00Z", "online": True, "temperature_c": 14.4, "humidity_pct": 79, "pressure_hpa": 1021.5, "wind_kmh": 5.2, "wind_gust_kmh": 18.4, "wind_direction_deg": 0, "wind_direction": "N",
    "rain_last_hour_mm": 0.0, "rain_today_mm": 0.0, "rain_last_24h_mm": 0.0, "rain_rate_mm_h": 0.0, "rain_intensity": "none", "pressure_status": "high", "pressure_change_3h_hpa": -0.2, "pressure_trend": "steady",
}  # fmt: skip
DAILY = {"days": [
    {"date": "2026-12-23", "temperature_min_c": 8.3, "temperature_max_c": 13.3, "wind_gust_max_kmh": 31.2, "rain_mm": 0.0},
    {"date": "2026-12-24", "temperature_min_c": 10.2, "temperature_max_c": 14.5, "wind_gust_max_kmh": 36.0, "rain_mm": 0.0},
]}  # fmt: skip
HEALTH = {"status": "ok", "builtAt": "2026-12-22T09:05:31Z", "boards": {"online": 1, "total": 2}}
DIAGNOSTICS = {
    "version": "2026.12.24-7a43d95", "builtAt": "2026-12-24T09:05:31Z", "startedAt": "2026-12-24T09:06:00.000Z",
    "boards": [
        {"slug": "kitchen", "name": "Kitchen", "online": True, "cards": 14, "firmware": "2.2.0", "hardware": "i75w", "uptimeMs": 7_200_000, "wifiRssiDbm": -61, "lastSeenAt": "2026-12-24T16:59:00Z"},
        {"slug": "hall", "name": "Hall", "online": False, "cards": None, "firmware": None, "hardware": None, "uptimeMs": None, "wifiRssiDbm": None, "lastSeenAt": None},
    ],
}  # fmt: skip
