# 🎬 Drama Finder

You watch one clip of a mini-drama on TikTok, it ends on a cliffhanger, and the other
episodes are nowhere to be found. Paste the clip's link here and get the rest of the
series — every episode it can track down, in order, with the gaps flagged and one-tap
searches for them.

Standalone, single-user, no API keys. Your login, your library, nobody else's.

## What it does

1. Paste a TikTok link (`Share → Copy link`; short `vt.tiktok.com` links work too).
2. It works out the series name, which episode you just watched, and how many there are.
3. You get a numbered grid: solid tiles link straight to the episode, dashed tiles are
   gaps with ready-made TikTok, Google and YouTube searches for that exact episode.
4. **★ Track this series** saves it, so you get a **▶ Continue: ep N** button, watched
   marks, and a **↻ Re-scan** that picks up episodes posted since.

## How it finds the episodes

TikTok publishes no API for "give me the other episodes of this series", so the finder
stacks four best-effort strategies:

| Strategy | What it gets |
| --- | --- |
| oEmbed (public, no key) | The caption, creator and thumbnail. Almost always works. |
| The video page's embedded JSON | The clip's playlist id, and usually a batch of sibling clips. |
| **The playlist** | The whole series. Mini-dramas are nearly always posted as a TikTok playlist, so this is the one that does the heavy lifting. |
| The creator's profile | Other clips by the same account, when there's no playlist. |

Anything it finds is then grouped and numbered by parsing captions — `EP 4`, `Part 6`,
`3/24`, `第8集`, `[EP 22]` are all understood, and the series name is pulled out from
around the hashtags and emoji.

## The honest limits

- **TikTok can refuse.** Every strategy above except oEmbed depends on TikTok serving a
  real page rather than a bot check, and that's its call, not ours. When it refuses you
  get a yellow notice and fewer auto-found episodes — the search links are always there,
  so the page still does its job. Running this on a home connection (a NAS, a spare box)
  helps a lot; it's datacenter IPs that get blocked hardest. Setting a TikTok cookie in
  Settings helps more.
- **The series name is a guess** unless it came from a playlist name, because captions
  are mostly hashtags. It's an editable field — type over it and every search link
  updates as you type.
- **The clips may simply not exist on TikTok.** These dramas are usually cut from a paid
  short-drama app, and uploaders often post only the first few episodes as bait. That's
  what the "Can't find them one by one?" row is for — it searches for the complete series,
  including on ReelShort, DramaBox, GoodShort and ShortMax.

## Running it

### Docker Compose

```bash
cp docker-compose.example.yml docker-compose.yml
docker compose up -d
```

Then open `http://<your-host>:5055` and create your login on the first-run page.

`./config` on the host holds `config.json` — your login (hashed), your TikTok cookie, and
your tracked series. Back that file up and you've backed up everything.

### Synology Container Manager

1. Copy this folder to your NAS (e.g. `/docker/dramafinder`).
2. Container Manager → **Project** → **Create**, point it at that folder, and pick
   `docker-compose.yml`.
3. Build and run, then browse to `http://<nas-ip>:5055`.

### Without Docker

```bash
pip install -r requirements.txt
CONFIG_PATH=./config/config.json python app.py     # http://localhost:5000
```

## Settings

Everything is in the **⚙ Settings** panel:

- **TikTok cookie** — optional, and the single biggest thing you can do to stop TikTok
  answering with a bot check. In a browser where you're logged into TikTok: DevTools →
  Network → click any `tiktok.com` request → Request Headers → copy the whole `Cookie`
  value. It's stored in your config file, never shown back in the browser, and only ever
  sent to TikTok. Clear it any time.
- **Accent colour** and **change password**.

## Configuration

Every environment variable is optional — see [.env.example](.env.example).

| Variable | Purpose |
| --- | --- |
| `DRAMA_USERNAME` / `DRAMA_PASSWORD` | Set your login here instead of on the setup page. Both must be set; the setup page is then skipped. |
| `TIKTOK_COOKIE` | Same as the Settings field, if you'd rather keep it in compose. |
| `CONFIG_PATH` | Where `config.json` lives. Default `/config/config.json`. |
| `SESSION_COOKIE_SECURE` | Set `true` only when serving over HTTPS. |
| `ACCENT_COLOR` | Starting accent colour, as a 6-digit hex. |

## A note on privacy

Nothing leaves your machine except requests to TikTok (and the search links you choose to
click). There's no telemetry, no third-party API, no account anywhere. The app is a single
Flask process and a JSON file.
