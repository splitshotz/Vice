# What Vice does

Every feature in Vice 2.15.0, with its default and any platform limits. The README and the website describe a selection of these; this page is the full list.

## Capture

- **Instant replay.** Vice keeps the last 2 minutes of gameplay in a rolling buffer and saves the last 20 seconds when you press F9. Both lengths can be changed, up to 30 minutes each, by dragging or typing exact seconds.
- **gpu-screen-recorder underneath.** The GPU does the encoding (NVENC on NVIDIA, VAAPI on AMD and Intel), so recording usually costs under 1% CPU.
- **Codec and encoder choice.** H.264, HEVC or AV1 on NVENC, VAAPI or Vulkan, or x264/x265 on the CPU. Auto is the default and picks what the GPU reports it can do.
- **Automatic fallbacks.** If the GPU encoder will not open, Vice tries another codec, then the CPU, and a banner says why. When the cause is an NVIDIA driver too old for the system's FFmpeg, the banner names that and points to the Flatpak recorder.
- **The Flatpak recorder.** Vice can run the Flatpak build of gpu-screen-recorder, which carries its own FFmpeg and keeps older NVIDIA cards encoding on the GPU. It is used automatically when it is the only one installed, or when chosen in Settings, Recording.
- **Frame rate, resolution, 10-bit.** 24 to 144 fps (60 by default), output resolution (native by default), and 8-bit or 10-bit colour (10-bit needs HEVC or AV1).
- **MP4 or MKV.** MP4 by default, for Discord and browsers. MKV survives crashes better.
- **Buffer in RAM or on disk.** Auto keeps buffers up to 10 minutes in RAM and moves longer ones to disk.
- **Game Capture.** Records only the focused game's window instead of the whole display, so Discord and other windows stay out of clips. Off by default. Needs a game Vice recognises.
- **Follow my mouse.** Records whichever monitor the pointer is on. Off by default. X11, Hyprland and Sway.
- **Display choice.** Any monitor gpu-screen-recorder can see, or the portal on Wayland.
- **Sessions.** Double-tap the clip key to record a whole match to one file. Tap once during a session to drop a highlight at that moment.
- **Custom recorder flags.** Extra gpu-screen-recorder arguments, appended as written.
- **Other backends.** wf-recorder and ffmpeg can be chosen in Settings for unusual setups. They are never picked automatically.

## Clips and library

- **Home.** Recent clips, most viewed, playlists, quick settings tiles (microphone, desktop audio, Game Capture, public link), disk space and a save-now button.
- **All Clips.** Every clip, searchable from the sidebar, with playlists, view counts and durations.
- **Clip names.** `Vice_Clip_N` by default, or a template with `{n}`, `{date}`, `{time}` and `{game}`. The game is added to the name by default when Vice recognises it. Clips are never overwritten.
- **Rename anywhere.** Double-click a name on a card or in the viewer. Share links, playlists, highlights and saved keys follow the rename.
- **Auto playlists.** Clips are filed under the game they were recorded in, each with its own colour. On by default.
- **Custom playlists.** Any name, emoji and colour. Drag clips onto them, or right-click a clip.
- **Copy video.** Puts the clip file on the clipboard to paste into a chat.
- **Unreadable clips stay.** A file ffmpeg cannot read is marked in the gallery, with the reason, and left on disk.

## Viewer and trim

- **Viewer.** Play, scrub, step between clips with the arrow keys, fill the window, set volume, and see the clip's highlights on the timeline.
- **Highlights.** Mark a moment with H. Each one can be renamed, recoloured, moved or removed.
- **Save a frame.** The camera button saves the current frame as a screenshot.
- **Trim.** Pick a range and loop it to check. Save as new clip is the default and leaves the original alone. Replace original asks first. The cut keeps the clip's codec and bitrate.
- **H.265 previews.** HEVC clips the window cannot decode play through a cached H.264 preview. The clip itself is never changed.
- **Open elsewhere.** Open in the system video player, or show in the file manager.

## Editor

- **Timeline.** Multiple video and audio tracks, a text track, drag, trim, snap, undo.
- **Transitions.** Crossfade, fade to black, fade to white, dip to accent colour, blur dissolve and slide.
- **Text.** Title, subtitle, caption and lower-third presets, with font, size, weight, colour and position.
- **Separate audio tracks.** Each recorded source gets its own lane with its own volume.
- **Export.** H.264 and AAC into the library, Videos or a folder you pick. A Discord-sized option keeps the file under the free upload limit. Clips with saved keys can show them in the export.

## Sharing

- **Public links.** Every clip gets a link that plays inline in Discord (and anywhere that shows link previews), served straight from your computer through a Cloudflare quick tunnel. No upload and no size limit. On by default. Needs cloudflared; without it links work on your local network only.
- **Links nobody can guess.** Each link uses a random token, so one link never leads to any other clip.
- **Embeds in your colour.** The Discord embed is tinted with your accent.
- **Discord-sized copies.** Right-click Share to copy a version that fits Discord's free upload limit, ready to paste. Settings, Sharing can make that what Share does.
- **Limits.** Quick-tunnel links change when the tunnel restarts. A permanent address needs your own domain, which Vice does not offer yet.

## Discord

- **Rich Presence.** "Clipping <game> with Vice" on your profile while a known game is focused. On by default. Window titles are never sent.
- **Game icons.** The game's own icon on your profile, with Vice's logo as a badge. On by default.
- **Your own app.** A Discord application ID of your own can replace Vice's.

## Game detection

- **Curated list.** 347 games, plus any you add as `Name | match1, match2`. Matched against the focused window's process and class, never its title.
- **Steam fallback.** Any installed Steam game is named from its Steam manifest when it is not on the list.
- **Where it works.** X11, Hyprland, Sway, Niri, and KDE Plasma Wayland with kdotool. On GNOME Wayland it sees XWayland games only.

## Screenshots

- **Screenshot key.** Saves what is on screen to the Images section and the clipboard. Unset by default.
- **Images.** Browse, enlarge, copy, open in an image viewer, and draw on a screenshot with the pen.

## Keyboard overlay

- **On screen.** A panel showing the keys you press over your game, in your accent colour, so it is in recordings and streams. Pick a corner or drag it, change its size, and toggle it with a key. Off by default.
- **With clips.** Optionally keeps the keys pressed during each clip, shows them in the viewer, and can burn them into editor exports. Off by default.
- **Private by design.** Only the panel's keys are read: 1 to 5, Tab, Q W E R, Shift, A S D F, Ctrl and Space. Saved keys are readable by you only and are deleted with the clip.
- **Where it works.** X11, and Wayland with layer-shell (KDE Plasma, Hyprland, Sway, Niri). Not GNOME Wayland. Needs PyGObject, pycairo and gtk-layer-shell.

## Audio

- **Desktop audio and microphone.** Desktop audio on by default, microphone off. Any device or application can be the source, including everything except one app.
- **Volume balance.** Desktop and microphone levels, applied as clips are saved.
- **Mono microphone.** Centres a mic that only fills one ear, which most XLR interfaces do.
- **Separate tracks.** Record sources as their own tracks, in an order you choose, with an optional combined track 1 for players and Discord. Each track has its own volume.

## Hotkeys

- **Global hotkeys.** Read from the keyboard device, so they work on X11, every Wayland compositor and in fullscreen games. Keyboards can be unplugged and replugged.
- **Combos.** Any key or modifier combination, set by pressing it.
- **Clip presets.** Extra keys that each save their own length.
- **Blocklist.** Vice ignores its keys while listed apps are focused, for games that use the same keys.

## Desktop integration

- **Native window.** Closing it leaves recording running. One Vice window at a time.
- **System tray.** On desktops with a tray, closing the window keeps Vice in the tray.
- **Starts at login** as a systemd user service, and restarts itself onto a new version after an upgrade.
- **Sounds.** Distinct tones for clip saved, clip failed, session start and stop, highlight and screenshot, each replaceable with your own file.
- **Themes.** Five Material You accent schemes (blue, purple, green, red, orange), picked in the first-run tour.
- **Effects.** Motion and depth that measure how fast frames arrive and turn themselves down when the window cannot keep up.
- **What's new.** A short window on the first launch after an update.
- **Updates.** A daily check against GitHub releases that sends nothing about you.

## Platforms and install

- **Arch.** `yay -S vice-clipper` from the AUR.
- **Debian, Ubuntu, Fedora, openSUSE and derivatives.** `install.sh`, which builds gpu-screen-recorder and sets everything up.
- **NixOS.** A flake with a package and a NixOS module.
- **Not yet.** Windows, Flatpak (tracked in #97), and immutable distros like Bazzite.

## Languages

English, French, German and Brazilian Portuguese, translated by people who use Vice. Missing strings fall back to English.

## Privacy and reliability

- No account, no subscription, no telemetry.
- Clips stay on your disk. Sharing serves them from your computer.
- A clip that fails to save has its own tone and an error in the window. A "saved" sound is never played for a clip that did not save.
- Trims and edits never replace a file Vice has not checked will play.
- `vice doctor` prints everything needed to diagnose a setup.

## CLI

`vice start`, `stop`, `status`, `clip`, `clips`, `ui`, `config`, `open-config`, `list-keys`, `doctor` and `uninstall`.
