# TheEntertainmentIndex

Search for an actor, browse their movie/TV filmography from TMDB (with bio and synopsis),
and add specific titles straight to Sonarr or Radarr — with control over which titles go to
your kids' library vs your regular library.

Built because Ombi/Overseerr either don't support actor search (Ombi) or add every title
from an actor automatically (Radarr's built-in TMDb Person list) instead of letting you
pick.

## Screenshots

*(Illustrative mockups with placeholder data — not real accounts, titles, or servers.)*

<table>
<tr>
<td width="50%"><img src="static/guide/guide-login.svg" alt="Sign-in screen"><br><sub>Sign in — case-sensitivity hint and a show/hide password toggle.</sub></td>
<td width="50%"><img src="static/guide/guide-search.svg" alt="Search screen"><br><sub>Actor/Title/Genre search with in-library and requested badges.</sub></td>
</tr>
<tr>
<td width="50%"><img src="static/guide/guide-detail.svg" alt="Detail popup"><br><sub>Detail popup: synopsis, collection, and a clickable cast list.</sub></td>
<td width="50%"><img src="static/guide/guide-requests.svg" alt="Pending requests panel"><br><sub>Admin's pending-requests panel — approve, deny, pick a folder.</sub></td>
</tr>
</table>

<img src="static/guide/guide-settings.svg" alt="Settings screen" width="70%">
<br><sub>In-app Settings — no manual config file editing required.</sub>

## Features

- Search TMDB for an actor or actress, with live autocomplete suggestions
- Browse their full movie + TV credits: sort by year/name, filter by type, filter by title
- Click any title for a detail popup with synopsis, rating, and character name
- Define as many root folders as you need (Movies, Kids Movies, Anime, Documentaries,
  4K, etc.) in Settings, each tagged as Movie or TV — pick the right one per title when adding
- Choose a Sonarr/Radarr quality profile before adding
- One click sends the title to Sonarr/Radarr via their native API (same mechanism Ombi uses)
- All configuration (TMDB key, Sonarr/Radarr URLs & keys, root folders) is done from an
  in-app **Settings** panel — no manual file editing required
- Built-in login system (no separate reverse-proxy auth needed) with two account roles:
  - **Admin** — full access to Settings, manages users, and approves/denies requests
  - **Requester** — can search and submit requests, but can't choose the destination
    folder (so a kids' account can't accidentally file an adult title into a kids' library)
    or see any credentials
- Optional email notifications (any SMTP provider) alert the admin when a new request comes
  in, and requesters get emailed on approval/denial and again once their title is downloaded
  and ready to watch
- Optional browser push notifications (Web Push, no third-party service required) alert
  admins instantly on this device when a new title or account request comes in — requires
  HTTPS (see below), same as any Web Push implementation
- Installable as a PWA — "Add to Home Screen" on mobile gives a full-screen, app-like icon
- Built-in error-report button lets any user describe a problem (with optional screenshots)
  and emails it straight to the admin, with the date, time, and page it happened on

## Requirements

- A running Sonarr and/or Radarr instance
- A free [TMDB API key](https://www.themoviedb.org/settings/api)
- Docker (via Docker Compose, Synology Container Manager, or any other Docker host)

## Where to get the image

The image is published to both:

- **GitHub Container Registry**: `ghcr.io/boostwano/theentertainmentindex:latest`
- **Docker Hub**: `boostwano/theentertainmentindex:latest`

Either works identically — pick whichever your setup finds easier. Docker Hub is the one
that shows up if you search for the app by name in Synology's **Container Manager →
Registry** tab, since Container Manager's built-in search only looks at Docker Hub by
default.

## Setup

### Docker Compose

1. Copy `docker-compose.example.yml` to `docker-compose.yml`, and update the image
   reference if needed. Optionally, copy `.env.example` to `.env` and fill in your TMDB/
   Sonarr/Radarr details up front — or skip this and configure everything from the app's
   Settings page after first run instead, whichever you prefer.
2. `docker compose up -d`
3. Open `http://<your-host>:19792` — the first visit walks you through creating an admin
   account (choose any username you like).
4. Click the gear icon (top-right) and fill in your TMDB API key, Sonarr/Radarr URLs & API
   keys, and root folder paths (see notes below), if you didn't already via `.env`. Use the
   **Test** button next to each service to confirm it can connect before saving.
5. Optionally add more accounts under **Settings → Users** — pick "Requester" for anyone
   who should be able to search and request titles but not manage settings or choose which
   folder something gets filed into.

### Synology Container Manager (no compose file needed)

1. **Registry** tab → search `boostwano/theentertainmentindex` → **Download** → choose the
   `latest` tag.
2. **Container** tab → **Create** → select the image you just downloaded. Give the
   container a name (e.g. `theentertainmentindex`) on the **General Settings** screen.
   Leave "Enable resource limitation", "Enable auto-restart", and "Set up web portal via
   Web Station" as you prefer — none are required. Click **Next**.
3. On **Advanced Settings**:
   - **Port Settings** — in the empty "Local Port" field, enter the port you want to reach
     the app on (e.g. `19792`); leave the container port at `5000` and protocol at `TCP`.
   - **Volume Settings** → **Add Folder**. If you don't already have a shared folder for
     your containers (commonly named `docker` or `container`), create one first via
     **Control Panel → Shared Folder**, or use the **Create Folder** button inside this same
     dialog. Create a subfolder for this app (e.g. `docker/theentertainmentindex`), then a
     `config` subfolder inside *that*, and select it. Back on the main screen, set its
     **mount path** to exactly `/config` (case-sensitive, with the leading slash) and leave
     the mode as **Read/Write** — this is where accounts, settings, and requests get saved,
     so it needs to persist across restarts/updates.
   - **Environment** (optional — everything here can also be set later from the app's own
     Settings page instead): add any variables from `.env.example` if you want them
     pre-filled, most usefully `TMDB_API_KEY`, `SONARR_URL`, `SONARR_API_KEY`,
     `RADARR_URL`, `RADARR_API_KEY`. Also worth adding `TZ` (e.g. `Australia/Sydney`) so
     timestamps in emails and the ⚠ Report feature show your local time instead of UTC.
     Leave **Capabilities**, **Network** (`bridge` is fine), and **Execution Command**
     (leave blank — the image's built-in command is what runs) on their defaults.
4. Review the **Summary** screen, make sure "Run this container after the wizard is
   finished" is checked, and click **Done**.
5. Open `http://<your-nas-ip>:<port>` — you'll land on the same first-run **"Create your
   admin account"** screen as the Docker Compose path. Continue from step 3 in the Docker
   Compose instructions above.

**Note:** this image doesn't use `PUID`/`PGID` environment variables — those are a
linuxserver.io convention this app doesn't implement, so setting them has no effect (the
container always runs as root internally).

If you want the download-ready email feature, also mount your actual Sonarr/Radarr root
folders read-only (e.g. host `/volume1/Movies` → container `/data/Movies`), matching
whatever paths you set for your root folders in Settings.

Settings (including accounts and pending requests) are saved to `./config/config.json` on
the host (via the mounted `/config` volume), so they persist across container
restarts/rebuilds. Values from `.env` are only used as initial defaults the first time each
setting is saved — after that, the Settings page is the source of truth.

### A note on hostnames and root folder paths

- Sonarr/Radarr **URL** fields should use the **Docker container name** if this app runs on
  the same Docker network (e.g. `http://sonarr:8989`), not the host's externally mapped
  port. If TheEntertainmentIndex isn't on the same network, use the host's IP and externally
  published port instead.
- **Root folder** fields must match the path **as seen from inside the Sonarr/Radarr
  container** (i.e. the right-hand side of your Sonarr/Radarr volume mount, such as
  `/data/Movies`), not the path on your NAS/host filesystem.
- On first run, Settings → Configuration → Root Folders will already show four entries
  (Movies, Kids Movies, TV, Kids Shows with `/data/...` paths) — these are just built-in
  placeholder defaults, not anything pulled from your setup. Edit or remove them to match
  your actual Sonarr/Radarr root folders before adding/requesting anything, or set the
  `ROOT_FOLDER_*` variables in `.env` beforehand to override the defaults from the start.

## Accessing this from outside your home network

TheEntertainmentIndex listens on whatever host port you mapped in `docker-compose.yml` (`19792` in
the example). To reach it from outside your home network, you generally need three things:

1. **Note the external/host port** you chose in the `ports:` line (e.g. `19792:5000` means
   `19792` is what the outside world connects to).
2. **Forward that port on your router** to your server's LAN IP address, on the same port
   number. Every router's admin UI calls this something slightly different ("Port
   Forwarding," "Virtual Server," "NAT Rules").
3. **(Optional) Set up a dynamic DNS hostname** — most home internet connections don't have
   a fixed public IP, so a free dynamic DNS service (e.g. No-IP, DuckDNS) gives you a stable
   hostname that always points at your current home IP, instead of you having to track a
   changing number.

**Security note:** unlike a raw SSH port, forwarding a single web app's port is lower risk
since it's just HTTP traffic to one service — but it *is* reachable by anyone on the
internet who finds it, so the built-in login is your only line of defense at that point.
For anything more sensitive, consider putting a reverse proxy with HTTPS in front of it
instead of forwarding the raw port directly (see below), and/or use a VPN (Tailscale,
WireGuard, your router's built-in VPN server) to reach your home network instead of exposing
the app to the whole internet.

## Setting up HTTPS

HTTPS isn't required to run the app, but it's needed for a few specific features: browser
push notifications, and the padlock/secure-cookie protection worth having if you're exposing
this outside your home network at all. Here's a full walkthrough using free tools — this is
the exact setup this project's own instance uses.

You'll need a reverse proxy in front of the app. **Nginx Proxy Manager (NPM)** is a common,
free choice with a simple web UI — it's its own separate Docker container, not something
this app's `docker-compose.yml` sets up for you. If you don't already have it running,
search "Nginx Proxy Manager docker-compose" for setup instructions, or use whatever reverse
proxy you're already comfortable with (Caddy, Traefik, and Synology's own built-in reverse
proxy all work the same way in principle).

1. **Register a free dynamic DNS hostname.** Most home internet connections don't have a
   fixed public IP, so a service like [No-IP](https://www.noip.com) or
   [DuckDNS](https://www.duckdns.org) gives you a stable hostname (e.g.
   `yourname.duckdns.org`) that always points at your current home IP. If your router or
   NAS has a built-in DDNS client (Synology: **Control Panel → External Access → DDNS**),
   use that to keep the hostname updated automatically — otherwise the provider's own
   updater app/client does the same job.
2. **Forward ports 80 and 443 on your router** to the LAN IP of whatever's running your
   reverse proxy (not directly to this app's own port) — 80 for the Let's Encrypt
   verification challenge, 443 for HTTPS traffic itself.
3. **In NPM, add a Proxy Host:**
   - **Domain Names**: the hostname from step 1
   - **Scheme**: `http`, **Forward Hostname/IP**: your NAS's LAN IP, **Forward Port**: this
     app's port (`19792` in the example)
   - **SSL tab**: Request a new SSL Certificate → enable **Force SSL** and **HTTP/2
     Support** → agree to the Let's Encrypt terms → Save
4. **Confirm it works**: visit `https://yourhostname` and check for a valid padlock.
5. **Lock down cookies**: once confirmed, set `SESSION_COOKIE_SECURE=true` as an
   environment variable on the container and restart it — this makes the login cookie
   HTTPS-only. Note this means the app will no longer accept logins over a plain
   `http://` connection afterward, so make sure the HTTPS route is fully working first.
6. **Remove any direct port-forward** you had pointed straight at this app's own port —
   once traffic goes through the reverse proxy, that direct forward just leaves an
   unencrypted way in.

**Optional — faster access from your own home network:** without any extra setup, visiting
your hostname from inside your house still works, but every request round-trips out to the
internet and back in (`hairpin NAT`), which is slower than it needs to be. Setting up local
DNS (e.g. Synology's own **DNS Server** package, or Pi-hole/AdGuard Home if you run one) to
resolve your hostname straight to your NAS's LAN IP for devices on your home network fixes
this, while external access keeps working normally through the real DNS/reverse-proxy path.
This is a nice-to-have, not required for HTTPS to work.

## User guide

Every logged-in user can click **❓ Guide** in the top bar for a version of this tailored to
their role (admin or requester). The summary below covers the same ground.

### Searching

Three tabs above the search box:

- **Actor** — search a person's name, browse their full filmography.
- **Title** — search a movie or show directly by name. Also matches movies by *collection*
  name (e.g. searching "Star Wars" surfaces "The Empire Strikes Back" too).
- **Genre** — pick from official genre pills (Movies and TV listed separately), or use the
  "search a theme/keyword" box for things that aren't official genres (Martial Arts, Zombie,
  Heist, etc.), or the "search a studio" box to browse a specific studio's catalog (Shaw
  Brothers, A24, and so on).

### Viewing a title

Click any poster or title for a detail popup: synopsis, rating, a "Part of a Collection"
section when applicable (with an option to add/request every movie in the collection at
once), and a cast list — click a cast member to jump straight into Actor search for them. A
green **In Library** badge means it's already in Sonarr/Radarr; an amber **Requested** badge
means someone already has a pending or approved request for it.

### Admins: adding titles and reviewing requests

Admins see an **Add** button that sends a title straight to Sonarr/Radarr, choosing the
destination folder and quality profile on the spot — titles tagged Animation/Family/Kids on
TMDB automatically default to your Kids Movies/Kids Shows folder if you've named one, though
you can always override it. When a requester submits a title instead, it shows up under the
🔔 bell as a **Pending Title Request** — approve (choosing the destination folder there) or
deny it. Either action emails the requester, if they have one on file — approval tells them
it's queued, denial asks them to follow up. The same bell panel shows **Pending Account
Requests** from the public "Request an account" page; approving one creates the account and
emails a temporary password.

A title already in your library or already requested shows a badge and its Add/Request
button is disabled, so you can't accidentally send a duplicate to Sonarr/Radarr.

### Requesters: requesting titles

Requesters see a **Request** button instead of Add, and don't choose a destination folder —
the admin handles that on approval, so nothing ends up in the wrong library. The 🔔 bell shows
the outcome once an admin approves or denies a request.

### Download-ready notifications

Once a title is approved, an hourly background check looks for a matching file in the actual
root folder. The first time it's found, the requester (if they have an email on file) gets an
email that it's ready to watch — sent once per request, never repeated.

### Push notifications (admins)

In addition to email, admins can enable browser push notifications from Settings →
Configuration, so a new title or account request pops up as a real notification on that
device instantly, no email checking required. This is per-device — enable it separately on
your phone, tablet, or desktop browser, wherever you want to be alerted. Uses the standard
Web Push API directly (no third-party push service or account needed), so it requires the
site be served over HTTPS.

### Reporting a problem

Any logged-in user can click **⚠ Report** in the top bar to describe an issue, optionally
attaching up to 3 screenshots. It emails the admin with the description, the screenshots, and
the date/time and page it happened on.

### Settings (admins only)

- **Configuration tab** — TMDB/Sonarr/Radarr connection details, which quality profiles
  requesters may pick from, root folders (tag each as Movie or TV), SMTP settings, the push
  notification toggle, a manual "Check Now" button for the download-ready check, and your own
  password change.
- **Users tab** — add accounts (an email address is required, so notifications always have
  somewhere to go), rename a username, add/change a user's email at any time, remove
  accounts, or change a user's role between Admin and Requester. You can't change your own
  role or remove yourself, and the last remaining admin can't be demoted.

Anyone can open Settings to change their own password.

## Building the image yourself

```bash
docker compose build
```

## Support this project

Thanks for checking out TheEntertainmentIndex!

If this Docker package has saved you from endless scrolling, or helped you instantly sync
your favorite actor's entire filmography straight to Sonarr and Radarr, consider
[buying me a coffee](https://buymeacoffee.com/boostwano).

Your support keeps the bugs squashed and the updates coming, so you can keep expanding your
media library with a single click.

Drop a coffee to keep the project going, and let me know what feature we should build next! ☕🚀

## License

MIT — see [LICENSE](LICENSE).
