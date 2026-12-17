---
title: Smart Traffic Cloud
emoji: 🚦
colorFrom: yellow
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
---

# Smart Traffic Monitor · Cloud server

The free online cloud server for the [Smart Traffic Monitor](https://github.com/hamzathecarter/smart-traffic-monitor)
desktop app. Cameras upload frames here, YOLOv8 + ByteTrack find and track the vehicles, and the
results go back to the app. Edge cameras in Hybrid mode send their small JSON summaries here too.

Open this Space's page to see the live dashboard (frames processed, AI time, server terminal,
edge messages received).

## Set it up (about 5 minutes, free)

1. Sign in at **huggingface.co** (free account).
2. Click your profile → **New Space**.
   - Name: `smart-traffic-cloud`
   - SDK: **Docker** → **Blank**
   - Hardware: **CPU basic (free)**
   - Visibility: **Public** (or Private - then the app needs a token, so Public is easier)
3. Click **Files** → **Add file → Upload files** and upload the 3 files from this folder:
   `Dockerfile`, `README.md`, `cloud_server.py`. Click **Commit**.
4. Wait for the build (5-10 minutes the first time). When it says **Running**, the dashboard appears.
5. Copy the Space address. It looks like `https://YOURNAME-smart-traffic-cloud.hf.space`.
   (Click **⋮ → Embed this Space** to see the "Direct URL".)
6. In the app: **Cloud** page → Server: **Online** → paste the address → **Check connection**.

### Optional: protect it with a key
In the Space: **Settings → Variables and secrets → New secret**: name `STM_API_KEY`, any value.
Put the same value in the app's **API key** box.

### Good to know
- Free Spaces go to sleep after a while without visitors; the first request wakes it (about a minute).
- The free CPU is slower than a GPU, and the internet trip adds delay - that's exactly what the
  Edge vs Cloud comparison measures.
