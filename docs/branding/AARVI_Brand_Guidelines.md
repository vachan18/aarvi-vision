# AARVI Brand Guidelines

**AARVI** — *A smarter way to see the world.*
AI-Powered Assistive Vision Technology

These guidelines cover the product name, voice, logo, colours and accessibility rules. The previous identity (IRIS, "Intelligent Vision") is archived in [legacy/](legacy/) for reference only.

## 1. Identity

| Element | Value |
|---|---|
| Name | AARVI (always upper case) |
| Tagline | A smarter way to see the world. |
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

The mark is an open eye on a deep navy tile: AARVI sees on the user's behalf. Its simple geometry keeps it legible at 16 px.

| Asset | Use |
|---|---|
| `app/static/img/aarvi-mark.svg` | Mark (source). Header, drawer, showcase. |
| `app/static/img/aarvi-mark.png` | Mark, 512 × 512, for places that need a raster image. |
| `app/static/img/aarvi-logo.svg` / `.png` | Mark + wordmark + tagline on white (1200 × 360). README and documents. |
| `app/static/img/aarvi-social.svg` / `.png` | Social card on navy (1200 × 630). Open Graph and Twitter images. |
| `app/static/icons/favicon.svg` | Favicon, with thicker strokes for small sizes. |
| `app/static/icons/icon-192.png`, `icon-512.png` | PWA icons. Full-bleed navy so they work as maskable icons. |

Rules:

- Keep clear space of at least a quarter of the mark's width on every side.
- Do not recolour, stretch, rotate, outline or add effects to the mark. The one approved colourway besides navy and cyan is the **Signature** mark used by the React app (`frontend/src/components/layout/BrandMark.tsx`): an aubergine `#1E1A2E` tile with a marigold `#FFC233` eye, approved by the owner on 8 December 2026 (#189). The classic pages and the static assets above keep navy and cyan until the O5 cutover (#144).
- **Do not animate the mark.** AARVI uses no idle or looping logo motion, which helps users with low vision, vestibular disorders or attention difficulties.
- In the interface the mark is decorative (`aria-hidden="true"`), because the visible "AARVI" wordmark next to it already names the product. Standalone SVG files carry a `<title>` for when they are used on their own.

**Regenerating PNGs:** the SVG files are the source of truth. Render them at their native size with a headless browser, for example:

```bash
chrome --headless=new --disable-gpu --hide-scrollbars --default-background-color=00000000 \
  --force-device-scale-factor=1 --window-size=1200,360 \
  --screenshot=aarvi-logo.png file:///<repo>/app/static/img/aarvi-logo.svg
```

Then resize the 512 px icon to 192 px with Pillow (LANCZOS). The wordmark uses Plus Jakarta Sans with a system sans-serif fallback.

## 5. Colour

| Name | Hex | Use | Contrast |
|---|---|---|---|
| Deep Navy | `#0B1F33` | Text, primary actions, logo tile | 16.7:1 on white |
| Teal | `#0F766E` | Accent, links, primary buttons, focus ring | 5.5:1 on white; white text on it 5.5:1 |
| Teal hover | `#0D6660` | Button hover, link hover | 6.8:1 on white |
| Light Teal | `#5FD4C7` | Logo eye, dark-theme accent | 9.3:1 against navy |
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
