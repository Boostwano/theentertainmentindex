# TheEntertainmentIndex

Search for an actor, browse their movie/TV filmography from TMDB (with bio and synopsis),
and add specific titles straight to Sonarr or Radarr — with control over which titles go to
your kids' library vs your regular library.

Built because Ombi/Overseerr either don't support actor search (Ombi) or add every title
from an actor automatically (Radarr's built-in TMDb Person list) instead of letting you
pick.

**📖 [Setup Guide](docs/SETUP.md)** — installation (Docker Compose or Synology Container
Manager), where to get the image, and a full HTTPS walkthrough.

**🚀 [Synology Quick Start](docs/CONTAINER_MANAGER_QUICKSTART.md)** — the fastest path if
you're on a Synology NAS: find the package, install it, and fill in TMDB/Sonarr/Radarr,
step by step.

**📘 [User Guide](docs/USER_GUIDE.md)** — searching, requesting, admin approval workflow,
notifications, and Settings reference.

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
  HTTPS ([see the setup guide](docs/SETUP.md#setting-up-https))
- **🎬 Drama Finder** — paste the link to a single TikTok mini-drama clip and get the rest
  of the series: it reads the clip's TikTok playlist (or matches the creator's other clips
  by caption) and lays out every episode in order, flags the gaps with one-tap searches for
  them, and tracks your place so you can pick up where you left off
- Installable as a PWA — "Add to Home Screen" on mobile gives a full-screen, app-like icon
- Built-in error-report button lets any user describe a problem (with optional screenshots)
  and emails it straight to the admin, with the date, time, and page it happened on
- Admin activity log of recent logins (username, time, IP), and a one-click password reset
  for any user who forgets theirs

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
