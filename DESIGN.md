---
version: 1.0
name: Minimal-Light-Widget-Design-System
description: "Minimal light design system for the GCP Credit Monitor Windows desktop widget (Edge WebView2, 96 DPI)."
source_of_truth: ui/tokens.css
---

# DESIGN.md — Minimal Light Design System (GCP Credit Monitor)

## 1. Visual Theme & Atmosphere

- **Craft-first, dense, calm utility UI.** Built like a clean native desktop surface at **96 DPI** on Windows Edge WebView2 (`384px` main card, `468px` settings panel).
- **Light surface ladder, never dark-mode marketing copy.** Surfaces step cleanly between `#F9F9FA` (chrome) and `#FFFFFF` (body), separated by single `1px` hairlines (`#EAEAEB`) rather than heavy borders or gradients.
- **Single chromatic accent (`#5E6AD2`).** Indigo accent appears strictly on primary CTAs, focus rings, active tab/pin indicators, and link emphasis. Semantic status colors (`green`, `orange`, `red`) communicate health/budget thresholds only — never decoration.
- **Exception-only chrome.** Healthy/normal states stay quiet (e.g. no `LIVE` pill in the toolbar); badges appear only for `DEMO`, `오류`, `OFF`, or `ERR`.

---

## 2. Color Tokens (Canonical: `ui/tokens.css`)

### Surface Ladder (4-Step Light Hierarchy)
| Token | Hex | Role |
|---|---|---|
| `--bg-surface` | `#FFFFFF` | Primary card body, active segmented pill, inputs on focus |
| `--bg-base` | `#F9F9FA` | Toolbar/footer chrome, hairline setting group cards, chips |
| `--bg-sub` | `#EFEFF0` | Hover wash, segmented tab track, progress bar track |
| `--bg-shade` | `#E9E9EA` | Pressed/active control state |

### Borders & Hairlines
| Token | Hex | Role |
|---|---|---|
| `--divider` | `#EAEAEB` | Internal section & setting-row rules |
| `--border-soft` | `#E6E6E8` | Group card & pill borders |
| `--border` | `#DEDEDE` | Default button & input borders |
| `--border-hover` | `#C6C6CA` | Interactive hover border |
| `--border-outer` | `#D3D3D3` | Window outer hairline (paired with DWM) |

### Ink Hierarchy (96-DPI High Contrast)
| Token | Hex | Role |
|---|---|---|
| `--text-title` | `#111113` | Hero values, headers, active labels |
| `--text-body` | `#1F2024` | Primary UI text, buttons, inputs |
| `--text-muted` | `#3F4046` | Secondary labels, inactive tabs, row descriptions |
| `--text-faint` | `#57585F` | Helper text, timestamps, metadata |

### Accent & Semantic Status
| Token | Base | Text | Bg | Border | Usage |
|---|---|---|---|---|---|
| `--accent` | `#5E6AD2` | `#424DAE` (`--accent-dark`) | `rgba(94,106,210,0.10)` | `#5E6AD2` | Primary CTA, focus ring, pin active, links |
| `--green` | `#4CB782` | `#1E7A4B` | `#EAF7F0` | `#CBEAD9` | Healthy balance (`>= 40%`), OK test state |
| `--orange` | `#F2994A` | `#B45309` | `#FFF4E8` | `#F6DFC2` | Warning (`15%–40%`, expiring `<= 14d`) |
| `--red` | `#EB5757` | `#C53030` | `#FEF2F2` | `#FECACA` | Error, critical (`< 15%`), expired, destructive hover |

---

## 3. Typography

- **Primary UI (`--font-sans`)**: `"Inter Variable", "Noto Sans KR", "Segoe UI", system-ui, sans-serif`
  - Optical sizing: `font-optical-sizing: auto`
  - OpenType features: `"cv01" 1, "ss03" 1, "cv05" 1, "calt" 1`
  - **Korean rule**: Never render Korean labels (`월간 프로 혜택`, `사용 가능`, `목록 4`, metadata subtitles) in `--font-mono`; use `--font-sans` with `tabular-nums` so spacing stays natural and never wraps awkwardly.
- **Technical / Numeric (`--font-mono`)**: `"Berkeley Mono", "Inter Variable", "Noto Sans KR", "Cascadia Mono", ui-monospace, monospace`
  - OpenType features: `"tnum" 1, "lnum" 1, "zero" 1, "cv08" 1`
  - Use strictly for dates, IDs, paths, pure numeric readouts, and diagnostic log output.
- **96-DPI Minimum Floor**: Every visible label is **`>= 11px`**.
- **Weight & Tracking Hierarchy** (avoid flat `700` everywhere):
  - Hero balance: `29px` / `650` / `-0.04em` / `opsz 32`
  - Card title / header: `12.5px–13px` / `560–600` / `-0.015em`
  - Setting section eyebrow / label: `11px–11.5px` / `550–600`
  - Values / chips: `13px–14px` / `580–600` / `tabular-nums`
  - Metadata / helper: `11px–11.5px` / `450–500`

---

## 4. Layout, Spacing & Elevation

- **4px Grid (`--space-1`..`--space-6`)**: `4px`, `8px`, `12px`, `16px`, `20px`, `24px`.
- **Single Horizontal Padding Rail (Settings & Credits)**:
  - All sections inside Settings (`.settings-header`, `.settings-body`, `.settings-footer`) align strictly to **`16px`** left/right rails (`--rail-x: 16px`).
  - Back buttons in headers pull left by `-6px` so the `<` chevron aligns visually with the `16px` body edge rather than sitting awkwardly indented.
- **Radius Scale**:
  - `--radius-xs: 5px` (tags, status pills, model chips)
  - `--radius-sm: 6px` (buttons, inputs, icon buttons)
  - `--radius-md: 8px` (setting groups, credit cards, context menu)
  - `--radius-lg: 10px` (window shell)
  - `--radius-pill: 999px` (progress tracks, switches, summary pills)
- **Z-Index Scale**:
  - `--z-base: 1`, `--z-tooltip: 9998`, `--z-menu: 9999`
- **Icons (96-DPI Pixel Grid)**:
  - Author inline SVGs on exact `1:1` integer viewBoxes (`14×14`, `16×16`) matching rendered size so strokes never blur across half-pixels.
  - Vertex AI uses Google Cloud two-tone blue nodes (`16×16`); Gemini uses smooth 4-point sparkle gradient (`14×14`); GCP header uses 4-color cloud mark (`16×16`).

---

## 5. Component Patterns

- **Hairline Setting Groups (`.setting-group`)**: Group related settings inside `#F9F9FA` panels with `1px solid #E6E6E8` border and `1px solid #EAEAEB` horizontal dividers between rows. No loose floating fields or inconsistent margins.
- **Segmented Control (`.segmented`)**: 2-tab switcher (`GCP 연결` / `일반`) on `#EFEFF0` track with lifted `#FFFFFF` active pill (`box-shadow: 0 1px 2px rgba(0,0,0,0.08)`).
- **Hover-Overlay Card Actions (`.card-hover-actions`)**: Hidden actions (`×`, `↺`) overlap the exact same right-aligned slot as `.credit-status-tag` via `opacity` crossfade so pills stay flush right with zero layout shift on hover.
- **Advanced Disclosure (`.disclosure`)**: Low-frequency manual calibration fields (`크레딧 기준값 수동 보정`) stay tucked inside a clean hairline `<details>`/`<button>` disclosure so the primary `일반` tab remains uncluttered.
- **Direct Console Link**: External console links point directly to the GCP Billing Credits page (`/billing/{BILLING_ACCOUNT_ID}/credits`), never the generic billing root.

---

## 6. Motion & Resize Discipline

- **Compositor-only transitions**: Animate only `opacity` and `transform` — never `width`, `height`, `padding`, or `margin` (`baseline-ui` / `fixing-motion-performance`).
- **Duration cap**: Interaction feedback stays `<= 160ms` (`--dur-fast: 110ms`, `--dur-base: 160ms`, `--ease: cubic-bezier(0.22, 1, 0.36, 1)`).
- **Window resize synchronization**:
  - View switches (`main` ↔ `settings` / `credits`) run atomically via `transition_view()` with `.is-switching` opacity curtain + synchronous WinForms `form.Invoke(SetBounds)` so no stretched/squished intermediate frame appears.
  - Lockstep expand/collapse (`지난 크레딧`): toggle DOM and resize OS window in the same tick with opacity-only card fade (`110ms`) — zero empty white gap above the footer.
- **Reduced motion**: Respect `@media (prefers-reduced-motion: reduce)` globally in `ui/tokens.css`.

---

## 7. Do's & Don'ts

### Do
- Source all colors, fonts, radii, spacings, z-indices, and timings from `ui/tokens.css`.
- Keep all icon-only buttons equipped with `aria-label`.
- Keep interactive alignment locked to a single horizontal rail per view.
- Use `tabular-nums` on every financial value, token count, percentage, and timestamp.
- Commit `DESIGN.md`, `ui/tokens.css`, and code changes together whenever tokens or layout contracts evolve.

### Don't
- Don't hardcode ad-hoc hex colors in `ui/index.html` when a token exists (except brand SVGs and intentional white-on-accent text).
- Don't mix Korean prose into `--font-mono`.
- Don't animate layout properties (`height`, `grid-template-rows`) alongside OS window resizes.
- Don't add a second chromatic brand accent or decorative gradients/glows.
- Don't reintroduce keyboard shortcut badges or `LIVE` pills for healthy default states.
