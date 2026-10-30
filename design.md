# Nordic Clean Health-Tech: UI & UX Design Standards
## Human-Centered Daylight Design System for Assistive AI Person & Expression Recognition

- **Document Version:** 1.0.0 (Phase 7 Standard)
- **Status:** Approved Architecture Standard
- **Target Specification:** WCAG 2.2 AAA / AA Compliance, Section 508, Universal Healthcare Ergonomics
- **Full Specification Location:** [`docs/design.md`](docs/design.md)

---

> [!NOTE]
> The full comprehensive design specification, design tokens, spatial scale, component blueprints, spatial audio architecture, and phased implementation roadmap are located at **[`docs/design.md`](docs/design.md)**.
>
> For the system architectural breakdown, see **[`docs/architecture.md`](docs/architecture.md)**.
> For testing and evaluation metrics, see **[`docs/testing-and-evaluation.md`](docs/testing-and-evaluation.md)**.

---

### Core Pillars of Nordic Clean Health-Tech

1. **Calm Computing & Glare-Free Daylight Surfaces:** Soft off-white canvas (`#f8fafc`, `#ffffff`) with deep slate typography (`#0f172a`), Scandinavian teal accents (`#0d9488`), and non-intrusive soft elevation shadows.
2. **Accessible by Design (WCAG 2.2 AAA):** Minimum $48 \times 48\text{ px}$ interactive touch targets, 3px high-visibility dual-contour focus rings, and full `@media (forced-colors: active)` support.
3. **Spatial Directional Audio (3D Hearing):** Horizontal stereo panning (`StereoPannerNode`) that guides the user toward where a person is standing in the room before speech starts.
4. **Probabilistic Humility:** Calibrated visual badges and speech phrasing ("Warm smile observed", "Confident match: 88%") to respect the nuance of human emotion.
5. **Screen Reader Harmonization:** Strict separation between browser Web Speech API announcements and native screen reader (`aria-live`) reading to prevent voice collision.

*(Refer to [`docs/design.md`](docs/design.md) for full details, color variables, and implementation schedules).*

