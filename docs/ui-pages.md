# UI pages and layout

The route structure and the top-to-bottom layout of every screen in `frontend/src/`: the
single UI reference for frontend work. Read it with [design-system.md](design-system.md)
(tokens, components, the money-colour rule), [api.md](api.md) (the endpoints each screen
calls) and [architecture.md §6.2](architecture.md#62-frontend).

## 1. Route tree (SvelteKit 3, adapter-static SPA)

There are two route groups: `(auth)` sits outside the app shell and `(app)` sits behind it.

```mermaid
flowchart LR
    LOGIN["/login"] -->|session| GUARD{"(app) guard"}
    GUARD -->|no active account| WELCOME["/welcome"]
    GUARD --> HOME["/ Accueil"]
    HOME --- BUDGET["/budget"] & TXN["/transactions"] & IMPORT["/import"] & ACC["/accounts"] & SCHED["/schedules"] & GOALS["/goals"] & REPORTS["/reports"] & SETTINGS["/settings"]
    BUDGET --- CATS["/budget/categories"] & TAGS["/budget/tags"]
    TXN --- PAYEES["/transactions/payees"] & RULES["/rules"]
    ACC --- DETAIL["/accounts/[id]"] --- REC["/accounts/[id]/reconcile"]
```

- Dialogs and sheets are **not** routes, but every one of them that a link might open has a **query-param deep link** (list below the tree).
- Route slugs are English; all visible copy is French.

```
src/routes/
├── +layout.svelte / +layout.ts      # root; ssr = false
├── layout.css                       # Tailwind 4 entry + tokens (light + dark)
├── (auth)/login/+page.svelte        # Connexion
└── (app)/
    ├── +layout.svelte               # shell + auth guard + global shortcuts
    ├── +page.svelte                 # Accueil (home)
    ├── welcome/+page.svelte         # first-run setup (no shell)
    ├── dashboard/+page.svelte       # → redirect to /
    ├── budget/ +page · categories/ · tags/
    ├── goals/+page.svelte           # under the Budget tabs
    ├── transactions/ +page · payees/
    ├── rules/+page.svelte           # under the Transactions tabs
    ├── import/+page.svelte          # staged: upload → review → done
    ├── accounts/ +page · [id]/ · [id]/reconcile/
    ├── schedules/+page.svelte       # Échéances
    ├── reports/+page.svelte         # Rapports
    └── settings/+page.svelte        # Réglages
```

**Deep links.** Pages read these query params on load and write them back with `goto(url, { replace: true, shallow: true })`:

| Page | Param | Effect |
|------|-------|--------|
| `/transactions` | `?new=1` | opens a new transaction |
| `/transactions` | `?transfer=1` | opens a new transfer |
| `/transactions` | `?open={id}` | opens that transaction |
| `/transactions` | every filter field | round-trips the filters (`filters.ts`) |
| `/budget` | `?month=` | shows that month |
| `/budget` | `?filter=` | applies the envelope filter |
| `/budget` | `?category={id}` | opens the detail panel |
| `/budget` | `?move=1` | opens the move dialog |
| `/import` | `?batch={id}` | resumes a live draft |
| `/rules` | `?from={bank label}` | opens a new rule seeded from that label |

**Locale.** Paraglide is wired with `fr` as the base locale, but the UI strings are hardcoded French.

---

## 2. Shell & shared frame

**Desktop (`lg`+): `AppRail`.** The left rail holds:
- the logo;
- the bell with an unread count, which opens `NotificationsPanel`;
- a "Rechercher… ⌘K" button, which opens `CommandPalette`;
- the nav from `lib/nav.ts`: Accueil, Budget, Transactions, Importer, Comptes, Échéances, Objectifs, Rapports;
- an import-draft badge;
- **budgeted-account balances** and a *Tous les comptes* link;
- Réglages, the user's initials, the theme toggle and logout.

**Mobile: `MobileHeader` + `MobileTabs`.**
- The header has the logo, search and the bell.
- The tabs are Accueil / Budget / **+** (→ `/transactions?new=1`) / Transactions / Plus.
- *Plus* opens `MoreSheet` with the remaining sections, settings and logout.
- `main` carries `pb-28` to clear the tabs.

**Shell state** (`lib/state/shell.svelte.ts`):
- `accounts` (active), `unreadCount`, the overlay flags, and `importDraft`.
- The draft is persisted in `localStorage` under `solde.importDraft`, as `{batchId, accountName, rows, expiresAt}`.
- Pages call `shell.refreshAccounts()` after any write that moves a balance.
- Unread notifications are re-read on every navigation.

**Guard** (`(app)/+layout.svelte`):
- `auth.refresh()` runs first; with no session the user goes to `/login`.
- After that, `shell.refresh()`.
- With **no active account**, the user goes to `/welcome`. That route renders without the rail or tabs.

**Global shortcuts.** These are ignored while typing or while a dialog is open, except ⌘K.

| Key | Action |
|-----|--------|
| ⌘/Ctrl K | toggle the palette |
| `N` | new transaction |
| `I` | import |
| `M` | move money |
| `/` | focus the page's list search (event `solde:focus-search`) |
| `?` | open the palette |
| `G` then a letter | go to a section: `h` home, `b` budget, `t` transactions, `i` import, `a` accounts, `e` échéances, `o` objectifs, `r` rapports, `s` settings |

**`CommandPalette`:**
- `GET /search?q&limit=5` (debounced), grouped as Enveloppes / Comptes / Bénéficiaires / Transactions;
- then actions and pages;
- arrow keys and Enter to choose.

**`NotificationsPanel`:**
- *Non lues* / *Toutes* tabs;
- read, read-all and dismiss;
- copy from `lib/insights.ts` `notificationMessage`, which holds the French per kind; the server sends figures only.

**Page frame:** `components/page/PageHeader` and `SubNav`.
- **Budget tabs:** Mois / Catégories / Étiquettes / Objectifs (`features/budget/tabs.ts`).
- **Transactions tabs:** Registre / Bénéficiaires / Règles (`features/transactions/tabs.ts`).

**Shared components** (`lib/components/`):
- money: `Amount`, `MoneyPill`, `MoneyInput`;
- state: `StatePill`, `StatusBadge`, `EnvelopeBar`;
- dates: `DatePicker`, `DateRangePicker`;
- charts: `TrendChart`, `DonutChart`, `DivergingBarChart`, `chart-slices.ts`;
- `EditableNameList` (étiquettes) and `Logo`.

**Primitives** (`lib/components/ui/`, shadcn-svelte): AlertDialog, Badge, Button, Calendar, Card, Checkbox, Dialog, Input, Label, Popover, RangeCalendar, Select, Separator, Sheet, Switch, Table.

**Shared modules:**
- `lib/money.ts`, `lib/date.ts` (incl. `todayIso`), `lib/envelope.ts`;
- `lib/insights.ts` (`insightMessage`, `notificationMessage`);
- `lib/nav.ts`;
- `lib/api/client.ts` (`errorMessage`, `errorCode`).

---

## 3. Feature modules (`src/lib/features/`)

```
accounts/      AccountForm, AdjustmentDialog, LoanCard, DebtPayoffCard, ValuationsCard,
               FlowsCard, ReconciliationsCard, schema
budget/        EnvelopeTable, EnvelopePanel, MoveMoneyDialog, CategoryForm, tabs, schema
dashboard/     NetWorthChart, CashFlowChart, SpendingChart, TrendsCard, BudgetPerformanceCard
               (used by /reports; the folder name predates the redesign)
goals/         GoalCard (+ monthsLeft / monthlyNeed / pacing), GoalForm, schema
import/        ImportUpload, ColumnMapping, ImportReview, schema
rules/         RuleForm, schema
schedules/     UpcomingBills, RecurringSuggestions, SubscriptionsList, ScheduleForm, schema
settings/      InviteUserDialog, schema
transactions/  TransactionTable, TransactionFilters, TransactionForm, TransferForm,
               BulkStatusBar, AttachmentsField, filters, tabs, schema
```

- Each domain's `schema.ts` holds its Zod form schema plus the French enum labels.
- Every page owns its own `$state` and fetches on mount; there is no client-side query cache.

---

## 4. Per-page layout

Each page is described top to bottom.
- Money renders through `Amount` / `MoneyPill`.
- A liability's balance is never orange (design system §1).
- Every destructive action goes through an `AlertDialog`.

### Accueil (`/`)
- **Header.** The date as eyebrow, "Accueil", and the actions *Importer un relevé* and *Nouvelle transaction* `N`.
- **Hero (inverse): Reste à dépenser ce mois-ci.** The forecast's `safe_to_spend`.
  - Below it: "dont X pour le quotidien" (what is available in non-rollover leaf envelopes) and a per-day figure for the days left.
  - A breakdown follows: comptes budgétés, factures d'ici la fin du mois, revenus attendus (non comptés).
- **À traiter**, one actionable row each:
  - the open import draft;
  - overspent envelopes (→ cover);
  - bills due within 7 days;
  - budgeted accounts not reconciled for more than 31 days.
- **Patrimoine.** Valeur nette with its change since the first non-zero point, plus Argent réel, linking to Rapports.
- **Solde prévu, 90 jours.** `TrendChart` of the forecast with the low point and the projected end balance. It shows "Négatif dès le …" when `first_negative_date` is set.
- **À venir.** Upcoming occurrences (`/schedules/upcoming`).
- **Observations du mois.** `GET /reports/insights` rendered by `insightMessage`, each with its action link and *Ignorer* (`POST /reports/insights/{id}/dismiss`).
- **Dernières transactions.**
- **Data:** `/reports/forecast`, `/budget/{month}`, `/schedules/upcoming`, `/reports/net-worth`, `/reports/insights`, `/transactions`, `/categories`, `/payees`.

### Bienvenue (`/welcome`), the first run
- **Frame.** No shell. The heading is "Bienvenue, {prénom}." with a two-step indicator (*Vos comptes*, *Vos enveloppes*).
- **Account form.**
  - A kind picker with four option cards: Compte courant, Épargne, Carte de crédit, Espèces.
  - Nom, prefilled from the kind until the user types.
  - *Solde aujourd'hui* (*Montant dû aujourd'hui* for a card). `POST /accounts` with `opening_date = today` and `on_budget = true`. A card is `is_liability` and its amount is stored negative.
  - Loans and investments are deferred to Comptes, because they need terms or valuations.
- **Created accounts** are listed with *À affecter dans le budget* = their sum, which is exactly the budget's first Ready-to-Assign (conservation).
- **Resuming.** A reload resumes from `shell.accounts`.
- **Step 2: *Vos enveloppes sont prêtes*.**
  - The default category tree is seeded on user creation, so there is nothing to choose. The step shows the counts and group chips.
  - Actions: *Importer un relevé* and *Affecter mon argent* (→ `/budget`), plus *Revoir les catégories d'abord*.
- **Data:** `POST /accounts`, `GET /categories`.

### Budget, Mois (`/budget`)
- **Header.** Budget tabs and a month stepper with "n jours restants".
- **Hero (inverse): À affecter.**
  - Hints: *à répartir* / *budget équilibré* / *trop affecté*.
  - Actions: *Répartir…* (the move dialog from À affecter, with suggestions) and *Déplacer de l'argent*.
- **Reste à dépenser card.** Revenus / Affecté / Dépensé, then a **reste par groupe** bar with a legend. A "Hors répartition" line appears when overspent groups make the slices fall short of the total.
- **Overspend banner** (outlined orange) for the worst envelope. It gives one-click cover buttons; `coverFrom` prefers a sibling envelope with money, then À affecter.
- **`EnvelopeTable`.**
  - Filter pills (Toutes / À surveiller / Dépassées, with counts) and *Trier par reste croissant*.
  - Groups are collapsible and show subtree totals.
  - Row columns:
    - the name with its `StatePill`;
    - `EnvelopeBar`, with the today tick;
    - an **Affecté** `MoneyInput` that commits on blur or Enter (`PUT …/categories/{id}`);
    - Dépensé;
    - Reste as a `MoneyPill`.
  - Clicking a row selects it.
  - On mobile the table becomes per-group cards.
- **`EnvelopePanel`** (sticky, right). It shows:
  - six months of history (`GET /budget/{month}/categories/{id}/history?months=6`) as SVG bars;
  - a suggested amount with *Utiliser*;
  - recent transactions;
  - the Report (rollover) switch (`PATCH /categories/{id}`).
- **`MoveMoneyDialog`.**
  - Choose a source and a destination; the source can be **À affecter** (`READY_TO_ASSIGN`).
  - It has quick-amount chips and a before → after preview.
  - From À affecter it sends `PUT assigned + amount`; between envelopes it sends `POST …/move`. Neither touches an account.
- Every write re-renders from the month view the API returns.

### Catégories (`/budget/categories`)
- **Layout.** Budget tabs, an *Afficher les archivées* switch, and sections in the order **Dépenses**, then **Revenus**.
- **Group cards.**
  - Each has *+ Sous-catégorie* and a **⋯ menu**: Modifier, Monter / Descendre (`POST /categories/reorder {ids}`), *Fusionner dans…* (`POST /categories/{target}/merge {source_category_ids}`), exclude-from-budget, and Archiver.
  - Child rows carry a Report switch and the same menu.
  - System categories (`system_kind`, e.g. the adjustment category) show a lock badge and no destructive actions.
- **`CategoryForm`** dialog.

### Étiquettes (`/budget/tags`)
Budget tabs plus `EditableNameList`: inline rename, and delete behind a confirm that names the cascade.

### Objectifs (`/goals`)
- **Summary card:** total saved over total targets, and the monthly need.
- **Tabs:** Actifs / Atteints / Archivés.
- **`GoalCard`:**
  - progress, months left and monthly need;
  - a pacing pill;
  - *Provisionner*, which opens `MoveMoneyDialog` into the goal's category with suggestions;
  - a ⋯ menu: atteint / réactiver / archiver / supprimer.
- **Rule.** Funding moves budget money, never account money.

### Transactions, Registre (`/transactions`)
- **Header.** Transactions tabs, plus *Nouveau virement* and *Nouvelle transaction* `N`.
- **Saved-search chips.** *Tout* plus each saved search, removable (`GET/POST/DELETE /saved-searches`). *Enregistrer la recherche* opens a name dialog.
- **`TransactionFilters`.**
  - The search box is focused by `/`.
  - Selects: Compte, Catégorie, Type, Statut, Étiquette, Bénéficiaire.
  - A Montant popover with signed min/max, the Période `DateRangePicker`, and a *Ventilées* toggle.
  - Active filters show as removable chips with *Tout effacer*.
  - Below `sm` the selects fold behind *Filtres · n*.
  - Every field round-trips through the URL.
- **Summary line:** count · sorties · entrées · sort.
- **`TransactionTable`.**
  - The grid template is an inline `style`, because the column set varies.
  - Columns: checkbox, date, payee (or label) with the bank label under it, account, category or *Ventilée (n)* with split lines beneath, tags, amount, and a status chip that cycles on click.
  - Under a category filter, a split row shows that category's share ("-80,00 € sur -132,00 €"), and the page, selection and day totals and the amount sort use the share, so the list adds up to the envelope.
  - Attachment and schedule icons appear on the row.
  - Transfers are ink, labelled *Virement* with the counterpart account.
  - On mobile it becomes cards grouped by day, each day with its total.
- **`BulkStatusBar`** appears on selection:
  - count and total;
  - the three statuses, Catégorie and Étiquette (add/remove) — `PATCH /transactions`;
  - Supprimer (`POST /transactions/bulk-delete`);
  - a clear-selection button.
- **`TransactionForm`** (right Sheet, `sm:max-w-lg`):
  - Type, Compte, Date, Montant;
  - the split editor, Catégorie, Bénéficiaire, Note, Tags;
  - Statut as a radio group;
  - **Pièces jointes** (`AttachmentsField`: list / upload as multipart / delete / open);
  - the bank-label block, linking to `/rules?from=`.
  - A `RECONCILED` row opens **locked**.
  - Footer: Supprimer / Dupliquer / Annuler / Enregistrer.
- **`TransferForm`** sheet: Depuis / Vers, Montant, Date, Note.
  - Opening a transfer leg, on this register or on an account page, fetches `GET /transfers/{group}` and edits the pair with `PATCH`.
  - A transfer with a reconciled leg (`locked`) opens read-only.
  - Footer: Supprimer (both legs, after a confirmation) / Annuler / Enregistrer.
- **Data:** `/transactions` (+ `/{id}`, bulk), `/saved-searches`, `/accounts`, `/categories`, `/tags`, `/payees`.

### Bénéficiaires (`/transactions/payees`)
- **Table columns:**
  - a checkbox;
  - an inline-renamed name;
  - **default category** (a select, `PATCH default_category_id`);
  - `transaction_count`;
  - `last_used`.
- **Alias expander per payee** (`GET/POST/DELETE /payees/{id}/aliases`):
  - match type CONTAINS / EXACT;
  - source labels: manual, from a merge, or from import;
  - a preview of the normalised text, using the same normalisation as the server.
- **Merge.** Tick two or more → a bar with a *Conserver* picker → a confirm → `POST /payees/{id}/merge`. A merge seeds an alias from each merged-away name.

### Règles (`/rules`)
- **Layout.** Transactions tabs.
- **Rule list.** Each rule shows priority · name · Si … · Alors …, its `match_count`, and enable / edit / delete.
- **Retroactive apply:** *Simuler* (dry run), then *Appliquer* (`POST /rules/apply`).
- **`RuleForm`:**
  - conditions and actions;
  - a **live preview** of matching transactions (`POST /rules/preview`, debounced);
  - `seedDescription` from `?from=`.

### Importer (`/import`): staged, one route
- **Stepper:** *Fichier & colonnes* → *À valider* → *Terminé*.
- **Upload** (`ImportUpload`):
  - **Choosing the file.** A destination-account select (`#import-account`) and a drop zone. A chosen file runs `POST /imports/inspect`, which gives the detected format, sample rows and a `ColumnMapping` panel (skipped for OFX).
  - **Side column.** A *Reprendre* card for a live draft, and *Derniers imports* with undo on every batch.
  - **Next step.** *Analyser le fichier →* (`POST /imports`). The draft is remembered in the shell and the URL gets `?batch=`.
- **Review** (`ImportReview`):
  - **Tabs:** Tout / À vérifier / Avec suggestion / Sans catégorie / Doublons ignorés.
  - **Rows** carry the reason for each match:
    - `EXTERNAL_ID`;
    - `FINGERPRINT`;
    - `FUZZY`, showing the matched existing transaction;
    - `REPEATED_IN_FILE`.
  - **Category source** is explained per row: rule, payee default, or none.
  - **Actions:** Importer / Ignorer / Fusionner (reconcile with the matched existing row).
  - **Keyboard:** J/K to move; I, X and F for import, skip and merge.
  - **Detail panel:** payee, category, and the envelope impact against the current month.
  - **Footer:** *Abandonner* and *Confirmer l'import (n)* (`POST /imports/{id}/commit`). Nothing is written before commit.
- **Resume.** `?batch=` resumes through `GET /imports/{id}`. An expired draft clears itself with a note.
- **Done.** Counts, *Voir le budget*, *Importer un autre fichier*, and *Annuler cet import* (one-shot undo, `DELETE /imports/{id}`).

### Comptes (`/accounts`)
- **Header.** Actifs / Archivés / Tous tabs and *Nouveau compte*.
- **Hero: Valeur nette**, with Argent réel and a composition bar (budgeted / off-budget / debts) and a `TrendChart` of net worth.
- **Account groups:** *Budgétés*, *Suivis hors budget* and *Archivés*. Each row has:
  - the type icon and name;
  - a status line: "rapproché le …" / "jamais rapproché" / "n en attente", and for a loan, "% remboursé" (from `GET /accounts/{id}/loan`);
  - the balance (ink for liabilities);
  - a ⋯ menu.
- **Data:** `/accounts`, `/accounts/{id}/loan`, `/reports/net-worth`, `PATCH /accounts/{id}`.

### Détail du compte (`/accounts/[id]`)
- **Header.** A back link and the name, with actions Modifier, *Ajustement de solde* (`AdjustmentDialog` → `POST /accounts/{id}/adjustments`), *Rapprocher avec un relevé*, and Archiver/Réactiver.
- **Balance cards.** Solde (inverse hero; says "valorisé le … + mouvements depuis" when a valuation exists), Pointé and Rapproché.
- **Register.** `TransactionTable` with `showRunningBalance` and without the account and tag columns, plus a search, a period filter and the bulk bar.
- **Side cards by type:**
  - **loan:** `LoanCard` (terms, remaining capital, end date, remaining interest, schedule) and `DebtPayoffCard` (`GET /reports/debt-payoff?strategy&extra`, compared with the `strategy = null` baseline);
  - **off-budget:** `ValuationsCard`;
  - **investment:** `FlowsCard` (`GET /accounts/{id}/flows`);
  - **every account:** `ReconciliationsCard` (history; undo the latest) and Informations.

### Rapprocher (`/accounts/[id]/reconcile`)
- **Setup.** Statement date and final balance → *Préparer* (`GET /accounts/{id}/reconcile`).
- **Equation strip:** relevé − pointé = écart.
- **Candidates.** Rows to tick; transfers show as "Virement" in ink.
- **Side panel:**
  - the remaining gap;
  - an adjustment offer when the gap won't close;
  - *Clôturer*, enabled only at a zero gap.
- **Rule.** The ledger's balance never moves; only statuses change.

### Échéances (`/schedules`)
- **Left column:**
  - `UpcomingBills`: *Confirmer* posts an occurrence. *Sauter* sets one aside, for when the import already brought it in. A skipped one shows a dashed *Sautée* badge and *Rétablir* through its month;
  - all schedules with pause, edit and delete.
- **Right column:**
  - `#detected` `RecurringSuggestions` (*Créer l'échéance* pre-fills `ScheduleForm` with a future `dtstart`; *Ignorer* has an undo);
  - `#subscriptions` `SubscriptionsList`, with a price-rise flag.

### Rapports (`/reports`)
- **Period control.** A preset segmented control (12 mois / Cette année / 24 mois / 5 ans) drives the trend reads.
- **Charts and cards:**
  - **`NetWorthChart`** (`#net-worth`):
    - toggles: *Valeur nette / Argent réel* and *Mois / Jour*;
    - point stepping;
    - A/B compare through `/reports/net-worth/compare`, listing the accounts that moved.
  - **`CashFlowChart`:** in vs out.
  - **`SpendingChart`:** a donut for one month, with its own stepper.
  - **`TrendsCard`:** with a Catégories / Bénéficiaires toggle.
  - **`BudgetPerformanceCard`.**

### Réglages (`/settings`)
- **Navigation.** Anchor chips at the top: Préférences, Notifications, Mon compte, Données & sauvegardes, Utilisateurs (admin).
- **Préférences:**
  - Thème, a segmented control: Clair / Sombre / Système (`mode-watcher` `setMode`);
  - Langue (Français, read-only);
  - Devise (EUR).
- **Notifications:**
  - a switch per `NotificationKind` (`disabled_kinds`);
  - *Prévenir les factures n jours avant* (`bill_due_days`);
  - `GET/PUT /notifications/preferences`, optimistic with rollback.
- **Mon compte:** nom affiché, plus the current and new password → `PATCH /auth/me`. The response replaces `auth.user`, so the rail updates.
- **Données & sauvegardes:**
  - export *CSV (archive zip)* / *JSON* (`GET /export`);
  - for admins, the last backup (`GET /system/backup`), or a prompt to run `just backup`, with the `just restore FICHIER` hint.
- **Utilisateurs** (admin):
  - the users table;
  - Inviter (`InviteUserDialog`, `POST /users`);
  - promote / demote and deactivate / reactivate (`PATCH /users/{id}`, with confirmation; the last-admin guard is server-side).

### Connexion (`/login`)
- **Layout.** Split screen. The left is an inverse brand panel (`lg`+ only); the right is the form: Email, Mot de passe and *Se connecter*. It lands on `/`.
- **Errors** are French by `errorCode`:
  - `TOO_MANY_REQUESTS` → "Trop de tentatives…";
  - anything else → "Email ou mot de passe incorrect.".

---

## 5. Known gaps

- **French strings are hardcoded.** The declared `en` locale renders nothing.
- **No table library.** Tables are CSS grids, and sorting is hand-rolled over the loaded window.
- **Static favicons still carry the v1 teal tile** (design system §2b).

### 5.1 Endpoints with no UI reaching them

Re-audited on **2026-11-08**. The audit diffs the operations in `lib/api/schema.d.ts` against every `api.VERB('/api/v1/…')` call site, plus raw `/api/v1/…` URLs.

**110 operations: 103 called through `api.*`, and 2 more by raw URL.** The two raw-URL ones are:
- `GET /reports/net-worth/compare`;
- the attachment download, opened as a link.

The `/transfers/{group}` trio (`GET` / `PATCH` / `DELETE`) is called from `TransferForm`'s edit flow, added 2026-10-27.

The remaining five:
- **Redundant by design**, because the SPA already holds the row: `GET /goals/{id}`, `GET /schedules/{id}`, and `POST /payees` (payees are get-or-create on every save).
- **Real gaps, both small:**
  - `DELETE /accounts/{id}/loan`: there is no "remove the loan terms" action in `LoanCard`.
  - `PATCH /saved-searches/{id}`: a saved search can be deleted and re-saved but not renamed in place.

**To repeat the audit:**
1. List the `paths` × methods in `schema.d.ts`.
2. Regex the `api.(GET|POST|PUT|PATCH|DELETE)(\s*'…'` call sites over `src`. The regex must match multi-line calls.
3. Separately grep for raw `'/api/v1/` strings.
