# HomeLab for Home Assistant

Brings things you run at home into Home Assistant, each set up from a form with no YAML:

| Source | What it reads | What you get |
|---|---|---|
| **ADS-B receiver** | readsb's own files, as ultrafeeder and tar1090 serve them | Aircraft now, seen today, furthest today and ever, closest, highest, fastest, military, helicopters, new types, and receiver health (signal, noise, gain, dropped samples). Optionally, whether your FR24 feeder is connected |
| **Weather station** | A Supabase API with `weather_current` and `weather_daily` functions | Temperature with today's high and low, humidity, pressure and its trend, wind, gusts and rain, and the station's own Wi-Fi, running time and version |
| **Tailwind** | A Tailwind server | How many boards are online and, with its diagnostics token, the server's version and a picture of each board's panel, its cards, firmware, Wi-Fi strength, running time and last contact |
| **Gas meter** | Hildebrand's Glow service, with your Bright app sign-in | Gas use and cost for up to 13 months, dated by when the gas was used, for Halo's NSP Usage card and the Energy dashboard |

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
- **FR24 feeder** is optional: enter the address of the feeder's own page (port 8754) to get whether it
  is connected, since when, and how many aircraft it is tracking. *Connected since* is counted from when
  this integration first saw it connected. If the feeder stops, the receiver's figures carry on. To add
  it later, choose **Reconfigure** on the receiver.
- **Gain**, **tuning error**, **processor use** and **dropped samples** come from readsb's `stats.json`,
  and stay unknown where the receiver doesn't publish them.
- **Furthest** counts only aircraft your own receiver heard sending their position, not estimated
  or shared ones.
- Distances need the receiver's location to be set in readsb.
- **New types today** lists aircraft types never heard before. It starts on the second day, as
  everything is new on the first.

The *Aircraft* sensor also carries the figures for the NSP Flights card
in [Halo Cards](https://github.com/themistoapp/halo-cards).

## Weather station

Enter the API's address and its public (anon) key. If no new reading arrives for 15 minutes the
sensors become unavailable, so an old temperature never looks current.

If `weather_current` also returns `wifi_signal_dbm`, `uptime_s` (seconds) or `app_version`, they become the
station's Wi-Fi signal, running time and version. Until then those three are unknown.

## Gas meter

For a UK smart gas meter that shows in Hildebrand's **Bright** app. Enter the email and password you use there. If the
*Hildebrand Glow (DCC)* integration is set up, HomeLab offers to copy its sign-in instead.

- **History:** it fills in up to 13 months the first time, in the background, then reads the last ten days every
  30 minutes. Late or missing readings are put right by themselves.
- **Dates:** each half hour goes into Home Assistant's long-term statistics at the time the gas was used, so days run
  from midnight to midnight whenever the readings arrive.
- **Energy dashboard:** choose the statistics **Gas use** and **Gas cost**. Remove any other sensor for the same
  meter there, or the gas is counted twice.
- **Cost** is what Glow gives. Where it gives none, it is worked out from the unit rate. The rate and the **standing
  charge** come from Glow too; if it has neither, choose **Reconfigure** and type them in. Past days without a cost
  of their own use the present price, so they are approximate if it has changed.
- **Standing charge** is a statistic of its own, once a day. If Glow's costs already include it, it isn't added again.
- [Halo Cards](https://github.com/themistoapp/halo-cards)' NSP Usage card finds this meter by itself.

## Tailwind

The address alone gives how many boards are online. For the server's version and each board, add
Tailwind's diagnostics token, which can only read. Set its hash as `DIAGNOSTICS_TOKEN_HASH` on the
server, and enter the token itself here. Boards added later appear by themselves.

Each board that is on also has a **Preview** picture of its panel, read once a minute with the same token.
It needs a Tailwind that lets that token open previews; without one, everything else still works.
