# Design system

One visual system that design and implementation (shadcn-svelte + Tailwind 4) both build
from. The tokens below are live in `frontend/src/routes/layout.css` and the components in
`frontend/src/lib/components/`. It dates from the October 2026 redesign, which replaced the
original teal and warm-neutral look.

**Single source:** `layout.css` is the running copy. Keep it and §2 in step.

## 1. Design language

Calm, precise, trustworthy. The money and the next action are the heroes; the chrome is ink on a cool grey ground. Principles:

- **Two colours carry meaning, nothing else does.**
  - **Blue** means money that is available, or the one main action on a screen.
  - **Orange** means a problem to fix.
  - Everything else is ink, in three steps: `foreground`, `subtle-foreground` and `muted-foreground`.
- **Numbers are first-class.** `tabular-nums` is set on `body`, so every figure in the app is tabular. Amounts are right-aligned.
- **One hero per page.** The figure that answers the page's question goes on a dark `inverse` card:
  - À affecter on Budget;
  - Reste à dépenser on Accueil;
  - Solde on an account.
- **Shape before colour.** Status, envelope state and severity are told apart by outline, fill and icon, so they still read without colour.
- **Two themes, one system.** The dark theme is its own set of steps, chosen against the dark surface. It is not an automatic inversion.
- **French-first.** Amounts read `1 234,56 €` and dates `DD/MM/YYYY`.

**The money-colour rule (important, and easy to get wrong).** Do **not** paint expenses, or any negative figure, in a colour. Normal outflows are ink.

- **Blue** (`text-positive`) marks:
  - income;
  - money still available in an envelope;
  - a healthy À affecter.
- **Orange** (`text-negative`) marks only:
  - an overspent envelope;
  - a negative À affecter;
  - an overdraft on an **asset** account;
  - a balance forecast to go below zero.
- **A liability's negative balance is not a problem.** For example, a loan at −8 157,90 € or a credit card owing 728 €. These stay ink everywhere: the account hero, the cleared/reconciled cards, the accounts list and the rail. Check `is_liability` before reaching for orange.
- **Transfers are ink**, labelled "Virement". They are neither income nor spending.

---

## 2. Colour tokens

shadcn-svelte token names, plus Solde extensions.

```css
:root {
  --background: #F5F6F8;   --foreground: #111318;
  --card: #FFFFFF;         --card-foreground: #111318;
  --popover: #FFFFFF;      --popover-foreground: #111318;
  --muted: #F1F2F5;        --muted-foreground: #5B6170;
  --subtle-foreground: #3B404C;          /* secondary ink: body copy that isn't the headline */
  --border: #E4E6EB;       --border-soft: #EEF0F3;   /* soft = row separators inside a card */
  --input: #DADDE4;

  --primary: #2F4BDB;      --primary-foreground: #FFFFFF;
  --primary-tint: #F0F3FE; --primary-border: #C9D2F6;  /* selected chip / option card */
  --secondary: #EEF0F4;    --accent: #EEF0F4;          /* segmented-control track, hover */
  --ring: #2F4BDB;

  /* the dark hero card */
  --inverse: #111318;      --inverse-foreground: #FFFFFF;
  --inverse-muted: #B7BCC8; --inverse-border: #2A2F38;
  --inverse-negative: #F5A774;           /* orange that holds on the hero */

  --surface-2: #FAFAFB;                  /* group header rows, panel insets */
  --track: #ECEEF2;                      /* bar tracks */
  --neutral-bar: #B8BEC9;                /* a spent-on-purpose fill, debts in composition bars */

  --destructive: #A8380A;
  /* finance-semantic */
  --positive: #2238B8;     --positive-bg: #E9EDFC;     /* available money: deeper than --primary for text */
  --negative: #A8380A;     --negative-strong: #C2410C; --negative-bg: #FDEBDD;
  --warning: #A8380A;      --warning-bg: #FDF1E8;
  --warning-border: #F5D2BC; --warning-foreground: #5E2206;
  --status-pending: #3B404C; --status-cleared: #111318; --status-reconciled: #111318;

  --chart-cat-1 … --chart-cat-8          /* categorical, see below */
  --radius: 0.625rem;
}
.dark {
  --background: #0E1014;   --foreground: #ECEEF2;
  --card: #16191F;         --popover: #1B1F26;
  --muted: #1B1F26;        --muted-foreground: #9097A5;  --subtle-foreground: #C4C8D1;
  --border: #2A2F38;       --border-soft: #222731;       --input: #3A404B;
  --primary: #7B90FF;      --primary-foreground: #0E1014;
  --primary-tint: #1A2040; --primary-border: #2E3A7A;
  --secondary: #252A33;    --accent: #252A33;            --ring: #7B90FF;
  --inverse: #1B1F26;      --inverse-foreground: #ECEEF2; --inverse-muted: #9097A5;
  --inverse-border: #2A2F38; --inverse-negative: #F5A774;
  --surface-2: #1B1F26;    --track: #252A33;             --neutral-bar: #4A505E;
  --destructive: #F08A4B;
  --positive: #A9B6FF;     --positive-bg: #1E2650;
  --negative: #F5A774;     --negative-strong: #F08A4B;   --negative-bg: #3A2216;
  --warning: #F5A774;      --warning-bg: #2A1C14;
  --warning-border: #5A3420; --warning-foreground: #FBE3D3;
  --status-pending: #C4C8D1; --status-cleared: #ECEEF2; --status-reconciled: #ECEEF2;
}
```

**Tailwind classes.** Every token is exposed through `@theme inline`, so `text-positive`, `bg-primary-tint`, `border-border-soft`, `bg-inverse`, `text-inverse-muted`, `bg-track`, `bg-warning-bg` and the rest all work as classes. The `--radius-*` scale derives from `--radius`. The stock `--chart-1…5` greyscale is unused. The shadcn `--sidebar-*` aliases were removed with the `ui/sidebar` kit.

**Warning versus negative.** Both are orange, and they differ in shape:
- `warning` is drawn **outlined** (`border-warning-border`), for a heads-up such as the *Rythme* pill or the overspend banner;
- `negative` is drawn **filled** (`bg-negative-bg`), for a problem such as *Dépassé* or an overspent Reste.

**Dark mode.** `mode-watcher` sets `.dark` on `<html>`. The theme is chosen in Réglages (Clair / Sombre / Système) or toggled from the rail, and it persists. In dark mode the `inverse` hero becomes a slightly raised surface, not a light card.

**Categorical palette** (the donut and multi-series charts), `--chart-cat-1 … 8`:
```
light: #0D9488 · #B45309 · #4338CA · #9F1239 · #15803D · #7C3AED · #A16207 · #0369A1
dark:  #2DD4BF · #F59E0B · #818CF8 · #FB7185 · #4ADE80 · #A78BFA · #D6A22B · #38BDF8
```
- The **slot order is fixed.** Slot *N* means "series *N*"; slots are never re-sorted and never cycled.
- Past 8 series, the tail folds into *Autres* (`chart-slices.ts` `foldSlices`).
- Both rows are validated for lightness band, chroma floor, colour-vision separation and 3:1 contrast against `--card`. Re-run that check before changing a value.
- It is the one place hue is used for identity rather than meaning.

---

## 2b. Brand mark

**The monogram.** An `S` drawn as two 270° elliptical arcs of one radius, round-capped. One construction stays legible from 96 px down to 16 px. Rejected earlier takes, worth not repeating:
- circular arcs on tangent circles make the S twice as tall as wide;
- a flat, squared S reads as a **5**;
- a "balance bar" through the middle looks like a strikethrough at small sizes.

`Logo.svelte` has two variants:
- **`tile`** (default): an **ink** rounded square (`fill-foreground`) with the S knocked out in `stroke-background`. It flips with the theme.
  - On the inverse login panel, it is re-tinted by the caller with `[&_rect]:fill-inverse-foreground [&_path]:stroke-inverse`.
- **`mark`**: the bare S in `currentColor`.

**Static copies.** `frontend/static/` holds `favicon.svg`, `favicon.ico` and `apple-touch-icon.png`, because they render outside the app and can't read tokens. They still carry the v1 teal tile. Regenerate them from the SVG if the in-app tile should match.

---

## 3. Typography

- **Fonts.**
  - UI: **Geist Variable** (`@fontsource-variable/geist`).
  - Code, keyboard hints (`kbd`) and bank labels: **Geist Mono**.
  - Wired as `--font-sans` / `--font-mono`.
- **Weights:** 400 body · 500 labels · 600 headings and amounts.

| Role | Size | Weight | Notes |
|------|------|--------|-------|
| Hero figure (À affecter, Reste à dépenser, Valeur nette) | 36–44px | 600 | `tracking-tight`, on the inverse card |
| Page title (`PageHeader`) | 26px | 600 | `tracking-tight` |
| Card title | 15px | 600 | `card-title.svelte` |
| Body / table | 14px (`text-sm`) | 400 | baseline |
| Secondary rows, chips | 13px | 400–500 | |
| Meta / hints | 12px (`text-xs`) | 400 | `muted-` or `subtle-foreground` |
| Group headings in tables | 11–12px | 600 | uppercase, tracked |

---

## 4. Space, radius, elevation

- **Spacing:** 4px base.
  - Card padding `p-5`.
  - Page sections `gap-5`.
  - Main gutter `px-4` (mobile) → `px-6` → `lg:px-10`.
  - Mobile `pb-28` clears the tab bar.
- **Radius:**
  - cards `rounded-2xl`;
  - buttons, inputs and selects `rounded-[10px]`;
  - option cards `rounded-xl`;
  - chips and pills `rounded-full`.
- **Control heights:** default `h-10`, `lg` `h-11`, `sm` `h-8`. Filter triggers are `h-[38px]`.
- **Elevation:** borders, not shadows. Cards are `border` only, and a segmented control's selected segment gets `shadow-xs`.

---

## 5. Component patterns

**Buttons** (`ui/button`):
- `default` is solid blue, for the one main action on a screen.
- `inverse` is solid ink, for secondary emphasis on light surfaces (e.g. "Voir le budget").
- `outline` is the middle tier and `ghost` is for row actions.
- `destructive` is **outlined orange**, never a filled red block.
- Keyboard hints render as a small `kbd` inside the button (e.g. *Nouvelle transaction* `N`).

**Segmented control.** A `bg-secondary rounded-[10px] p-[3px]` track of `h-8` buttons; the selected one is `bg-card font-semibold shadow-xs`. Used for:
- the theme switch;
- report periods;
- the trend grouping;
- tab rows (`SubNav`).

**Page frame** (`components/page/`):
- `PageHeader` takes `title`, `eyebrow`, `description`, `back`, `tabs` and an `actions` snippet.
- `SubNav` renders the section tabs (Budget: Mois / Catégories / Étiquettes / Objectifs; Transactions: Registre / Bénéficiaires / Règles).

**Hero card.** `bg-inverse text-inverse-foreground rounded-2xl`, with `text-inverse-muted` labels and `text-inverse-negative` for a problem figure. Use one per page, at most.

**Money:**
- `Amount` applies the money-colour rule:
  - `tone="signed"`: inflow blue, outflow ink;
  - `tone="balance"`: negative orange;
  - `tone="plain"`: never coloured. Use it for a liability's balances.
- `MoneyPill` is an envelope's *Reste*: blue tint with money, grey at zero, orange tint when overspent.
- Components must not colour money ad hoc.

**Status** (`StatusBadge`). Three shapes, not three colours:
- *En attente*: dashed outline + clock;
- *Pointé*: solid outline + check;
- *Rapproché*: filled + lock.

**Envelope state** (`$lib/envelope.ts` → `StatePill`):
- `over` (*Dépassé*): filled orange;
- `pace` (*Rythme*): outlined orange;
- `spent` (*Épuisé*): quiet grey;
- `ok`: no pill.

Amber/orange pace is **pace-based, not level-based**. It fires only when `reste > 0` and `spent% ≥ elapsed% + 15`, never for rollover envelopes, and never on group rows. An envelope emptied on purpose is success in zero-based budgeting.

**Envelope bar** (`EnvelopeBar`):
- **Track** `bg-track h-2`.
- **Fill:**
  - `bg-primary` normally;
  - `bg-neutral-bar` when spent to zero;
  - `bg-negative-strong` when over.
  - Rollover money shows at 55% opacity.
- **Denominator:** the money that was *in* the envelope (`available − activity`), not `assigned`.
- **Today tick:** an ink tick marks today's point in the month. It is hidden for rollover, closed or future months, and untouched envelopes.

**Charts.** No chart library.
- **`TrendChart`** is an SVG area/line. It supports point stepping (`navigable`), markers, and `onpick` for A/B date comparison. Used for net worth, the forecast and the accounts page.
- **`DonutChart`** is a CSS `conic-gradient` with a direct-labelled legend (Dépenses par catégorie).
- **`DivergingBarChart`** draws cash-flow in versus out.
- **Envelope history** is a small inline SVG bar chart in `EnvelopePanel`.

**Option cards.** A grid of `rounded-xl border p-3` buttons with `role="radio"`; the selected one is `border-primary bg-primary-tint ring-2 ring-primary/20`. Used for:
- account kinds on `/welcome`;
- debt strategies;
- import row actions.

**Mobile.** Below `lg` the rail becomes `MobileHeader` + `MobileTabs` (Accueil / Budget / **+** / Transactions / Plus), with the rest in `MoreSheet`. Other mobile rules:
- Data-dense grids switch to card lists below `sm`/`md`; nothing scrolls the page sideways.
- The transaction filters fold behind a `Filtres · n` button below `sm`.

**Confirmations.** Every destructive action goes through `AlertDialog`, never `window.confirm`.

**Empty, loading and error states:**
- Loading is one calm `text-muted-foreground` line or a card-shaped placeholder.
- An error is one `text-destructive text-sm` line.
- Server error messages are English, so code that expects a failure matches on `errorCode()` and writes French copy (see login and payee rename).

---

## 6. Formatting rules (bake into components)

- **Money.** State holds integer centimes.
  - Render with `lib/money.ts` `formatCentimes()` (`Intl.NumberFormat('fr-FR', {style:'currency', currency:'EUR'})`), giving `1 234,56 €`.
  - Parse input with `parseAmountToCentimes()`. `MoneyInput` keeps the field a string with a keystroke filter, never `type="number"`.
- **Dates.**
  - `formatDate()` gives `DD/MM/YYYY`. It splits the ISO string; it never calls `new Date(iso)`.
  - `monthLabel()` gives *Octobre 2026*.
  - `todayIso()` is the local "today". Never use `toISOString().slice(0,10)`, which is UTC and returns yesterday after midnight in Paris.
- **Sign.** Amounts carry their own sign (`-31,52 €`). Colour never replaces the sign.

---

## 7. Working with this system

- **Design / prototyping:** start from §1–§3 and the running app.
- **Implementation:**
  - follow §4–§6;
  - render money through `Amount` / `MoneyPill` and status through `StatusBadge`;
  - pick from a list that grows with the user's data (categories, payees, tags) through `SearchSelect`. It looks like the `Select` trigger, but its list can be searched, ignoring case and accents. Build category options with `categoryOptions()` (`features/budget/category-options.ts`), which groups them under their parent. Short fixed enums (type, status, frequency) and account lists stay on `Select`;
  - reach for a primitive or one of the page components before writing a bespoke one.
- **Changing a token:** edit `layout.css` and §2 together. A token that exists in only one of them is the start of drift.
