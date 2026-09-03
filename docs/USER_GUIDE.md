# User Guide

[← Back to README](../README.md)

Every logged-in user can click **❓ Guide** in the top bar for a version of this tailored to
their role (admin or requester). This page covers the same ground.

## Searching

Three tabs above the search box:

- **Actor** — search a person's name, browse their full filmography.
- **Title** — search a movie or show directly by name. Also matches movies by *collection*
  name (e.g. searching "Star Wars" surfaces "The Empire Strikes Back" too).
- **Genre** — pick from official genre pills (Movies and TV listed separately), or use the
  "search a theme/keyword" box for things that aren't official genres (Martial Arts, Zombie,
  Heist, etc.), or the "search a studio" box to browse a specific studio's catalog (Shaw
  Brothers, A24, and so on).

## Viewing a title

Click any poster or title for a detail popup: synopsis, rating, a "Part of a Collection"
section when applicable (with an option to add/request every movie in the collection at
once), and a cast list — click a cast member to jump straight into Actor search for them. A
green **In Library** badge means it's already in Sonarr/Radarr; an amber **Requested** badge
means someone already has a pending or approved request for it.

## Admins: adding titles and reviewing requests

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

## Requesters: requesting titles

Requesters see a **Request** button instead of Add, and don't choose a destination folder —
the admin handles that on approval, so nothing ends up in the wrong library. The 🔔 bell shows
the outcome once an admin approves or denies a request.

## Download-ready notifications

Once a title is approved, a background check runs every 5 minutes looking for a matching
file in the actual root folder. The first time it's found, the requester (if they have an
email on file) gets an email that it's ready to watch — sent once per request, never
repeated.

## Push notifications (admins)

In addition to email, admins can enable browser push notifications from Settings →
Configuration, so a new title or account request pops up as a real notification on that
device instantly, no email checking required. This is per-device — enable it separately on
your phone, tablet, or desktop browser, wherever you want to be alerted. Uses the standard
Web Push API directly (no third-party push service or account needed), so it requires the
site be served over HTTPS.

## Reporting a problem

Any logged-in user can click **⚠ Report** in the top bar to describe an issue, optionally
attaching up to 3 screenshots. It emails the admin with the description, the screenshots, and
the date/time and page it happened on.

## Drama Finder — finding the rest of a TikTok mini-drama

Ever watched one clip of a mini-drama on TikTok and then never found the other episodes?
Click **🎬 Drama** in the top bar, paste the clip's link, and hit **Find the rest**.

1. On TikTok, tap **Share → Copy link** on the clip. Short `vt.tiktok.com` links work too.
2. Paste it in and press **Find the rest**.
3. You get the series name, which episode you just watched, and a numbered grid of every
   episode. Solid tiles are episodes it found a link for — tap one to watch it. Dashed
   tiles are gaps; tap one for ready-made TikTok, Google and YouTube searches for exactly
   that episode.

### How it finds them

Most mini-dramas are posted as a **TikTok playlist**, so the finder pulls the playlist the
clip belongs to and lists every episode in it. When there's no playlist, it matches the
other clips on the creator's profile by caption instead ("Married To My Enemy EP 4" and
"… EP 5" are the same series, episodes 4 and 5).

TikTok gives no guarantee here — it sometimes answers with a bot check instead of the
page, in which case you'll see a yellow notice and fewer auto-found episodes. The search
links are always there regardless, so the page is still useful when that happens. An admin
can cut down on bot checks by pasting a TikTok cookie in Settings → Drama Finder.

The series name is a guess pulled out of the caption unless it came from a playlist name.
If it guessed wrong, just type over it — every search link below updates as you type.

### Tracking a series

Hit **★ Track this series** and it's saved under **My series** at the bottom of the page,
with your place kept:

- **▶ Continue: ep N** jumps straight to the first episode you haven't watched.
- **Episodes** opens the grid; tap the ○ in a tile's corner to mark it watched (opening an
  episode marks it watched automatically), or tap a dashed tile to paste in a link you
  found yourself.
- **↻ Re-scan** checks TikTok again for episodes that have been posted since — your watched
  marks and hand-pasted links are kept.
- **# Episodes** sets how many episodes the series has, when the finder couldn't tell.

Each account has its own series list — what you're watching isn't visible to anyone else.

### When the clips just aren't on TikTok

Mini-drama clips are usually cut from a paid short-drama app, and the uploader often only
posts the first few episodes as bait. The **Can't find them one by one?** row searches for
the complete series — including on ReelShort, DramaBox, GoodShort and ShortMax, where these
series normally come from.

## Settings (admins only)

- **Configuration tab** — TMDB/Sonarr/Radarr connection details, which quality profiles
  requesters may pick from, root folders (tag each as Movie or TV), SMTP settings, the push
  notification toggle, an optional TikTok cookie for the Drama Finder, a manual "Check Now"
  button for the download-ready check, and your own password change.
- **Users tab** — add accounts (an email address is required, so notifications always have
  somewhere to go), rename a username, add/change a user's email at any time, reset a
  forgotten password (🔑 Reset — emails a temporary password if they have an address on
  file, otherwise shows it to you to share manually), remove accounts, or change a user's
  role between Admin and Requester. You can't change your own role or remove yourself, and
  the last remaining admin can't be demoted.

Anyone can open Settings to change their own password.

## Activity log (admins)

Settings → Configuration → Activity Log shows the most recent logins — username, time, and
IP address, newest first — useful for spotting an account being used somewhere unexpected.

[← Back to README](../README.md)
