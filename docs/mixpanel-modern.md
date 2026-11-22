# AARVI Visual System (Mixpanel Modern layout)

AARVI uses the Mixpanel Modern layout system (compact controls, generous whitespace) with the AARVI navy and teal palette: soft neutral surfaces, deep navy text, a teal accent and light-teal highlights. Brand rules are in [branding/AARVI_Brand_Guidelines.md](branding/AARVI_Brand_Guidelines.md). This design system governs application colors, typography, spacing, surfaces, and shared components.

## Color tokens

| Token | Value | Use |
| --- | --- | --- |
| Primary | `#0B1F33` | Deep navy: primary text and strong actions (16:1 on white) |
| Secondary | `#4A5868` | Slate: supporting copy and subdued navigation (7.3:1 on white) |
| Accent | `#0F766E` | Teal: links, selected states, primary buttons, focus ring (5.5:1 on white) |
| Accent hover / active | `#0D6660` / `#0A524D` | Teal button states |
| Light teal | `#5FD4C7` | Logo eye; accent in the dark theme |
| Mint | `#C4F1ED` | Subtle highlights |
| Canvas | `#F6F8FA` | Main application background |
| Surface | `#FFFFFF` | Cards, panels, and inputs |
| Border | `#DDE3EA` | Quiet component separation |
| Accent soft | `#E6F4F3` | Teal-tinted surfaces |
| Error | `#FF5A5F` | Error and validation emphasis |

The dark theme uses a navy canvas (`#0B1622`), navy surfaces (`#12202E`), near-white text (`#F3F6F9`) and light teal (`#5FD4C7`) as the accent, with navy text on teal buttons. Every text and button pair meets WCAG 2.2 AA; `tests/test_aarvi_brand_identity.py` enforces it.

Use light teal and mint as decoration or soft fills, not as small text on white. Semantic text colors in the CSS tokens provide readable foregrounds for success, warning, and error states.

## Typography

Garnett Medium is the display face; Garnett Regular is used for body copy. UI labels, navigation, and buttons use a neutral sans-serif. Garnett is not bundled with the project, so the stylesheet falls back to the available Plus Jakarta Sans and system sans-serif fonts.

| Role | Size | Weight | Line height |
| --- | ---: | ---: | ---: |
| Display headline | 48px | 400 | 57.6px |
| Large headline | 36px | 400 | 57.6px |
| Medium headline | 28px | 400 | 34px |
| Small headline | 21px | 400 | 25px |
| Large body | 18px | 400 | 28px |
| Body | 16px | 400 | 25.6px |
| Small body | 14px | 400 | 22px |
| Navigation | 14px | 400 | 20px |
| Button text | 12px | 400 | 16px |

Avoid heavy uppercase treatments and excessive letter spacing. Keep large editorial type for page introductions and use compact labels for application controls.

## Layout, shape, and elevation

Use a wide, centered content area with generous whitespace and a clear text column above product content. The spacing rhythm is 6px, 14px, 24px, 48px, and 160px; reserve the largest interval for hero or landing-page composition rather than dense application screens.

The radius scale is 4px, 10px, 16px, and 24px, with pill shapes for primary interactive controls. Prefer faint borders, white surfaces, and restrained ambient shadows over heavy ones.

## Components

- **Primary button:** dark ink with white text, pill-shaped, 40px high, and 4px by 14px padding.
- **Secondary button:** neutral surface with dark text, pill-shaped, and the same compact dimensions.
- **Tertiary button:** transparent, text-only, and 24px high.
- **Card:** white surface, 10px radius, 11px by 12px padding, and a subtle border.
- **Input:** white surface, dark text, 14px body type, 10px radius, 12px by 14px padding, and 40px desktop height.
- **Navigation, tabs, and chips:** compact, lightly separated, and minimally ornamented.

Touch layouts preserve larger targets for accessible interaction while retaining the compact desktop appearance. The application keeps its light/dark theme switch; light is the default when no stored or operating-system preference is available.
