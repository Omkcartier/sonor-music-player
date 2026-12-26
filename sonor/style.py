"""Obsidian Black & Navy Blue Glassmorphism Theme for Sonor.

Strictly built around two hues:
  - Black:     #000000 .. #060a14
  - Navy Blue: #0a1938 .. #1c4496 .. #3268d6 (with soft cool navy luminance for text/glow)
"""

CSS = """
/* ── Core Obsidian Black + Midnight Navy Palette ───────────────────────── */
@define-color window_bg_color #000000;
@define-color window_fg_color #d8e5ff;
@define-color view_bg_color transparent;
@define-color view_fg_color #d8e5ff;
@define-color headerbar_bg_color rgba(1, 3, 10, 0.88);
@define-color headerbar_fg_color #d8e5ff;
@define-color headerbar_border_color rgba(44, 88, 178, 0.16);
@define-color headerbar_backdrop_color rgba(0, 1, 5, 0.94);
@define-color card_bg_color rgba(4, 10, 26, 0.62);
@define-color card_fg_color #d8e5ff;
@define-color card_shade_color rgba(0, 0, 0, 0.72);
@define-color popover_bg_color rgba(2, 5, 14, 0.96);
@define-color popover_fg_color #d8e5ff;
@define-color dialog_bg_color #01030a;
@define-color dialog_fg_color #d8e5ff;
@define-color accent_bg_color #183a7e;
@define-color accent_fg_color #eef4ff;
@define-color accent_color #4d86f0;
@define-color borders rgba(46, 92, 184, 0.16);

/* ── Main Window Atmospheric Backdrop ──────────────────────────────────── */
window,
window.background {
    background-color: #000000;
    background-image:
        radial-gradient(ellipse 64% 52% at 14% 4%, rgba(14, 34, 82, 0.24), transparent 62%),
        radial-gradient(ellipse 54% 48% at 88% 92%, rgba(10, 26, 66, 0.20), transparent 62%),
        radial-gradient(ellipse 36% 32% at 72% 18%, rgba(8, 22, 56, 0.14), transparent 68%),
        linear-gradient(155deg, #000000 0%, #000000 58%, #020612 100%);
    color: #d8e5ff;
}

/* Tabular numerals */
.tabular {
    font-variant-numeric: tabular-nums;
}

.sonor-brand {
    font-weight: 700;
    font-size: 15px;
    letter-spacing: 0.04em;
    color: #e4eeff;
    text-shadow: 0 0 14px rgba(56, 114, 232, 0.55);
}

/* ── Glassmorphic Header Bar ───────────────────────────────────────────── */
.sonor-headerbar {
    background: linear-gradient(
        180deg,
        rgba(3, 8, 20, 0.88) 0%,
        rgba(0, 2, 8, 0.90) 100%
    );
    border-bottom: 1px solid rgba(54, 100, 198, 0.18);
    box-shadow:
        inset 0 1px 0 rgba(120, 165, 255, 0.08),
        0 8px 28px rgba(0, 0, 0, 0.72);
}

/* ── Glass Segmented Navigation Pills ──────────────────────────────────── */
.sonor-nav-box {
    background: rgba(0, 2, 8, 0.84);
    border: 1px solid rgba(48, 94, 188, 0.18);
    border-radius: 999px;
    padding: 3px;
    box-shadow: inset 0 1px 4px rgba(0, 0, 0, 0.80);
}

.sonor-nav-btn {
    border-radius: 999px;
    padding: 5px 15px;
    min-height: 26px;
    font-size: 12.5px;
    font-weight: 500;
    border: 1px solid transparent;
    box-shadow: none;
    background: transparent;
    color: rgba(168, 194, 242, 0.64);
    transition:
        background-color 220ms cubic-bezier(0.22, 1, 0.36, 1),
        color 220ms cubic-bezier(0.22, 1, 0.36, 1),
        border-color 220ms cubic-bezier(0.22, 1, 0.36, 1),
        box-shadow 220ms cubic-bezier(0.22, 1, 0.36, 1);
}

.sonor-nav-btn:hover {
    color: #e4eeff;
    background: rgba(28, 62, 134, 0.34);
    border-color: rgba(74, 128, 240, 0.26);
    box-shadow: 0 0 12px rgba(42, 92, 200, 0.22);
}

.sonor-nav-btn:checked {
    background: linear-gradient(180deg, rgba(28, 64, 140, 0.82), rgba(14, 34, 78, 0.88));
    color: #eef4ff;
    font-weight: 600;
    border-color: rgba(96, 148, 255, 0.38);
    box-shadow:
        inset 0 1px 0 rgba(165, 200, 255, 0.24),
        0 0 16px rgba(42, 96, 212, 0.40);
}

/* ── Track List (Glass Cards + Butter-Smooth Hover) ────────────────────── */
.sonor-track-list {
    background: transparent;
    padding: 8px 14px 20px 14px;
}

.sonor-track-list > row {
    border-radius: 12px;
    padding: 0;
    margin: 2px 0;
    background: transparent;
    border: 1px solid transparent;
    box-shadow: none;
    transition:
        background-color 200ms cubic-bezier(0.22, 1, 0.36, 1),
        border-color 200ms cubic-bezier(0.22, 1, 0.36, 1),
        box-shadow 200ms cubic-bezier(0.22, 1, 0.36, 1);
}

.sonor-track-list > row:hover {
    background: linear-gradient(
        90deg,
        rgba(22, 50, 112, 0.46) 0%,
        rgba(10, 24, 58, 0.38) 100%
    );
    border-color: rgba(72, 126, 238, 0.26);
    box-shadow:
        inset 0 1px 0 rgba(148, 190, 255, 0.10),
        0 4px 16px rgba(0, 0, 0, 0.36),
        0 0 18px rgba(34, 78, 178, 0.18);
}

.sonor-track-list > row:selected {
    background: linear-gradient(
        90deg,
        rgba(28, 66, 146, 0.54) 0%,
        rgba(12, 28, 66, 0.46) 100%
    );
    border-color: rgba(84, 140, 248, 0.38);
    color: #eef4ff;
}

.sonor-track-row {
    padding: 9px 14px;
    border-radius: 11px;
    transition: background-color 220ms cubic-bezier(0.22, 1, 0.36, 1);
}

.sonor-track-row.playing {
    background: linear-gradient(
        90deg,
        rgba(28, 68, 152, 0.40) 0%,
        rgba(8, 20, 48, 0.22) 100%
    );
    box-shadow: inset 3px 0 0 rgba(88, 148, 255, 0.90);
}

.sonor-track-row.playing .sonor-row-title {
    color: #82b0ff;
    font-weight: 600;
    text-shadow: 0 0 14px rgba(58, 118, 242, 0.55);
}

.sonor-row-title {
    font-size: 13.5px;
    font-weight: 500;
    color: rgba(226, 236, 255, 0.94);
    transition: color 180ms ease, text-shadow 180ms ease;
}

.sonor-row-sub {
    font-size: 12px;
    color: rgba(138, 168, 224, 0.58);
}

.sonor-row-duration {
    font-size: 12px;
    color: rgba(144, 174, 228, 0.56);
    font-variant-numeric: tabular-nums;
    min-width: 44px;
}

.sonor-format-pill {
    font-size: 9.5px;
    font-weight: 600;
    letter-spacing: 0.06em;
    color: rgba(152, 186, 248, 0.72);
    padding: 2px 7px;
    border-radius: 5px;
    background: rgba(20, 46, 104, 0.46);
    border: 1px solid rgba(68, 122, 232, 0.20);
}

.sonor-row-index {
    font-size: 12px;
    color: rgba(130, 164, 226, 0.48);
    font-variant-numeric: tabular-nums;
    min-width: 24px;
}

.sonor-track-row.playing .sonor-row-index {
    color: #6ea3ff;
    text-shadow: 0 0 10px rgba(68, 130, 250, 0.85);
}

/* ── Glassmorphic Album Cover Art ──────────────────────────────────────── */
.sonor-cover-large {
    border-radius: 18px;
    background: rgba(6, 14, 34, 0.65);
}

.sonor-cover-mini {
    border-radius: 9px;
    background: rgba(8, 18, 42, 0.72);
}

.sonor-cover-placeholder {
    border-radius: 18px;
    border: 1px solid rgba(76, 132, 242, 0.28);
    background: linear-gradient(
        145deg,
        rgba(24, 58, 130, 0.65) 0%,
        rgba(4, 10, 24, 0.88) 100%
    );
    box-shadow:
        inset 0 1px 0 rgba(160, 196, 255, 0.16),
        0 18px 46px rgba(0, 0, 0, 0.72),
        0 0 38px rgba(30, 74, 174, 0.28);
    transition: box-shadow 280ms cubic-bezier(0.22, 1, 0.36, 1), border-color 280ms ease;
}

.sonor-cover-placeholder:hover {
    border-color: rgba(102, 156, 255, 0.46);
    box-shadow:
        inset 0 1px 0 rgba(180, 210, 255, 0.24),
        0 20px 52px rgba(0, 0, 0, 0.78),
        0 0 50px rgba(48, 104, 224, 0.42);
}

.sonor-cover-mini-placeholder {
    border-radius: 9px;
    border: 1px solid rgba(68, 122, 232, 0.24);
    background: linear-gradient(145deg, rgba(22, 54, 124, 0.68), rgba(4, 10, 24, 0.88));
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.50);
}

/* ── Glass Focus / Lyrics Panel ────────────────────────────────────────── */
.sonor-focus-panel {
    background: linear-gradient(
        180deg,
        rgba(2, 6, 16, 0.82) 0%,
        rgba(0, 2, 8, 0.90) 100%
    );
    border-left: 1px solid rgba(54, 100, 198, 0.18);
    box-shadow: inset 1px 0 0 rgba(120, 165, 255, 0.06);
}

.sonor-now-title {
    font-size: 20px;
    font-weight: 700;
    letter-spacing: -0.015em;
    color: #eaf2ff;
    text-shadow: 0 0 18px rgba(48, 104, 220, 0.35);
}

.sonor-now-artist {
    font-size: 14px;
    color: rgba(164, 192, 244, 0.72);
}

.sonor-now-meta {
    font-size: 11px;
    letter-spacing: 0.05em;
    color: rgba(128, 162, 228, 0.52);
}

/* ── Glowing Synced Lyrics ─────────────────────────────────────────────── */
.sonor-lyric-line {
    font-size: 14.5px;
    font-weight: 400;
    color: rgba(160, 188, 240, 0.34);
    padding: 7px 14px;
    margin: 2px 0;
    border-radius: 10px;
    border: 1px solid transparent;
    box-shadow: none;
    background: transparent;
    text-shadow: none;
    transition:
        color 260ms cubic-bezier(0.22, 1, 0.36, 1),
        background-color 260ms cubic-bezier(0.22, 1, 0.36, 1),
        border-color 260ms cubic-bezier(0.22, 1, 0.36, 1),
        box-shadow 260ms cubic-bezier(0.22, 1, 0.36, 1),
        text-shadow 260ms cubic-bezier(0.22, 1, 0.36, 1);
}

.sonor-lyric-line:hover {
    color: rgba(214, 230, 255, 0.86);
    background: rgba(22, 52, 118, 0.30);
    border-color: rgba(74, 130, 242, 0.22);
    text-shadow: 0 0 12px rgba(62, 120, 240, 0.48);
}

.sonor-lyric-active {
    font-size: 16.5px;
    font-weight: 700;
    color: #eef5ff;
    background: linear-gradient(
        90deg,
        rgba(30, 70, 156, 0.52) 0%,
        rgba(14, 34, 82, 0.28) 100%
    );
    border-color: rgba(94, 148, 255, 0.38);
    box-shadow:
        inset 0 1px 0 rgba(176, 208, 255, 0.20),
        0 0 22px rgba(42, 98, 224, 0.34),
        0 4px 16px rgba(0, 0, 0, 0.40);
    text-shadow:
        0 0 10px rgba(82, 142, 255, 0.95),
        0 0 22px rgba(44, 98, 220, 0.72),
        0 0 38px rgba(24, 62, 156, 0.52);
}

.sonor-lyric-active:hover {
    color: #ffffff;
    border-color: rgba(120, 168, 255, 0.52);
}

.sonor-lyric-plain {
    font-size: 14px;
    color: rgba(190, 212, 250, 0.72);
    padding: 5px 12px;
}

/* ── Glass Bottom Transport Bar ────────────────────────────────────────── */
.sonor-player-bar {
    background: linear-gradient(
        180deg,
        rgba(2, 6, 16, 0.90) 0%,
        rgba(0, 1, 5, 0.96) 100%
    );
    border-top: 1px solid rgba(54, 100, 198, 0.20);
    box-shadow:
        inset 0 1px 0 rgba(120, 165, 255, 0.09),
        0 -8px 28px rgba(0, 0, 0, 0.72);
    padding: 8px 18px 12px 18px;
}

.sonor-play-btn {
    min-width: 44px;
    min-height: 44px;
    border-radius: 999px;
    padding: 0;
    background: linear-gradient(145deg, #2d66db 0%, #173a88 100%);
    color: #f0f6ff;
    border: 1px solid rgba(118, 168, 255, 0.44);
    box-shadow:
        inset 0 1px 0 rgba(190, 216, 255, 0.32),
        0 0 18px rgba(42, 98, 224, 0.48),
        0 4px 12px rgba(0, 0, 0, 0.55);
    transition:
        background-image 200ms ease,
        border-color 200ms cubic-bezier(0.22, 1, 0.36, 1),
        box-shadow 220ms cubic-bezier(0.22, 1, 0.36, 1);
}

.sonor-play-btn:hover {
    background: linear-gradient(145deg, #3b77ee 0%, #1d49aa 100%);
    border-color: rgba(154, 194, 255, 0.65);
    box-shadow:
        inset 0 1px 0 rgba(212, 230, 255, 0.42),
        0 0 28px rgba(64, 124, 246, 0.72),
        0 6px 16px rgba(0, 0, 0, 0.60);
}

.sonor-play-btn:active {
    background: linear-gradient(145deg, #1b449e 0%, #0f2964 100%);
    box-shadow: 0 0 12px rgba(42, 98, 224, 0.45);
}

.sonor-ctrl-btn {
    min-width: 34px;
    min-height: 34px;
    border-radius: 999px;
    padding: 0;
    color: rgba(196, 216, 252, 0.78);
    border: 1px solid transparent;
    transition:
        background-color 200ms cubic-bezier(0.22, 1, 0.36, 1),
        color 200ms cubic-bezier(0.22, 1, 0.36, 1),
        border-color 200ms cubic-bezier(0.22, 1, 0.36, 1),
        box-shadow 200ms cubic-bezier(0.22, 1, 0.36, 1);
}

.sonor-ctrl-btn:hover {
    color: #f0f6ff;
    background: rgba(28, 62, 138, 0.42);
    border-color: rgba(78, 132, 242, 0.30);
    box-shadow: 0 0 14px rgba(46, 102, 222, 0.30);
}

.sonor-ctrl-btn:checked {
    color: #82b2ff;
    background: rgba(26, 62, 140, 0.56);
    border-color: rgba(88, 142, 248, 0.38);
    box-shadow: 0 0 14px rgba(46, 104, 228, 0.38);
}

/* Stay strictly navy-blue + black even for favorites & repeat accents */
.sonor-fav-active,
.accent {
    color: #7eb0ff;
    text-shadow: 0 0 12px rgba(72, 134, 255, 0.80);
}

/* General flat/pill button polish */
button.flat {
    border-radius: 9px;
    transition:
        background-color 200ms cubic-bezier(0.22, 1, 0.36, 1),
        color 200ms ease,
        box-shadow 200ms ease;
}

button.flat:hover {
    background: rgba(26, 58, 128, 0.38);
    box-shadow: 0 0 10px rgba(42, 92, 200, 0.22);
}

button.suggested-action {
    background: linear-gradient(145deg, #2b62d4 0%, #163780 100%);
    color: #f0f6ff;
    border: 1px solid rgba(112, 162, 255, 0.42);
    box-shadow: 0 0 18px rgba(42, 96, 214, 0.42);
}

button.suggested-action:hover {
    background: linear-gradient(145deg, #3a75eb 0%, #1e48a6 100%);
    box-shadow: 0 0 26px rgba(64, 122, 244, 0.65);
}

/* ── Glowing Glass Seek & Volume Sliders ───────────────────────────────── */
.sonor-seek trough {
    min-height: 4px;
    border-radius: 999px;
    background: rgba(24, 52, 112, 0.48);
    border: 1px solid rgba(68, 120, 226, 0.16);
}

.sonor-seek highlight {
    min-height: 4px;
    border-radius: 999px;
    background: linear-gradient(90deg, #1b4499 0%, #4d88f8 100%);
    box-shadow: 0 0 10px rgba(64, 124, 246, 0.72);
}

.sonor-seek slider {
    min-width: 13px;
    min-height: 13px;
    margin: -5px;
    border-radius: 999px;
    background: #dbeaff;
    border: 2px solid #2b62d4;
    box-shadow:
        0 0 12px rgba(78, 138, 255, 0.88),
        0 2px 6px rgba(0, 0, 0, 0.65);
    opacity: 0.0;
    transition: opacity 180ms cubic-bezier(0.22, 1, 0.36, 1), box-shadow 180ms ease;
}

.sonor-seek:hover slider,
.sonor-seek:focus-within slider {
    opacity: 1.0;
}

.sonor-time-label {
    font-size: 11px;
    color: rgba(154, 184, 238, 0.62);
    font-variant-numeric: tabular-nums;
    min-width: 38px;
}

/* ── Glass Search Bar, Scan Bar, Scrollbars, Cards, Popovers ───────────── */
searchbar > revealer > box {
    background: rgba(1, 3, 10, 0.88);
    border-bottom: 1px solid rgba(52, 98, 192, 0.16);
}

.sonor-search-entry {
    border-radius: 999px;
    min-height: 32px;
    background: rgba(2, 6, 18, 0.88);
    border: 1px solid rgba(56, 104, 204, 0.24);
    color: #eaf2ff;
    box-shadow: inset 0 1px 4px rgba(0, 0, 0, 0.72);
    transition: border-color 200ms ease, box-shadow 200ms ease;
}

.sonor-search-entry:focus-within {
    border-color: rgba(98, 152, 255, 0.62);
    box-shadow:
        inset 0 1px 4px rgba(0, 0, 0, 0.55),
        0 0 16px rgba(48, 106, 228, 0.38);
}

progressbar trough {
    min-height: 3px;
    background: rgba(10, 22, 52, 0.55);
}

progressbar progress {
    min-height: 3px;
    background: linear-gradient(90deg, #1b4499 0%, #5a94ff 100%);
    box-shadow: 0 0 10px rgba(72, 134, 255, 0.80);
}

scrollbar {
    background: transparent;
}

scrollbar slider {
    min-width: 5px;
    min-height: 28px;
    margin: 2px;
    border-radius: 999px;
    background: rgba(68, 122, 232, 0.34);
    transition: background-color 200ms ease, box-shadow 200ms ease;
}

scrollbar slider:hover {
    background: rgba(98, 154, 255, 0.68);
    box-shadow: 0 0 10px rgba(68, 128, 250, 0.62);
}

/* Preferences / Folders glass cards */
list.boxed-list {
    background: rgba(2, 6, 16, 0.78);
    border: 1px solid rgba(52, 98, 192, 0.18);
    border-radius: 14px;
    box-shadow:
        inset 0 1px 0 rgba(120, 165, 255, 0.07),
        0 10px 30px rgba(0, 0, 0, 0.65);
}

list.boxed-list > row {
    transition: background-color 200ms cubic-bezier(0.22, 1, 0.36, 1);
}

list.boxed-list > row:hover {
    background: rgba(16, 38, 86, 0.34);
}

popover > contents {
    background: rgba(1, 4, 12, 0.97);
    border: 1px solid rgba(58, 106, 206, 0.22);
    border-radius: 12px;
    box-shadow:
        inset 0 1px 0 rgba(130, 175, 255, 0.09),
        0 14px 36px rgba(0, 0, 0, 0.85),
        0 0 22px rgba(18, 48, 120, 0.22);
}

toast {
    background: rgba(3, 8, 22, 0.95);
    border: 1px solid rgba(64, 114, 218, 0.30);
    color: #eaf2ff;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.78), 0 0 16px rgba(32, 78, 180, 0.26);
}

.sonor-subtle-bar {
    font-size: 12px;
    color: rgba(148, 178, 234, 0.60);
    padding: 6px 18px 2px 18px;
}

/* ── Glassmorphic Miniplayer ───────────────────────────────────────────── */
.sonor-mini-root {
    background-color: #000000;
    background-image:
        radial-gradient(ellipse 80% 90% at 10% 10%, rgba(16, 40, 96, 0.26), transparent 62%),
        radial-gradient(ellipse 65% 75% at 95% 90%, rgba(10, 26, 68, 0.22), transparent 62%),
        linear-gradient(145deg, #000000 0%, #000000 62%, #020716 100%);
    border: 1px solid rgba(56, 104, 204, 0.20);
    box-shadow: inset 0 1px 0 rgba(130, 175, 255, 0.09);
}

.sonor-mini-art-frame {
    border-radius: 12px;
    border: 1px solid rgba(82, 138, 248, 0.30);
    background: linear-gradient(145deg, rgba(24, 58, 134, 0.62), rgba(4, 10, 24, 0.90));
    box-shadow:
        0 6px 20px rgba(0, 0, 0, 0.65),
        0 0 18px rgba(38, 88, 196, 0.32);
}

.sonor-mini-title {
    font-size: 14px;
    font-weight: 700;
    letter-spacing: -0.01em;
    color: #eef5ff;
}

.sonor-mini-artist {
    font-size: 12px;
    color: rgba(154, 184, 238, 0.64);
}

.sonor-mini-lyric {
    font-size: 11px;
    font-weight: 600;
    color: #cfe0ff;
    text-shadow:
        0 0 8px rgba(78, 138, 255, 0.92),
        0 0 18px rgba(38, 88, 208, 0.62);
}

.sonor-mini-play-btn {
    min-width: 34px;
    min-height: 34px;
    border-radius: 999px;
    padding: 0;
    background: linear-gradient(145deg, #2d66db 0%, #173a88 100%);
    color: #f0f6ff;
    border: 1px solid rgba(124, 172, 255, 0.45);
    box-shadow:
        inset 0 1px 0 rgba(190, 216, 255, 0.30),
        0 0 14px rgba(46, 102, 224, 0.50);
    transition: box-shadow 200ms cubic-bezier(0.22, 1, 0.36, 1), background-image 200ms ease;
}

.sonor-mini-play-btn:hover {
    background: linear-gradient(145deg, #3b77ee 0%, #1e49aa 100%);
    box-shadow:
        inset 0 1px 0 rgba(210, 230, 255, 0.40),
        0 0 22px rgba(68, 128, 248, 0.78);
}

.sonor-mini-ctrl {
    min-width: 28px;
    min-height: 28px;
    border-radius: 999px;
    padding: 0;
    color: rgba(188, 210, 250, 0.74);
    border: 1px solid transparent;
    transition:
        color 180ms ease,
        background-color 180ms cubic-bezier(0.22, 1, 0.36, 1),
        border-color 180ms ease,
        box-shadow 180ms ease;
}

.sonor-mini-ctrl:hover {
    color: #eef5ff;
    background: rgba(28, 62, 138, 0.46);
    border-color: rgba(78, 132, 242, 0.30);
    box-shadow: 0 0 12px rgba(48, 104, 224, 0.35);
}

.sonor-mini-ctrl:checked {
    color: #82b2ff;
    background: rgba(26, 62, 140, 0.56);
    border-color: rgba(88, 142, 248, 0.36);
}

.sonor-mini-seek {
    padding: 0;
    margin: 0;
}

.sonor-mini-seek trough {
    min-height: 3px;
    border-radius: 0;
    background: rgba(20, 44, 96, 0.58);
}

.sonor-mini-seek highlight {
    min-height: 3px;
    border-radius: 0;
    background: linear-gradient(90deg, #1b4499 0%, #5c96ff 100%);
    box-shadow: 0 0 10px rgba(72, 134, 255, 0.85);
}

.sonor-mini-seek slider {
    min-width: 10px;
    min-height: 10px;
    margin: -4px;
    border-radius: 999px;
    background: #dceaff;
    border: 1.5px solid #2b62d4;
    box-shadow: 0 0 10px rgba(78, 138, 255, 0.90);
    opacity: 0.0;
    transition: opacity 160ms ease;
}

.sonor-mini-seek:hover slider {
    opacity: 1.0;
}

.sonor-mini-time {
    font-size: 10px;
    color: rgba(148, 180, 236, 0.56);
    font-variant-numeric: tabular-nums;
}
"""
