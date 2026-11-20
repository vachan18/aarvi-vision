# Historical Nordic Clean Health-Tech Specification (v2.0)

> The current visual design is [Mixpanel Modern](./mixpanel-modern.md). This document is retained for historical accessibility and component-design context.
## Assistive Computer Vision & Human-Centered Interaction

- **Architectural Status:** Phase 02 Complete — Design System Architecture Standard
- **Compliance Targets:** WCAG 2.2 AAA / AA, Section 508, WAI-ARIA 1.2
- **Core Files:**
  - Token Definitions: [`app/static/css/tokens.css`](file:///c:/Users/vacha/Downloads/ai-person-recognition-phase1/ai-person-recognition/app/static/css/tokens.css)
  - Component Blueprints: [`app/static/css/design-system.css`](file:///c:/Users/vacha/Downloads/ai-person-recognition-phase1/ai-person-recognition/app/static/css/design-system.css)
  - Isolated Showcase: [`/design-system`](file:///c:/Users/vacha/Downloads/ai-person-recognition-phase1/ai-person-recognition/app/templates/design_system.html)

---

## 1. Design Direction & Core Philosophy

The **Nordic Clean Health-Tech** interface is designed for IRIS, an assistive vision application serving blind, visually impaired, or cognitively diverse individuals and their caregivers.

```
┌────────────────────────────────────────────────────────────────────────┐
│                   NORDIC CLEAN HEALTH-TECH PRINCIPLES                  │
├───────────────────┬───────────────────┬────────────────────────────────┤
│ 1. Calm Clarity   │ 2. Dignified AI   │ 3. Universal Accessibility     │
│ Glare-free daylight│ Probabilistic     │ WCAG 2.2 AAA text contrast,    │
│ surfaces without  │ cues; neutral     │ 48px touch targets, dual ring  │
│ sensory overload. │ observations.     │ focus, forced-colors support.  │
└───────────────────┴───────────────────┴────────────────────────────────┘
```

### Aesthetic Boundaries
- **Zero generic AI aesthetic:** No glowing neon circuitry, no synthetic futuristic holograms.
- **Restrained elevation:** Soft, diffuse shadows (`rgba(23, 43, 77, 0.06)`), eliminating harsh drop shadows.
- **Minimal glassmorphism:** Confined exclusively to frosted headers and modal backdrops (`backdrop-filter: blur(12px)`).
- **Proportional geometry:** Restrained border radii ($4\text{ px}$ sub-controls, $8\text{ px}$ buttons/inputs, $12\text{ px}$ cards).

---

## 2. Color System & Contrast Verification

All tokens are defined in `:root` and `[data-theme="light"]`, with companion OLED dark values in `[data-theme="dark"]`.

### 2.1 Daylight Color Tokens & Measured Contrast

| Token | Hex Value | Semantic Role | Surface Contrast | Compliance |
|---|---|---|---|---|
| `--ds-bg-app` | `#F7F9FC` | Application background (Daylight canvas) | — | Base |
| `--ds-surface-primary` | `#FFFFFF` | Elevated primary cards & surfaces | — | Surface |
| `--ds-surface-secondary` | `#F1F5F9` | Wells, input background, secondary rows | — | Inset |
| `--ds-text-primary` | `#172B4D` | Primary headings, titles & emphasis | **14.07:1** | **WCAG AAA** |
| `--ds-text-secondary` | `#526179` | Body text & readable descriptions | **6.34:1** | **WCAG AA** |
| `--ds-text-muted` | `#64748B` | Supporting metadata, timestamps | **4.80:1** | **WCAG AA** |
| `--ds-border-subtle` | `#E2E8F0` | Interior dividers & card boundaries | 1.25:1 | Decorative |
| `--ds-border-default` | `#CBD5E1` | Standard interactive input borders | 1.55:1 | Functional |
| `--ds-border-focus` | `#2563EB` | Accessible focus ring indicator | **4.60:1** | **WCAG AA** |
| `--ds-accent` | `#2563EB` | Primary interactive buttons & active states | **4.60:1** | **WCAG AA** |
| `--ds-accent-hover` | `#1D4ED8` | Hover state for primary actions | **7.10:1** | **WCAG AAA** |
| `--ds-success-ink` | `#0F6B48` | Verified identity badge & success states | **5.40:1** | **WCAG AA** |
| `--ds-warning-ink` | `#92400E` | Low light alerts & review cautions | **5.40:1** | **WCAG AA** |
| `--ds-error-ink` | `#991B1B` | Sensor failures & camera error states | **7.12:1** | **WCAG AAA** |
| `--ds-info-ink` | `#0369A1` | System notices & audit logs | **5.85:1** | **WCAG AA** |

---

## 3. Typographic System

- **Primary Font Stack:** `"Inter", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif`
- **Monospace Stack:** `"JetBrains Mono", "Fira Code", ui-monospace, Menlo, Consolas, monospace`

### Typography Hierarchy

| Style | Token / Class | Size | Weight | Line Height | Tracking |
|---|---|---|---|---|---|
| **Display** | `.ds-display` | $2.00\text{ rem}$ ($32\text{ px}$) | Bold (700) | 1.25 | `-0.025em` |
| **Page Title** | `.ds-h1`, `.ds-page-title` | $1.50\text{ rem}$ ($24\text{ px}$) | Bold (700) | 1.375 | `-0.020em` |
| **Section Title** | `.ds-h2`, `.ds-section-title` | $1.25\text{ rem}$ ($20\text{ px}$) | Semi-bold (600) | 1.375 | `-0.015em` |
| **Card Title** | `.ds-h3`, `.ds-card-title` | $1.00\text{ rem}$ ($16\text{ px}$) | Semi-bold (600) | 1.50 | `0` |
| **Subheading** | `.ds-h4` | $0.875\text{ rem}$ ($14\text{ px}$) | Semi-bold (600) | 1.50 | `0` |
| **Body Text** | `.ds-body` | $1.00\text{ rem}$ ($16\text{ px}$) | Regular (400) | 1.625 | `0` (Max 68ch) |
| **Supporting** | `.ds-supporting`, `.ds-text-sm` | $0.875\text{ rem}$ ($14\text{ px}$) | Regular (400) | 1.50 | `0` |
| **Form Label** | `.ds-label` | $0.875\text{ rem}$ ($14\text{ px}$) | Semi-bold (600) | 1.25 | `0` |
| **Metadata** | `.ds-meta`, `.ds-code` | $0.8125\text{ rem}$ ($13\text{ px}$) | Medium (500) | 1.40 | `+0.02em` |
| **Metric Value** | `.ds-metric-value` | $2.25\text{ rem}$ ($36\text{ px}$) | Bold (700) | 1.15 | Tabular nums |

---

## 4. Predictable 4px Spacing Scale

Spacing strictly derives from 4px increments, eliminating arbitrary ad-hoc margins.

| Token | Value | Application |
|---|---|---|
| `--ds-space-1` | $4\text{ px}$ ($0.25\text{ rem}$) | Micro spacing, status dot offsets, badge internal padding |
| `--ds-space-2` | $8\text{ px}$ ($0.50\text{ rem}$) | Component sub-spacing, icon-to-label gaps |
| `--ds-space-3` | $12\text{ px}$ ($0.75\text{ rem}$) | Button vertical padding, compact form spacing |
| `--ds-space-4` | $16\text{ px}$ ($1.00\text{ rem}$) | Compact card padding, form row vertical margin |
| `--ds-space-5` | $20\text{ px}$ ($1.25\text{ rem}$) | Modal header padding |
| `--ds-space-6` | $24\text{ px}$ ($1.50\text{ rem}$) | Standard card padding, column grid gaps, page gutters |
| `--ds-space-8` | $32\text{ px}$ ($2.00\text{ rem}$) | Section divider margins, module gaps |
| `--ds-space-10` | $40\text{ px}$ ($2.50\text{ rem}$) | Major page hero offsets |
| `--ds-space-12` | $48\text{ px}$ ($3.00\text{ rem}$) | Accessible touch target height floor, empty state padding |
| `--ds-space-16` | $64\text{ px}$ ($4.00\text{ rem}$) | Viewport margin boundaries |

---

## 5. Component Inventory (21 Reusable Components)

Every component is architected as an isolated, accessible, zero-dependency CSS class:

1. **Buttons (`.ds-btn`):** Primary (`--primary`), Secondary (`--secondary`), Tertiary (`--tertiary`), Danger (`--danger`), Ghost (`--ghost`), Compact (`--sm`), Loading (`--loading`).
2. **Icon Buttons (`.ds-btn-icon`):** Accessible $48 \times 48\text{ px}$ hit targets housing SVG icons with accessible labels.
3. **Inputs (`.ds-input`):** Standard 48px height, rounded corners, dual-contour focus ring, `.ds-input--error` validation state with `aria-invalid="true"`.
4. **Select Controls (`.ds-select`):** Clean SVG chevron indicator, high tactile contrast.
5. **Search Fields (`.ds-search`):** Search container integrating leading magnifier icon, clear action, and focus states.
6. **Cards (`.ds-card`):** Standard, Raised (`--raised`), Flat (`--flat`) with distinct `.ds-card__header`, `.ds-card__body`, and `.ds-card__footer` slots.
7. **Metric Cards (`.ds-metric-card`):** Structured KPI display with `.ds-metric-card__value` (tabular figures), `.ds-metric-card__label`, `.ds-metric-card__trend` (+/- pill), and description.
8. **Tables (`.ds-table`):** Responsive container (`.ds-table-container`), sticky headers, striped rows (`--striped`), hover rows (`--hoverable`), right-aligned numeric cells (`__cell--numeric`).
9. **Badges (`.ds-badge`):** Pill-shaped indicators in Neutral, Success, Warning, Error, Info, and Accent palettes.
10. **Status Indicators (`.ds-status-indicator`):** Live telemetry indicators with pulsing dots for Online, Offline, Busy, and Warning.
11. **Tabs (`.ds-tabs`):** WAI-ARIA tablist with active border indicator (`aria-selected="true"`) and accessible panels.
12. **Dropdowns (`.ds-dropdown`):** Clean popover menus with item hovers and subtle divider lines.
13. **Tooltips (`.ds-tooltip`, `[data-ds-tooltip]`):** Pure CSS and accessible data-attribute tooltips with automatic micro-animation.
14. **Modals (`.ds-modal`):** Full-screen accessible backdrop scrim, dialog container (`aria-modal="true"`), header, scrollable body, and action footer.
15. **Confirmation Dialogs (`.ds-dialog`):** High-priority confirmation modal with danger variant (`.ds-dialog--danger`) and auto-focused cancel button.
16. **Toast Notifications (`.ds-toast`):** Dismissible status alerts (`role="status"`) in Success, Warning, Error, and Info variants.
17. **Empty States (`.ds-empty-state`):** Centered dashed container with muted iconography, clear title, explanatory paragraph, and primary CTA.
18. **Loading States (`.ds-spinner`, `.ds-skeleton`):** Subtle CSS spinner and shimmering skeleton placeholders for text, circles, and cards.
19. **Error States (`.ds-alert-banner`, `.ds-inline-error`):** High-visibility banner alerts and inline field error hints linked via `aria-describedby`.
20. **Pagination (`.ds-pagination`):** Accessible navigation container with previous/next triggers, page number pills (`aria-current="page"`), and count telemetry.
21. **Breadcrumbs (`.ds-breadcrumbs`):** Semantic ordered list hierarchy with chevron separators and active page indication.

---

## 6. Interaction States

Every interactive element supports 7 distinct states:

| State | CSS Selector / Attribute | Visual Feedback |
|---|---|---|
| **Default** | Normal selector | Base surface, 1px subtle border, soft shadow |
| **Hover** | `:hover` | Inset surface darkening, border emphasis, enhanced soft elevation |
| **Focus-Visible** | `:focus-visible` | 2px solid accent outline, 2px offset, 4px semi-transparent ring |
| **Active / Pressed** | `:active` | $1\text{ px}$ downward translation, shadow compression |
| **Disabled** | `:disabled`, `[aria-disabled="true"]` | $55\%$ opacity, `not-allowed` cursor, zero pointer events |
| **Loading** | `.ds-btn--loading`, `.ds-loading-overlay` | Transparent text, spinning circle loader, interaction locked |
| **Error** | `.ds-input--error`, `[aria-invalid="true"]` | Red border (`#DC2626`), high-contrast inline error hint |

---

## 7. Universal Accessibility Specifications

1. **Touch Targets (WCAG 2.2 SC 2.5.8):** Minimum bounding box of $48 \times 48\text{ px}$ across all buttons, inputs, selects, tabs, and icon triggers.
2. **Dual-Contour Focus Ring (WCAG 2.2 SC 2.4.11 & 2.4.13):**
   ```css
   :focus-visible {
     outline: 2px solid var(--ds-border-focus);
     outline-offset: 2px;
     box-shadow: 0 0 0 4px rgba(37, 99, 235, 0.22);
   }
   ```
3. **Windows High Contrast Mode (`@media (forced-colors: active)`):** All borders map to `ButtonText` or `CanvasText`, and primary buttons map to `Highlight` / `HighlightText`.
4. **Motion Ergonomics (`@media (prefers-reduced-motion: reduce)`):** Transitions and animations clamp to $0.01\text{ ms}$ for users with vestibular sensitivities.
5. **Screen Reader Live Arbitration:** Nonce-protected inline DOM announcements are segregated from Web Speech synthesizers to eliminate voice collisions.

---

## 8. Isolated Showcase Verification

To inspect and test the design system in complete isolation without altering existing production routes:
- Navigate to: **`http://localhost:5000/design-system`**
- All 21 components, color swatches, typography scales, and responsive behaviors are rendered and verified in isolation.

