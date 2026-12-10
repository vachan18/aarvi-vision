# Project-Specific UI & UX Standards: Assistive AI
## Accessibility, AI Communication, and Interaction Design

> The current visual palette, typography, and shared component style are defined in [Mixpanel Modern](./mixpanel-modern.md). The Nordic palette examples below are historical; the assistive interaction, accessibility, and AI feedback guidance remains project-specific.

- **Document Version:** 1.0.0 (Phase 7 Standard)
- **Status:** Approved Architecture Standard
- **Target Specification:** WCAG 2.2 AAA / AA Compliance, Section 508, Universal Healthcare Ergonomics
- **Reference Application:** AI Person & Facial Expression Recognition System

---

## 1. Design System Philosophy & Principles

The **Nordic Clean Health-Tech** design system is engineered specifically for an assistive computer vision application serving individuals who are blind, visually impaired, or experiencing cognitive decline, as well as their caregivers, educators, and clinical assistants.

```
┌────────────────────────────────────────────────────────────────────────┐
│                   NORDIC HEALTH-TECH DESIGN PILLARS                    │
├───────────────────┬───────────────────┬────────────────────────────────┤
│ 1. Calm Clarity   │ 2. Dignified AI   │ 3. Universal Accessibility     │
│ High-contrast,    │ Cues described as │ WCAG 2.2 AAA compliance,       │
│ glare-free daylight│ probabilistic     │ 48px+ targets, non-visual      │
│ surfaces with zero│ observations, not │ spatial audio, zero audio      │
│ sensory clutter.  │ affective labels. │ collisions.                    │
└───────────────────┴───────────────────┴────────────────────────────────┘
```

### Core Design Tenets
1. **Calm Computing (Ambient Non-Intrusiveness):** The interface must never induce stress, sensory overload, or screen fatigue. Video frames, bounding boxes, and probability charts should feel like serene instruments rather than harsh surveillance feeds.
2. **Daylight-First Ergonomics:** In bright daylight, high-glare environments, or well-lit clinical rooms, pure dark interfaces can suffer from severe screen reflections. Nordic Clean uses soft off-white surfaces (`#f8fafc`, `#ffffff`) with deep slate typography (`#0f172a`) to achieve pristine contrast without ocular strain.
3. **Dual-Persona Harmony:**
   - *Primary Visually Impaired User:* Interacts primarily through non-visual channels (stereo-panned procedural chimes, spoken announcements, keyboard shortcuts, screen reader announcements, and large tactile click surfaces).
   - *Sighted Caregiver / Administrator:* Enjoys a clean, human-centered dossier view for enrolling relatives, managing photos, inspecting system health, and viewing audit logs.
4. **Probabilistic Humility in AI:** Visible facial expressions are communicative cues, not internal emotional certainties. The UI always uses calibrated phrases ("Appears smiling", "Visible expression: neutral") rather than definitive assertions ("Is happy").

---

## 2. Design Tokens & Color Architecture

All colors and spatial values are defined as CSS Custom Properties in `:root`. The palette uses warm Scandinavian slate, calm Nordic teal, and high-contrast semantic indicators.

### 2.1 Daylight Color Tokens (Default Theme)

```css
:root,
[data-theme="light"] {
  /* Surfaces & Canvas */
  --bg-canvas: #f8fafc;            /* Clean Scandinavian mist base */
  --bg-surface: #ffffff;           /* Elevated card surface */
  --bg-surface-raised: #f1f5f9;    /* Secondary card & well background */
  --bg-surface-glass: rgba(255, 255, 255, 0.92); /* Frosted header */
  --stage-bg: #0f172a;             /* Dark video viewport for camera feed */
  --stage-border: #e2e8f0;         /* Stage framing border */

  /* Structural Lines & Dividers */
  --border-subtle: #e2e8f0;        /* Subtle component borders */
  --border-strong: #cbd5e1;        /* Interactive component borders */
  --border-focus: #0d9488;         /* Accessible focus ring color (Teal 600) */

  /* Typography & Ink Hierarchy (WCAG AAA Contrast) */
  --text-primary: #0f172a;         /* Deep slate titles & primary labels (Contrast 15.8:1) */
  --text-secondary: #334155;       /* Charcoal body text (Contrast 9.6:1) */
  --text-muted: #64748b;           /* Metadata, timestamps, captions (Contrast 4.8:1) */
  --text-inverse: #ffffff;         /* Text on dark buttons and badges */

  /* Primary Accent: Nordic Teal */
  --teal-50: #f0fdfa;
  --teal-100: #ccfbf1;
  --teal-500: #14b8a6;
  --teal-600: #0d9488;             /* Primary action buttons */
  --teal-700: #0f766e;             /* Primary button hover state */
  --teal-glow: rgba(13, 148, 136, 0.20);

  /* Secondary Accent: Ocean Cobalt */
  --blue-50: #eff6ff;
  --blue-600: #2563eb;
  --blue-700: #1d4ed8;

  /* Semantic State Tokens */
  --state-success-bg: #ecfdf5;     /* Emerald 50 */
  --state-success-border: #a7f3d0; /* Emerald 200 */
  --state-success-ink: #047857;    /* Emerald 700 (Contrast 7.2:1) */

  --state-warning-bg: #fffbeb;     /* Amber 50 */
  --state-warning-border: #fde68a; /* Amber 200 */
  --state-warning-ink: #b45309;    /* Amber 700 (Contrast 5.4:1) */

  --state-error-bg: #fff1f2;       /* Rose 50 */
  --state-error-border: #fecdd3;   /* Rose 200 */
  --state-error-ink: #be123c;      /* Rose 700 (Contrast 7.1:1) */

  --state-neutral-bg: #f1f5f9;     /* Slate 100 */
  --state-neutral-border: #cbd5e1; /* Slate 300 */
  --state-neutral-ink: #475569;    /* Slate 600 (Contrast 5.2:1) */

  /* Elevation Shadows (Soft & Diffuse) */
  --shadow-sm: 0 1px 3px 0 rgba(15, 23, 42, 0.05);
  --shadow-card: 0 4px 20px -2px rgba(15, 23, 42, 0.06), 0 0 0 1px var(--border-subtle);
  --shadow-hover: 0 10px 25px -4px rgba(15, 23, 42, 0.10), 0 0 0 1px var(--border-strong);
  --shadow-modal: 0 20px 40px -8px rgba(15, 23, 42, 0.22);
}
```

### 2.2 OLED-Friendly Companion Dark Tokens

Users with photophobia or low-vision light sensitivity can toggle into the companion dark mode. The Nordic hierarchy remains identical, anchored by slate and teal:

```css
[data-theme="dark"] {
  --bg-canvas: #090e17;            /* Deep obsidian slate */
  --bg-surface: #0f172a;           /* Slate 900 */
  --bg-surface-raised: #1e293b;    /* Slate 800 */
  --bg-surface-glass: rgba(15, 23, 42, 0.92);
  --stage-bg: #050811;
  --stage-border: #1e293b;

  --border-subtle: #1e293b;
  --border-strong: #334155;
  --border-focus: #2dd4bf;         /* Teal 400 */

  --text-primary: #f8fafc;         /* Slate 50 */
  --text-secondary: #cbd5e1;       /* Slate 300 */
  --text-muted: #94a3b8;           /* Slate 400 */
  --text-inverse: #0f172a;

  --teal-600: #14b8a6;             /* Teal 500 for dark mode */
  --teal-700: #2dd4bf;             /* Teal 400 hover */

  --state-success-bg: rgba(16, 185, 129, 0.12);
  --state-success-border: rgba(52, 211, 153, 0.35);
  --state-success-ink: #34d399;

  --state-warning-bg: rgba(245, 158, 11, 0.12);
  --state-warning-border: rgba(251, 191, 36, 0.35);
  --state-warning-ink: #fbbf24;

  --state-error-bg: rgba(244, 63, 94, 0.12);
  --state-error-border: rgba(251, 113, 133, 0.35);
  --state-error-ink: #fda4af;

  --shadow-card: 0 8px 24px -4px rgba(0, 0, 0, 0.5), 0 0 0 1px var(--border-subtle);
  --shadow-hover: 0 12px 32px -4px rgba(0, 0, 0, 0.65), 0 0 0 1px var(--border-strong);
}
```

### 2.3 Windows High Contrast Mode (`forced-colors: active`)

To guarantee support for assistive technology users running native Windows Contrast themes:

```css
@media (forced-colors: active) {
  .card, .btn, .badge, .form-input, .stage {
    border: 2px solid ButtonText !important;
  }
  .btn--primary {
    background: Highlight !important;
    color: HighlightText !important;
  }
  :focus-visible {
    outline: 3px solid Highlight !important;
    outline-offset: 4px;
  }
}
```

---

## 3. Spatial System, Typography & Layout Grid

### 3.1 8-Point Spatial Hierarchy

Layout spacing follows an 8-point base unit grid:

| Token | Pixels | Rem | Usage |
| :--- | :--- | :--- | :--- |
| `--space-1` | 4 px | 0.25 rem | Micro padding, badge offsets, dot indicators |
| `--space-2` | 8 px | 0.50 rem | Icon/text gaps, tight component padding |
| `--space-3` | 12 px | 0.75 rem | Button vertical padding, alert padding |
| `--space-4` | 16 px | 1.00 rem | Standard card body padding, form row spacing |
| `--space-6` | 24 px | 1.50 rem | Large card padding, column gap |
| `--space-8` | 32 px | 2.00 rem | Section divider spacing, header margins |
| `--space-12` | 48 px | 3.00 rem | Major page section margins |

### 3.2 Typography Scale & Rules

```
Display:  32px / 2.0rem  (Bold 700, -0.02em letter-spacing)
H1:       24px / 1.5rem  (Bold 700, -0.015em letter-spacing)
H2:       20px / 1.25rem (Semi-bold 600)
H3:       16px / 1.0rem  (Semi-bold 600)
Body:     16px / 1.0rem  (Regular 400, line-height 1.6, max-width 68ch)
Small:    14px / 0.875rem(Regular 400 or Medium 500)
Meta:     13px / 0.8125rem(Medium 500) -> ABSOLUTE MINIMUM FLOOR
```

> [!CAUTION]
> **Typography Accessibility Rule:** Never render text below $12\text{ px}$. All font sizes must be declared in scalable `rem` units so user browser magnification ($100\%\dots400\%$) functions smoothly without overlapping containers.

### 3.3 Border Radii Tokens

- `--radius-sm`: $6\text{ px}$ (Input elements, sub-controls)
- `--radius-md`: $12\text{ px}$ (Standard buttons, dropdowns, tags)
- `--radius-lg`: $16\text{ px}$ (Card containers, video stage)
- `--radius-xl`: $24\text{ px}$ (Hero cards, onboarding dialogs)
- `--radius-pill`: $9999\text{ px}$ (Status pills, telemetry badges, avatar frames)

---

## 4. Component Design Standards

### 4.1 Interactive Target Sizes (WCAG 2.2 SC 2.5.8)
Every clickable or tap target must have a minimum bounding box of **$48 \times 48\text{ px}$**:
- Primary & Secondary Buttons: `min-height: 48px; min-width: 48px;`
- Toggle switches & checkboxes: Minimum interactive hit area padded to $48\text{ px}$.
- Form dropdowns & text fields: `height: 48px;`

```css
/* Accessible Touch Target Standard */
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 48px;
  padding: 0.75rem 1.25rem;
  font-size: 0.9375rem;
  font-weight: 600;
  border-radius: var(--radius-md);
  transition: all 0.15s cubic-bezier(0.16, 1, 0.3, 1);
}

.btn--primary {
  background: var(--teal-600);
  color: #ffffff;
  border: 1px solid transparent;
  box-shadow: 0 1px 2px rgba(13, 148, 136, 0.2);
}

.btn--primary:hover {
  background: var(--teal-700);
  box-shadow: 0 4px 12px var(--teal-glow);
}
```

### 4.2 Focus Indicator Standard (WCAG 2.2 SC 2.4.11 & 2.4.13)
All focusable controls display a crisp, dual-contour focus ring visible against both light and dark surfaces:
```css
:focus-visible {
  outline: 3px solid var(--border-focus);
  outline-offset: 3px;
  box-shadow: 0 0 0 5px rgba(13, 148, 136, 0.20);
  border-radius: var(--radius-sm);
}
```

### 4.3 Human-Centered Person Dossier Card
Instead of sterile data rows, registered identities are displayed as dignified biographical cards:

```
┌────────────────────────────────────────────────────────┐
│ [Avatar 64x64]  Alice Smith             [Known Acq.]   │
│                 Enrolled: Oct 12, 2026                 │
│                 Photos: 4 reference angles             │
│                                                        │
│ "Spoken name: Alice"                                   │
│ ┌──────────────────────┐  ┌──────────────────────────┐ │
│ │ 🔊 Test Audio        │  │ ✏️ Edit Profile          │ │
│ └──────────────────────┘  └──────────────────────────┘ │
└────────────────────────────────────────────────────────┘
```

- **Avatar:** $64 \times 64\text{ px}$ image with $16\text{ px}$ rounded corners and a $2\text{ px}$ border.
- **Pose Indicators:** Small pill badges showing which angles are recorded (`Frontal`, `Left`, `Right`, `Smile`).
- **Quick Action Bar:** Direct access to profile details, photo re-taking, and pronunciation check.

### 4.4 Calibrated Confidence Meter
Raw cosine similarity ranges from $0.00$ to $1.00$, with the recognition threshold set at $\ge 0.51$ (`RECOGNITION_COSINE_THRESHOLD`, calibrated in [testing-and-evaluation.md](testing-and-evaluation.md) §4). Showing "0.42" or "42%" causes confusion because users associate 42% with failure.

The Nordic Clean standard normalizes raw cosine similarity into human-calibrated **Certainty Tiers**, relative to the configured thresholds (defaults shown; `normalizeCertainty` in `recognition.js`):

| Raw SFace Cosine Score | Normalized Display % | Certainty Tier | Visual Badge |
| :--- | :--- | :--- | :--- |
| $< 0.40$ (uncertain lower bound) | $0\%\dots49\%$ | Unrecognized Visitor | Neutral Grey / Warning Amber |
| $0.40 \dots 0.51$ | $50\%\dots69\%$ | Borderline / Low Light | Warning Amber |
| $0.51 \dots 0.66$ (threshold + 0.15) | $70\%\dots89\%$ | Confident Match | Success Emerald |
| $> 0.66$ | $90\%\dots100\%$ | High-Certainty Match | Deep Teal |

---

## 5. Non-Visual & Audio Ergonomics Standards

In assistive vision software, the **auditory interface is the primary interface**. Visual cues are secondary.

```
┌─────────────────────────────────────────────────────────────────────────┐
│                      AUDITORY FEEDBACK PIPELINE                         │
│                                                                         │
│  [Face Detected] ──► [YuNet Center X] ──► [Stereo Panner Node]          │
│                                                │                        │
│                                                ▼                        │
│  [Known Match?] ──► Yes ──► [Dual Ascending Sine Chime (C5 -> G5)]      │
│                 └── No  ──► [Soft Low Single Chime (E3)]                │
│                                                │                        │
│                                                ▼                        │
│  [Speech Synthesis] ──► "Recognized Alice. Estimated expression: smiling"
└─────────────────────────────────────────────────────────────────────────┘
```

### 5.1 Spatial Audio Directionality (3D Sound Positioning)
Using the bounding box $X$-coordinate from YuNet ($x + w/2$ relative to frame width $W$), calculate the normalized stereo pan $P \in [-0.8, +0.8]$:

$$\text{pan} = \left(\frac{x + w/2}{W} - 0.5\right) \times 1.6$$

- **Person on Left:** Chime sounds predominantly in the left earbud.
- **Person Centered:** Chime is balanced across both ears.
- **Person on Right:** Chime sounds predominantly in the right earbud.

*Result:* The user immediately knows where to turn their head before speech even begins.

### 5.2 Screen Reader vs. Browser Voice Collision Standard
To eliminate voice collision when a screen-reader user operates NVDA, JAWS, or VoiceOver:
1. Provide a global setting: **Audio Mode**:
   - `Web Speech Voice (Default)`: Uses browser TTS engine. Sets visual announcement containers to `aria-live="off"`.
   - `Screen Reader Native (ARIA)`: Silences Web Speech API completely and routes text announcements through `aria-live="polite"` so the user's native screen reader reads it cleanly.
2. Global Keybind `M` toggles mute instantly; `R` repeats the last spoken announcement.

### 5.3 Ear Fatigue & Calmness Protocol
Continuous recognition runs every $1200\text{ ms}$. If the same person remains in view:
- **Zero Repeating Announcements:** Never announce the same name repeatedly while the person is continuously standing in the frame.
- **Cooldown Interval:** Configurable between $4\text{s}$, $6\text{s}$, and $10\text{s}$ (Default: $6\text{s}$).
- **Quiet Re-entry:** When a person steps away and returns, play only the soft spatial chime first; follow with spoken voice only if they remain in view for $\ge 1.2\text{s}$.

---

## 6. Page-by-Page Architectural Blueprint

```mermaid
flowchart TD
    Dashboard["/ (AARVI Dashboard)"]
    Register["/register (Guided 3-Step Enrollment Studio)"]
    Manage["/manage (Identity Library & Directory)"]
    Person["/person/:id (Biographical Identity Dossier)"]
    History["/history (Biometric Activity & Audit Trail)"]
    Diagnostics["/diagnostics (Hardware & ONNX Health Hub)"]

    Dashboard <--> Manage
    Manage <--> Register
    Manage <--> Person
    Dashboard <--> History
    Dashboard <--> Diagnostics
```

### 6.1 Dashboard (`/`) – Vision Companion & Command Center
- **Dominant Hero Area:** Clean $640\times480$ live camera viewport with soft $16\text{ px}$ rounded corners and a gentle slate border.
- **Active Observation Dossier Card:** Directly beside or below the camera:
  - Big bold name header ($24\text{ px}$).
  - Expression tag with daylight-calibrated colors (e.g. emerald for smiling, warm amber for surprised).
  - Spatial audio direction pill (e.g., `📍 Center View`).
- **Telemetry HUD:** Clean 3-column pill cluster:
  - `Total in View: 1`
  - `Known: 1`
  - `Unknown: 0`
- **Voice Control Deck:** Large tactile buttons for Start/Stop Camera, Repeat Last Announcement, Mute Voice, and Audio Chimes toggle.

### 6.2 Register Person (`/register`) – 3-Step Guided Enrollment Studio
Refactored from a crowded single-page form into an intuitive guided flow:
- **Step 1: Identity & Legal Consent:** Name input with autocomplete disabled, plus explicit, accessible biometric consent confirmation checkbox.
- **Step 2: Guided Camera Framing Studio:**
  - Live webcam feed with audio/visual framing guidance:
    - *"Center face in frame"*
    - *"Look straight ahead (Frontal)"*
    - *"Turn head slightly left (~15°)"*
    - *"Turn head slightly right (~15°)"*
    - *"Smile naturally"*
  - Snapshot counter badge: `Progress: 3 of 4 poses captured`.
- **Step 3: Review & Finalize:** Displays thumbnail preview grid with single-click remove/retake options before saving to the local database.

### 6.3 Manage People (`/manage`) – Identity Library
- **Top Command Bar:** Search field with instant keyboard shortcut (`/`), Export Backup (.zip), Restore Backup, and Batch Register (ZIP).
- **Directory Grid:** Responsive grid (`repeat(auto-fill, minmax(300px, 1fr))`) of human-centered dossier cards.
- **Zero-State Experience:** Friendly illustration, clear explanation of how enrolled photos train the local SFace model, and an oversized "Register First Person" button.

### 6.4 History & Audit Log (`/history`)
- **Privacy Notice:** Clear indication that logs are stored strictly on local disk and never synchronized to any cloud server.
- **Summary Metrics:** 4 clean stat cards with soft backgrounds (`Total Events`, `Known Matches`, `Unknown Visitors`, `Unique Individuals Seen`).
- **Audit Table:** High-contrast table with face thumbnail crops, timestamp, recognized identity link, visible expression, and normalized certainty percentage.
- **Actions:** Export CSV button and Clear Logs modal with double-confirmation dialog.

### 6.5 System Diagnostics (`/diagnostics`)
- **Model Readiness Cards:** Clean status cards for YuNet (Face Detection), SFace (Feature Extraction), and MobileFaceNet (FER) with runtime latency metrics.
- **Maintenance Actions:** "Recompute Facial Embeddings" utility with a real-time progress bar and success feedback banner.

---

## 7. Implementation Roadmap & Migration Plan

This design standard will be rolled out across the application in **four structured phases**:

### Phase 1: Core Design Tokens & Theme Foundation
- [ ] Implement `:root` and `[data-theme="light"]` Nordic Clean token variables in `app/static/css/styles.css`.
- [ ] Update `app/static/js/theme.js` to ensure default theme loads as `light` (Nordic Clean) with clean switching to `dark`.
- [ ] Add `@media (forced-colors: active)` support for native high-contrast modes.

### Phase 2: Component Refinement & Touch Target Sizing
- [ ] Audit and adjust all buttons, inputs, and controls to guarantee minimum $48 \times 48\text{ px}$ target boundaries.
- [ ] Upgrade focus rings to 3px teal with dual-contour contrast.
- [ ] Style all status pills and badges with soft pastel backgrounds and high-contrast text.

### Phase 3: Spatial Audio & Voice Collision Harmonization
- [ ] Integrate `StereoPannerNode` in `app/static/js/audio_feedback.js` to enable horizontal spatial audio directionality.
- [ ] Implement the screen reader vs. Web Speech API arbitration toggle in `app/static/js/recognition.js`.
- [ ] Normalize raw SFace cosine similarity to the $0\%\dots100\%$ Certainty Tier scale on the dashboard.

### Phase 4: Guided Enrollment & Dossier Upgrades
- [ ] Enhance `/register` with progressive multi-pose audio cues.
- [ ] Update `/manage` and `/person/<id>` templates with the human-centered dossier card design.
- [ ] Verify complete automated test suite (`pytest`) against all refreshed templates.

---

*This document serves as the permanent UX/UI specification for the AI Person and Facial Expression Recognition project.*

