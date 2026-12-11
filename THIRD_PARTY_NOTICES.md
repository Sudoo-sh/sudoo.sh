# Third-party notices

**Audience:** anyone who redistributes Sudoo.sh or wants to know where its bundled media come from.
**Covers:** files in this repository that were made by others, with their source and licence.

---

## Contents

1. [Sounds](#1-sounds)

---

## 1. Sounds

| File | Name | Source | Licence | Retrieved |
| :--- | :--- | :--- | :--- | :--- |
| `web/public/sounds/success.ogg`, `web/public/sounds/success.mp3` | Notification 2 (the sound of a build that succeeded) | <https://cdn.creatorassets.com/sfx/notification/2.mp3> ([licence terms](https://creatorassets.com/legal)) | CC0 1.0 Universal (CreatorAssets) | 2026-12-11 |

The files were trimmed of their silence, made mono, levelled to the loudness of the panel's other notification
sounds and converted to OGG Vorbis and MP3. CC0 1.0 places the work in the public domain; no attribution is required,
and it is given here all the same. The other notification sounds (push received, build started, build failed,
warning) are made by the web app itself (`web/src/lib/sounds.ts`) and are part of Sudoo.sh.
