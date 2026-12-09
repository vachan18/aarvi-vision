# AARVI Brand Guidelines

**AARVI** — *Your vision companion*
AI-Powered Assistive Vision Technology

These guidelines cover the product name, voice, logo, colours and accessibility rules. The previous identity (IRIS, "Intelligent Vision") is archived in [legacy/](legacy/) for reference only.

## 1. Identity

| Element | Value |
|---|---|
| Name | AARVI (always upper case) |
| Tagline | Your vision companion (set in capitals with wide spacing in the logo lockup) |
| Category | AI-Powered Assistive Vision Technology |
| One-line description | AARVI is an assistive vision companion for blind and visually impaired people and older adults. It recognises familiar people and announces who is nearby by voice. |

The name, tagline and descriptor live in `app/config.py` (`PRODUCT_NAME`, `BRAND_TAGLINE`, `BRAND_DESCRIPTOR`, `BRAND_DESCRIPTION`), and templates read them from there. `APP_NAME` keeps the legacy value "AI Person Recognition" for API compatibility (`/api/health` `app`). Do not use it in user-facing text.

## 2. Audience and positioning

AARVI is assistive technology, not a facial-recognition demo. Write for:

- blind and visually impaired people,
- older adults,
- anyone who needs help identifying familiar people,
- and the family members or carers who set AARVI up.

Lead with what AARVI does for the person (knowing who is nearby, independence, privacy), not with model names or accuracy figures.

## 3. Voice and copy

- **Plain and calm.** Short sentences. Say what happened and what to do next: "AARVI is busy. Please wait 5 seconds, then try again."
- **Spoken first.** Announcements are heard, not read. Put the name first, avoid symbols and abbreviations, and keep them short.
- **Honest.** Never claim a feature that is not implemented. Expression labels are "estimated"; recognition can be uncertain, so say so.
- **Respectful.** Refer to "people you know" or "registered people", not "targets" or "subjects". Don't use surveillance language.
- **No hype.** Avoid "revolutionary", "100%", "perfect" or "military-grade".

## 4. Logo

The mark is an **A** for AARVI, folded like a ribbon over its apex: the continuous guidance and support AARVI gives. Inside it, five **soundwave bars** stand for the spoken output that tells the user who is there. The rounded, open form is meant to feel friendly and accessible rather than technical. The lockup puts the mark beside the wordmark "AARVI" with the tagline "YOUR VISION COMPANION" beneath it, separated by a thin vertical rule.

| Asset | Use |
|---|---|
| `app/static/img/aarvi-mark.svg` | Mark (source of truth), on a transparent ground. |
| `app/static/img/aarvi-mark.png` | Mark, 512 × 512, transparent, for places that need a raster image. |
| `app/static/img/aarvi-icon.svg` | App icon: the mark on the deep indigo tile, full bleed. Source for the PWA icons. |
| `app/static/img/aarvi-logo.svg` / `.png` | Lockup on white (1200 × 360). README and documents. |
| `app/static/img/aarvi-social.svg` / `.png` | Social card on deep indigo (1200 × 630). Open Graph and Twitter images. |
| `app/static/icons/favicon.svg` | Favicon: the mark on a rounded indigo tile, enlarged so it reads at 16 px. |
| `app/static/icons/icon-192.png`, `icon-512.png` | PWA icons, rendered from `aarvi-icon.svg`. The mark sits inside the central 80 % so the icons work as maskable icons. |

The mark is also drawn inline, from the same geometry, in four places: the classic header (`brand_mark` in `app/templates/components/ui.html`), the React header (`frontend/src/components/layout/BrandMark.tsx`), the favicon and the first-visit intro (`app/static/js/aarvi_intro.js`). `tests/test_aarvi_brand_identity.py::test_aarvi_mark_is_one_drawing_everywhere` fails if any of them drifts from `aarvi-mark.svg`.

Rules:

- Keep clear space of at least a quarter of the mark's width on every side.
- Do not recolour, stretch, rotate, outline or add effects to the mark. The only variation is the colour of the soundwave bars: violet on light grounds, white to soft lilac on dark grounds and on the app icon, so they stay visible. In the interfaces the bar colour follows the theme (`--c-brand-bars` in `app/static/css/aarvi.css`; the `dark:` variant in `BrandMark.tsx`).
- The logo colours (below) belong to the logo. The interfaces keep their own palettes: navy and teal for the classic pages, the Signature palette for the React app (#189).
- **Do not animate the mark.** AARVI uses no idle or looping logo motion, which helps users with low vision, vestibular disorders or attention difficulties. The one-time intro may assemble the mark from particles; it is skippable and follows `prefers-reduced-motion`.
- In the interface the mark is decorative (`aria-hidden="true"`), because the visible "AARVI" wordmark next to it already names the product. Standalone SVG files carry a `<title>` for when they are used on their own.

### Logo colours

| Name | Hex | Use |
|---|---|---|
| Vibrant Blue | `#38AEFF` | Ribbon start (bottom of the left leg) |
| Electric Violet | `#7C3AED` family: `#7B7BF7`, `#A55CF2`, `#9A48F5` | Ribbon over the apex and the right leg |
| Fold shadow | `#2E1A8C` to `#5B34E0` | Top of the right leg, where the ribbon folds over it |
| Bars, light ground | `#6D4AEF` (gradient `#8B5CF6` to `#5B4FE9` in the logo files) | Soundwave bars |
| Bars, dark ground | `#FFFFFF` to `#C4B5FD` (Soft Lilac) | Soundwave bars on the app icon, social card and dark themes |
| Deep Indigo | `#101426` | Wordmark; app icon tile runs `#341A86` to `#0B0A24` |
| Tagline grey | `#3F3D56` | Tagline in the lockup on white |

The wordmark is Lexend ExtraBold (800) with 0.2 em letter spacing; the tagline is Lexend Regular in capitals with 0.3 em spacing. In the SVG files both are converted to outlines, so the logo looks the same wherever it is shown, with or without the font installed.

**Regenerating PNGs:** the SVG files are the source of truth. Render them at their native size with a headless browser, for example:

```bash
chrome --headless=new --disable-gpu --hide-scrollbars --default-background-color=00000000   --force-device-scale-factor=1 --window-size=1200,360   --screenshot=aarvi-logo.png file:///<repo>/app/static/img/aarvi-logo.svg
```

Render `aarvi-icon.svg` at 512 × 512 for `icon-512.png`, then resize it to 192 px with Pillow (LANCZOS) for `icon-192.png`. After changing the icons, bump `CACHE_NAME` in `app/static/sw.js` so installed apps fetch them again.

## 5. Colour

These are the colours of the classic interface. The logo has its own colours (section 4), and the React app uses the Signature palette (`frontend/src/styles/tokens.css`).

| Name | Hex | Use | Contrast |
|---|---|---|---|
| Deep Navy | `#0B1F33` | Text, primary actions | 16.7:1 on white |
| Teal | `#0F766E` | Accent, links, primary buttons, focus ring | 5.5:1 on white; white text on it 5.5:1 |
| Teal hover | `#0D6660` | Button hover, link hover | 6.8:1 on white |
| Light Teal | `#5FD4C7` | Dark-theme accent | 9.3:1 against navy |
| Mint | `#C4F1ED` | Soft highlights only, never text | n/a |
| Canvas | `#F6F8FA` | Light-theme background | n/a |
| Slate | `#4A5868` | Supporting text | 7.3:1 on white |

Dark theme: canvas `#0B1622`, surface `#12202E`, text `#F3F6F9`, accent `#5FD4C7` with navy text on teal buttons.

All tokens are defined in `app/static/css/mixpanel-modern.css`. Text, button and focus colours must meet **WCAG 2.2 AA** (4.5:1 for text, 3:1 for focus indicators and UI parts) in both themes. `tests/test_aarvi_brand_identity.py::test_aarvi_palette_meets_wcag_aa` checks this, so a palette change that breaks contrast fails CI.

## 6. Typography

- Display and body: Plus Jakarta Sans (Google Fonts), falling back to system sans-serif. "Garnett" is listed first in the token stack but is not bundled.
- Body text is at least 16 px with a 1.6 line height.
- Avoid long runs of upper case. Screen readers may spell them out letter by letter, and they are harder to read for people with low vision. The wordmark "AARVI" is the exception.

## 7. Accessibility commitments

- Every interactive element works by keyboard and has a visible focus ring.
- Spoken output and screen-reader live regions carry all critical information; nothing important is conveyed by colour alone.
- Motion respects `prefers-reduced-motion`; the logo never moves.
- Light and dark themes both meet the contrast rules above.
