# AARVI design architecture, version 2: a new design language

- **Status:** Proposal, awaiting owner approval. No code has been changed.
- **Date:** 2026-12-08
- **Replaces:** version 1 of this document (an evolution of the current look), at the owner's request: nothing of the current colour, layout, UI, UX, animation or transitions is kept.
- **Kept, because they are functions rather than looks:** every feature, route, API, authentication rule, stored setting, the recognition and announcement logic, consent rules, and accessibility behaviour (keyboard, screen reader, speech, reduced motion, text size, high contrast).

## Summary

The new design is called **Signature**. Each person AARVI knows gets a signature: a colour, a filled shape and a chime. When AARVI recognises someone, the whole answer area of the screen becomes their colour, their name fills it in very large type, and their chime plays before the name is spoken. A low-vision user can tell who it is from across the room by the colour alone; a blind user hears the chime and the name; nobody relies on any single cue.

Everything else follows the same idea: big, warm, tactile shapes instead of thin bordered boxes; a marigold "press here" colour for the one main action; status shown where you acted instead of in corner pop-ups; four large noun tabs instead of a sidebar; and motion that only ever explains a change.

## What changes, dimension by dimension

| Dimension | Today | Signature |
|---|---|---|
| Colour | Dark navy canvas, electric cyan accent, teal success | Warm white and warm night grounds, aubergine ink, marigold action colour, plum links, eight personal signature colours |
| Typeface | Geist, Geist Mono capitals for labels | Lexend (display and text), no monospace in the interface, sentence case |
| Text size | 15 px body | 18 px body in Care, 22 px in Who's here, names up to 120 px |
| Containers | Bordered cards with 1 px lines and shadows | Borderless tonal sheets (colour blocks) with 24 px corners |
| Navigation | Collapsible left sidebar plus top bar, phone drawer | Four large noun tabs: top bar on desktop, bottom bar on phones; no drawer, no collapse |
| Main screen | Live Vision dashboard with eight panels | "Who's here": a full-colour answer field, a 120 px marigold button, camera as a small window |
| Recognition states | Text chips and a similarity ring | Filled shape = known, half-filled = not sure, dashed outline = someone new; plus colour field, chime and words |
| Feedback | Corner toasts, modal dialogs | Status in place (the button reports its own result), in-place confirmations, undo windows; dialogs only for consent and sign-in |
| Registration | 3-step wizard with tab-style stepper | "Introduce someone": one question per screen, voice-guided photos, a signature chosen at the end |
| Home | KPI tiles, server status | "Today": attention items first, then a day ribbon of who came by in their colours |
| People | Card grid with counts | Portrait wall with signature bands and an A–Z rail |
| History and analytics | Tables and KPI charts | Relaxed 64 px rows with filters as removable lozenges; insights written as answers with one chart each |
| Settings | Grouped panels of segmented controls | "Comfort": a live preview of the answer card that changes as you adjust size, contrast, voice, sound and intensity |
| Icons | Lucide line icons | Phosphor in bold or fill weight, always with a text label |
| Motion | Drawer slide, toast slide, fades, pulsing status, cinematic intro | Three meaningful motions only (fill, press, arrive); no page transitions, no loops, no intro |
| Sound | Match and unknown chimes | A designed earcon family: a personal chime per person, plus not-sure, someone-new, error and ready |
| Focus | 2 px cyan ring | Double ring: 3 px ink outside, 3 px marigold inside, visible on every ground |

---

## 1. Product analysis

Unchanged from version 1 in substance, summarised here.

- **Product:** a local-first, voice-first companion that recognises registered familiar people from a camera and announces them by speech. Assistive technology, self-hosted and privacy-first; not SaaS or surveillance.
- **Primary users:** blind people using a screen reader or a phone's built-in reader; people with low vision and older adults who use large text and magnification.
- **Secondary users:** the carer who registers people with consent and reviews activity; the operator (often the same person) who handles backups, retention and system health.
- **Stakeholder:** each registered person, whose consent must stay visible and revocable.
- **Audit headline:** the engineering is accessible, but the experience is an analytics console: the main action is one of eight equal destinations and sits far down the phone screen; the look (dark, cyan, monospace capitals, 15 px text, neon intro) contradicts the brand's own rules and works against low vision.

---

## 2. Research

### 2.1 What was read

| Source | Status | Most useful findings |
|---|---|---|
| Pencil & Paper (10 articles: dashboards, data tables, navigation, visibility of system status, loading feedback, success messages, filters, search, visual hierarchy, interaction patterns; plus errors and empty states) | Read in full | Put status near the trigger, not in a corner; never rely on sound alone; keep feedback for very frequent updates minimal; scale success messages to the stakes and point to the next action; say what will happen ("Delete 5 photos permanently"); nouns for navigation and no custom back buttons; monitoring dashboards surface warnings first; tables left-align text, right-align numbers, use tabular figures, line divisions not zebra stripes, a relaxed 56 px density option; filters as removable lozenges with counts and Clear all; loading: nothing under 1 s, skeletons for data pages, progress with steps from 2 s, percent-done from 10 s; keep sensitive defaults (consent) unticked. |
| Google, Material 3 Expressive research | Read | 46 studies, 18,000+ participants. Key elements found up to 4× faster in expressive versions; a larger, coloured primary button near the hand was seen 4× faster; age differences in fixation time largely disappeared for users 45+; removing text labels hurt usability ("No amount of expressive design will beat basic functionality"); a strong minority preferred calmer versions. |
| Nielsen Norman Group: older adults (2019, 123 participants aged 65+; 2013 study) and inclusive design (2022) | Read | Tiny, light-coloured text and small targets are the commonest failures; large targets with white space between them reduce errors; avoid pull-down and moving menus; avoid navigation changes (45% of seniors kept written step lists); seniors blame themselves for errors 90% of the time; let people type or speak; accept names with apostrophes, accents and hyphens; offer dark mode but do not enforce it. |
| GOV.UK design principles and Design System | Read | Start with user needs; make it simple to use, not simple-looking; accessible design is good design; understand context (home user versus carer at a desk); be consistent, not uniform; components alone do not make a service accessible: test with people. |
| Awwwards (listing, four site entries, a 2026 case study) | Read | Calm minimal layouts with clear type (SevenGrid, Fluid Glass) suit this product; SevenGrid's themes that repaint the whole page support a whole-screen colour change; scroll-driven reveals, WebGL, infinite galleries, loaders and page transitions do not suit blind or older users. |
| Designlab (blog list and a 2026 article) | Read | Mostly course listings; the 2026 survey warns that AI-generated polish makes weak UX look good, which argues for hand-checked design. |
| Benchmarks: Seeing AI, Envision, Google Lookout, Apple People Detection | Read (version 1) | Camera and answer central with bottom mode tabs; guided multi-angle face capture with spoken naming; minimal interaction once open; sound, speech and haptics combinable. |
| UX Planet "50 design styles" | **Not read** | The site refused the request (HTTP 403); a retry through archive mirrors was blocked by this session's permission check, so I did not pursue it. |
| Dribbble tag page | **Not read** | Empty response; the archive retry was blocked as above. |
| Apple Human Interface Guidelines, Material 3 blog | **Not read** | The pages render only with JavaScript, so their numbers are not quoted. |

### 2.2 Research rules and where Signature applies them

| # | Rule | Source | Applied in |
|---|---|---|---|
| 1 | Make the one main action large, coloured and near the hand | Material 3 Expressive research | 120 px marigold "Who's here?" at the bottom of the screen |
| 2 | Keep a visible text label on every action | Material 3 Expressive research | Every icon carries a word; no icon-only buttons |
| 3 | Offer a calmer version | Material 3 Expressive research | Comfort › Intensity: Vivid (default) or Calm |
| 4 | Never rely on sound alone; pair cues | Pencil & Paper, system status | Colour field + shape + words + chime + speech for every result |
| 5 | Minimal feedback for very frequent updates | Pencil & Paper, loading | Keep watching speaks only when the answer changes |
| 6 | Show status near the trigger | Pencil & Paper, system status | Buttons report their own result; no corner toasts |
| 7 | Scale success to the stakes; point to the next step | Pencil & Paper, success | Introducing someone ends on a full screen with "Try it now" |
| 8 | Large targets with white space; no moving or pull-down menus | NN/g, older adults | 56 px Care targets with 16 px gaps; tabs never move or collapse |
| 9 | Avoid navigation changes | NN/g, older adults; GOV.UK "consistent" | Four tabs in a fixed order on every screen and size |
| 10 | Errors: focus, explain, make easy to fix | NN/g, older adults | Errors appear at the field or button, say how to fix, and are spoken |
| 11 | Accept real names and multiple input modes | NN/g, inclusive design | Name field accepts any characters; photos by upload or camera |
| 12 | Text large and dark; user can enlarge | NN/g | 18 px body, aubergine ink, three text sizes up to 150% |
| 13 | Nouns for navigation; no custom back button | Pencil & Paper, navigation | Home, People, Activity, Settings; browser back works everywhere |
| 14 | Monitoring home shows warnings first | Pencil & Paper, dashboards | Today opens with "Needs you" items |
| 15 | Tables: relaxed rows, right-aligned numbers, lozenge filters | Pencil & Paper, tables and filters | Activity |
| 16 | Keep sensitive defaults empty | Pencil & Paper, interaction | Consent is never pre-ticked |
| 17 | One thing per page for hard tasks | GOV.UK pattern, NN/g step lists | Introduce someone asks one question per screen |
| 18 | No scroll-driven reveals, WebGL or decorative loaders | Awwwards review | None anywhere; content is present on load |

---

## 3. Design strategy

### 3.1 Concept: Signature

People recognise each other by many cues at once: a face, a voice, a coat they always wear. AARVI gives each known person a signature that works through whatever sense the user has:

- **Colour:** one of eight signature colours, filling the answer area.
- **Shape:** a solid filled disc beside the name (known), a half-filled disc (not sure), a dashed outline (someone new).
- **Sound:** a personal chime before the spoken name.
- **Words:** the name and a short phrase, always.

The carer picks the signature colour when introducing someone (or AARVI suggests the next free one). It is stored in the browser with the existing preferences mechanism, keyed by person id, so no backend change is needed; people without a choice get a colour derived from their id.

**Personality:** warm, bold, plain-spoken, steady. Equipment you trust, made friendly.

### 3.2 Style

**Accessible expressive.** It takes the research-backed parts of expressive design (bigger, coloured, shaped key elements found faster, especially by older users) and holds them to accessibility rules: labels always, large type, no decorative motion. Flat tonal colour blocks, generous rounded shapes, no borders or shadows on content, one strong action colour.

Not used: thin-line minimalism, dark-by-default, glass, neon, gradients, bento tiles, scroll storytelling, illustrations.

### 3.3 Colour

All pairs calculated with the WCAG formula.

**Day (light)**

| Role | Value | Contrast |
|---|---|---|
| Ground | `#FBF8F3` warm white | — |
| Sheet (tonal container) | `#F1ECE3` | — |
| Ink | `#1C1830` aubergine | 16.2:1 on ground, 14.6:1 on sheet |
| Ink 2 (supporting text) | `#4F4A5E` | 8.0:1 |
| Action | `#FFB000` marigold, ink label, 2 px ink outline | label 9.4:1; the outline carries the 3:1 edge because marigold on ground is only 1.7:1 |
| Link and selected | `#5B2A86` plum | 9.4:1 |
| Control edge | `#8A8398` | 3.4:1 |
| Success text | `#1E6B35` | 6.2:1 |
| Danger | `#B3261E` | 6.2:1 |

**Night (dark)**

| Role | Value | Contrast on `#15121E` |
|---|---|---|
| Ground / sheet | `#15121E` / `#221E2E` | — |
| Ink / ink 2 | `#F5F0E8` / `#C3BCCF` | 16.3:1 / 10.0:1 |
| Action | `#FFC233`, ink label | 11.5:1 against ground; label 10.7:1 |
| Link and selected | `#CDB4FF` | 10.2:1 |
| Control edge | `#7D768C` | 4.3:1 |
| Danger | `#FF9B8F` | 9.1:1 |

**Signature colours** (name text in ink by day, in light ink by night)

| Name | Day | Ink on it | Night | Light ink on it |
|---|---|---|---|---|
| Rose | `#F7C9D4` | 11.7:1 | `#6B2E44` | 8.8:1 |
| Mint | `#BFE3C0` | 12.2:1 | `#24553A` | 7.6:1 |
| Sky | `#BFD7FF` | 11.8:1 | `#24447A` | 8.5:1 |
| Apricot | `#FFD8A8` | 12.8:1 | `#7A4A1A` | 6.6:1 |
| Lilac | `#D9C8FF` | 11.2:1 | `#4B3585` | 8.6:1 |
| Aqua | `#BDE8E4` | 12.9:1 | `#1E5A57` | 7.0:1 |
| Lemon | `#F3E59A` | 13.5:1 | `#5E5212` | 6.9:1 |
| Sand | `#E6D6C4` | 12.1:1 | `#55463A` | 8.0:1 |
| Not sure (neutral, hatched) | `#E4E0EA` | 13.2:1 | `#3A3548` | 10.4:1 |

Colour never carries meaning alone: the shape, the words and the chime carry it too. **High contrast** mode switches every field to pure white or black with ink outlines and keeps the shapes. **Calm** intensity desaturates signature fields to a 12 px coloured band and turns the action button ink-on-ground.

### 3.4 Typography

- **Lexend** (Google Fonts, self-hosted through Fontsource for offline use) for everything. Its creators designed it to reduce visual stress and improve reading fluency; its wide, open letters hold up at very large sizes, which suits names shown across a room. Tabular figures for numbers in tables.
- Scale: name 64 to 120 px (fluid); title 40 px; heading 26 px; lead 22 px; body 18 px; small 16 px (the floor; nothing smaller). Line height 1.1 for names and titles, 1.55 for text. Weights 400, 600, 700.
- Sentence case everywhere; numbers spoken naturally ("3 people", never "3 PPL").

### 3.5 Shape, space and size

- Corners: 24 px sheets, 20 px buttons, full circle for state discs and avatars.
- Spacing: 8 px base; steps 8, 16, 24, 32, 48, 72.
- Targets: Care 56 px minimum with 16 px gaps; Who's here 72 px minimum; main button 120 px tall, full width on phones.
- No borders on content. Separation comes from tonal sheets and space. Controls (inputs, chips) keep a visible 2 px edge.
- Focus: 3 px ink outer ring and 3 px marigold inner ring, on every interactive element.

### 3.6 Iconography

Phosphor icons at bold weight (filled when selected), 28 px in Care, 36 px in Who's here, always with a text label beside or under them.

### 3.7 Sound (earcons)

Same playback service, new sound design:

| Event | Earcon | Then |
|---|---|---|
| Known person | Their personal two-note chime (pitch set by signature), panned to where they stand | Name spoken |
| Not sure | Two equal soft notes | "Not sure. Try a clearer view." |
| Someone new | One low warm note | "Someone I don't know." |
| Ready / camera on | Short rising note | — |
| Problem | Short falling note | What happened and what to do |

Volume, mute and the screen-reader mode keep working as today.

---

## 4. UI/UX architecture

### 4.1 Two places, one app

- **Who's here** (route `/live`): for the person who needs to know. No admin session needed.
- **Care** (all other routes): for the carer and operator. Admin passcode when protection is on.

On first open, AARVI asks "Who will use this screen?" and remembers the answer for that browser. Who's here shows a quiet "Care" tab-button; Care shows a "Who's here" button in its tab bar.

### 4.2 Navigation

Care has four tabs, nouns, fixed order: **Home** (`/`), **People** (`/manage`, `/register`, `/person/<id>`), **Activity** (`/history`, `/analytics`), **Settings** (`/accessibility`, `/diagnostics`, plus Privacy & data). Desktop and tablet: a 72 px tab bar across the top under the wordmark. Phone: a 72 px bottom tab bar within thumb reach. Inside a tab, sections appear as large text links at the top of the page (for example Activity › History | Insights), never as dropdowns. Every existing URL keeps working.

### 4.3 Who's here

```
┌─────────────────────────────┐
│ AARVI        ● Watching  Care│  72 px bar
├─────────────────────────────┤
│                             │
│   ● Recognised              │  answer field: whole area in the
│                             │  person's signature colour
│   Alice                     │  name 64–120 px
│   Just now, on your left    │
│                    ┌──────┐ │
│                    │camera│ │  camera window, 120 px, can be hidden
│                    └──────┘ │
├─────────────────────────────┤
│ [ Repeat ] [ Mute ] [ More ]│  72 px
│ ┌─────────────────────────┐ │
│ │      Who's here?        │ │  120 px marigold, full width
│ └─────────────────────────┘ │
│  Keep watching  ( switch )  │
│  Count eye blinks ( switch )│
└─────────────────────────────┘
```

- Tapping the answer field repeats the announcement.
- **More** opens an in-page sheet with: recognise from a photo, choose camera, save snapshot, auto-snapshot, expression estimate and similarity (all existing features).
- Camera off: the answer field shows "Camera is off" in neutral, and "Who's here?" starts the camera and scans.
- Several people: the field splits into stacked colour bands, one per person, largest face first; speech says "Alice and Ben, and someone I don't know".
- Desktop: answer field on the left two-thirds, camera and controls on the right third; tablet landscape the same; phone as drawn.

### 4.4 Care › Home ("Today")

1. Greeting and one sentence: "Good afternoon. AARVI is ready. 3 people came by today."
2. **Needs you** (only when there is something): temporary visitors expiring, people with only one photo, someone new seen several times (admin only), no backup yet. Each has one button.
3. **Today's ribbon:** a horizontal day line from morning to night with a coloured disc for each recognition, by person, in local time; a list version for screen readers.
4. Two large actions: "Introduce someone" and "Open Who's here".

### 4.5 People

- **Portrait wall:** large tiles (photo or initials disc in signature colour, name, "3 photos · seen today"), an A–Z rail on the right, search at the top, filter lozenges (All, Everyday, Visitors) with counts.
- **Introduce someone** (`/register`), one question per screen: their name → their consent (unticked by default, plain-language explanation) → everyday person or visitor (with expiry) → photos (five pose cards; the camera speaks "Look straight ahead… now turn a little to your left"; each capture confirms with a tick and a sound) → their signature (colour suggested, chime preview) → check and save → "Alice is ready. Try it now".
- **Person page** (`/person/<id>`): a header in their colour with name, Hear name and Rename; sections Photos, Seen, Consent; "Remove Alice" at the end, confirmed in place.
- Batch upload: "Add many people" on the wall, same steps condensed.

### 4.6 Activity

- **History:** filter lozenges (date presets plus custom range, person, outcome) with Clear all; 64 px rows with signature disc, name or "Someone new", time, thumbnail where kept; numbers right-aligned; most recent first; Export and Delete with in-place confirmation.
- **Insights:** each block is a sentence answer with one chart: "Alice came by most this week (9 times)"; "Most visits happen in the afternoon"; expressions labelled "estimated"; processing speed under "Performance details". Charts use plum and marigold, direct labels, no legends where avoidable.

### 4.7 Settings

- **Comfort** (`/accessibility`): a live preview answer card at the top changes as you adjust: text size (Standard, Large, Largest), theme (Day, Night, follow device), contrast (Standard, High), intensity (Vivid, Calm), motion (On, Reduced), voice (mode, speed, repeat gap), sounds (on/off, volume, preview).
- **Privacy & data:** what AARVI stores, backup, restore, retention, passcode status.
- **System:** health summary first; maintenance actions in their own section with in-place confirmation.

### 4.8 Feedback patterns

| Pattern | Rule |
|---|---|
| In-place status | The button shows "Saving…", then "Saved ✓" for 3 seconds, then returns. Spoken through the live region. |
| In-place confirm | A destructive button turns into "Remove Alice and her 4 photos? · Remove · Keep" in the same spot. |
| Undo window | Removals of a photo, a history entry or a person wait 6 seconds with "Undo" before the request is sent. |
| Inline error | Under the field or button, in danger colour with an icon, saying how to fix; focus moves to it. |
| Page alert | Only for whole-page problems (offline, signed out, server unavailable), at the top of the page, not floating. |
| Dialog | Only for consent and passcode sign-in. |
| Loading | Under 1 s nothing; data pages use shaped skeletons; anything over 2 s says what it is doing ("Checking photos, 3 of 5"). |
| Busy (503) and rate limit (429) | Stated in place with the wait time; Who's here retries automatically as today. |
| Empty | A sentence on what will appear here and one action; never sample people. |

### 4.9 Motion

Only three motions exist. All use a soft spring-like ease (`cubic-bezier(0.34, 1.3, 0.64, 1)`), none loops, and with reduced motion each becomes an instant change.

1. **Fill** (240 ms): a new answer fills the answer field from the button upward in the signature colour; the name is already there and readable at once.
2. **Press** (90 ms): buttons settle 2 px and darken while pressed.
3. **Arrive** (200 ms): a new row in History or a new disc on Today's ribbon moves 8 px into place.

No page transitions (pages change instantly, so the layout never moves under someone's eyes), no hover animations, no loaders with personality, no intro.

### 4.10 Responsive

| Width | Who's here | Care |
|---|---|---|
| Phone, under 600 px | Answer field above, controls and the 120 px button at the bottom | Bottom tab bar; one column; tables become rows of stacked text |
| Tablet, 600 to 1023 px | Landscape: answer field left, controls right | Top tab bar; two columns where they fit |
| Desktop, 1024 px and up | Answer two-thirds, camera and controls one-third | Top tab bar; content up to 1200 px |

Accessibility acceptance for every screen: WCAG 2.2 AA (AAA for body text), keyboard complete, one h1 and landmarks, route changes announced, 200% zoom and 320 px width without sideways scroll, forced-colours mode, no meaning by colour alone.

---

## 5. Implementation roadmap

All work is in the React app; the classic pages are removed at the O5 cutover (#144) and are not restyled. No backend, API, auth or business-logic changes. One PR per phase.

| Phase | Objective | Done when |
|---|---|---|
| S1 Foundations | New tokens (Day, Night, High contrast, Calm), Lexend, Phosphor, shape and spacing scale, focus ring; remove Geist, mono labels, borders and shadows on content | CI contrast test passes for every token pair; no text under 16 px; no target under 56 px in Care (Playwright check) |
| S2 Shell | Four-tab navigation (top and bottom), Who's here / Care split, first-run question, in-place feedback components replacing toasts | Every old URL resolves; tab order fixed on all sizes; axe clean |
| S3 Who's here | Answer field, signatures (colour store, shape, earcon), 120 px button, More sheet, multi-person bands | Main button reachable in 2 key presses and visible without scrolling at 390 px; announcement tests unchanged and green |
| S4 Home, Activity, Settings | Today, History, Insights, Comfort with live preview, Privacy & data, System (completes O4, #143) | Feature parity with the classic inventory in #138; every state in 4.8 built and tested |
| S5 People | Portrait wall, Introduce someone (one question per screen), person page, batch | Consent never pre-ticked; registration tests green |
| S6 Motion and sound | Fill, press, arrive; earcon family | No transition over 240 ms, none loops; reduced motion gives zero transitions (test) |
| S7 Responsive, QA, cutover | Tablet layouts, zoom and reflow, forced colours; test with a screen-reader user and an older adult; O5 removes classic templates and CSS | No sideways scroll at 320 px; Lighthouse accessibility 100; findings fixed or filed |

## 6. Realism pass (v3)

The aim of this pass is for AARVI to look like a shipped product rather than a generated mock-up. I compared it with two products: [Sahayak](https://sahayak-plum-three.vercel.app/home) (home, a scheme page and the application tracker) and [Saathi](https://saathi-vachanus-4552s-projects.vercel.app/) (welcome, onboarding steps 1 to 6 and the demo page). I looked at each at 1440 px and 390 px.

### What makes them read as real

| # | Pattern | Evidence |
|---|---|---|
| 1 | Specific data that agrees everywhere | Scheme names, ₹ amounts, token KA-KISAN-2026-84920, helplines, office names, honest caveats ("usual time, not a legal guarantee") |
| 2 | Faces and places | Contextual photos with a credit line |
| 3 | Complete product chrome | Search with Ctrl K, language, text size, a bell with a badge, an avatar, a profile switcher, a bottom tab bar with a raised Speak button |
| 4 | Layered surfaces | White cards with hairline borders and soft shadows on light grey; one dark hero band |
| 5 | Tuned type | One family, negative tracking on headings, medium weights, tabular figures |
| 6 | Status vocabulary | "On track", "Needs your action", "Closing soon", steppers, progress bars |
| 7 | The product's promise repeated | "Listen" on every card |
| 8 | Device realism (Saathi) | Status bar, dynamic island, onboarding segments, native-script language buttons, a permanent SOS pill |
| 9 | Storytelling | Named people, ages, places and distances |
| 10 | Restraint | One accent colour; everything else neutral |

Weaknesses not to copy:

- Sahayak uses a conventional sidebar and many equal cards.
- Metadata is set at 13 to 14 px.
- Some photos are only decorative.
- Both use Plus Jakarta Sans; AARVI would look like a sibling if it used it too.

Why v2 looked generated:

- Full-screen pastel slabs.
- Grey placeholder photos and letter avatars.
- No chrome.
- Text glyphs where icons belong.
- 700 weight everywhere.
- No elevation.
- Sample data disagreed between screens.

### Changes in v3 (these refine section 3; they do not replace it)

- **Surfaces.** Ground `#F6F4F0` (night `#121019`). White cards (night `#1C1926`) with a hairline `rgba(28,24,48,.09)` and a soft two-layer shadow. 20 px corners. One deep aubergine band per page: Home's "today" panel.
- **Signature colour as an accent, not a slab.** It appears as the ring round a face, a band on a portrait card, a timeline dot, and the tint behind the answer in Who's here. The shapes keep their meaning: filled for known, hatched for not sure, dashed for someone new.
- **Faces everywhere.** Each person's own reference photo, with their signature ring, appears in Who's here, Home, People, History, Insights and batch upload.
  - History snapshots are shown for known people only; unknown faces show "Not kept" (`HISTORY_THUMBNAILS=known_only`).
  - The mock-ups use illustrated portraits because stock photos could not be downloaded automatically.
- **Type.** Lexend 600 for headings and names, tracked −0.025em. Atkinson Hyperlegible Next for text at 16 to 18 px, with metadata never under 14 px. Tabular figures.
- **Chrome.**
  - The Care top bar has four tabs with Phosphor icons, search (Ctrl K), text size, notifications that mirror "Needs you", the signed-in carer, and a persistent Who's here button.
  - Who's here shows a camera picker and a "Watching" status.
  - The camera view has a HUD: live, camera name and time.
- **Status vocabulary.** Recognised, Not sure, Someone new, Visitor until…, Needs photos. Also steppers, progress bars and Undo bars. No toasts.
- **Consistent sample data.** All mock-ups use one household and one day: Monday 8 December, now 4:32 pm. The sightings are Alice at 9:40 am and 2:05 pm, Ben at 11:15 am, someone new at 1:42 pm, not sure at 3:10 pm and Grace at 4:30 pm.
- **Nothing invented in the backend.**
  - Every field shown already exists: names, photo counts, visitor expiry, consent, history, match score, expressions, diagnostics, backup and retention.
  - Signature colour stays a browser-side choice unless decision 4 below says otherwise.

## Decisions needed

1. Approve **Signature, at the v3 realism finish**, as the design direction?
2. The brand guidelines forbid recolouring the logo, and the new palette replaces navy and teal. Should the AARVI mark move to aubergine and marigold (an update to the brand guidelines), or keep its current colours?
3. Approve **Lexend + Atkinson Hyperlegible Next** and **Phosphor**?
4. Store signature colours **in the browser only** (no backend change, per device), or add a field to the person record later as a separate backend ticket?
5. Fold S1 to S4 into O4 (#143), or file a new design epic?

## Sources

- Pencil & Paper: [articles](https://www.pencilandpaper.io/articles), [dashboards](https://www.pencilandpaper.io/articles/ux-pattern-analysis-data-dashboards), [data tables](https://www.pencilandpaper.io/articles/ux-pattern-analysis-enterprise-data-tables), [navigation](https://www.pencilandpaper.io/articles/ux-pattern-analysis-navigation), [system status](https://www.pencilandpaper.io/articles/visibility-system-status), [loading](https://www.pencilandpaper.io/articles/ux-pattern-analysis-loading-feedback---new-examples), [success](https://www.pencilandpaper.io/articles/success-ux), [filters](https://www.pencilandpaper.io/articles/ux-pattern-analysis-enterprise-filtering), [search](https://www.pencilandpaper.io/articles/search-ux), [visual hierarchy](https://www.pencilandpaper.io/articles/visual-hierarchy-in-ui), [interaction patterns](https://www.pencilandpaper.io/articles/microinteractions-ux-interaction-patterns), [errors](https://www.pencilandpaper.io/articles/ux-pattern-analysis-error-feedback), [empty states](https://www.pencilandpaper.io/articles/empty-states)
- [Google: expressive design research](https://design.google/library/expressive-material-design-google-research)
- NN/g: [older adults 2019](https://www.nngroup.com/articles/usability-for-senior-citizens/), [seniors 2013](https://www.nngroup.com/articles/usability-seniors-improvements/), [inclusive design](https://www.nngroup.com/articles/inclusive-design/)
- GOV.UK: [design principles](https://www.gov.uk/guidance/government-design-principles), [Design System accessibility](https://design-system.service.gov.uk/accessibility/)
- Awwwards: [UI design](https://www.awwwards.com/websites/ui-design/), [SevenGrid](https://www.awwwards.com/sites/sevengrid), [Fluid Glass case study](https://www.awwwards.com/fluid-glass-case-study.html)
- [Designlab: State of AI in UX 2026](https://designlab.com/blog/ai-in-ux-product-design-trends-2026)
- Benchmarks: [Seeing AI 2](https://blogs.microsoft.com/accessibility/seeing-ai-2/), [Envision](https://support.letsenvision.com/hc/en-us/articles/8118364337297), [Lookout](https://support.google.com/accessibility/android/answer/9031274), [Apple People Detection](https://support.apple.com/guide/iphone/detect-people-around-you-iph41bdfe6c7/15.0)
