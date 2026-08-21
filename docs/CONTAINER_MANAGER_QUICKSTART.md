# Quick Start: Installing on Synology (Container Manager)

[← Back to README](../README.md)

A beginner-friendly, step-by-step guide to installing TheEntertainmentIndex on a Synology
NAS using Container Manager — no command line needed.

## 1. Create a folder on your NAS first

Before downloading anything, set up a place for the app to store its settings — do this via
**File Station** (or **Control Panel → Shared Folder**):

1. If you don't already have a shared folder for your Docker containers, create one called
   `docker` (Control Panel → Shared Folder → Create).
2. Inside `docker`, create a folder called `theentertainmentindex`.
3. Inside *that*, create one more folder called `config`.

You should end up with a path like `docker/theentertainmentindex/config`. You'll point the
container at this folder in step 3 — having it ready first makes that step quicker.

## 2. Find the package

1. Open **Container Manager** on your Synology NAS.
2. Click **Registry** in the left sidebar.
3. In the search box, type `theentertainmentindex`.
4. Click on **boostwano/theentertainmentindex**, then click **Download**.
5. When asked which tag to download, choose **latest**.

## 3. Create the container

1. Click **Container** in the left sidebar, then click **Create**.
2. Choose the `boostwano/theentertainmentindex:latest` image you just downloaded.
3. Give it a name, e.g. `theentertainmentindex`. Click **Next**.
4. On the next screen:
   - **Port Settings**: type a port number you want to use, e.g. `19792`, into the empty
     "Local Port" box. Leave the container port as `5000`.
   - **Volume Settings**: click **Add Folder**, then browse to the `config` folder you
     created in step 1 and select it.
   - Back on the main screen, in the box next to the folder you just picked, type `/config`
     exactly (this tells the app where to save its settings).
5. Click **Next**, then **Next** again until you reach the **Summary** screen.
6. Make sure **"Run this container after the wizard is finished"** is checked, then click
   **Done**.

## 4. Open the app and create your account

1. On a computer or phone connected to your home network, open a web browser and go to:
   `http://<your-nas-ip>:19792` (use the port you chose in step 3).
2. You'll see a **"Create your admin account"** screen. Choose any username and password —
   this account is just for you as the admin.
3. You're now logged in. Click the **⚙ Settings** button at the top.

## 5. Get your TMDB API key

TMDB is the free movie/TV database this app searches. You need your own free key:

1. Go to [themoviedb.org](https://www.themoviedb.org) and create a free account.
2. Once logged in, go to **Settings → API** (in your account menu).
3. Follow their steps to request a free **API key (v3 auth)**.
4. Copy the key — it's a long string of letters and numbers.
5. Back in TheEntertainmentIndex Settings, paste it into the **TMDB → API Key** box, then
   click **Test** to confirm it works.

## 6. Connect Sonarr

1. Open your **Sonarr** web interface in another browser tab.
2. Go to **Settings → General**.
3. Find the **API Key** field — click the eye icon to reveal it, then copy it.
4. Also note Sonarr's **address** — if Sonarr runs in Docker on the same NAS, this is usually
   `http://sonarr:8989` (using the container's name); otherwise use your NAS's IP and
   Sonarr's port, e.g. `http://192.168.1.X:8989`.
5. Back in TheEntertainmentIndex Settings, under **Sonarr**:
   - Paste the address into **URL**
   - Paste the API key into **API Key**
   - Click **Test** to confirm it connects

## 7. Connect Radarr

Same idea as Sonarr:

1. In Radarr, go to **Settings → General**, reveal and copy the **API Key**.
2. Note Radarr's address (e.g. `http://radarr:7878` if it's a Docker container on the same
   NAS, or `http://192.168.1.X:7878` otherwise).
3. Back in TheEntertainmentIndex Settings, under **Radarr**, paste the URL and API key, then
   click **Test**.

## 8. Set up your root folders

Root folders tell the app which library each title should be added to (e.g. Movies, Kids
Movies, TV).

1. Still in Settings, scroll to **Root Folders**. You'll see four already there as examples —
   edit these to match your own setup, or remove/add as needed.
2. For each one, the **Path** must match exactly what Sonarr or Radarr shows for that root
   folder in *their own* settings (Sonarr/Radarr → Settings → Media Management → Root
   Folders) — not the raw NAS file path. For example, if Radarr shows a root folder as
   `/data/Movies`, use `/data/Movies` here too, even if the "real" folder on your NAS is
   somewhere else.
3. Tag each one as **Movie** or **TV**.

## 9. Click Save — you're done

Click **Save** at the bottom of Settings. Head back to the main search page and try searching
for an actor or title — if a title shows a green **In Library** badge or you can successfully
click **Add**, everything's connected correctly.

---

Want more (adding other user accounts, email notifications, HTTPS access from outside your
home): see the [full Setup Guide](SETUP.md) and [User Guide](USER_GUIDE.md).

[← Back to README](../README.md)
