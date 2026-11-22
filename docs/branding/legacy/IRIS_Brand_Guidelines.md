# IRIS — Intelligent Vision Brand Guidelines

> **Product Name**: IRIS  
> **Brand Descriptor**: INTELLIGENT VISION  
> **Tagline**: AI-Powered Assistive Recognition  
> **Brand Idea**: Intelligent vision. Human-centered assistance.

---

## 1. Product Overview & Positioning

**IRIS** is an AI-powered assistive vision and person-recognition platform designed to help users (particularly visually impaired and low-vision individuals) understand who is nearby through real-time on-device facial recognition and spoken audio feedback.

### Key Tenets
1. **Human-Centered Assistance**: Communication must be calm, clear, and reassuring.
2. **Operational Honesty**: Clearly communicate detection confidence, classification uncertainty, and system status without anthropomorphizing or overclaiming.
3. **100% On-Device Privacy**: Biometric embeddings and face crops remain strictly local. Zero cloud transmission.

---

## 2. Logo Concept: The Neural Eye

The IRIS Neural Eye logo symbol synthesizes three core concepts:
- **Perception (The Eye)**: Represents vision, focus, and human assistance.
- **Intelligence (The Iris Network)**: Connected nodes and intersecting lines symbolize edge deep learning and neural network feature extraction.
- **Precision (The Framing Brackets)**: The four bounding corners symbolize real-time face detection, spatial location, and identity recognition.

---

## 3. Official Brand Color Palette

| Color Name | Hex Code | Semantic Token | Role & Usage | WCAG Contrast on White |
| :--- | :--- | :--- | :--- | :--- |
| **Deep Navy** | `#172B4D` | `--ds-text-primary` | Primary brand ink, dark headers, active icons | 14.07:1 (AAA) |
| **Electric Blue**| `#2563EB` | `--ds-accent`, `--ds-border-focus` | Interactive focus, primary buttons, status badges | 4.60:1 (AA) |
| **White** | `#FFFFFF` | `--ds-surface-primary` | Card surfaces, modals, canvas contrast | - |
| **Slate Blue-Gray** | `#526179` | `--ds-text-secondary` | Secondary ink, metadata labels, subtle icons | 6.34:1 (AA) |

---

## 4. Logo Usage Guidelines

### Available Assets
- `app/static/img/iris-logo.png`: Cropped transparent full logo (Symbol + Wordmark).
- `app/static/img/iris-logo-white.png`: Full logo on solid white background.
- `app/static/img/iris-mark.png`: Neural Eye symbol mark alone (Icon version).
- `app/static/img/iris-animated-mark.svg`: Standalone animated SVG mark (Neural Eye with natural blinking & neural pulse).
- `app/static/img/iris-animated-logo.svg`: Standalone animated SVG full logo (Mark + Wordmark).
- `app/static/img/iris-static-mark.svg`: Crisp static SVG mark for small placements or reduced-motion.
- `app/templates/components/iris_logo.html`: Reusable Jinja template component for responsive embedding.
- `app/static/icons/icon-512.png`: 512×512 PWA app icon.
- `app/static/icons/icon-192.png`: 192×192 PWA app icon.
- `app/static/icons/favicon.svg`: Neural Eye vector favicon.

### Recommendations
1. **Full Logo**: Use for marketing pages, login screens, documentation, and formal presentations.
2. **Mark Only**: Use for application headers, mobile drawers, favicons, and compact touch targets.
3. **Backgrounds**: Always prefer clean white (`#FFFFFF`) or Nordic daylight mist (`#F7F9FC`).
4. **Clear Space**: Maintain generous breathing room around the mark (minimum 1/4 the mark's height).
5. **Prohibitions**: Do not stretch, skew, recolor arbitrarily, apply drop shadows, or place over busy imagery.

---

## 5. Animated Brand Logo Specification (Motion Engineering)

### Motion Principles
1. **Anatomical Eyelid Blinking**:
   - The eye does not vertically squash or stretch. Eyelid movement is achieved using SVG `<mask maskUnits="userSpaceOnUse">` with curved upper and lower occluding curtains that meet naturally along a downward arc.
   - **Blink Duration**: ~180ms total event (closure in ~95ms, closed seam for ~30ms, reopening in ~90ms).
   - **Idle Interval**: ~6.5 seconds of serene, open gaze.
   - **Eyelid Crease**: A subtle eyelid seam line (`.iris-eyelid-crease`) fades in only during peak closure.
2. **Neural Luminescence**:
   - The neural-network nodes and synaptic lines gently breathe in opacity (`0.82` to `1.0` with subtle blue drop-shadow over a 4-second sinusoidal cycle).
3. **Rock-Solid Stability**:
   - The four scanning recognition brackets and the IRIS wordmark remain **100% static, stable, and anchored**.
4. **Interactive Hover Response**:
   - Hovering over the mark illuminates the iris core with an Electric Blue glow (`filter: drop-shadow(0 0 8px rgba(37, 99, 235, 0.55))`). It intentionally **does not** trigger continuous or rapid blinking.
5. **Accessibility & Ergonomics**:
   - Fully honors `@media (prefers-reduced-motion: reduce)` by freezing eyelids in the open state and turning off all keyframes.
   - Zero layout shifts across screen sizes (`viewBox` preservation).

---

## 6. Naming Note

*IRIS* is the selected working product name. Check relevant trademark, company-name, and domain availability in target operating markets prior to general commercial availability.

