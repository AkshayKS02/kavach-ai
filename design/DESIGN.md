# Design System: Kavach
**Project Title:** Kavach MSME Contract Dashboard  
**Project ID:** `3923125311813692357`  
**Design System Asset:** `assets/canvas_node_node_17833041652028316717` (`Kavach - Design System`)  
**Target Viewport:** Mobile (`393px` max-width single-column layout)

---

## 1. Visual Theme & Atmosphere

Kavach is a **calm, high-trust, protective, plain-spoken** fintech design system built for Indian micro-entrepreneurs screening commercial contracts (11-month shop leases, supplier quotes, purchase orders) before signing. Because users may have low digital literacy or read primarily in Kannada, the atmosphere deliberately rejects visual noise in favor of **warm clarity, generous breathing room, and unmistakable risk verdicts**.

Think **Stripe-grade restraint on warm paper**:
- **Warm, approachable, low-glare:** Pages sit on a warm off-white paper canvas (`#FAF9F6`) rather than stark clinical white, reducing eye strain and feeling closer to a trusted ledger or printed summary.
- **Crisp, flat structural clarity:** Pure white cards (`#FFFFFF`) are separated by hairline silver borders (`#E5E7EB`) with zero drop shadows, zero gradients, zero glassmorphism (`backdrop-blur`), and zero 3D icons.
- **Single-purpose semantic color:** Deep slate navy (`#1E3A5F`) anchors brand identity, primary actions, and audio playback, while crimson (`#C62828`), burnt amber (`#B45309`), and forest emerald (`#15803D`) are reserved strictly for contract risk statuses and negotiation outcomes.
- **Light-mode lock:** Both `surface.light` and `surface.dark` in the design manifest intentionally map to the same warm light palette (`#FAF9F6` canvas, `#FFFFFF` cards, `#1A1C1E` ink). The sole dark surface in the app is the **Camera Capture viewfinder backdrop** (`#1A1C1E`), which maximizes contrast against illuminated paper documents.

---

## 2. Color Palette & Roles

All 19 canonical hex values verified across the Stitch design manifest (`manifestJson`) and all four exported mobile screens:

### Brand & Trust Anchor
- **Deep Slate Navy (`#1E3A5F`) — `primary`:** Brand shield badge background, "Kavach" wordmark, active EN/ಕನ್ನಡ toggle fill, active navigation tab and elevated Scan button fill, primary CTAs ("Retake Photo", "Play Kannada Explanation"), sticky Kannada audio summary card, and active tab pill. Foreground: Crisp Pure White (`#FFFFFF`, `on-primary`).
- **Soft Ice-Blue Tint (`#EBF1FF`) — `primary-container`:** Icon tile backgrounds for document scan cards ("Shop Rental Agreement", "Supplier Quote / PO"), active profile dropdown option, "Rule Engine Verified" chip, and subtle button hover fill. Foreground: Midnight Ink Navy (`#001C3B`, `on-primary-container`).
- **Midnight Ink Navy (`#001C3B`) — `on-primary-container`:** Text/icon ink inside ice-blue containers and hover fill for primary buttons.

### Surfaces & Ink Neutrals
- **Warm Off-White Paper (`#FAF9F6`) — `surface`:** Root page canvas, sticky top headers, inner nested snippet boxes, printed rent sub-card, and editable textarea resting fill. Foreground: Charcoal Ink (`#1A1C1E`, `on-surface`).
- **Crisp Pure White (`#FFFFFF`) — `surface-container`:** Primary card surfaces, bottom navigation bar, camera bottom drawer, sticky negotiation footer, language toggle track, profile pill, secondary buttons, and text on solid semantic fills (`on-primary`, `on-secondary`, `on-error`, `on-warning`, `on-safe`). Foreground: Charcoal Ink (`#1A1C1E`, `on-surface-container`).
- **Cool Whisper Grey (`#F1F0F4`) — `surface-container-low`:** Subtle hover fill for icon/list rows and resting background for cost breakdown chips (`+₹3,500 CAM`, `+₹2,950 locked deposit cost`).
- **Charcoal Ink (`#1A1C1E`) — `on-surface` / `on-surface-container`:** Primary headlines, card titles, currency totals, form input text, and full-bleed dark backdrop on the Camera Capture screen.
- **Graphite Secondary Slate (`#46474A`) — `on-surface-variant`:** Body descriptions, legal quote context, inactive navigation tabs, inactive toggle labels, dates, and helper metadata.
- **Medium Neutral Stone (`#77777A`) — `outline`:** Dashed border on empty camera thumbnail slot and viewfinder frame perimeter.
- **Crisp Hairline Silver (`#E5E7EB`) — `outline-variant`:** Standard `1px` border framing cards, inputs, secondary buttons, chips, and top/bottom bar dividers.

### Semantic Risk & Action States
- **High-Alert Crimson (`#C62828`) — `error`:** Walk-away trap bounding box border (`2px`), circular marker badge (`1`), and border accent on the "True Monthly Cost" highlight box. Foreground: Crisp Pure White (`#FFFFFF`, `on-error`).
- **Soft Rose-Blush Tint (`#FEE2E2`) — `error-container`:** Critical risk status pill background, "True Monthly Cost" sub-card fill, and translucent lease highlight overlay (`bg-error-container/40` at 40% opacity). Foreground: Deep Oxblood Red (`#93000E`, `on-error-container`).
- **Deep Oxblood Red (`#93000E`) — `on-error-container`:** Text and icons inside critical error pills and cost alert boxes.
- **Cautionary Burnt Amber (`#B45309`) — `warning`:** Blurry photo bounding box border (`2px`), warning banner border (`1px`), active retake thumbnail border/label, and missing clause marker (`2`). Foreground: Crisp Pure White (`#FFFFFF`, `on-warning`).
- **Pale Marigold Highlight (`#FEF3C7`) — `warning-container`:** Warning/missing-clause badge fill, camera blur alert banner background, inline `<mark>` text highlight for risky contract quotes, and translucent blur overlay (`bg-warning-container/40` at 40% opacity). Foreground: Dark Espresso Amber (`#763300`, `on-warning-container`).
- **Dark Espresso Amber (`#763300`) — `on-warning-container`:** Text inside warning pills, inline alert banner copy, and highlighted contract quote text.
- **Verified Forest Emerald (`#15803D`) — `safe` / `secondary`:** Safe-status dot indicator and sticky "Send Polite Message on WhatsApp" primary action button. Foreground: Crisp Pure White (`#FFFFFF`, `on-safe` / `on-secondary`).
- **Pale Mint Wash (`#DCFCE7`) — `safe-container` / `secondary-container`:** "Safe to Negotiate" status badge background. Foreground: Deep Botanical Green (`#005323`, `on-safe-container` / `on-secondary-container`).
- **Deep Botanical Green (`#005323`) — `on-safe-container` / `on-secondary-container`:** Text/icons inside safe badges and hover fill for the WhatsApp CTA button.

### Complete YAML Token Map
```yaml
colors:
  primary: "#1E3A5F"
  on-primary: "#FFFFFF"
  primary-container: "#EBF1FF"
  on-primary-container: "#001C3B"
  secondary: "#15803D"
  on-secondary: "#FFFFFF"
  secondary-container: "#DCFCE7"
  on-secondary-container: "#005323"
  surface: "#FAF9F6"
  on-surface: "#1A1C1E"
  surface-container: "#FFFFFF"
  on-surface-container: "#1A1C1E"
  surface-container-low: "#F1F0F4"
  on-surface-variant: "#46474A"
  outline: "#77777A"
  outline-variant: "#E5E7EB"
  error: "#C62828"
  on-error: "#FFFFFF"
  error-container: "#FEE2E2"
  on-error-container: "#93000E"
  warning: "#B45309"
  on-warning: "#FFFFFF"
  warning-container: "#FEF3C7"
  on-warning-container: "#763300"
  safe: "#15803D"
  on-safe: "#FFFFFF"
  safe-container: "#DCFCE7"
  on-safe-container: "#005323"
```

---

## 3. Typography Rules

Kavach pairs two clean sans-serif families with dedicated Kannada script support so headings feel crisp and financial numbers align tightly, while body copy remains effortlessly readable in both English and Kannada:

- **Headings, Titles & UI Labels:** `Inter` (loaded weights: `500`, `600`, `700`) — tight, confident negative tracking on larger headings for a trustworthy fintech feel.
- **Body & Multi-script Copy:** `Noto Sans` with `Noto Sans Kannada` fallback (`body { font-family: "Noto Sans", "Noto Sans Kannada", sans-serif; }`, loaded weights: `400`, `500`, `600`).
- **Iconography:** `Material Symbols Outlined` (`wght 100..700`, `FILL 0..1`, `display: block`, `1em` box with `line-height: 1`). Use `FILL 1` selectively for emphasis: brand shield emblem, active Home tab icon, audio Play/Pause icon, and `volume_up` speaker icon.

### Type Scale
| Token | Font Family | Size | Weight | Line Height | Letter Spacing | Primary Use |
|---|---|---|---|---|---|---|
| `headline-lg` | Inter | `24px` | `700` | `34px` | `-0.3px` | Hero display headlines ("Check Before You Sign" canonical) |
| `headline-md` | Inter | `20px` | `700` | `28px` | `-0.2px` | Brand wordmark ("Kavach"), currency totals (`₹25,000`, `₹31,450`) |
| `title-lg` | Inter | `18px` | `600` | `26px` | `-0.1px` | Screen headers, major section titles ("Recent Scans", "Shop Lease Report") |
| `title-md` | Inter | `16px` | `600` | `24px` | `0px` | Card titles, clause headings, cost values (`₹34,200/mo true cost`) |
| `body-lg` | Noto Sans | `18px` | `400` | `28px` | `0px` | Lead prose and high-emphasis plain explanations |
| `body-md` | Noto Sans | `16px` | `400` | `24px` | `0px` | Minimum body copy, card subtitles, quoted clauses, editable textarea |
| `label-lg` | Inter | `15px` | `600` | `22px` | `0px` | Primary/secondary button labels ("Retake Photo", "Send Polite Message on WhatsApp") |
| `label-md` | Inter | `14px` | `500` | `20px` | `0px` | Profile pill, camera page pill, audio label, tab labels, EN/ಕನ್ನಡ (Home) |
| `label-sm` | Inter | `12px` | `600` | `18px` | `0.1px` | Status badges, nav labels, numeric badges, breakdown chips, timestamps (`0:42`) |

### Script, Numerals & Wrapping Rules
- **Kannada Vertical Breathing Room:** Never drop body text below `16px` and keep generous line heights (`1.5×`–`1.56×`) plus vertical padding so Kannada vowel signs, ascenders, and subscript conjuncts (*ottakshara*) never clip.
- **Tabular Numerals:** Apply `tabular-nums` on every currency figure (`₹34,200/mo`, `₹25,000`, `₹31,450`, `+₹3,500 CAM`, `+₹2,950 locked deposit cost`), timer (`0:42`), and numeric badge (`3`).
- **Indian Currency Formatting:** Always use the `₹` symbol with Indian comma grouping (`₹2,50,000`, not `₹250,000`).
- **Line Balancing:** Apply `text-balance` on section headings and `text-pretty` on descriptive copy and plain explanations.
- **Voice & Casing:** Title Case for product/document/card names; concise sentence case for subtitles and status explanations; avoid legalese ("2 Walk-Away Traps · 3 Missing" instead of "Indemnity/Forfeiture Exception").

---

## 4. Geometry, Spacing & Elevation

### Shape Language (Corner Radii)
- **Gently nipped corners (`sm`, `4px`):** Inline `<mark>` highlight spans, lease annotation bounding boxes, and camera corner alignment brackets.
- **Softly rounded corners (`DEFAULT`, `8px`):** Page thumbnail frames in the camera capture strip.
- **Smoothly rounded corners (`md`, `12px`):** Buttons, segmented tab pills, textareas, icon tiles (`48×48px`), profile dropdown rows, nested cost comparison sub-cards, blurry warning overlay box, and inline document snippet cards.
- **Generously rounded corners (`lg`, `16px`):** All primary content cards, alert banners, sticky audio player, camera viewfinder frame, segmented tab container track, and top corners of the camera bottom drawer (`rounded-t-lg`).
- **Extra-rounded corners (`xl`, `24px`):** Reserved token for future expanded modals/bottom sheets.
- **Pill-shaped / circular (`full`, `9999px`):** Status badges, numeric/dot badges, EN/ಕನ್ನಡ language toggle track and active pill, business profile selector pill, cost breakdown chips, circular icon buttons, elevated Scan FAB, and audio waveform bars.

### Spacing Scale
```yaml
spacing:
  gutter-xs: 4px    # Tight inline gaps, icon-to-label, toggle inner padding
  gutter-sm: 8px    # Badge/icon spacing, button icon gap, chip wrap gap
  gutter-md: 12px   # Card grid gaps, header gaps, alert/player/snippet padding
  gutter-lg: 16px   # Standard card padding, major inner vertical rhythm
  gutter-xl: 20px   # Horizontal button padding, bottom screen breathing room
  section: 24px     # Vertical rhythm between top-level Home Dashboard sections
  page-margin: 16px # Outer horizontal screen margin
```

### Depth & Elevation Philosophy
Kavach uses **flat tonal separation and `1px` crisp silver borders (`#E5E7EB`)** rather than drop shadows or blurs:
- Level 0: Warm off-white page canvas (`#FAF9F6`).
- Level 1: Pure white card containers (`#FFFFFF`) with `1px solid #E5E7EB`.
- Level 2 (Sticky/Fixed Chrome): Opaque white bars separated from scrolling content by a single `1px solid #E5E7EB` rule (`border-b` on headers, `border-t` on bottom nav/footers).
- Emphasis Accent (Center Scan Button): Solid `#1E3A5F` circle (`56×56px`) protruding `-24px` (`-mt-6`) above the bottom bar, isolated by a thick `4px` solid `#FFFFFF` halo ring (`border-4 border-surface-container`) rather than a heavy shadow.

---

## 5. Component Stylings

### Buttons
All buttons use `120ms ease-out` color/border transitions, `focus-visible:ring-2 focus-visible:ring-primary` rings, and a `48px` minimum touch-target height.
- **Primary (`button-primary`):** Smoothly rounded corners (`12px`), solid Deep Slate Navy (`#1E3A5F`), Crisp Pure White (`#FFFFFF`) `label-lg` (`15px`, `600`). Hover darkens to Midnight Ink Navy (`#001C3B`); active drops opacity to `90%`; disabled uses `opacity-50` + `cursor-not-allowed`. Minimum padding `12px 20px` (`py-gutter-md px-gutter-xl`).
- **WhatsApp Negotiation CTA (Safe Primary):** Same geometry as `button-primary` (`min-h-[48px]`, `12px` radius, full-width), using Verified Forest Emerald (`#15803D`) fill with white `chat` icon and label; hover darkens to Deep Botanical Green (`#005323`).
- **Secondary Outlined Button:** Smoothly rounded corners (`12px`), Crisp Pure White (`#FFFFFF`) fill, `1px solid #E5E7EB` border, Deep Slate Navy (`#1E3A5F`) text/icon. Hover shifts fill to Soft Ice-Blue (`#EBF1FF`). Used for "Upload from Gallery" and "Skip to Report" (`#FAF9F6` surface variant).
- **Ghost / Tertiary Button:** Full-width `min-h-[48px]`, `12px` radius, transparent/white fill with Deep Slate Navy (`#1E3A5F`) icon and label; hover shifts to Soft Ice-Blue (`#EBF1FF`). Used for "Copy Message".
- **Circular Icon Button (`button-icon`):** `48×48px` (`w-12 h-12`), pill/circular (`9999px`), Crisp Pure White (`#FFFFFF`) fill with `1px solid #E5E7EB` (bordered on camera overlay) or borderless transparent (on report/detail headers with hover `#F1F0F4`). Icon size `22px–24px`.
- **Icon-Labeled Pill Button (`button-with-icon`):** Full-width or inline pill (`9999px`), `min-h-[48px]`, Crisp Pure White (`#FFFFFF`) fill with `1px solid #E5E7EB`, leading `20px` `#1E3A5F` icon + `label-md` text. Hover shifts border to `#1E3A5F` (disclosure pill) or fill to `#EBF1FF` (canonical).

### Badges & Pills
- **Status Pills (`badge-error`, `badge-warning`, `badge-success`):** Pill-shaped (`9999px`), `px-3 py-1` (`12px 4px`), `label-sm` (`12px`, `600`), optional `16px` leading Material icon with `4px` gap.
  - Critical Trap: `#FEE2E2` fill, `#93000E` text (`error` icon).
  - Warning / Missing Clause: `#FEF3C7` fill, `#763300` text (`warning` icon).
  - Safe to Negotiate: `#DCFCE7` fill, `#005323` text (`check_circle` icon).
- **Verification Chip:** Pill-shaped (`9999px`), Soft Ice-Blue (`#EBF1FF`) fill, Midnight Ink Navy (`#001C3B`) text, `16px` `verified` icon ("Rule Engine Verified").
- **Numeric Badge (`badge-numeric`):** Pill/circle (`min-w-[24px] h-6 px-2`), `#1E3A5F` fill, `#FFFFFF` `label-sm` text with `tabular-nums`.
- **Activity Dot (`badge-dot`):** `10×10px` (`w-2.5 h-2.5`) solid `#15803D` circle.
- **Cost Breakdown Chips:** Pill-shaped (`9999px`), Cool Whisper Grey (`#F1F0F4`) fill, `1px solid #E5E7EB` border, `label-sm` (`#1A1C1E`) with `tabular-nums` (`+₹3,500 CAM`, `+₹2,950 locked deposit cost`).

### Cards & Containers
All cards share a flat `#FFFFFF` background, `1px solid #E5E7EB` border, generously rounded `16px` (`rounded-lg`) corners, and `16px` (`p-gutter-lg`) padding (tightened to `12px` on image preview cards). **Never add `border-l-4` accent stripes or drop shadows.**
- **Elevated / Summary Card (`card-elevated`):** Static informational card (e.g., cost breakdown, snippet wrapper, plain explanation).
- **Action Card (`card-action`):** Informational card with header, body, and bottom-right aligned primary action button (`min-h-[48px]`).
- **Interactive Card (`card-interactive` / `card-interactive-2`):** Full-surface tappable link/button card (`min-h-[96px]` for primary scan category cards with `48×48px` `#EBF1FF` rounded-`12px` icon tile and trailing `chevron_right`). Hover transitions border from `#E5E7EB` to `#1E3A5F` (`120ms ease-out`).

### Inputs, Toggles & Segmented Tabs
- **Editable Textarea (Counter-Offer):** Full-width, smoothly rounded corners (`12px`), Warm Off-White (`#FAF9F6`) fill, `1px solid #E5E7EB` border, `16px` padding, `body-md` (`16px` Noto Sans) Charcoal Ink (`#1A1C1E`), `rows="5"`. Focus swaps border and ring to Deep Slate Navy (`#1E3A5F`).
- **Language Toggle Pill (`EN | ಕನ್ನಡ`):** Pill container (`#FFFFFF`, `1px solid #E5E7EB`, `4px` inner padding). Active option fills `#1E3A5F` with white text; inactive uses `#FFFFFF` with `#46474A` text. Inner button height is `min-h-[40px]` on Home Dashboard (`label-md`) and `min-h-[36px]` on Shop Lease Report (`label-sm`).
- **Risk Category Segmented Tabs:** Equal 2-column grid inside a `#FFFFFF` card track (`rounded-lg`, `1px solid #E5E7EB`, `4px` padding). Each tab button meets `min-h-[48px]`, `12px` radius; active tab fills `#1E3A5F` with `#FFFFFF` text, inactive uses `#FFFFFF` with `#46474A` text.
- **Profile Disclosure Dropdown:** Pill trigger (`button-with-icon`) toggles a flat `#FFFFFF` card menu (`mt-2`, `16px` radius, `8px` inner padding) with `min-h-[48px]` `12px`-radius option rows. Selected row uses `#EBF1FF` fill + `#001C3B` text + trailing `check` icon.

### Specialized Kavach Patterns
- **3-Tab Bottom Navigation Bar:** Fixed bottom (`max-w-[393px]`, centered), `#FFFFFF` with `1px solid #E5E7EB` top border, `px-4 py-2`, 3 equal columns: `Home` (filled icon when active), elevated center `Scan` (`56×56px` `#1E3A5F` circle, `-mt-6`, `border-4 border-surface-container`, `document_scanner` icon + "Scan" label), and `History` (`history` icon). Side tabs meet `min-h-[48px]`.
- **Camera Viewfinder & Legibility Gate:** Full-height dark backdrop (`#1A1C1E`). Floating circular Close and Flash controls (`48×48px` `#FFFFFF`) flank a central pill (`Page 1 of 3 · Shop Lease`). Captured document (`380px` tall `object-cover` inside `16px`-radius frame) displays four `24×24px` white L-shaped corner alignment brackets (`border-2`, `4px` outer radius). Blurry region highlights with a `2px solid #B45309` box (`12px` radius, `bg-warning-container/40`) and top-right `"Blurry"` amber pill. Below sits a full-width `16px`-radius inline warning alert banner (`#FEF3C7` fill, `1px solid #B45309`, `#763300` text). Bottom drawer (`rounded-t-lg`, `#FFFFFF`) holds `48×56px` (`w-12 h-14`) page thumbnails (amber border for retake, silver border for clear, dashed `#77777A` for empty slot), a `"Skip to Report →"` link, and stacked full-width CTAs (`Retake Photo` + `Upload from Gallery`).
- **Sticky Kannada Audio Summary Player:** Sticks below header (`sticky top-0 z-20`) on `#FAF9F6` bar with `1px solid #E5E7EB` bottom rule. Solid `#1E3A5F` card (`16px` radius, `12px` padding) containing a `48×48px` white circular Play/Pause button (`28px` filled `#1E3A5F` icon), bilingual label (`Listen in Kannada (ಕನ್ನಡದಲ್ಲಿ ಕೇಳಿ)`), tabular duration (`0:42`), and a flat 16-bar pill waveform (`w-1`, varying heights `8px–20px`; played bars `#FFFFFF`, unplayed bars `#FFFFFF` at 40% opacity).
- **Annotated Document Preview & Bounding Boxes:** Cropped `210px`-tall `object-cover` lease preview (`12px` radius, `1px solid #E5E7EB`) overlaid with tappable `2px` semantic bounding boxes (`4px` radius, 40% translucent container tint) carrying top-left `24×24px` solid circular numbered badges (`1` in `#C62828`, `2` in `#B45309`).
- **True Effective Monthly Cost Card:** 2-column comparison grid (`gap-3`). Left sub-card ("Printed Rent") uses `#FAF9F6` + `1px solid #E5E7EB`; right sub-card ("True Monthly Cost") uses `#FEE2E2` + `1px solid #C62828` with `#93000E` tabular `headline-md` figures. Cost breakdown chips wrap underneath.
- **Highlighted Legal Clause Quote:** Nested `#FAF9F6` container (`12px` radius, `1px solid #E5E7EB`, `12px` padding) where the flagged contract excerpt wraps in `<mark>` (`#FEF3C7` fill, `#763300` ink, `px-1 py-0.5`, `4px` radius).

### Material Symbols Icon Inventory
| Screen | Icon Name | Fill | Size | Context |
|---|---|---|---|---|
| Home Dashboard | `shield` | `1` | `22px` | Top bar Kavach brand mark |
| Home Dashboard | `verified_user` | `0` | `20px` | Business profile pill |
| Home Dashboard | `check` | `0` | `20px` | Active dropdown selection |
| Home Dashboard | `storefront` | `0` | `26px` | Shop Rental Agreement card |
| Home Dashboard | `receipt_long` | `0` | `26px` | Supplier Quote / PO card |
| Home Dashboard | `chevron_right` | `0` | `20px–22px` | Interactive card affordance |
| Home Dashboard | `cloud_done` | `0` | `18px` | "Saved" sync indicator |
| Home Dashboard | `error`, `warning`, `check_circle` | `0` | `16px` | Semantic risk status badges |
| Home Dashboard | `home`, `document_scanner`, `history` | `1`/`0`/`0` | `24px–26px` | Bottom navigation bar |
| Camera Capture | `close`, `flash_off` / `flash_on` | `0` | `22px–24px` | Floating overlay controls |
| Camera Capture | `warning`, `add`, `arrow_forward`, `photo_camera`, `photo_library` | `0` | `18px–22px` | Alert, empty slot, actions |
| Shop Lease Report | `arrow_back`, `chevron_right` | `0` | `20px–24px` | Back navigation & card affordance |
| Shop Lease Report | `play_arrow` / `pause` | `1` | `28px` | Sticky Kannada audio player |
| Clause Detail | `arrow_back`, `verified`, `chat`, `content_copy` | `0` | `16px–24px` | Header, chip, footer CTAs |
| Clause Detail | `volume_up` | `1` | `22px` | Play Kannada Explanation button |

---

## 6. Layout Principles

- **Mobile-First Single Column (`393px`):** All screens cap at `max-w-[393px] mx-auto min-h-screen` to optimize for one-handed thumb navigation on typical Indian Android viewports.
- **Consistent Outer Margins & Rhythm:** Use `16px` (`page-margin`) horizontal padding on every screen, `24px` (`section`) spacing between distinct Home Dashboard sections, and `16px` (`gutter-lg`) between cards on report and detail screens.
- **Thumb-Zone Bottom Actions:** Primary navigation and high-urgency actions live in fixed bottom bars (`z-20`). Compensate scrolling containers with explicit bottom padding:
  - Home Dashboard: `pb-[104px]` (clears bottom nav + protruding Scan button).
  - Clause Detail & Negotiation: `pb-[148px]` (clears stacked WhatsApp + Copy Message buttons).
- **2-Column Grids Only for Direct Comparisons:** Reserve `grid-cols-2` strictly for side-by-side numeric contrast ("Printed Rent" vs "True Monthly Cost") and paired segmented risk tabs ("Walk-Away Traps" vs "Missing Clauses"). Keep scan choices and clause lists single-column.
- **Touch Target Discipline:** Ensure every interactive card, tab, CTA button, dropdown item, and icon button meets at least `48px` height/width (`min-h-[48px]` / `w-12 h-12`). Note: Inside the compact EN/ಕನ್ನಡ pill toggle, inner buttons use `40px` (Home) or `36px` (Report) height within the bordered pill frame.
- **Motion:** Keep transitions brisk and purposeful — `120ms ease-out` for tap/border/color state changes, `200ms cubic-bezier(0.2, 0, 0, 1)` for surface entry (menus/sheets). Always honor `prefers-reduced-motion` and avoid infinite decorative loops.

---

## 7. Do's and Don'ts

- **Do** use `#FAF9F6` canvas, `#FFFFFF` cards, `1px solid #E5E7EB` borders, and `16px` corner radius consistently.
- **Do** keep body copy at `16px+` with `Noto Sans Kannada` fallback and generous line-height so Kannada glyphs never clip.
- **Do** apply `tabular-nums` and Indian comma grouping (`₹2,50,000`, `₹34,200/mo`) on every monetary figure and count.
- **Do** reserve `#C62828` / `#FEE2E2`, `#B45309` / `#FEF3C7`, and `#15803D` / `#DCFCE7` strictly for risk statuses, legibility alerts, and WhatsApp negotiation actions.
- **Don't** add gradients, `backdrop-blur` glassmorphism, 3D icons, or heavy drop shadows anywhere.
- **Don't** place `border-l-4` colored accent stripes on cards — communicate severity via semantic pill badges and bordered tinted containers instead.
- **Don't** introduce dark-mode surfaces outside the camera viewfinder backdrop (`#1A1C1E`).

---

## 8. Exported Screen References

Saved under `design/screens/`:
1. **Home Dashboard** (`393×916`, `node_15228964065840378419`) — [`01-home-dashboard.html`](./screens/01-home-dashboard.html)
2. **Camera Capture & Legibility Gate** (`393×884`, `node_4912964073142963794`) — [`02-camera-capture-legibility-gate.html`](./screens/02-camera-capture-legibility-gate.html) *(includes embedded base64 reference lease photos)*
3. **Shop Lease Report** (`393×1044`, `node_14438428404396616946`) — [`03-shop-lease-report.html`](./screens/03-shop-lease-report.html) *(includes embedded base64 annotated lease photo)*
4. **Clause Detail & Negotiation** (`393×971`, `node_6399781618393271941`) — [`04-clause-detail-negotiation.html`](./screens/04-clause-detail-negotiation.html) | [`04-clause-detail-negotiation.png`](./screens/04-clause-detail-negotiation.png) *(`780×1386` project thumbnail PNG returned by Stitch)*

> **Note on screenshots:** This `DESIGN_V2` project exposes `htmlCode` for all four screens via Stitch's V1 MCP tools (`list_screens`/`get_screen`), while `screenshot` is returned empty (`{}`) on each individual screen. Only the project's `thumbnailScreenshot` PNG (Screen 4: Clause Detail & Negotiation) was downloadable via MCP. To export PNG screenshots of Screens 1–3 directly, open `https://stitch.withgoogle.com/projects/3923125311813692357` or render the self-contained HTML files in `design/screens/` in a browser at `393px` width.
