# Mixpanel Modern

The current IRIS visual system uses a light, airy SaaS interface with dark ink, violet accents, restrained mint highlights, and compact utility controls. This design system governs application colors, typography, spacing, surfaces, and shared components.

## Color tokens

| Token | Value | Use |
| --- | --- | --- |
| Primary | `#1F2023` | Primary actions and strong text |
| Secondary | `#6E6A7A` | Supporting copy and subdued navigation |
| Tertiary | `#A78BFA` | Violet accents and selected states |
| Accent | `#C4F1ED` | Subtle mint highlights |
| Canvas | `#FAFAFA` | Main application background |
| Surface | `#FFFFFF` | Cards, panels, and inputs |
| Border | `#E7E5EE` | Quiet component separation |
| Primary soft | `#F2F0FF` | Lavender-tinted surfaces |
| Primary tint | `#C956FF` | Small decorative glow accents |
| Error | `#FF5A5F` | Error and validation emphasis |

Use the bright accent colors as decoration or soft fills, not as small text on white. Semantic text colors in the CSS tokens provide readable foregrounds for success, warning, and error states.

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

The radius scale is 4px, 10px, 16px, and 24px, with pill shapes for primary interactive controls. Prefer faint borders, white surfaces, and restrained inset or ambient violet treatment over heavy shadows.

## Components

- **Primary button:** dark ink with white text, pill-shaped, 40px high, and 4px by 14px padding.
- **Secondary button:** neutral surface with dark text, pill-shaped, and the same compact dimensions.
- **Tertiary button:** transparent, text-only, and 24px high.
- **Card:** white surface, 10px radius, 11px by 12px padding, and a subtle border.
- **Input:** white surface, dark text, 14px body type, 10px radius, 12px by 14px padding, and 40px desktop height.
- **Navigation, tabs, and chips:** compact, lightly separated, and minimally ornamented.

Touch layouts preserve larger targets for accessible interaction while retaining the compact desktop appearance. The application keeps its light/dark theme switch; light is the default when no stored or operating-system preference is available.
