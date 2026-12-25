# HomeLab for Home Assistant

Brings things you run at home into Home Assistant, each set up from a form with no YAML:

| Source | What it reads | What you get |
|---|---|---|
| **ADS-B receiver** | readsb's own files, as ultrafeeder and tar1090 serve them | Aircraft now, seen today, furthest today and ever, closest, highest, fastest, military, helicopters, new types, and receiver health |
| **Weather station** | A Supabase API with `weather_current` and `weather_daily` functions | Temperature with today's high and low, humidity, pressure and its trend, wind, gusts and rain |
| **Tailwind** | A Tailwind server | How many boards are online and, with its diagnostics token, the server's version and a picture of each board's panel, its cards, firmware, Wi-Fi strength, running time and last contact |

It only reads. Nothing is changed on any of them.

## Set up

1. In HACS, open the ⋮ menu → **Custom repositories** and add
   `https://github.com/themistoapp/ha-halo-homelab` as an **Integration**. Install **HomeLab**
   and restart Home Assistant.
2. **Settings → Devices & services → Add integration → HomeLab**, and pick a source.
3. Enter its address. Repeat for each source you have.

To change an address or key later, open the integration and choose **Reconfigure** on that source.

## ADS-B receiver

Enter the address where the receiver's map opens. It is read every 15 seconds.

- **Seen today**, the hourly counts and the records are kept by this integration, so they start
  when you add it. They are saved every five minutes and when Home Assistant restarts.
- **Furthest** counts only aircraft your own receiver heard sending their position, not estimated
  or shared ones.
- Distances need the receiver's location to be set in readsb.
- **New types today** lists aircraft types never heard before. It starts on the second day, as
  everything is new on the first.

The *Aircraft* sensor also carries the nearest aircraft and a small radar for the NSP Flights card
in [Halo Cards](https://github.com/themistoapp/halo-cards).

## Weather station

Enter the API's address and its public (anon) key. If no new reading arrives for 15 minutes the
sensors become unavailable, so an old temperature never looks current.

## Tailwind

The address alone gives how many boards are online. For the server's version and each board, add
Tailwind's diagnostics token, which can only read. Set its hash as `DIAGNOSTICS_TOKEN_HASH` on the
server, and enter the token itself here. Boards added later appear by themselves.

Each board that is on also has a **Preview** picture of its panel, read once a minute with the same token.
It needs a Tailwind that lets that token open previews; without one, everything else still works.
