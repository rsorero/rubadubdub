# Handoff: continuing work on Rubadubdub

For a new Claude Code session picking this up. Read `CLAUDE.md` first: it has the deploy
steps, the checks to run before publishing, the code conventions and the secrets rules.
This file adds where things stand, what's open, and what tripped us up before.

## Where things stand (27 November 2026)

- **The app** is live as the owner's claude.ai artifact, titled **Rubadubdub**
  ("Stock, shop, cook"). Find it with `list_artifacts` query `Rubadubdub`, entry marked
  `mine`. It is shared only with its owner (`read: owner`). Its database holds the
  household's real pantry: never wipe or reseed it.
- **This repo** (public, AGPL-3.0) is the source of truth. History was squashed to one
  clean commit before it went public, so personal data never appears in it.
- **Product lookups** run as the owner's scheduled task **Rubadubdub product lookups**
  (find it with `list_triggers`), seven times a day. It reads `tools/lookup.py.txt` from
  the artifact, so republish `tools/lookup.py` whenever it changes.
- **Location** (city, usual shop) is the `settings/home` document, set on the Meals tab.
  It is never in code.
- **Live version:** artifact version 39 (28 December 2026), which matches `main` after #28,
  A dish on the Meals tab (name a dish, get its recipe and a shopping list to tick). Before
  that, #27 brought shopping list reordering (see "Reorder the shopping list" below), and `main` had
  everything up to #25, the Fresh herbs category (see "Product categories" below). Before
  that, #23 kept Claude calls within the per-request image limit (see "Image limit per Claude
  call" below), #21 brought product categories
  (issue #20), and #17 brought the Simple
  meals option, and #15 brought pack counting (#12),
  meal freshness (#13), sharing (#14) and who last edited (#15) on top of #11.
  On 8 December a deploy from `main` had removed sharing and meal freshness, because their
  branches had been deployed without a PR. So open a PR for whatever you deploy, and before
  deploying, check the live page against `main` and any open branches (see "Parallel sessions" below).

## What the app does

| Tab | What's there |
|---|---|
| Pantry | Stock grouped by shelf (fruit and veg, fridge, freezer, cupboard, drinks, household) or by category, a "Use soon" group for expired and soon-expiring items, +/− and Empty, search, a sort and filter sheet (category, shop, sort by name, use first or recently bought), item sheet with product details, purchase date, "View receipt" and expiry date (scan, enter, confirm) |
| Add | Receipt photo or text, product photos (expiry dates read from the same photos), barcode, by hand. Everything Claude reads is reviewed before it's added. Past receipts open in a viewer with the photo beside the lines |
| List | Shopping list grouped by shop, with shop filter pills; each entry can have its own shop (tap its name to change shop, amount or note). Last price and place bought; the count and estimated total are in the header |
| Meals | One meal (three ranked options) or several days from what's in stock, or A dish (name it, get its recipe and a tick list of what to buy; also opened by "Shop for a dish" on the List tab), options (servings, time or Simple, shopping, nutrition focus, kitchen equipment, notes, location), collapsible meal cards, nutrition per serving and per day, recipe, Tweak, Cooked it, favourites |
| History | Everything that happened (pantry, adding, list, meals), with search, kind, date, shop and item filters, and summaries of spend per month and shop, most bought items, meals cooked and waste. Entries from before logging started are rebuilt from receipts, plans, favourites and items |

Every tab has a line of figures in the header (Pantry: stock, low, use soon, value; Add:
receipts kept, spent this month; List: to buy, estimated; Meals: meals to cook,
favourites; History: see item 3), followed by the connection status. See backlog item 5.

Data model: `docs/data-model.md`. Lookup flow: `docs/lookup-task.md`. Setting up a new
copy: `docs/setup.md`.

## Design

The visual system is described in the comment at the top of the `<style>` block in
`app/index.html`:

- **Look:** a market stall. Leaf-green awning header (scalloped on phones), tomato for
  primary actions, butter for counts.
- **Type:** Instrument Sans throughout: condensed bold for titles, normal width for body text.
- **Shapes:** pills for toggles and steppers, 14 px radius for buttons and fields, 20 px
  and up for surfaces.
- **Phone first:**
  - item names get their own line;
  - controls sit in thumb reach;
  - shelf labels are sticky;
  - meal options are folded behind a summary line;
  - the nav is a bottom bar under 600 px.

Keep new screens in that system, check them at 390 px (and 320 px for wrapping), and in
dark mode.

## Open items

1. **Standalone version (no Claude login), proposed but not started.** The owner asked
   whether the app could run fully independently. The proposal:
   - Cloudflare Pages for hosting;
   - Supabase for the database, email-link sign-in and per-household row-level security;
   - a Cloudflare Worker holding an Anthropic API key, which calls Claude and also does
     product lookups directly, so the scheduled task isn't needed.

   The owner hasn't said go yet. Next steps if they do:
   - Check current Claude API prices and estimate monthly cost.
   - Plan the schema, the Worker and the data migration.
   - The owner creates the accounts and keys and pastes secrets themselves. Never handle
     keys for them.
2. **Lookup task prompt** updated on 27 November 2026 at the owner's request to the text in
   `docs/lookup-task.md` (new name, more barcode databases, web search fallback, non-food
   items, network errors left pending). Keep the two in step when either changes.
3. **Unresolved: no camera in the Claude phone app (Android), parked by the owner on
   27 November 2026.** Every photo button (Barcode, Scan barcode, Scan for expiry, the receipt,
   and "Take a photo" in Product photos) opens only the photo gallery. What we tried:
   - Version 19 and earlier: inputs with `capture="environment"`. Tapping them did nothing.
   - Version 23: `capture` removed. The buttons work but open only the gallery; the Claude
     app's file picker offers no camera.
   - Version 24: a live in-page camera (`camOpen()`, `getUserMedia`), with a fallback to the file
     picker when the camera isn't allowed. On the phone the owner still gets only the gallery
     and didn't report the camera view or the "camera isn't available" message. So `liveOK()`
     is probably false there (the frame's permissions policy doesn't allow `camera`, or
     `pm-nocam` was set by an earlier refusal), and the tap goes straight to the picker.
   - Not checked: Android Settings → Apps → Claude → Permissions → Camera; the app in a phone
     browser (Chrome on claude.ai), where `capture` and the live camera should both work.

   Next time: first find out which case it is on the phone. A small debug line on the Add tab
   could show `liveOK()`, the permissions-policy answer and `pm-nocam`. If the artifact frame
   doesn't allow the camera, it's a claude.ai limit: suggest the browser, or take photos with
   the phone camera first and pick them from the gallery. Also check with the owner whether the
   barcode scan that worked early on 27 November was in a browser.
4. **Limits for other households.**
   - Prices show in euros.
   - Name-based product lookups search only Mercadona's Spanish online shop. Barcode
     lookups use Open Food Facts and work anywhere.
5. **Push notifications, parked by the owner on 1 December 2026.** Wanted: daily reminders
   to use the app, and a channel for other notifications later. Details in
   [rsorero/rubadubdub#9](https://github.com/rsorero/rubadubdub/issues/9).
   - The artifact can't send browser push itself. Browsers don't let pages in another site's
     frame ask for notification permission, the frame can't install a service worker, and
     the CSP blocks outside servers.
   - Three routes were offered:
     - Claude app notifications from a daily scheduled task. Only the owner gets them.
     - A Web Push companion page with its own server. Every household phone can
       subscribe, but tapping through still opens the app inside claude.ai.
     - The standalone version (item 1) with Web Push built in. The only route that also
       removes the claude.ai toolbar, which the owner asked about.
   - Still to decide: which route, what the reminder covers, and what time it goes out.

## Backlog

Requested by the owner on 26 November 2026, in their order. Each item needs the usual
checks, a smoke-test check, screenshots at 390 px, and a deploy.

### 1. Choose a nicer font (done, 27 November 2026)

- Compared three Google Fonts pairings against Fraunces + Rethink Sans in the real app.
  The owner chose **Instrument Sans** for everything: titles condensed bold
  (`font-stretch:85%`), body text at normal width. It is the lightest to load (about 55 KB).
- Google Fonts do load inside the claude.ai artifact (seen on the live page), so no
  self-hosted fonts are needed.
- Its spaces are narrow, so small secondary text gets `word-spacing:.12em` (the rule after
  the `h1,h2` font rules) to keep "Shop · €1.00" readable.

### 2. Show the shopping list total in the heading (done, 27 November 2026)

- On the List tab the header shows "N to buy" and "≈ €X estimated" for the whole list
  (`render()`, using `sumS()`), plus "Shared live" when online, whatever shop filter is on.
  The separate estimate card is gone; the price note, the count without a price and the
  in-basket estimate are one quiet line (`.listnote`) under the list. Pantry keeps its
  stats. (Add and Meals hid theirs at first; item 5 gave them their own.)

### 3. History tab (done, deployed 27 November 2026)

Built on branch `claude/tender-shannon-wpk5o1`, tried by the owner on a private preview copy
(test data only, no capabilities; deleted after approval), merged with main (#3, the header
figures and connection indicator) and deployed with the Artifact tool. Capabilities unchanged;
`tools/lookup.py.txt` untouched. Logging starts from this deploy, so everything earlier shows as
"Before history".

- **The owner's choices:** a fifth tab; every kind of event; summaries for spend per month,
  spend per shop, most bought items, and meals cooked and waste; keep 12 months, max 3000
  events.
- **Event log:** `history/{id}`, written by `logEv(kind, {...})` at the call sites that matter,
  never inside `put`/`del`. Undo calls `unlog(id)`. Kinds and fields are in
  `docs/data-model.md`. `settings/history.started` records when logging began.
- **Before logging:** `hRebuilt()` rebuilds entries in the browser from receipts, plans, favourites
  and items, marked "Before history", never written. It skips anything a logged event already
  covers, so nothing shows twice.
- **Pantry Save button (owner's request):** +, − and Empty no longer save straight away. They
  change the screen (`PEND`, kept in `localStorage` `pm-pend`), a bar above the nav offers
  Save or Discard, and leaving the tab reminds you. Save writes one `amount` or `used` event per
  item. Other places that change amounts (Cooked it, receipts, the barcode "Add 1") still save at
  once; the owner confirmed Cooked it stays that way. **This changes how the Pantry is used:** other household members see the new amounts
  only after Save.
- **Tab:** search (`#hq`), kind pills (multi), date pills (This month, Last month, Last 3 months,
  This year, Pick dates), shop pills (multi, shown with two or more shops), and an item filter
  set from an event's sheet ("Only this item"; it also matches receipts and cooked meals that used
  the item). A summary card on top uses the date and shop filters; it starts folded and remembers whether it was opened (`pm-hsum`). Events are grouped by
  day; tapping one opens a sheet with links to the receipt, item or plan.
- **Header:** like the other tabs, History has its own figures: things recorded this month and
  receipt spend this year.
- **Smoke checks:** "unsaved pantry changes", "history log" and "history tab" in
  `tests/smoke.py`. Screenshots `7-savebar`, `8-history*`.

### 5. List amounts, list review on receipts, receipts correcting hand-added stock (done, 27 November 2026)

- List entries have a number and a unit (`qty`, `unit`) instead of free text; the add and
  entry sheets have Amount, Unit and Note. The entry sheet shows when it was added.
- Receipts no longer silently clear the list. The receipt (and product photo) review has a
  "Shopping list" section that suggests which entries were bought; the user confirms.
- Stock added without a receipt is marked `provisional`; a later receipt replaces it with
  what was really bought. Details in `docs/data-model.md`.

### 4. Filter the shopping list by shop (done, 27 November 2026)

- **The owner's rule:** a shop on a list entry means "buy it there", and only the user sets
  it. Without one the entry is for **anywhere**, even if the item was last bought at a
  particular shop, and can be ticked off wherever it's bought. The last shop and price
  still show on the entry and feed the estimate. "Banana" at Mercadona and "Banana"
  anywhere are two separate entries; the shop is an attribute, never part of the name.
- Optional `store` on `shopping/{id}` (see `docs/data-model.md`); `shopOf(entry)` is just
  that. Grouping ("At Corner shop", "Anywhere") uses it.
- **Adding:** one search bar (`#sq`, styled like the Pantry search) both filters the list and
  suggests things to add (`renderAdd()`, `#sadd`): matching pantry items, plus the typed
  text as something new. Tapping one (or Enter for the first) opens `openAdd()`, a sheet
  with shop chips, amount and note. Escape clears the search.
- **Shop chips** (`shopPick()`, `wireShopPick()`, `shopRead()`): Anywhere (default), each
  known shop, and "+ New shop" with a text box. Typed names take the spelling of a known
  shop (`canonStore()`). The entry sheet (`openEntry()`, tap an entry's name) uses the same
  chips; moving an entry onto one that already exists combines the two.
- **Shop filter** (`#sfilt`, `listF` is a Set): pick any number of shops; tapping a chosen
  one again removes it, All clears. Anywhere entries show under every choice. "Clear
  ticked" and "Put ticked in pantry" act on the ticked entries shown. Pills hide with fewer
  than two shops.
- `addToList()` merges only into an entry for the same shop. `clearFromList(item, shop)`
  clears the anywhere entry and that shop's entry.
- **One design across screens** (owner's request): every shop choice uses the same chips,
  from the "shop chips" section near the top of the script: the List tab's add and entry
  sheets (none = "Anywhere"), and Add by hand, Edit item, the barcode sheet and the receipt
  and photo review (none = "Not recorded"). The browser's own suggestion list (`datalist`)
  is gone. The Add-by-hand name suggestions (`ac()`, `.acl`) use the same rows as the List
  tab's "Add to the list" suggestions.

### 5. Header the same on every tab, and a real connection status (done, 27 November 2026)

Raised by the owner from screenshots; [rsorero/rubadubdub#3](https://github.com/rsorero/rubadubdub/pull/3),
first deployed as artifact version 15; the History deploy (item 3) carries it forward.

- **Same height on every tab.** The header jumped because Add and Meals hid the figures
  line. The owner preferred keeping the space over removing it, so each tab now has its own
  figures (`render()`): Add shows receipts kept and spent this month (receipt `total`s
  dated this month), Meals shows uncooked meals across all plans and the number of
  favourites. `.stats` has a `min-height` on wide screens. On phones the line never wraps:
  it scrolls sideways with a faded right edge.
- **No orange ring on a tapped tab.** It was the `:focus-visible` outline staying on the
  tab link after a click. Tab links now blur after a pointer click (`e.detail` is 0 for
  keyboard), and their keyboard ring is green (`--leaf2`) instead of tomato.
- **Connection status** (`liveState()`). It used to say "Shared live" whenever the db
  capability existed at startup and never changed. Now:
  - *Connecting…* (hollow dot) until every collection has had a snapshot from the server;
  - *Offline* (red) when `navigator.onLine` is false, when a loaded collection's latest
    snapshot is `fromCache` (`stale`), or after a listener error (`lost`; the banner still
    says to reopen the page);
  - *View only* (grey) when `RO`;
  - *Shared live* (yellow) otherwise; nothing when there's no db (the local-only banner
    covers that).

  On phones it comes first in the figures line so it isn't scrolled out of view.
- **Tests:** the smoke test checks the header height on every tab (five since History) at 1000
  and 390 px
  (screenshots `0-header-<width>-<tab>.png`), the Add and Meals figures, and every
  connection state, using a second page with a fake db whose snapshots the test sends by
  hand (`__send(fromCache)`).

### 6. Meals: ranked options, collapsible cards, button-style Recipe (done, deployed 27 November 2026)

Raised by the owner from phone screenshots; [rsorero/rubadubdub#7](https://github.com/rsorero/rubadubdub/pull/7),
first live in artifact version 21, carried forward in 22.

- **Three options for one meal.** "One meal" asks Claude for `NOPT` (3) alternatives, ranked
  best first by expiring items, little to buy, nutrition focus and time. Each meal has `rank`
  and `why` (one line on the ranking); the plan has `opts: true`. The top one is labelled
  "Best match". Details in `docs/data-model.md`.
  - An options plan counts as one meal to cook in the header until one option is cooked
    (`toCookIn()`).
  - Tweaking an option never adjusts the others, and keeps its rank and reason.
  - Several-days plans are unchanged: one meal per slot.
- **Collapsible meal cards.** Every meal (both modes) is `article.mcard > details.mc`. The
  summary shows the tag, time, servings, star, title and one line of facts (rank, kcal,
  "N to buy" or "All in your kitchen"). A newly shown plan opens its first meal still to cook
  (`#pout` `data-pid` marks the plan last opened). After that `keepOpen()` keeps the user's
  choice. The star sits in the summary, so the `#pout` click handler calls `preventDefault()`
  for buttons there.
- **Recipe and Nutrition details** are `details.m` rows with a border and a chevron, contents
  in `.mb`. Recipe comes first. `details.m` is also used by "Paste receipt text instead" on
  the Add tab, which picks up the same look.
- **Spacing:** `#pout` gets a gap and a divider under "Suggest meals". Sections inside a card are
  `.msec` with a hairline, and the action row has its own divider.
- **Smoke checks:** the "meal options" block (fixture `tests/fixtures/options.json`, chosen
  when the prompt contains "different options for one"). Screenshot `5a-options.png`. The
  multi-day header check expects 4: 3 meals plus 1 for the options plan.

### 7. Meals: freshness in the plan prompts (done, deployed 1 December 2026, artifact version 25)

- **Inventory order and fields.** `invLines()` (used by the plan, options and Tweak prompts)
  sorts with `byFreshness()`: dated items soonest first (expired at the top), then undated ones,
  longest in the kitchen first. Each line gives `expires DATE (in N days)` or
  `EXPIRED N days ago (DATE, printed "...")` (`expTxt()`), and `bought N days ago` from
  `it.bought || it.added` (`boughtOn()`). The header is `INVHEAD`.
- **Rules** (in `RULES`, so Tweak follows them too): use what expires soonest and put it on a day
  before its date; for undated items estimate shelf life from kind, storage and purchase date
  (rough table in the prompt); never use expired meat, fish, eggs, dairy, ready meals, fresh food
  or use-by items; a shelf-stable best-before item may be used, but the summary has to say so.
  The old "most perishable first" rule is folded into these.
- **Meal cards** flag an ingredient that is expired, or due today or tomorrow, on its chip
  ("· expired" in red, "· use today", "· use in 1 day"), worked out when the card is drawn.
- **Caveat:** `bought` is reset on every restock, so "bought N days ago" can understate the age
  of older stock in the same item. The prompt warns Claude of this.
- **Smoke checks:** the "meal plan" block makes the sea bream expired and the potatoes bought
  12 days ago, then checks order, wording, rules and the chip. Screenshot `5c-plan-expired.png`.

## Counting what's inside packs (deployed 8 December 2026)

The owner asked to tell apart what's bought (a pack, with its price) from what's inside (pieces or
grams, for recipes). Their choices: one pantry item can hold packs of **different sizes**, each with
its own price and shop; the value counts packs (`left ÷ n × price`), so moving pieces around never
changes what a pack is worth.

- Fields `pack` and `packs` on items, described in `docs/data-model.md` ("Items counted in packs").
  Items without them work as before, so the live data needs no change.
- One set of helpers in the "packs" section of the script (`withQty`, `addPacks`, `addStock`,
  `toPacks`, `fromPacks`, `valOf`, `perU`) is used by every place that changes stock.
- Turned on per item in Edit item; the item page lists its packs; tapping one (pencil) edits it. The toggle is "Count contents".
- Tried by the owner on a private preview copy (test data, no capabilities), then deployed. Not
  yet: reading the pack count from product photos.
- Smoke checks: the "packs" block. Screenshots `9a`–`9f`.

## Simple meals (deployed 11 December 2026, PR #17)

The owner asked for a "Simple" choice beside the time limits: a super simple recipe with few
ingredients that is easy and fast to make, like eggs on toast. It's about effort, not portion
size (that's what the Snack slot is for).

- `<option value="simple">` in `#ptime`. `genPlan()` reads it as `simple` (no minute limit) and
  adds the `SIMPLE` rule (defined after `RULES`) to the prompt: at most about 5 ingredients
  besides salt, pepper and oil, 2 to 4 steps (replacing the 3 to 7 in `RULES`), one pan or none,
  about 15 minutes, a normal portion.
- The saved preference `pm-plan.ptime` is `"simple"` or a number of minutes. Plans made with it
  store `simple: true`, show "Simple" in their summary line, and Tweak adds the same rule.
- Favourites are still offered with their own recipes, so a favourite that isn't simple can
  appear in a Simple plan.
- Not yet checked: real recipes from Claude with Simple on (the smoke test uses fixture replies).
- Smoke checks: the "simple meals" block and a line in "tweak". Screenshots `5d`, `5e`.

## Product categories (deployed 16 December 2026, PR #21, issue #20)

The owner asked for category tags (Spices, Canned, Fruit, Veg, Pastry…) to filter and sort the
Pantry by, not only by where things are kept. Plan and open questions in
[rsorero/rubadubdub#20](https://github.com/rsorero/rubadubdub/issues/20); nobody had answered them
when this was built, so it follows the recommendations there:

- **One category per item** (`items.cat`), from a fixed list of 20 plus the household's own
  (`x:Name`, added with "New category…" in Edit item, the by-hand form or the barcode sheet). Data
  details in `docs/data-model.md`.
- **Pantry:** a toggle *Where it's kept* / *Category* (remembered per device in `pm-pgroup`, starts on
  *Where it's kept*) and a *Filter* button with a count. It opens a "Sort and filter" sheet: sort each
  group by Name, Use first (expiry, soonest first) or Recently bought (`pm-psort`), a multi-select
  category filter (including "Not sorted") and a multi-select shop filter (this replaces the old
  single-choice store pills, `#pfilt`). What's on shows as removable chips under the bar (`#pact`).
  Filters themselves aren't remembered. Each row's small text names the other grouping
  ("Cupboard · …" in the category view, "Spices and dried herbs · …" in the place view).
- **Fresh herbs** (`fresh`) was split from "Herbs and spices" at the owner's request on
  17 December 2026; that category became "Spices and dried herbs", keeping its key `herbs`.
  A herb's name alone (coriander, basil…) is guessed as fresh, with "dried", "ground" or
  "flakes" as the spice. Items sorted before the split stay under the spices until moved.
  Deployed with PR #25; the owner's two fresh herbs sorted before the split (Coriander,
  Cilantro) were then moved to `fresh` with `db_write` (merge, `ifVersion`).
- **Sorting existing items:** while any item has no category, the category view starts with "N items
  have no category yet" and a *Sort into categories* button (also in the filter sheet), see
  `sortCats()`.
- **Not done yet (from the issue's "later"):** the shopping list sorted by category within a shop,
  History summaries by category, and categories in the meal prompts. The lookup task doesn't set
  categories.
- Not yet checked: real categories from Claude (the smoke test uses fixture replies, `cats.json`).
- Smoke checks: "categories", "sort and filter", "category on an item", and lines in product photos,
  receipts and by hand. Screenshots `10a`–`10g`.

## Barcode then photo (fixed 27 November 2026, artifact version 19)

- A product photo of something added the same day (for example scanned by barcode a minute earlier)
  now offers "Replaces the 1 pc added with its barcode", ticked by default, so it isn't counted twice
  (`provOf()` allows photos when the provisional stock is from the same day).
- An item still called "New product 1234" (`autoName`) takes the name read from the pack or receipt
  when a line matches it, and its lookup is asked again under that name.
- The item sheet says when a pending lookup was asked and that runs happen a few times a day.
- `tools/lookup.py ean` no longer reports "not found" when Open Food Facts can't be reached: it
  prints `error` (with `notFound`, so the older task prompt doesn't save it) and exits 2.
  The task prompt leaves such requests pending.

## Image limit per Claude call (17 December 2026, PR #23)

- Claude calls from the page take at most `limits().images.maxCount` images (4 today).
  `limits().images` is an object `{maxCount, maxInputBytes, mediaTypes}`, not a number.
- A receipt photo used to be cut into up to 8 overlapping slices, so one long receipt was
  refused with "at most 4 images per call". `sliceImage(file, max)` now makes at most
  `imgMax(lim)` slices (4 when the view doesn't say, never more than 8): a very long receipt
  gets taller slices instead, so its end is no longer dropped.
- The product photo tray (`PH_MAX`) holds 4, and `readPhotos` sends at most `imgMax(lim)`.
- `aiErr` has a message for `image_rejected`.
- The platform downsizes each image to about 1.2 megapixels, so taller slices lose some
  resolution. If very long receipts read badly, the next step is several calls of up to
  `maxCount` slices each, with the lines merged.
- Smoke check "long receipt photo": the fake Claude refuses more than 4 images, and an
  800 × 12000 px receipt must go through as at most 4 slices.

## More lookup sources and a camera tray (27 November 2026, artifact version 22)

- `lookup.py ean` tries Open Food Facts, then Open Products Facts, Open Beauty Facts, Open Pet
  Food Facts and UPCitemdb. A product found in the products or beauty database gets `food: false`.
  Then the task can web-search the barcode (`match: "web"`: name, brand and size only).
- Product photos open a tray sheet (`openTray()`): "Take a photo" (camera input, one shot each)
  and "From gallery" (several), up to 6, then "Read N photos". (Up to 4 since #23.)
- Merged branch `claude/recipe-ui-spacing-collapsible-r05n9w` (meal options), which another
  session had deployed as version 21.
- Fixed in version 23: in the Claude phone app, tapping a file input with `capture="environment"`
  (Barcode, Scan barcode, Scan for expiry, Take a photo) did nothing. No input uses `capture` now;
  the phone asks camera or files instead. Smoke check "no file input forces the camera".
- Version 24, live camera: the Claude app's file picker offers no camera at all, so file buttons
  marked `data-cam` ("barcode" or "photo") open an in-page camera (`camOpen()`, `getUserMedia`).
  Barcode mode reads codes from the video (BarcodeDetector, else ZXing on a centre strip);
  photo mode has Take photo and hands the picture to the input as if chosen. If the camera is
  refused or missing it says so, offers the file picker, and `pm-nocam` skips it on that device
  for a week. Not yet confirmed inside the Claude phone app. Smoke checks "live camera".

## Sharing (added 2 December 2026)

- **The owner's choices:** share with anyone, as a message (no app or Claude account needed);
  a recipe, a whole meal plan, the shopping list and a favourite; the phone's share sheet plus
  Copy, and it must also work on claude.ai in a desktop browser.
- **Where (one design everywhere):** page headings get a small "Share" pill at the right end of
  the title row (`.hrow2`, `.shb`): the List tab title (`#sshare`, hidden when nothing is shown)
  and a several-days plan's title (`shareplan`; an options plan has none). Cards get the share
  icon alone, beside the star at the top right (`.mhi`, `.shi`): every meal card
  (`data-a="share"`) and favourite (`data-fa="share"`). The tag and time sit in `.mhl` and wrap
  under each other on narrow cards so the icons stay put. Version 26 had full-width buttons at
  the bottom instead; the owner found "Share the list" crowded and hard to find on the phone
  (2 December 2026), hence the move.
- **What goes out:** plain text built in the browser (`shareMealTxt`, `sharePlanTxt`,
  `shareListTxt`), nothing stored or logged. Recipes drop kitchen notes ("short", "to buy").
  Toggles: nutrition (says whether it is product data or Claude's estimate), recipes in a plan,
  estimated prices and ticked entries on the list. The list follows the shop filter and search.
- **The sheet** (`openShare()`): a preview, then Share… (Web Share, shown only when
  `navigator.share` exists and the frame's permissions policy allows `web-share`; any error but
  a cancel hides it), Copy text (clipboard API, else `execCommand('copy')`, else the text is
  selected for a manual copy), WhatsApp (`https://wa.me/?text=`, phone and desktop) and Email
  (`mailto:`, the one non-https link, built from our own text; over about 1800 characters it
  copies the text and opens the email with only a subject).
- **Confirmed on the phone** (2 December 2026, version 27): the owner says sharing works in the
  Claude phone app. Which of the sheet's buttons they used wasn't recorded.
  **Not yet confirmed on desktop** (claude.ai in a browser): whether Share… shows (the frame may not
  allow `web-share`), whether Copy reaches the clipboard, and whether the WhatsApp and Email links
  open. Ask the owner which ones work there.
- **Smoke checks:** "share". Screenshots `9-*`.

## Reorder the shopping list (added 25 December 2026)

- **What:** the owner asked to move items up and down. A "Reorder" pill sits beside Share in the
  List heading. While it's on (the pill reads "Done"), open rows show up and down arrows in place of
  the price and Remove, and when there's more than one shop group each group heading gets arrows
  too.
  - Items move within their shop group. To move an item to another shop, change its shop in the
    entry sheet.
  - Basket rows have no arrows.
  - It's hidden while searching or when fewer than two entries are open, and it turns off when you
    leave the tab.
- **Data:**
  - Shopping entries get an optional `ord`. The sort key is `ordOf(s) = ord || t`, so old entries
    keep their added order and new ones land at the bottom.
  - A move writes only the moved entry: the midpoint between its new neighbours, or a minute past
    the end. If there's no room left between two entries, the group is numbered again.
  - Shop group order is `settings/listorder` `{shops:[...]}`, where `''` is Anywhere. Shops not in
    the array go after it, A to Z, with Anywhere last.
  - Moves aren't logged in History.
- **Code:** `ordOf`, `byOrd`, `shopKeys`, `moveEntry`, `moveShop` and `mvBtns` sit next to
  `inView`. The shared list text (`listInView`, `shareListTxt`) follows the same order.
- **Smoke checks:** "reorder the list". Screenshots `10-reorder-*`.

## Look up now (added 27 November 2026, artifact version 20)

- Owner's question: why do lookups take hours? The page can't reach other websites (CSP), and
  Claude inside the page can't browse, so lookups wait for the scheduled task's next run.
- A pending lookup's item sheet now has **Look up now** (`lookNow()`). Through the Claude Code
  connector (`mcp` capability, tools `list_triggers` and `fire_trigger`) it finds the scheduled task
  by its name, "Rubadubdub product lookups", and starts it straight away. The task's id is never in
  the code. `settings/lookups.fired` records the start, so every device shows "Looking this up
  online now" for 15 minutes and hides the button.
- The button shows only when `use('mcp')` resolves. The first press asks the owner to allow the
  connector. Each error code gets its own message (`LOOK_ERR`). Not yet confirmed to work inside
  the phone app.
- If the task is renamed, update `LOOK_TASK`. Smoke check: "look up now".

## Receipt links and expiry dates (added 26 November 2026)

- **Deployed** on 26 November 2026 as artifact version 12, with `assets` declared. The publish
  tool now wraps the page in its standard document skeleton; the smoke test passes against
  the published file as served.

- Items remember the receipt and line they came from (`receipt`); receipts remember each
  line's item (`itemId`) and keep the photo through the `assets` capability. **`assets:{}`
  must be declared on the artifact before this version is published**, or receipts save
  without photos (lines still work).
- Expiry: `expirationDate` (`YYYY-MM-DD` or `YYYY-MM`) with `expirationSource`
  (`ocr` | `manual`). Claude only copies the date as printed; the app's `expCands()` works
  out what it can mean, in the browser locale's day/month order. One reading is saved as
  `ocr` and flagged "please check"; several readings are offered as a choice (or, in the
  product photo review, prefilled with the alternatives shown) rather than saved silently.
- Not done: the date input shows in the phone's own format, and "Month only" is a checkbox
  because date inputs can't hold a month alone.

## Things that tripped us up

- **Deploy tool names.** `CLAUDE.md` names `list_artifacts`, `get_artifact`, `publish_files` and
  `declare_capabilities`, which some sessions don't have. Then use the Artifact tool: `list` and
  find "Rubadubdub" marked mine, `read` it, and publish `app/index.html` with that `url`.
  Capabilities are the set listed in `CLAUDE.md` (they include `mcp` since version 20). Leave
  `capabilities` out of the publish call so they carry forward.
- **Previews.** To let the owner try a change first, publish a separate private copy as a new
  artifact, with no capabilities, and an inline script that seeds `localStorage` `pm-local`
  from `tests/fixtures/state.json`. Don't put "Rubadubdub" in its title, so the deploy search
  still finds one match. Delete it once the owner approves.

- **Parallel sessions.** A comment on the app can wake several sessions at once, and each may
  write its own fix (on 17 December about ten fixed the receipt image limit; the owner picked
  #23). Before building a fix for a comment, check open PRs and recent `main`. Several sessions may work on the app at once, and the live page can
  come from a branch that isn't merged yet. Before deploying, compare the live page with
  `main` and with the open `ccr-*`/`claude/*` branches (`Artifact` `read`, then `diff` against
  `git show <branch>:app/index.html`; only the wrapper skeleton lines should differ). If
  live is another branch, merge it with yours in a throwaway worktree (`git worktree add
  --detach`), run the checks there and publish that file, keeping your PR branch clean.
  Then tell the other session with `send_message` (`list_sessions` finds it) what is live,
  so its next deploy starts from a tip that has your work.
- **A comment sent to Claude on the artifact wakes every session that has published it,** not
  just one. On 17 December one comment woke about ten sessions: each wrote the same fix on its
  own branch, one opened a PR and another deployed without one. When a comment wakes you,
  first check `list_sessions` and the `claude/*` branches pushed in the last few minutes. If
  another session is already on it, stop and tell the owner; otherwise say in the thread that
  you are taking it.
- **Branches can't be deleted from a cloud session:** `git push --delete` and the GitHub API
  both return 403. List the branches and let the owner delete them.

- **Repo settings** (visibility, rename, description) can't be changed through the shell's
  GitHub proxy (403). Use the built-in browser, where the owner is signed in.
- **Downloading and running binaries** such as gitleaks is blocked here. The GitHub
  workflow runs gitleaks on every push instead; check the Actions tab.
- **Creating or editing scheduled tasks** can be stopped by a safety check. Explain what the
  change does and let the owner approve it.
- **Quick check that live matches `main`.** `list_files` gives the live file's size: on
  11 December it was the size of `main`'s `app/index.html` plus 546 bytes, the wrapper the
  publish tool adds (the sha256 differs because of it). The same 546 bytes on top of your file
  after publishing means nothing else changed. A different gap means live came from somewhere
  else: read it and diff before deploying.
- **`publish_files` can refuse the first call** because invited guests from outside the
  organisation can open the artifact. Sending the same call again went through.
- **`publish_files` won't serve `.py`,** hence `tools/lookup.py` → `tools/lookup.py.txt`.
- **The Artifact publish tool refuses an update until the live version has been viewed.**
  The first publish comes back with a diff of the live page against yours. If every line
  in it is your own change (compare the live file with `git show <base>:app/index.html`),
  publish the same file again, unchanged, and it goes through.
- **The smoke test** serves `app/` from a local HTTP server (so `/_blob/` photo URLs can be
  answered) with a simulated Claude, asset store and localStorage. Install the Python
  `playwright` package at the same version as the preinstalled browser (in the cloud
  sessions that is `pip install playwright==1.63.0`; check with
  `node -e "console.log(require('playwright/package.json').version)"`).
  The "Saved on this device only" banner in its screenshots is expected. Meal options
  start folded: open `#popts` before touching fields inside it.
- **`tools/check_secrets.py`** also reads a git-ignored `.private-words` list. It isn't in
  the repo, so in a fresh clone, ask the owner whether they want one recreated with their
  own words.

## Before you finish any change

1. `python3 tests/smoke.py` passes (add a check for new flows), `python3 tools/check_secrets.py`
   passes, and `node --check` on the last `<script>` is clean.
2. Look at `tests/out/` screenshots at phone width.
3. Deploy as in `CLAUDE.md`, then commit and push to `main`.
