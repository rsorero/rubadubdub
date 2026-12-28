#!/usr/bin/env python3
"""Smoke test for app/index.html, run in headless Chromium with a simulated Claude.

The page normally talks to claude.ai (`window.claude.use("db" | "sample" | "user" | "assets")`).
Here `db` is absent, so the app falls back to localStorage, which we seed from
tests/fixtures/state.json; `sample` (Claude) is replaced by canned JSON replies, and
`assets` by an in-memory store whose `/_blob/<id>` URLs serve the test receipt photo.
The page is served from a local HTTP server so those URLs resolve.

    pip install playwright && playwright install chromium
    python3 tests/smoke.py            # screenshots go to tests/out/

Barcode decoding loads ZXing from cdn.jsdelivr.net; without network that step is skipped.
"""
import asyncio, datetime, functools, http.server, json, pathlib, re, sys, threading
from playwright.async_api import async_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"
OUT = ROOT / "tests" / "out"

class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


SERVER = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT / "app")))
threading.Thread(target=SERVER.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{SERVER.server_address[1]}/index.html"

STATE = json.loads((FIX / "state.json").read_text())
REPLIES = {k: json.loads((FIX / f"{k}.json").read_text()) for k in ("dish", "plan", "options", "tweak", "products", "receipt", "expiry", "cats")}
TODAY = datetime.date.today()
OPT_BEST = next(m["title"] for m in REPLIES["options"]["meals"] if m["rank"] == 1)

MOCK = """
window.__R = %s; window.__prompts = []; window.__uploads = [];
window.claude = { use: async (name) => {
  if (name === 'assets') return {
    upload: async (blob, o) => { window.__uploads.push({size: blob.size, type: (o && o.type) || blob.type});
      const id = 'a'.repeat(28) + String(window.__uploads.length).padStart(4, '0');
      return { id, url: '/_blob/' + id, sizeBytes: blob.size, contentType: 'image/jpeg' }; },
    list: async () => ({ assets: [], usage: {} }), delete: async () => ({ deleted: true }) };
  if (name === 'mcp') { if (!window.__mcpOn) return null; window.__mcpCalls = window.__mcpCalls || []; return {
    callTool: async (server, tool, input) => { window.__mcpCalls.push({server, tool, input});
      if (server !== 'Claude Code Remote') throw {code: 'server_not_connected'};
      if (tool === 'list_triggers') return {payload: {data: [{id: 'trig_other', name: 'Something else', enabled: true}, {id: 'trig_test', name: 'Rubadubdub product lookups', enabled: true}]}};
      if (tool === 'fire_trigger') return {payload: {ok: true}};
      throw {code: 'not_in_manifest'}; } }; }
  if (name !== 'sample') return null;
  const f = async (prompt, opts) => {
    window.__prompts.push(prompt);
    const imgs = opts && opts.images ? [].concat(opts.images) : [];
    (window.__imgCounts = window.__imgCounts || []).push(imgs.length);
    // like the platform: at most limits().images.maxCount images per call
    if (imgs.length > 4) throw { code: 'image_rejected', message: 'at most 4 images per call' };
    await new Promise(r => setTimeout(r, 100));
    const key = prompt.includes('CHANGE MEAL') ? 'tweak'
              : prompt.includes('Find its expiry date only') ? 'expiry'
              : prompt.includes('Sort these household pantry items') ? 'cats'
              : prompt.includes('Read this supermarket receipt') ? 'receipt'
              : prompt.includes('grocery products I bought') ? 'products'
              : prompt.includes('THE DISH I WANT') ? 'dish'
              : prompt.includes('different options for one') ? 'options' : 'plan';
    const text = JSON.stringify(window.__R[key]);
    // Stream it like the real thing: many chunks, each with the text so far. Record which spinner is
    // on the page after each one, so tests can check it is kept rather than rebuilt.
    window.__spins = [];
    if (opts && opts.onText) for (let i = 1; i <= 12; i++) {
      opts.onText({ text: text.slice(0, Math.ceil(text.length * i / 12)) });
      window.__spins.push(document.querySelector('.spin'));
      await new Promise(r => setTimeout(r, 5));
    }
    return { text };
  };
  f.limits = async () => ({ maxPromptBytes: 262144, images: { maxCount: 4, maxInputBytes: 20000000, mediaTypes: ['image/jpeg', 'image/png'] } });
  return f;
}};
""" % json.dumps(REPLIES)

failures = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        failures.append(msg)


async def main():
    OUT.mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
        ctx = await browser.new_context(viewport={"width": 390, "height": 844}, locale="en-GB")
        await ctx.grant_permissions(["camera"])
        page = await ctx.new_page()
        receipt_jpg = (FIX / "receipt.jpg").read_bytes()
        await page.route("**/_blob/**", lambda route: route.fulfill(status=200, content_type="image/jpeg", body=receipt_jpg))
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.add_init_script(MOCK)

        async def load(hash_=""):
            await page.goto(URL + hash_)
            await page.reload()
            await page.wait_for_timeout(700)

        async def photos(files):
            """Product photos through the tray sheet: the first from the camera input, the rest from the gallery."""
            await page.click("#pfgo")
            await page.set_input_files("#pfc", files[0])
            if files[1:]:
                await page.set_input_files("#pf", files[1:])
            await page.click("#pfok")

        async def state():
            return await page.evaluate("JSON.parse(localStorage.getItem('pm-local'))")

        await page.goto(URL)
        await page.evaluate("s => localStorage.setItem('pm-local', s)", json.dumps(STATE))

        print("pantry")
        await load("#pantry")
        rows = await page.locator("#plist .row").count()
        check(rows >= 50, f"pantry lists items ({rows})")
        check(await page.is_visible("#pgrp") and await page.is_visible("#pfbtn"), "group toggle and filter button show")
        await page.screenshot(path=str(OUT / "1-pantry.png"))

        print("item details")
        await page.click('.row[data-id="i-protein-mousse"] .nm')
        await page.wait_for_timeout(300)
        txt = await page.inner_text("#sheet")
        check("Nutri-Score" in txt and "Mercadona" in txt, "details show nutrition and store")
        await page.screenshot(path=str(OUT / "2-details.png"))
        await page.click("#dclose")

        print("barcode scan")
        await load("#add")
        await page.set_input_files("#bf", str(FIX / "ean_photo.jpg"))
        await page.wait_for_timeout(5000)
        sheet = await page.inner_text("#sheet") if await page.is_visible("#sheet") else ""
        if "tomato" in sheet.lower():
            check(True, "barcode matched the tomato sauce")
        else:
            print("  skip barcode decode (no network for ZXing?)")

        print("file inputs")
        await load("#add")
        await page.click("#pfgo")
        await page.click("#pfx")
        check(await page.evaluate("document.querySelectorAll('input[capture]').length") == 0, "no file input forces the camera (the phone app ignores those)")

        print("product photos")
        await load("#add")
        before = (await state())["items"]["i-tomato-sauce"]["qty"]
        await page.click("#pfgo")
        await page.set_input_files("#pfc", str(FIX / "ean_photo.jpg"))
        check(await page.locator("#sheet .tph").count() == 1 and "Read 1 photo" in await page.inner_text("#pfok"), "camera photo goes into the tray")
        await page.set_input_files("#pf", [str(FIX / "ean_photo.jpg"), str(FIX / "ean_photo.jpg")])
        check(await page.locator("#sheet .tph").count() == 3, "gallery photos join the camera one")
        await page.screenshot(path=str(OUT / "3a-photo-tray.png"))
        await page.click('#sheet [data-rm="2"]')
        check(await page.locator("#sheet .tph").count() == 2, "a photo can be removed from the tray")
        await page.click("#pfok")
        await page.wait_for_timeout(2500)
        check(await page.locator("#review .rl").count() == len(REPLIES["products"]["products"]), "review lists every product")
        await page.screenshot(path=str(OUT / "3-photo-review.png"))
        rtxt = await page.inner_text("#review")
        check("15/03/2027" in rtxt and "Please check it" in rtxt, "review shows the expiry read from the photo")
        check("Check this" in rtxt and "could also be 11 Mar 2027" in rtxt, "ambiguous expiry is flagged with the other reading")
        check("No date found in the photo" in rtxt, "no expiry made up when none is visible")
        check(await page.locator('.rl[data-k="1"] [data-x=d]').input_value() == "2027-11-03", "ambiguous expiry prefilled in this locale's order")
        await page.click('.rl[data-k="2"] [data-f=on]')  # untick the shower gel
        await page.click("#rok")
        await page.wait_for_timeout(400)
        s = await state()
        check(not any("Shower" in i["name"] for i in s["items"].values()), "unticked product not added")
        check(len(s["receipts"]) == len(STATE["receipts"]), "photos don't create a receipt record")
        check(sum(1 for i in s["items"].values() if "tuna" in i["name"].lower() or i["id"] == "i-tomato-sauce") >= 1, "products added or restocked")
        _ = before
        tuna = next(i for i in s["items"].values() if "tuna" in i["name"].lower())
        check(tuna.get("expirationDate") == "2027-11-03" and tuna.get("expirationSource") == "ocr" and tuna.get("expirationAlt") == ["2027-03-11"], "photo item saved with its expiry, marked as read from the photo")
        check(any(i.get("expirationDate") == "2027-03-15" for i in s["items"].values()), "second photo item has its expiry")
        check(tuna.get("cat") == "canned", "photo item gets the category Claude read")

        print("photo of a product just added by barcode")
        await page.evaluate("""t => { const s = JSON.parse(localStorage.getItem('pm-local'));
          s.items['i-np'] = {id:'i-np', name:'New product 2223', autoName:true, aliases:[], qty:1, unit:'pc', loc:'pantry', food:true, low:0,
            barcode:'3596710532223', bought:t, added:t, provisional:{qty:1, unit:'pc', date:t, how:'barcode', made:true}};
          s.lookups = s.lookups || {}; s.lookups['i-np'] = {id:'i-np', itemId:'i-np', name:'New product 2223', aliases:[], barcode:'3596710532223', store:'', status:'pending', requested:Date.now()};
          localStorage.setItem('pm-local', JSON.stringify(s)); }""", TODAY.isoformat())
        await load("#add")
        await page.evaluate("""() => { window.__R.products = {products:[{seen:'Auchan sauce tomate 500 g', name:'Tomato sauce', match:'i-np', qty:1, unit:'pc', loc:'pantry', food:true, barcode:'', photo:1, expiry:'', expiry_iso:'', list:null}]}; }""")
        await load("#pantry")
        await page.click('.row[data-id="i-np"] .nm')
        await page.wait_for_timeout(300)
        txt = await page.inner_text("#sheet")
        check("Waiting to look this up online by barcode" in txt and "product photo" in txt, "pending lookup says when it was asked and how to name the item")
        await page.screenshot(path=str(OUT / "3b-autoname-sheet.png"))
        await page.click("#dclose")
        await load("#add")
        await page.evaluate("""() => { window.__R.products = {products:[{seen:'Auchan sauce tomate 500 g', name:'Tomato sauce', match:'i-np', qty:1, unit:'pc', loc:'pantry', food:true, barcode:'', photo:1, expiry:'', expiry_iso:'', list:null}]}; }""")
        await photos([str(FIX / "ean_photo.jpg")])
        await page.wait_for_timeout(2500)
        rtxt = await page.inner_text("#review")
        check("Replaces the 1 pc added with its barcode" in rtxt, "photo review offers to replace what the barcode scan added")
        await page.screenshot(path=str(OUT / "3c-photo-after-barcode.png"))
        await page.click("#rok")
        await page.wait_for_timeout(400)
        s = await state()
        np_ = s["items"]["i-np"]
        check(np_["qty"] == 1, f"photographing a just-scanned pack doesn't count it twice ({np_['qty']})")
        check(np_["name"] == "Tomato sauce" and not np_.get("autoName"), "placeholder name replaced by the name on the pack")
        check((np_.get("provisional") or {}).get("made") is True, "item still marked as made without a receipt")
        lk = (s.get("lookups") or {}).get("i-np") or {}
        check(lk.get("name") == "Tomato sauce" and lk.get("barcode") == "3596710532223" and lk.get("status") == "pending", "lookup asked again with the real name and the barcode")

        print("look up now")
        await page.add_init_script("window.__mcpOn = true")
        await page.evaluate("""() => { const s = JSON.parse(localStorage.getItem('pm-local'));
          s.lookups['i-np'] = {...s.lookups['i-np'], status:'pending', requested: Date.now()}; localStorage.setItem('pm-local', JSON.stringify(s)); }""")
        await load("#pantry")
        await page.click('.row[data-id="i-np"] .nm')
        await page.wait_for_timeout(300)
        check(await page.is_visible("#dlkn"), "Look up now shows for a pending lookup when the connector is there")
        await page.click("#dlkn")
        await page.wait_for_timeout(400)
        calls = await page.evaluate("window.__mcpCalls")
        fire = [c for c in calls if c["tool"] == "fire_trigger"]
        check(len(fire) == 1 and fire[0]["input"] == {"trigger_id": "trig_test"}, "starts the scheduled task found by its name")
        txt = await page.inner_text("#sheet")
        check("Looking this up online by barcode now" in txt and not await page.is_visible("#dlkn"), "sheet says the lookup is running and hides the button")
        check(((await state())["settings"].get("lookups") or {}).get("fired"), "start time saved for other devices")
        await page.screenshot(path=str(OUT / "3d-look-up-now.png"))
        await page.click("#dclose")

        print("live camera")
        await page.add_init_script("""window.BarcodeDetector = class { static async getSupportedFormats() { return ['ean_13']; }
          async detect(v) { return window.__camCode ? [{rawValue: window.__camCode}] : []; } };""")
        await load("#add")
        await page.click("label:has(#bf)")
        await page.wait_for_timeout(800)
        check(await page.is_visible("#cam") and "Point the camera" in await page.inner_text("#camtx"), "Barcode opens the live camera")
        await page.screenshot(path=str(OUT / "3e-live-camera.png"))
        await page.evaluate("window.__camCode = '3596710532223'")
        await page.wait_for_timeout(800)
        check(not await page.is_visible("#cam") and "Tomato sauce" in await page.inner_text("#sheet"), "a code seen by the camera opens that item")
        check(await page.evaluate("!document.getElementById('camv').srcObject"), "camera stopped after reading")
        await page.evaluate("window.__camCode = ''")
        prompts0 = await page.evaluate("window.__prompts.length")
        await page.click("label:has(#dxf)")
        await page.wait_for_timeout(800)
        check(await page.is_visible("#camshot"), "Scan for expiry opens the camera with a Take photo button")
        await page.click("#camshot")
        try:
            await page.wait_for_function("window.__prompts.some(p => p.includes('Find its expiry date only'))", timeout=8000)
        except Exception:
            pass
        ps = await page.evaluate("window.__prompts")
        check(len(ps) > prompts0 and "Find its expiry date only" in ps[-1], "the photo taken is read for the expiry date")
        await page.click("#dclose")
        await page.evaluate("""() => { navigator.mediaDevices.getUserMedia = async () => { const e = new Error('no'); e.name = 'NotAllowedError'; throw e; }; }""")
        await page.click("label:has(#bf)")
        await page.wait_for_timeout(400)
        check("isn’t available" in await page.inner_text("#camtx"), "says when the camera isn't allowed")
        async with page.expect_file_chooser() as fc:
            await page.click("#camfile")
        check((await fc.value) is not None and not await page.is_visible("#cam"), "falls back to choosing a photo")
        async with page.expect_file_chooser() as fc2:
            await page.click("label:has(#bf)")
        check((await fc2.value) is not None, "after a refusal the button goes straight to the photo picker")
        await page.evaluate("localStorage.removeItem('pm-nocam')")

        print("receipt links")
        await page.evaluate("""() => { const s = JSON.parse(localStorage.getItem('pm-local'));
          s.shopping['t-any'] = {id: 't-any', name: 'Artisan-style tomato sauce', itemId: 'i-tomato-sauce', amount: '', note: '', done: false, t: 1};
          s.shopping['t-corner'] = {id: 't-corner', name: 'Artisan-style tomato sauce', itemId: 'i-tomato-sauce', amount: '', note: '', store: 'Corner shop', done: false, t: 2};
          s.shopping['t-milk'] = {id: 't-milk', name: 'Milk for coffee', itemId: null, qty: 1, unit: 'L', note: '', done: true, t: 3};
          s.shopping['t-bread'] = {id: 't-bread', name: 'Bread', itemId: null, note: '', done: false, t: 4};
          s.shopping['t-late'] = {id: 't-late', name: 'Artisan-style tomato sauce', itemId: 'i-tomato-sauce', note: '', done: false, t: Date.now()};
          s.items['i-hand-milk'] = {id: 'i-hand-milk', name: 'Milk', aliases: [], qty: 2, unit: 'L', loc: 'fridge', food: true, low: 0, bought: '2026-11-20', added: '2026-11-20',
            provisional: {qty: 2, unit: 'L', date: '2026-11-20', how: 'hand', made: true}};
          localStorage.setItem('pm-local', JSON.stringify(s)); }""")
        await load("#add")
        await page.set_input_files("#rf", str(FIX / "receipt.jpg"))
        await page.wait_for_timeout(1500)
        check(await page.locator("#review .rl").count() == 3, "receipt review lists every line")
        check(await page.get_attribute('#rvsh [data-shop="Mercadona"]', "aria-pressed") == "true", "receipt review shows the store as a chosen shop chip")

        print("receipt and the shopping list")
        lr = page.locator("#rvlist")
        check(await lr.locator('[data-lid="t-any"] [data-l=on]').is_checked(), "list entry for the same item is suggested to cross off")
        check(await lr.locator('[data-lid="t-milk"] [data-l=on]').is_checked() and await lr.locator('[data-lid="t-milk"] [data-l=k]').input_value() == "1", "Claude's match crosses off an entry with a different name")
        check(await lr.locator('[data-lid="t-corner"]').count() == 1 and not await lr.locator('[data-lid="t-corner"] [data-l=on]').is_checked(), "an entry for another shop is shown but not crossed off")
        check(await lr.locator('[data-lid="t-late"]').count() == 0, "an entry added after the purchase isn't offered")
        check(not await lr.locator('[data-lid="t-bread"] [data-l=on]').is_checked() and "other entries on the list" in await lr.inner_text(), "unmatched entries are folded away and left alone")
        await lr.locator("details summary").click()
        await lr.locator('[data-lid="t-bread"] [data-l=k]').select_option("1")
        await page.wait_for_timeout(100)
        check(await lr.locator('[data-lid="t-bread"] [data-l=on]').is_checked() and await lr.locator("details").get_attribute("open") is not None, "picking the line an entry was bought as ticks it, and the fold stays open")
        check("3 will be crossed off" in await lr.inner_text(), "review counts what will be crossed off")

        print("receipt corrects stock added by hand")
        await page.select_option('.rl[data-k="1"] [data-f=match]', "i-hand-milk")
        await page.wait_for_timeout(100)
        pvt = await page.inner_text('.rl[data-k="1"] [data-f=pv]')
        check(await page.is_checked('.rl[data-k="1"] [data-f=repl]') and "Replaces the 2 L added by hand" in pvt and "name, amount, unit and price" in pvt, "line for a hand-added item offers to replace it")
        await page.locator("#review .rl").nth(1).scroll_into_view_if_needed()
        await page.screenshot(path=str(OUT / "7d-receipt-review-list.png"))
        await lr.scroll_into_view_if_needed()
        await page.screenshot(path=str(OUT / "7e-receipt-review-list2.png"))
        await page.emulate_media(color_scheme="dark")
        await page.screenshot(path=str(OUT / "7f-receipt-review-dark.png"))
        await page.emulate_media(color_scheme="light")
        await page.click("#rok")
        await page.wait_for_timeout(800)
        s = await state()
        new = [r for r in s["receipts"].values() if r["id"] not in STATE["receipts"]]
        check(len(new) == 1, "receipt record saved")
        r = new[0]
        check(str(r.get("image") or "").startswith("a" * 28), "receipt photo kept with the record")
        ls = r["lines"]
        check(ls[0]["itemId"] == "i-tomato-sauce" and ls[1]["itemId"] in s["items"] and ls[2].get("skip") and not ls[2]["itemId"], "receipt lines point to their items")
        check(abs((ls[0].get("y") or 0) - 0.34) < 0.01, "line position on the photo kept")
        tom = s["items"]["i-tomato-sauce"]
        check((tom.get("receipt") or {}).get("id") == r["id"] and tom["receipt"]["line"] == 0, "restocked item points to its receipt line")
        check((s["items"][ls[1]["itemId"]].get("receipt") or {}).get("line") == 1, "new item points to its receipt line")
        check("t-any" not in s["shopping"] and "t-corner" in s["shopping"], "buying it clears the anywhere entry but not another shop's")
        check("t-milk" not in s["shopping"] and "t-bread" not in s["shopping"] and "t-late" in s["shopping"], "the entries left ticked in the review are crossed off, the rest stay")
        hm = s["items"]["i-hand-milk"]
        check(ls[1]["itemId"] == "i-hand-milk" and hm["name"] == "Whole milk" and hm["unit"] == "pc" and hm["qty"] == 1 and "provisional" not in hm and hm.get("price") == 0.95,
              f"the receipt replaces the hand-added amount, unit and name ({hm.get('name')}, {hm.get('qty')} {hm.get('unit')})")
        check(hm.get("cat") == "dairy", "receipt line's category goes on an item that had none")
        check("cat: what the product is" in (await page.evaluate("window.__prompts.filter(p => p.includes('supermarket receipt')).pop()")), "receipt prompt asks for the category")
        check((hm.get("receipt") or {}).get("line") == 1 and (s["lookups"].get("i-hand-milk") or {}).get("name") == "Whole milk", "corrected item links to its receipt and is looked up again under its real name")
        await page.evaluate("() => { const s = JSON.parse(localStorage.getItem('pm-local')); for (const k of ['t-corner', 't-late']) delete s.shopping[k]; localStorage.setItem('pm-local', JSON.stringify(s)); }")

        print("item purchase date and receipt")
        await page.click('.row[data-id="i-tomato-sauce"] .nm')
        await page.wait_for_timeout(300)
        txt = await page.inner_text("#sheet")
        check("Bought 20 Nov 2026" in txt and "View receipt" in txt, "item shows the receipt date and a receipt link")
        await page.click("#dbuy [data-rv]")
        await page.wait_for_timeout(600)
        check("TOM. RECETA ARTESANA" in await page.inner_text("#rvl li.hl"), "receipt opens with the item's line highlighted")
        check("TOM. RECETA ARTESANA" in await page.inner_text(".rvhl"), "item's OCR line shown above the photo")
        check(await page.evaluate("(document.querySelector('#rvpic')||{}).naturalWidth||0") > 0, "receipt photo shows")
        await page.screenshot(path=str(OUT / "7-receipt.png"))
        await page.emulate_media(color_scheme="dark")
        await page.screenshot(path=str(OUT / "7b-receipt-dark.png"))
        await page.emulate_media(color_scheme="light")
        await page.set_viewport_size({"width": 1100, "height": 800})
        await page.wait_for_timeout(200)
        await page.screenshot(path=str(OUT / "7c-receipt-wide.png"))
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.click("#rvback")
        await page.wait_for_timeout(200)
        check("Artisan-style tomato sauce" in await page.inner_text("#sheet h2"), "back returns to the item")
        await page.click("#dclose")

        print("older receipt")
        await page.click('.row[data-id="i-oat-drink"] .nm')
        await page.wait_for_timeout(300)
        check("Bought 15 Jan 2025" in await page.inner_text("#sheet"), "older item shows its receipt date")
        await page.click("#dbuy [data-rv]")
        await page.wait_for_timeout(400)
        check("BEBIDA AVEIA" in await page.inner_text("#rvl li.hl"), "older receipt found by its label, line highlighted")
        check("No photo was kept" in await page.inner_text("#sheet"), "older receipt without a photo still opens")
        await page.click("#rvdone")

        print("receipt list")
        await load("#add")
        await page.click("#rlist details summary >> nth=0")
        await page.click("#rlist [data-rview] >> nth=0")
        await page.wait_for_timeout(400)
        check("LECHE ENTERA" in await page.inner_text("#rvl"), "past receipt opens in the viewer")
        await page.click('#rvl li[data-k="1"] [data-open]')
        await page.wait_for_timeout(300)
        check("Whole milk" in await page.inner_text("#sheet h2"), "tapping a receipt line opens its item")
        await page.click("#dclose")

        print("scan for expiry")
        await load("#pantry")
        n_items = len((await state())["items"])
        qty = (await state())["items"]["i-tomato-sauce"]["qty"]
        await page.click('.row[data-id="i-tomato-sauce"] .nm')
        await page.wait_for_timeout(300)
        await page.set_input_files("#dxf", str(FIX / "ean_photo.jpg"))
        await page.wait_for_timeout(1200)
        s = await state()
        tom = s["items"]["i-tomato-sauce"]
        check(tom.get("expirationDate") == "2027-11" and tom.get("expirationSource") == "ocr", "scan sets a month-only expiry on the existing item")
        check(len(s["items"]) == n_items and tom["qty"] == qty, "scan adds no item and changes no amount")
        txt = await page.inner_text("#dexp")
        check("Please check" in txt and "Nov 2027" in txt and "BB END 11/2027" in txt, "auto-read date is marked for checking")
        await page.screenshot(path=str(OUT / "8-expiry.png"))
        await page.set_viewport_size({"width": 320, "height": 700})
        await page.locator("#dexp").scroll_into_view_if_needed()
        await page.screenshot(path=str(OUT / "8c-expiry-320.png"))
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.evaluate("window.__R.expiry = {printed: 'USE BY 05/06/27', iso: '2027-06-05'}")
        await page.set_input_files("#dxf", str(FIX / "ean_photo.jpg"))
        await page.wait_for_timeout(1200)
        check("Which date is it?" in await page.inner_text("#dexp"), "ambiguous scan asks which date")
        check((await state())["items"]["i-tomato-sauce"]["expirationDate"] == "2027-11", "ambiguous scan isn't saved without asking")
        picks = await page.locator("#dxst [data-xask]").all_inner_texts()
        check(picks[:2] == ["5 Jun 2027", "6 May 2027"], f"this locale's reading is offered first {picks}")
        await page.screenshot(path=str(OUT / "8b-expiry-ask.png"))
        await page.click('#dxst [data-xask="2027-05-06"]')
        await page.wait_for_timeout(300)
        tom = (await state())["items"]["i-tomato-sauce"]
        check(tom["expirationDate"] == "2027-05-06" and tom["expirationSource"] == "manual", "chosen reading saved as confirmed")

        print("manual expiry")
        soon = (TODAY + datetime.timedelta(days=2)).isoformat()
        await page.click("#dxe")
        await page.fill("#dxin [data-x=d]", soon)
        await page.click("#dxform button.pri")
        await page.wait_for_timeout(300)
        tom = (await state())["items"]["i-tomato-sauce"]
        check(tom["expirationDate"] == soon and tom["expirationSource"] == "manual", "date entered by hand")
        await page.click("#dclose")
        await page.wait_for_timeout(200)
        check(await page.locator('#psoon .row[data-id="i-tomato-sauce"]').count() == 1, "item expiring soon is listed under Use soon")
        check("to use soon" in await page.inner_text("#stats"), "header counts items to use soon")
        check("Use in 2 days" in await page.inner_text('#psoon .row[data-id="i-tomato-sauce"]'), "row is flagged with days left")
        await page.evaluate("scrollTo(0, 0)")
        await page.screenshot(path=str(OUT / "9-use-soon.png"))
        await page.click('#psoon .row[data-id="i-tomato-sauce"] .nm')
        await page.wait_for_timeout(300)
        await page.click("#dxc")
        await page.wait_for_timeout(300)
        check((await state())["items"]["i-tomato-sauce"].get("expirationDate") is None, "date can be cleared")
        await page.click("#dedit")
        check(await page.get_attribute('#esh [data-shop="Mercadona"]', "aria-pressed") == "true", "edit sheet picks the usual shop with chips")
        await page.screenshot(path=str(OUT / "2b-edit.png"))
        await page.fill("#ex [data-x=d]", "2027-01-31")
        await page.check("#ex [data-x=m]")
        await page.click("#esave")
        await page.wait_for_timeout(300)
        tom = (await state())["items"]["i-tomato-sauce"]
        check(tom.get("expirationDate") == "2027-01" and tom.get("expirationSource") == "manual", "edit sheet saves a month-only date")
        await page.click("#dclose")

        print("expiry when adding by hand")
        await load("#add")
        check(await page.evaluate("document.querySelectorAll('datalist, input[list]').length") == 0, "no plain shop dropdowns left")
        await page.fill("#mn", "Test kefir")
        check(await page.input_value("#mc") == "dairy", "by hand form fills in a category guessed from the name")
        await page.fill("#mn", "Dried coriander leaves")
        g1 = await page.input_value("#mc")
        await page.fill("#mn", "Fresh coriander")
        g2 = await page.input_value("#mc")
        await page.fill("#mn", "Test kefir")
        check((g1, g2) == ("herbs", "fresh"), f"dried herbs go with the spices, fresh ones on their own ({g1}, {g2})")
        await page.fill("#mx", soon)
        await page.click("#msh [data-shopnew]")
        await page.fill("#mshi", "Farm shop")
        await page.locator("#mshw").scroll_into_view_if_needed()
        await page.screenshot(path=str(OUT / "3c-by-hand.png"))
        await page.click("#mf button.pri")
        await page.wait_for_timeout(300)
        kef = next((i for i in (await state())["items"].values() if i["name"] == "Test kefir"), {})
        check(kef.get("expirationDate") == soon and kef.get("expirationSource") == "manual", "by hand add keeps the expiry")
        check(kef.get("cat") == "dairy", "by hand add guesses the category from the name")
        pv = kef.get("provisional") or {}
        check(pv.get("how") == "hand" and pv.get("made") is True and pv.get("qty") == 1 and pv.get("date") == TODAY.isoformat(), "by hand add is remembered as provisional until a receipt confirms it")
        check((kef.get("stores") or [{}])[0].get("name") == "Farm shop", "by hand add records a new shop from the chips")
        check(await page.get_attribute('#msh [data-shop="Farm shop"]', "aria-pressed") == "true", "the new shop becomes a chip and stays chosen for the next item")

        print("add tab")
        await load("#add")
        check(await page.locator(".tiles .tile").count() == 4, "add tab shows four ways to add")
        await page.screenshot(path=str(OUT / "3b-add.png"))
        await page.click("#byhand")
        await page.wait_for_timeout(500)
        check(await page.evaluate("document.activeElement.id") == "mn", "by hand tile goes to the form")

        print("shopping list")
        await load("#add")
        st = await page.inner_text("#stats")
        check(await page.is_visible("#stats") and "spent this month" in st and "in stock" not in st, f"Add tab header shows receipt figures ({st!r})")
        await load("#list")
        lst = await page.inner_text("#slist")
        stats = await page.inner_text("#stats")
        check(await page.is_visible("#stats") and "to buy" in stats and "≈ €1.60" in stats and "estimated" in stats, f"header shows the list's figures ({stats!r})")
        check("in stock" not in stats, "pantry figures not shown on the List tab")
        check(await page.locator("#slist .card").count() == 0 and "estimated" not in lst, "separate estimate card is gone")
        check("Last bought" in lst and "Based on the last price you paid. 1 item has no price yet" in await page.inner_text("#slist .listnote"), "list shows last bought and the price note")
        check(not await page.is_visible("#sfilt"), "no shop filter before any shop is chosen")
        check("At Mercadona" not in lst, "entries without a chosen shop aren't filed under the shop they were last bought at")

        print("adding from the search bar")

        async def add_via_sheet(text, pick=None, new_shop=None, amount=None, unit=None, enter=False):
            await page.fill("#sq", text)
            await page.wait_for_timeout(100)
            if enter:
                await page.press("#sq", "Enter")
            else:
                await page.click('#sadd [data-add=""]')
            await page.wait_for_timeout(150)
            if new_shop is not None:
                await page.click("#shp [data-shopnew]")
                await page.fill("#shpi", new_shop)
            elif pick is not None:
                await page.click(f'#shp [data-shop="{pick}"]')
            if amount:
                await page.fill("#aq", amount)
            if unit:
                await page.select_option("#au", unit)
            await page.click("#aok")
            await page.wait_for_timeout(250)

        await page.fill("#sq", "Banan")
        await page.wait_for_timeout(100)
        sug = await page.inner_text("#sadd")
        check(await page.locator('#sadd [data-add="i-bananas"]').count() == 1 and "in stock" in sug, "search suggests matching pantry items to add")
        await page.screenshot(path=str(OUT / "4h-list-search.png"))
        await page.click('#sadd [data-add="i-bananas"]')
        await page.wait_for_timeout(150)
        check("Bananas" in await page.inner_text("#sheet h2") and await page.get_attribute('#shp [data-shop=""]', "aria-pressed") == "true", "add sheet opens with Anywhere chosen")
        await page.evaluate("document.querySelector('#toast').hidden = true")
        await page.screenshot(path=str(OUT / "4i-add-sheet.png"))
        await page.click("#acan")
        check(not any(x.get("itemId") == "i-bananas" for x in (await state())["shopping"].values()), "cancel adds nothing")

        await add_via_sheet("Test flour", new_shop="Corner shop", amount="1,5", unit="kg")
        sh = (await state())["shopping"]
        flour = next((x for x in sh.values() if x["name"] == "Test flour"), {})
        check(flour.get("store") == "Corner shop", "entry added from the sheet with a new shop")
        check(flour.get("qty") == 1.5 and flour.get("unit") == "kg" and flour.get("t", 0) > 1e12, "entry keeps its amount, unit and when it was added")
        check(await page.input_value("#sq") == "" and not await page.is_visible("#sadd"), "search clears after adding")
        check((await page.inner_text("#stats")).startswith("3"), "header count follows the list")
        check("At Corner shop" in await page.inner_text("#slist"), "entry grouped under its own shop")
        check(not await page.is_visible("#sfilt"), "no filter with a single shop, since anywhere entries show under it anyway")
        await add_via_sheet("Test rice", new_shop="Market stall")
        pills = await page.locator("#sfilt button").all_inner_texts()
        check(pills == ["All", "Corner shop", "Market stall"], f"shop filter lists the shops chosen on the list {pills}")
        check("Last bought 15 Jan 2025 at Mercadona" in await page.inner_text("#slist"), "anywhere entry still shows where it was last bought")
        await page.screenshot(path=str(OUT / "4-list.png"))
        await page.set_viewport_size({"width": 320, "height": 700})
        await page.screenshot(path=str(OUT / "4b-list-320.png"))
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.emulate_media(color_scheme="dark")
        await page.screenshot(path=str(OUT / "4c-list-dark.png"))
        await page.emulate_media(color_scheme="light")

        print("shop filter")
        await page.click('#sfilt [data-st="Corner shop"]')
        await page.wait_for_timeout(150)
        lst = await page.inner_text("#slist")
        check("Test flour" in lst and "Eggs" in lst and "Pizza dough" in lst and "Test rice" not in lst, "one shop shows its entries plus anywhere ones")
        await page.click('#sfilt [data-st="Market stall"]')
        await page.wait_for_timeout(150)
        lst = await page.inner_text("#slist")
        on = await page.locator('#sfilt button[aria-pressed="true"]').all_inner_texts()
        check("Test rice" in lst and "Test flour" in lst and on == ["Corner shop", "Market stall"], f"several shops can be chosen at once {on}")
        await page.screenshot(path=str(OUT / "4d-list-filtered.png"))
        await page.click('#sfilt [data-st="Corner shop"]')
        await page.wait_for_timeout(150)
        check("Test flour" not in await page.inner_text("#slist"), "tapping a chosen shop again removes it")
        await page.click('#sfilt [data-st=""]')
        await page.wait_for_timeout(150)
        check("Test flour" in await page.inner_text("#slist") and await page.get_attribute('#sfilt [data-st=""]', "aria-pressed") == "true", "All shows every entry again")

        await page.fill("#sq", "rice")
        await page.wait_for_timeout(150)
        lst = await page.inner_text("#slist")
        check("Test rice" in lst and "Test flour" not in lst, "search also finds entries on the list")
        await page.press("#sq", "Escape")
        await page.wait_for_timeout(100)
        check(await page.input_value("#sq") == "" and "Test flour" in await page.inner_text("#slist"), "Escape clears the search")

        await add_via_sheet("Eggs", new_shop="corner SHOP")
        eggs = [x for x in (await state())["shopping"].values() if x["name"] == "Eggs"]
        check(len(eggs) == 2 and sorted(x.get("store", "") for x in eggs) == ["", "Corner shop"], "the same thing for a shop and for anywhere are separate entries, shop spelt as known")
        await add_via_sheet("Eggs", enter=True)
        check(len([x for x in (await state())["shopping"].values() if x["name"] == "Eggs"]) == 2, "adding again for anywhere joins the anywhere entry")
        egg_c = next(x for x in (await state())["shopping"].values() if x["name"] == "Eggs" and x.get("store"))

        print("entry sheet")
        await page.click('#slist .row[data-id="s1"] .nm')
        await page.wait_for_timeout(200)
        txt = await page.inner_text("#sheet")
        check("Last bought at Mercadona" in txt and await page.get_attribute('#shp [data-shop=""]', "aria-pressed") == "true", "sheet shows anywhere chosen and where it was last bought")
        await page.click('#shp [data-shop="Corner shop"]')
        check("Added to the list" not in txt, "no added time shown for entries from before it was kept")
        await page.fill("#lsq", "2")
        await page.select_option("#lsu", "pack")
        await page.evaluate("document.querySelector('#toast').hidden = true")
        await page.screenshot(path=str(OUT / "4e-list-sheet.png"))
        await page.set_viewport_size({"width": 320, "height": 700})
        await page.screenshot(path=str(OUT / "4f-list-sheet-320.png"))
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.emulate_media(color_scheme="dark")
        await page.screenshot(path=str(OUT / "4g-list-sheet-dark.png"))
        await page.emulate_media(color_scheme="light")
        await page.click("#lssave")
        await page.wait_for_timeout(200)
        s1 = (await state())["shopping"]["s1"]
        check(s1.get("store") == "Corner shop" and s1.get("qty") == 2 and s1.get("unit") == "pack" and "amount" not in s1, "sheet changes the entry's shop, amount and unit")
        check("2 pack" in await page.inner_text('#slist .row[data-id="s1"]'), "entry shows its amount and unit")
        await page.click('#slist .row[data-id="s1"] .nm')
        await page.click("#lscan")
        check((await state())["shopping"]["s1"].get("store") == "Corner shop", "cancel changes nothing")
        await page.click('#slist .row[data-id="s1"] .nm')
        await page.click('#shp [data-shop=""]')
        await page.click("#lssave")
        await page.wait_for_timeout(200)
        check("store" not in (await state())["shopping"]["s1"], "shop can be set back to anywhere")
        await page.click(f'#slist .row[data-id="{egg_c["id"]}"] .nm')
        await page.click('#shp [data-shop=""]')
        await page.click("#lssave")
        await page.wait_for_timeout(200)
        check(len([x for x in (await state())["shopping"].values() if x["name"] == "Eggs"]) == 1, "moving an entry onto an existing one combines them")

        print("stock from the list")
        await page.check(f'#slist .row[data-id="{flour["id"]}"] [data-a=tick]')
        await page.wait_for_timeout(200)
        check("In the basket" in await page.inner_text("#slist"), "ticked entry moves to the basket")
        await page.click("#slist [data-a=stock]")
        await page.wait_for_timeout(300)
        it = next((i for i in (await state())["items"].values() if i["name"] == "Test flour"), {})
        check((it.get("stores") or [{}])[0].get("name") == "Corner shop", "stocked item records the entry's shop")
        check(it.get("qty") == 1.5 and it.get("unit") == "kg" and (it.get("provisional") or {}).get("how") == "list", "stocked item gets the entry's amount and unit, marked provisional")

        print("meal options")
        await load("#meals")
        await page.click("#pslot [data-s=lunch]")
        await page.click("#pgo")
        await page.wait_for_timeout(900)
        spins = await page.evaluate("(() => { const s = window.__spins || []; const late = s.filter(Boolean); return {n: s.length, shown: late.length, same: late.every(x => x === late[0])}; })()")
        check(spins["shown"] >= 3 and spins["same"], f"spinner is kept while recipes stream in, not rebuilt ({spins!r})")
        prompt = await page.evaluate("window.__prompts[window.__prompts.length-1]")
        check("3 different options for one lunch" in prompt and '"rank"' in prompt, "one meal asks for three ranked options")
        check(await page.locator("#pout article").count() == 3, "three options shown")
        titles = await page.locator("#pout article h3").all_inner_texts()
        check(titles[0] == OPT_BEST, f"options sorted best first ({titles!r})")
        check("Best match" in await page.inner_text("#pout article >> nth=0"), "best option is marked")
        opened = await page.evaluate("[...document.querySelectorAll('#pout details.mc')].map(d=>d.open)")
        check(opened == [True, False, False], f"only the best option starts open ({opened!r})")
        check(await page.inner_text("#stats span b") == "1", "options count as one meal to cook")
        gap = await page.evaluate("document.querySelector('#pout').getBoundingClientRect().top - document.querySelector('#pgo').getBoundingClientRect().bottom")
        check(gap >= 20, f"space between Suggest meals and the result ({gap})")
        await page.click("#pout article >> nth=1 >> summary >> nth=0")
        check(await page.locator("#pout article >> nth=1 >> [data-a=cook]").is_visible(), "tapping an option opens it")
        await page.click("#pout article >> nth=0 >> details.m >> nth=0 >> summary")
        check(await page.locator("#pout article >> nth=0 >> ol").is_visible(), "Recipe opens")
        star = page.locator("#pout article >> nth=2 >> [data-a=fav]")
        await star.click()
        await page.wait_for_timeout(200)
        check(not await page.evaluate("document.querySelectorAll('#pout details.mc')[2].open"), "star in a folded option doesn't open it")
        await page.screenshot(path=str(OUT / "5a-options.png"), full_page=True)
        await page.locator("#pout article >> nth=2 >> [data-a=fav]").click()
        await page.wait_for_timeout(200)

        print("meal plan")
        await page.evaluate("""() => { const s = JSON.parse(localStorage.getItem('pm-local')), d = n => { const t = new Date(); t.setDate(t.getDate() + n); return t.getFullYear() + '-' + String(t.getMonth() + 1).padStart(2, '0') + '-' + String(t.getDate()).padStart(2, '0'); };
          s.items['i-sea-bream'] = {...s.items['i-sea-bream'], qty: 2, expirationDate: d(-2), expirationSource: 'manual', expirationRaw: 'USE BY ' + d(-2)};
          s.items['i-potatoes'] = {...s.items['i-potatoes'], bought: d(-12), expirationDate: null};
          localStorage.setItem('pm-local', JSON.stringify(s)); }""")
        await load("#meals")
        await page.click("#pmode [data-m=multi]")
        await page.click("#pgo")
        await page.wait_for_timeout(900)
        check(await page.locator("#pout article").count() == 3, "plan has 3 meals")
        ms = await page.inner_text("#stats")
        check(await page.inner_text("#stats span b") == "4" and "meals to cook" in ms, f"Meals tab header counts meals to cook: 3 + 1 for the options ({ms!r})")
        for w in (1000, 390):
            await page.set_viewport_size({"width": w, "height": 800})
            hs = []
            for t in ("pantry", "add", "list", "meals", "history"):
                await page.click(f"#t-{t}")
                await page.wait_for_timeout(150)
                hs.append(await page.evaluate("document.querySelector('header').offsetHeight"))
                await page.screenshot(path=str(OUT / f"0-header-{w}-{t}.png"), clip={"x": 0, "y": 0, "width": w, "height": hs[-1] + 20})
            check(len(set(hs)) == 1, f"header is the same height on every tab at {w} px ({hs})")
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.evaluate("location.hash='#meals'")
        await page.wait_for_timeout(150)
        check(await page.locator("#pout .nutl").count() >= 3, "meals show nutrition per serving")
        await page.screenshot(path=str(OUT / "5-plan.png"))
        prompt = await page.evaluate("window.__prompts[window.__prompts.length-1]")
        check("what is in my kitchen. Today" in prompt, "plan prompt has no built-in location")
        check("| expires 2027-01" in prompt and "expires soonest first" in prompt, "plan prompt passes expiry dates")
        check(re.search(r"\| expires 20\d\d-\d\d(-\d\d)? \((today|tomorrow|in \d+ days)\)", prompt) is not None, "plan prompt gives days left")
        inv = prompt.split("MY KITCHEN (")[1].split("Always available")[0].strip().split("\n")[1:]
        check(inv and inv[0].startswith("i-sea-bream |") and "EXPIRED 2 days ago" in inv[0] and 'printed "USE BY' in inv[0], "expired item is listed first, marked expired with its printed label")
        dated = [l for l in inv if "| expires " in l or "EXPIRED" in l]
        check(inv[:len(dated)] == dated, "dated items come before undated ones")
        pot = next((l for l in inv if l.startswith("i-potatoes |")), "")
        check("| bought 12 days ago" in pot, f"plan prompt says how long ago an item was bought ({pot!r})")
        check("Items marked EXPIRED" in prompt and "Items without a date: judge how long they keep" in prompt, "plan prompt has the expired and undated rules")
        bream = page.locator("#pout article >> nth=0 >> .chip", has_text="Sea bream")
        check(await bream.count() == 1 and "expired" in await bream.inner_text() and "need" in (await bream.get_attribute("class")), "expired ingredient is flagged on the meal card")
        await page.locator("#pout article >> nth=0").screenshot(path=str(OUT / "5c-plan-expired.png"))

        print("location setting")
        check(not await page.is_visible("#pwhere"), "meal options start folded")
        await page.click("#popts summary")
        await page.select_option("#ptime", "20")
        check("20 min" in await page.inner_text("#poptsum"), "options summary follows the choices")
        await page.fill("#pwhere", "Lyon, France; mostly Carrefour")
        await page.dispatch_event("#pwhere", "change")
        await page.wait_for_timeout(200)
        st = await state()
        check(((st.get("settings") or {}).get("home") or {}).get("where") == "Lyon, France; mostly Carrefour", "location is saved")
        await page.click("#pgo")
        await page.wait_for_timeout(900)
        prompt = await page.evaluate("window.__prompts[window.__prompts.length-1]")
        check("my kitchen (Lyon, France; mostly Carrefour)" in prompt, "plan prompt uses the location")
        await load("#meals")
        check(await page.input_value("#pwhere") == "Lyon, France; mostly Carrefour", "location shows after reload")
        await page.click("#popts summary")
        await page.locator("#pwhere").scroll_into_view_if_needed()
        await page.screenshot(path=str(OUT / "5b-location.png"))

        print("simple meals")
        await page.evaluate("document.querySelector('#popts').open = true")
        await page.select_option("#ptime", "simple")
        check("simple" in await page.inner_text("#poptsum"), "options summary shows simple")
        await page.locator("#popts").screenshot(path=str(OUT / "5d-simple-options.png"))
        await page.click("#pgo")
        await page.wait_for_timeout(900)
        prompt = await page.evaluate("window.__prompts[window.__prompts.length-1]")
        check("SIMPLE MEALS" in prompt and "eggs on toast" in prompt and "minutes total" not in prompt, "simple asks for a simple recipe")
        check("Simple" in await page.inner_text("#pout .cov"), "plan shows it is simple")
        await page.locator("#pout").screenshot(path=str(OUT / "5e-simple-plan.png"))
        await load("#meals")
        check(await page.input_value("#ptime") == "simple", "simple stays chosen after reload")

        print("tweak")
        await page.click('#pout article[data-k="1"] summary')
        await page.click('#pout article[data-k="1"] [data-a=tweak]')
        await page.click('.tw[data-i="0"] [data-f=rm]')
        await page.click("#twch [data-c=vegetarian]")
        await page.click("#twgo")
        await page.wait_for_timeout(700)
        prompt = await page.evaluate("window.__prompts[window.__prompts.length-1]")
        check('"steps"' in prompt and "Change as little as possible" in prompt, "tweak sends the full recipe")
        check("SIMPLE MEALS" in prompt, "tweaking a simple plan keeps it simple")
        titles = await page.locator("#pout article h3").all_inner_texts()
        check(any("Goat cheese" in t for t in titles), "tweaked meal replaced")
        check(await page.locator("#pout .chg").count() >= 2, "other meal adjusted and marked")

        print("favourites")
        await page.click('#pout article[data-k="0"] [data-a=fav]')
        await page.wait_for_timeout(200)
        check(await page.is_visible("#favwrap"), "favourites section appears")
        n_plans = len((await state())["plans"])
        await page.click("#favs .fav [data-fa=again]")
        await page.wait_for_timeout(300)
        s = await state()
        check(len(s["plans"]) == n_plans + 1, "cook again creates a new plan")
        await page.screenshot(path=str(OUT / "6-favourites.png"))

        print("share")
        # record what would be shared or copied; the real share sheet and clipboard aren't in the test browser
        await page.evaluate("""() => {
          window.__shared = []; window.__copied = [];
          navigator.share = async d => { window.__shared.push(d.text) };
          Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {writeText: async t => { window.__copied.push(t) }}});
        }""")
        fav = next(iter((await state())["favs"].values()))
        await page.evaluate("document.getElementById('toast').hidden = true")
        await page.locator("#favs .fav >> nth=0").screenshot(path=str(OUT / "9-fav-row.png"))
        await page.click("#favs .fav [data-fa=share]")
        tx = await page.input_value("#shtx")
        check(tx.startswith(fav["title"]) and "Ingredients" in tx and "Method" in tx and "1. " in tx, "favourite shares its recipe as text")
        check(await page.is_visible("#shgo") and await page.is_visible("#shcp") and await page.is_visible("#shwa") and await page.is_visible("#shem"), "share sheet offers Share, Copy, WhatsApp and Email")
        await page.click("#sheet [data-sh=nut]")
        tx2 = await page.input_value("#shtx")
        check("Nutrition per serving" in tx2 and "kcal" in tx2 and ("Claude" in tx2 or "product data" in tx2), "nutrition toggle adds figures and where they come from")
        check((await page.get_attribute("#shwa", "href")).startswith("https://wa.me/?text=") and (await page.get_attribute("#shem", "href")).startswith("mailto:?subject="), "WhatsApp and email links built from the text")
        await page.evaluate("document.getElementById('toast').hidden = true")
        await page.screenshot(path=str(OUT / "9-share-meal-390.png"))
        await page.emulate_media(color_scheme="dark")
        await page.screenshot(path=str(OUT / "9-share-meal-dark.png"))
        await page.emulate_media(color_scheme="light")
        await page.click("#shgo")
        await page.wait_for_timeout(100)
        check(await page.evaluate("window.__shared.length") == 1 and await page.evaluate("window.__shared[0]") == tx2, "Share hands the text to the device's share sheet")
        await page.click("#shcp")
        await page.wait_for_timeout(100)
        check(await page.evaluate("window.__copied[0]") == tx2 and "Copied" in await page.inner_text("#shst"), "Copy text puts it on the clipboard")
        await page.click("#shx")

        check(await page.locator("#favs .fav .acts [data-fa=share]").count() == 0, "favourite's Share is in its top line, not the action row")

        # a meal card in the cook-again plan: the share icon sits in the card's top line
        card = page.locator("#pout article >> nth=0")
        was_open = await card.locator("details.mc").get_attribute("open") is not None
        check(await card.locator(".acts [data-a=share]").count() == 0 and await card.locator("summary .mh [data-a=share]").count() == 1, "meal card's Share is beside the star, not in the action row")
        await card.locator("[data-a=share]").click()
        tx = await page.input_value("#shtx")
        check(tx.startswith(fav["title"]) and "short" not in tx and "to buy" not in tx.lower(), "meal card shares the recipe without kitchen notes")
        await page.click("#shx")
        check((await card.locator("details.mc").get_attribute("open") is not None) == was_open, "tapping the share icon doesn't fold or unfold the card")

        # the several-days plan
        multi = next(p for p in (await state())["plans"].values() if p.get("multi"))
        await page.click(f'#phist [data-pid="{multi["id"]}"]')
        await page.wait_for_timeout(150)
        check(await page.locator("#pout .hrow2 > h2 + [data-a=shareplan]").count() == 1, "plan's Share sits beside its title")
        await page.screenshot(path=str(OUT / "9-plan-heading.png"))
        await page.locator("#pout article >> nth=0").screenshot(path=str(OUT / "9-plan-card.png"))
        await page.emulate_media(color_scheme="dark")
        await page.locator("#pout article >> nth=0").screenshot(path=str(OUT / "9-plan-card-dark.png"))
        await page.emulate_media(color_scheme="light")
        await page.click("#pout [data-a=shareplan]")
        tx = await page.input_value("#shtx")
        check("Day 1" in tx and "Method" in tx and all(m["title"] in tx for m in multi["meals"]), "plan shares every day's meals with recipes")
        check(("To buy" in tx) == any(not m.get("cooked") and m.get("buy") for m in multi["meals"]), "plan lists what to buy")
        await page.click("#sheet [data-sh=rec]")
        check("Method" not in await page.input_value("#shtx"), "plan without recipes is just the menu")
        await page.click("#shx")
        opt = next(p for p in (await state())["plans"].values() if p.get("opts"))
        await page.click(f'#phist [data-pid="{opt["id"]}"]')
        await page.wait_for_timeout(150)
        check(await page.locator("#pout [data-a=shareplan]").count() == 0, "an options plan has no plan share, only each option's")

        # shopping list, then a browser without a share sheet or clipboard
        await page.goto(URL + "#list")
        await page.wait_for_timeout(200)
        shown = await page.locator("#slist .row:not(.done)").count()
        check(await page.is_visible("#sshare") and await page.locator("#slist [data-a=share]").count() == 0, "list's Share is in the heading, not under the list")
        hy = await page.evaluate("[document.querySelector('#v-list h2').getBoundingClientRect(), document.getElementById('sshare').getBoundingClientRect()].map(r => r.top + r.height / 2)")
        check(abs(hy[0] - hy[1]) < 6, f"Share lines up with the heading ({hy})")
        await page.screenshot(path=str(OUT / "9-list-heading-390.png"))
        await page.set_viewport_size({"width": 320, "height": 700})
        await page.screenshot(path=str(OUT / "9-list-heading-320.png"))
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.click("#sshare")
        tx = await page.input_value("#shtx")
        check(tx.startswith("Shopping list") and tx.count("\n- ") == shown and "≈" not in tx, f"list shares the entries shown ({shown})")
        await page.click("#sheet [data-sh=price]")
        tx = await page.input_value("#shtx")
        check("≈ €" in tx and "Estimated total" in tx, "prices toggle adds estimates and a total")
        await page.screenshot(path=str(OUT / "9-share-list-390.png"))
        await page.set_viewport_size({"width": 320, "height": 700})
        await page.screenshot(path=str(OUT / "9-share-list-320.png"))
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.click("#shx")
        await page.evaluate("() => { delete navigator.share; Navigator.prototype.share = undefined; navigator.share = undefined; Object.defineProperty(navigator, 'clipboard', {configurable: true, value: undefined}) }")
        await page.click("#sshare")
        check(not await page.is_visible("#shgo") and await page.is_visible("#shcp"), "without a share sheet, Copy text leads")
        await page.click("#shcp")
        await page.wait_for_timeout(100)
        st = await page.inner_text("#shst")
        check("Copied" in st or "to copy it" in st, f"Copy falls back without the clipboard API ({st!r})")
        await page.click("#shx")
        saved_list = (await state())["shopping"]
        await page.evaluate("() => { const s = JSON.parse(localStorage.getItem('pm-local')); s.shopping = {}; localStorage.setItem('pm-local', JSON.stringify(s)) }")
        await load("#list")
        check(not await page.is_visible("#sshare"), "no Share on an empty list")
        await page.evaluate("l => { const s = JSON.parse(localStorage.getItem('pm-local')); s.shopping = l; localStorage.setItem('pm-local', JSON.stringify(s)) }", saved_list)

        print("reorder the list")
        T0 = 1796000000000
        seed = {
            "r-a": {"id": "r-a", "name": "Apples", "t": T0, "done": False},
            "r-b": {"id": "r-b", "name": "Bread", "t": T0 + 1000, "done": False},
            "r-c": {"id": "r-c", "name": "Carrots", "t": T0 + 2000, "done": False},
            "r-d": {"id": "r-d", "name": "Dates", "t": T0 + 3000, "done": False, "store": "Shop B"},
            "r-e": {"id": "r-e", "name": "Eggs", "t": T0 + 4000, "done": True, "doneAt": T0 + 5000},
        }
        await page.evaluate("l => { const s = JSON.parse(localStorage.getItem('pm-local')); s.shopping = l; delete (s.settings || {}).listorder; localStorage.setItem('pm-local', JSON.stringify(s)) }", seed)
        await load("#list")
        names = lambda: page.evaluate("[...document.querySelectorAll('#slist .row:not(.done) .nm')].map(b => b.firstChild.textContent)")
        groups = lambda: page.evaluate("[...document.querySelectorAll('#slist .shopgrp')].map(g => g.textContent.trim())")
        got = await names()
        check(got == ["Dates", "Apples", "Bread", "Carrots"], f"seeded list: Shop B, then anywhere in added order ({got})")
        check(await page.is_visible("#sord") and await page.locator("#slist .mvb").count() == 0, "Reorder sits in the heading; no arrows until it's on")
        hy = await page.evaluate("[document.querySelector('#v-list h2').getBoundingClientRect(), document.getElementById('sord').getBoundingClientRect(), document.getElementById('sshare').getBoundingClientRect()].map(r => Math.round(r.top + r.height / 2))")
        check(abs(hy[0] - hy[1]) < 6 and abs(hy[1] - hy[2]) < 3, f"Reorder and Share line up with the heading ({hy})")
        await page.click("#sord")
        check(await page.get_attribute("#sord", "aria-pressed") == "true" and "Done" in await page.inner_text("#sord"), "Reorder turns into Done")
        check(await page.locator("#slist .row:not(.done) [data-a=rm]").count() == 0 and await page.locator("#slist .row:not(.done) .mvb").count() == 4, "open rows swap Remove for arrows")
        check(await page.locator("#slist .row.done .mvb").count() == 0, "basket rows have no arrows")
        anywhere = [n for n in await names() if n != "Dates"]
        first, last = anywhere[0], anywhere[-1]
        fid = next(k for k, v in seed.items() if v["name"] == first)
        lid = next(k for k, v in seed.items() if v["name"] == last)
        check(await page.is_disabled(f'#slist .row[data-id="{fid}"] [data-a=up]') and await page.is_disabled(f'#slist .row[data-id="{lid}"] [data-a=dn]'), "the first can't go up, the last can't go down")
        await page.screenshot(path=str(OUT / "10-reorder-390.png"))
        await page.set_viewport_size({"width": 320, "height": 700})
        await page.screenshot(path=str(OUT / "10-reorder-320.png"))
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.emulate_media(color_scheme="dark")
        await page.screenshot(path=str(OUT / "10-reorder-dark.png"))
        await page.emulate_media(color_scheme="light")
        await page.click('#slist .row[data-id="r-c"] [data-a=up]')
        await page.wait_for_timeout(100)
        check(await page.evaluate("document.activeElement && document.activeElement.closest('.row') && document.activeElement.closest('.row').dataset.id") == "r-c", "focus stays on the moved row's arrow")
        await page.click('#slist .row[data-id="r-c"] [data-a=up]')
        await page.wait_for_timeout(150)
        got = [n for n in await names() if n != "Dates"]
        check(got == ["Carrots", "Apples", "Bread"], f"Carrots moved to the top ({got})")
        sh = (await state())["shopping"]
        check(isinstance(sh["r-c"].get("ord"), (int, float)) and "ord" not in sh["r-a"] and "ord" not in sh["r-b"], "a move writes only the moved entry")
        await page.click('#slist .row[data-id="r-a"] [data-a=dn]')
        await page.wait_for_timeout(150)
        got = [n for n in await names() if n != "Dates"]
        check(got == ["Carrots", "Bread", "Apples"], f"Apples moved down ({got})")
        g0 = await groups()
        check(len(g0) == 3 and g0[0].startswith("At Shop B") and g0[1].startswith("Anywhere"), f"shops A to Z, then Anywhere, then the basket ({g0})")
        await page.click('#slist .shopgrp [data-k=""][data-g=up]')
        await page.wait_for_timeout(150)
        g1 = await groups()
        check(g1[0].startswith("Anywhere") and g1[1].startswith("At Shop B"), f"a whole shop moves up ({g1})")
        lo = ((await state()).get("settings") or {}).get("listorder") or {}
        check(lo.get("shops") == ["", "Shop B"], f"shop order is saved ({lo})")
        await page.click("#sshare")
        tx = await page.input_value("#shtx")
        check(tx.index("Carrots") < tx.index("Bread") < tx.index("Apples") < tx.index("Dates"), "shared list follows the order")
        await page.click("#shx")
        await load("#list")
        got = await names()
        check(got == ["Carrots", "Bread", "Apples", "Dates"], f"order kept after a reload ({got})")
        check(await page.get_attribute("#sord", "aria-pressed") == "false" and await page.locator("#slist .row:not(.done) [data-a=rm]").count() == 4, "a reload starts outside reorder mode")
        await page.click("#sord")
        await page.click("#sord")
        check(await page.locator("#slist .mvb").count() == 0 and await page.locator("#slist .row:not(.done) [data-a=rm]").count() == 4, "Done brings back Remove")
        await page.click("#sord")
        await page.fill("#sq", "a")
        await page.wait_for_timeout(100)
        check(not await page.is_visible("#sord") and await page.locator("#slist .mvb").count() == 0, "no reordering while searching")
        await page.fill("#sq", "")
        await page.fill("#sq", "Figs")
        await page.press("#sq", "Enter")
        await page.click("#aok")
        await page.wait_for_timeout(150)
        got = [n for n in await names() if n != "Dates"]
        check(got[-1] == "Figs", f"something new goes to the bottom ({got})")
        await page.evaluate("l => { const s = JSON.parse(localStorage.getItem('pm-local')); s.shopping = l; delete s.settings.listorder; localStorage.setItem('pm-local', JSON.stringify(s)) }", saved_list)

        print("unsaved pantry changes")
        await load("#pantry")
        s = await state()
        tom_q = s["items"]["i-tomato-sauce"]["qty"]
        n_hist = len(s.get("history") or {})
        check(not await page.is_visible("#savebar"), "no save bar without changes")
        await page.click('#plist .row[data-id="i-tomato-sauce"] [data-a=inc]')
        await page.click('#plist .row[data-id="i-tomato-sauce"] [data-a=inc]')
        await page.wait_for_timeout(150)
        check(await page.is_visible("#savebar") and "1 unsaved change" in await page.inner_text("#savebar"), "plus shows the save bar")
        check((await state())["items"]["i-tomato-sauce"]["qty"] == tom_q, "plus doesn't save until Save")
        check("Was " + str(tom_q).rstrip("0").rstrip(".") in await page.inner_text('#plist .row[data-id="i-tomato-sauce"]'), "changed row shows the amount before")
        await load("#pantry")
        check(await page.locator('#plist .row.pend[data-id="i-tomato-sauce"]').count() == 1, "unsaved change survives a reload")
        await page.click('#plist .row[data-id="i-oat-drink"] [data-a=empty]')
        await page.wait_for_timeout(150)
        check("Save to keep it" in await page.inner_text("#toast") and "Add to list" in await page.inner_text("#toast"), "Empty waits for Save and still offers the list")
        await page.screenshot(path=str(OUT / "7-savebar.png"))
        await page.goto(URL + "#list")
        await page.wait_for_timeout(200)
        check("not saved yet" in await page.inner_text("#toast"), "leaving the Pantry reminds about unsaved changes")
        await page.goto(URL + "#pantry")
        await page.wait_for_timeout(200)
        await page.click("#sbsave")
        await page.wait_for_timeout(200)
        s = await state()
        check(s["items"]["i-tomato-sauce"]["qty"] == tom_q + 2 and s["items"]["i-oat-drink"]["qty"] == 0, "Save writes the amounts")
        hs = sorted(s["history"].values(), key=lambda e: e["t"])
        new = hs[n_hist - len(hs):] if len(hs) > n_hist else []
        check(sorted(e["kind"] for e in new) == ["amount", "used"], f"Save logs one event per item {[e['kind'] for e in new]}")
        amt = next((e for e in new if e["kind"] == "amount"), {})
        check(amt.get("from") == tom_q and amt.get("to") == tom_q + 2 and amt.get("itemId") == "i-tomato-sauce", "amount event records before and after")
        check(not await page.is_visible("#savebar"), "save bar goes after Save")
        await page.click('#plist .row[data-id="i-tomato-sauce"] [data-a=dec]')
        await page.click("#sbdis")
        await page.wait_for_timeout(150)
        check(not await page.is_visible("#savebar") and (await state())["items"]["i-tomato-sauce"]["qty"] == tom_q + 2, "Discard drops the change")

        print("history log")
        s = await state()
        kinds = {e["kind"] for e in s["history"].values()}
        for k in ("photo", "receipt", "hand", "edit", "listed", "ticked", "stocked", "planned", "fav"):
            check(k in kinds, f"{k} is logged")
        check(not any(e.get("kind") in ("lookup", "settings") for e in s["history"].values()), "lookups and settings aren't logged")
        check(max(len(json.dumps(e)) for e in s["history"].values()) < 400, "events stay small")
        check(((s.get("settings") or {}).get("history") or {}).get("started", 0) > 0, "logging start is recorded")
        n = len(s["history"])
        await load("#add")
        await page.fill("#mn", "Undo test item")
        await page.click("#mf button.pri")
        await page.wait_for_timeout(200)
        check(len((await state())["history"]) == n + 1, "by hand add is logged")
        await page.click("#toast button")
        await page.wait_for_timeout(200)
        check(len((await state())["history"]) == n, "Undo takes the event back out")

        print("history tab")
        await load("#history")
        check(await page.locator("#t-history.on").count() == 1, "History is the fifth tab")
        hst = await page.inner_text("#stats")
        check("this month" in hst and "spent this year" in hst and "in stock" not in hst, f"History tab header shows its own figures ({hst!r})")
        rows = await page.locator("#hlist .hrow").count()
        check(rows >= 15, f"history lists events ({rows})")
        txt = await page.inner_text("#hlist")
        check("Before history" in txt and "Receipt" in txt, "receipts from before logging show, marked as rebuilt")
        check("Amount " in txt and "Used up" in txt and "Added from a product photo" in txt, "logged events are described")
        check(not await page.is_visible("#hsum .tiles4"), "summary starts folded")
        await page.click("#hsum summary")
        await page.wait_for_timeout(100)
        sm = await page.inner_text("#hsum")
        check("Spend per month" in sm and "Spend per shop" in sm and "Most bought" in sm, "summaries show")
        check("€131.85" in sm or "131.85" in sm, "spend includes the older receipt")
        await load("#history")
        check(await page.is_visible("#hsum .tiles4"), "an opened summary stays open")
        await page.screenshot(path=str(OUT / "8-history.png"))
        await page.screenshot(path=str(OUT / "8b-history-full.png"), full_page=True)
        await page.click('#hkind [data-v=meals]')
        await page.wait_for_timeout(100)
        subs = await page.locator("#hlist .hrow > span small").all_inner_texts()
        check(subs and all(x.startswith("Meals") for x in subs), "kind filter shows only meals")
        await page.click('#hkind [data-v=list]')
        subs = await page.locator("#hlist .hrow > span small").all_inner_texts()
        check(any(x.startswith("List") for x in subs) and any(x.startswith("Meals") for x in subs), "kind filter takes several kinds")
        await page.click('#hkind [data-v=""]')
        await page.fill("#hq", "tuna")
        await page.wait_for_timeout(100)
        names = await page.locator("#hlist .hrow b").all_inner_texts()
        check(names and all("tuna" in x.lower() for x in names), "search finds by item")
        await page.fill("#hq", "")
        await page.click('#hper [data-v=m0]')
        await page.wait_for_timeout(100)
        check(await page.locator("#hlist .hrow").count() < rows, "this month hides older events")
        check("131.85" not in await page.inner_text("#hsum"), "this month leaves out the 2025 receipt")
        await page.click('#hper [data-v=pick]')
        await page.fill("#hfrom", "2025-01-01")
        await page.fill("#hto", "2025-01-31")
        await page.dispatch_event("#hto", "change")
        await page.wait_for_timeout(100)
        check("131.85" in await page.inner_text("#hsum") and await page.locator("#hlist .hrow").count() >= 1, "date range finds the old receipt")
        await page.click('#hper [data-v=""]')
        check(await page.is_visible("#hshop"), "shop filter shows")
        await page.click('#hshop [data-v="Farm shop"]')
        await page.wait_for_timeout(100)
        subs = await page.locator("#hlist .hrow > span small").all_inner_texts()
        check(subs and all("Farm shop" in x for x in subs), "shop filter shows that shop's events")
        await page.click('#hshop [data-v=""]')
        await page.click('#hlist .hrow:has-text("Amount")')
        await page.wait_for_timeout(150)
        check("What happened" in await page.inner_text("#sheet"), "tapping an event opens its details")
        await page.click('#sheet [data-ho=f]')
        await page.wait_for_timeout(150)
        check(await page.is_visible("#hitem"), "item filter set from the details")
        names = set(await page.locator("#hlist .hrow b").all_inner_texts())
        check(len(names - {"Artisan-style tomato sauce", "Mercadona", "Receipt"}) == 0 and len(names) >= 1, f"item filter keeps that item and its receipts {names}")
        await page.click("#hitemx")
        await page.set_viewport_size({"width": 320, "height": 720})
        await page.wait_for_timeout(150)
        check(await page.evaluate("document.documentElement.scrollWidth <= 320"), "no sideways scroll at 320 px")
        check(await page.evaluate("[...document.querySelectorAll('nav a')].every(a=>a.getBoundingClientRect().right<=320)"), "five tabs fit at 320 px")
        await page.screenshot(path=str(OUT / "8c-history-320.png"))
        await page.emulate_media(color_scheme="dark")
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.screenshot(path=str(OUT / "8d-history-dark.png"))
        await page.goto(URL + "#pantry")
        await page.click('#plist .row[data-id="i-tomato-sauce"] [data-a=inc]')
        await page.wait_for_timeout(150)
        await page.screenshot(path=str(OUT / "7b-savebar-dark.png"))
        await page.click("#sbdis")
        await page.emulate_media(color_scheme="light")

        print("packs")
        # an item bought in packs starts counting what's inside; prices stay per pack
        async def shelf():
            m = re.search(r"€([\d.]+)\s*on the shelves", await page.inner_text("#stats"))
            return float(m.group(1)) if m else -1
        seed = json.loads(json.dumps(STATE))
        seed["items"]["i-gyoza"] = {"id": "i-gyoza", "name": "Gyozas", "aliases": ["GYOZAS"], "qty": 1, "unit": "pack", "loc": "freezer", "food": True, "low": 0,
                                    "bought": "2026-11-20", "price": 3.0, "stores": [{"name": "Mercadona", "addr": "", "date": "2026-11-20", "price": 3.0}]}
        seed["info"]["i-gyoza"] = {"itemId": "i-gyoza", "size": "20 x 30 g", "match": "barcode", "sources": []}
        await page.evaluate("s => localStorage.setItem('pm-local', s)", json.dumps(seed))
        await load("#pantry")
        v0 = await shelf()
        await page.click('.row[data-id="i-gyoza"] .nm')
        await page.click("#dedit")
        await page.check("#epk")
        check(await page.input_value("#epn") == "20" and await page.input_value("#epg") == "600", "pack size suggested from the product's size online")
        await page.screenshot(path=str(OUT / "9a-pack-edit.png"))
        await page.click("#esave")
        await page.wait_for_timeout(200)
        g = (await state())["items"]["i-gyoza"]
        check(g["unit"] == "pc" and g["qty"] == 20 and g["pack"] == {"n": 20, "g": 600} and len(g["packs"]) == 1 and g["packs"][0]["price"] == 3, "counting what's inside turns 1 pack into 20 pc at €3.00 a pack")
        check(g["stores"][0]["price"] == 3 and g["price"] == 3, "prices stay per pack")
        await page.click("#dclose")
        check(abs(await shelf() - v0) < 0.005, "pantry value unchanged when an item starts counting pieces")
        row = await page.inner_text('.row[data-id="i-gyoza"]')
        check("20 pc" in row and "€3.00/pack" in row and "1 pack" in row, f"pantry row shows pieces, packs and the price per pack ({row!r})")
        for _ in range(6):
            await page.click('.row[data-id="i-gyoza"] [data-a=dec]')
        await page.click("#sbsave")
        await page.wait_for_timeout(200)
        check(abs(await shelf() - (v0 - 0.9)) < 0.005, "using 6 of 20 takes 6/20 of the pack's price off the value")

        await load("#add")
        await page.evaluate("""() => { window.__R0 = window.__R.receipt; window.__R.receipt = {store: 'Lidl', store_address: '', date: '2026-11-21', total: 2.4,
          lines: [{raw: 'GYOZAS', name: 'Gyozas', match: 'i-gyoza', qty: 1, unit: 'pc', total: 2.4, loc: 'freezer', food: true, skip: false, part: 1, pos: 0.3, list: null}]}; }""")
        await page.set_input_files("#rf", str(FIX / "receipt.jpg"))
        await page.wait_for_timeout(1500)
        check(await page.input_value('.rl[data-k="0"] [data-f=unit]') == "pack" and await page.input_value('.rl[data-k="0"] [data-f=pn]') == "20", "receipt line for it is read as a pack, sized like the last one")
        await page.fill('.rl[data-k="0"] [data-f=pn]', "12")
        await page.screenshot(path=str(OUT / "9b-pack-receipt.png"))
        await page.click("#rok")
        await page.wait_for_timeout(500)
        g = (await state())["items"]["i-gyoza"]
        ps = g.get("packs") or []
        check(g["qty"] == 26 and len(ps) == 2 and ps[1]["n"] == 12 and ps[1]["price"] == 2.4 and ps[1].get("store") == "Lidl" and ps[1].get("g") == 360, f"a second pack keeps its own size, price and shop ({ps!r})")
        check(g["price"] == 2.4 and g["stores"][0]["name"] == "Lidl" and g["stores"][0]["price"] == 2.4, "last price is the new pack's")
        await load("#pantry")
        check(abs(await shelf() - (v0 - 0.9 + 2.4)) < 0.005, "pantry value adds the new pack at its own price")
        await page.click('.row[data-id="i-gyoza"] .nm')
        txt = await page.inner_text("#sheet")
        check("Pack of 20 pc" in txt and "Pack of 12 pc" in txt and "14 left" in txt and "used first" in txt, "item page lists each pack, oldest used first")
        await page.screenshot(path=str(OUT / "9c-packs.png"), full_page=False)
        await page.locator("#dpk").scroll_into_view_if_needed()
        await page.screenshot(path=str(OUT / "9d-packs-list.png"))
        await page.click("#dclose")
        for _ in range(16):
            await page.click('.row[data-id="i-gyoza"] [data-a=dec]')
        await page.click("#sbsave")
        await page.wait_for_timeout(200)
        ps = (await state())["items"]["i-gyoza"]["packs"]
        check(len(ps) == 1 and ps[0]["n"] == 12 and ps[0]["left"] == 10, "using pieces empties the oldest pack first")
        check(abs(await shelf() - (v0 - 3 + 2.0)) < 0.005, "value counts what's left of each pack")

        await page.click('.row[data-id="i-gyoza"] .nm')
        await page.click("#dpk .pk >> nth=0")
        await page.fill("#pkn", "14")
        await page.screenshot(path=str(OUT / "9e-pack-fix.png"))
        await page.click("[data-pkform] .pri")
        await page.wait_for_timeout(200)
        g = (await state())["items"]["i-gyoza"]
        check(g["packs"][0]["n"] == 14 and g["packs"][0]["left"] == 12 and g["qty"] == 12 and g["packs"][0]["price"] == 2.4 and g["packs"][0]["g"] == 420 and g["pack"]["n"] == 12, "fixing a pack's size moves what's left with it, keeps its price and not the size of new packs")
        await page.emulate_media(color_scheme="dark")
        await page.locator("#dpk").scroll_into_view_if_needed()
        await page.screenshot(path=str(OUT / "9f-packs-dark.png"))
        await page.emulate_media(color_scheme="light")
        await page.click("#dclose")

        await load("#meals")
        await page.click("#pgo")
        await page.wait_for_timeout(900)
        prompt = await page.evaluate("window.__prompts[window.__prompts.length-1]")
        check("Gyozas | 12 pc (packs of 12 pc, about 30 g each)" in prompt, "meal planning sees pieces, the usual pack size and the weight")

        await page.evaluate("""() => { const s = JSON.parse(localStorage.getItem('pm-local'));
          s.shopping['t-gy'] = {id: 't-gy', name: 'Gyozas', itemId: 'i-gyoza', qty: 2, unit: 'pack', note: '', done: true, t: 1};
          localStorage.setItem('pm-local', JSON.stringify(s)); }""")
        await load("#list")
        check("€4.80" in await page.inner_text('#slist .row[data-id="t-gy"]'), "list estimate prices packs at the last pack price")
        await page.click("#slist [data-a=stock]")
        await page.wait_for_timeout(300)
        g = (await state())["items"]["i-gyoza"]
        check(g["qty"] == 36 and len(g["packs"]) == 2 and g["packs"][1]["k"] == 2 and g["packs"][1]["n"] == 12, "putting 2 packs from the list in the pantry adds 2 packs of the last size")

        await load("#pantry")
        await page.click('.row[data-id="i-gyoza"] .nm')
        await page.click("#dedit")
        await page.uncheck("#epk")
        await page.click("#esave")
        await page.wait_for_timeout(200)
        g = (await state())["items"]["i-gyoza"]
        check(g["unit"] == "pack" and "packs" not in g and abs(g["qty"] - (12/14 + 2)) < 0.01 and g["price"] == 2.4, "counting can be turned off: back to whole packs")
        await page.click("#dclose")

        print("categories")
        await page.evaluate("""d => { const s = JSON.parse(localStorage.getItem('pm-local'));
          s.items['i-garlic'].expirationDate = d; localStorage.setItem('pm-local', JSON.stringify(s)); }""", (TODAY + datetime.timedelta(days=30)).isoformat())
        await page.evaluate("localStorage.removeItem('pm-pgroup'); localStorage.removeItem('pm-psort')")
        await load("#pantry")
        check(await page.inner_text("#pgrp button.on") == "Where it’s kept", "pantry groups by where things are kept at first")
        check("Fresh herbs" in await page.inner_text('#plist .row[data-id="i-parsley"] .meta'), "a row shows its category when grouped by place")
        check(not await page.is_visible("#pcnote"), "no sorting note in the place view")
        await page.click("#pgrp [data-g=cat]")
        check(await page.locator('#plist .grp[data-g="fresh"] .row[data-id="i-parsley"]').count() == 1, "category view groups items by category")
        check(await page.locator('#plist .grp[data-g="x:Coffee"] .row[data-id="i-coffee-capsules"]').count() == 1, "the household's own category is a group")
        check("Fridge" in await page.inner_text('#plist .row[data-id="i-sea-bream"] .meta'), "a row shows where it's kept when grouped by category")
        un = sum(1 for i in (await state())["items"].values() if not i.get("cat"))
        check(await page.is_visible("#pcnote") and f"{un} items have no category yet" in await page.inner_text("#pcnote"), f"category view offers to sort the items without one ({un})")
        await page.screenshot(path=str(OUT / "10a-categories.png"))
        await load("#pantry")
        check(await page.inner_text("#pgrp button.on") == "Category", "the chosen grouping is remembered")
        await page.click("#pcsort")
        await page.wait_for_timeout(800)
        check(await page.locator("#sheet .csr").count() == un, "sorting lists every item without a category")
        cs = lambda i: page.locator(f'#sheet .csr[data-id="{i}"] select').input_value()
        check(await cs("i-basmati") == "grains" and await cs("i-mistura-intenso") == "x:Coffee", "Claude's categories are filled in, own categories included")
        check(await cs("i-gazpacho") == "" and await cs("i-garlic") == "veg", "an unknown category is dropped; items Claude skipped get a guess from the name")
        pr = await page.evaluate("window.__prompts.filter(p => p.includes('Sort these household pantry items')).pop()")
        check("x:Coffee: Coffee" in pr and "i-basmati | Basmati rice | Cupboard" in pr and "i-parsley |" not in pr, "the sorting prompt lists the categories and only unsorted items")
        await page.screenshot(path=str(OUT / "10b-sort-review.png"))
        await page.select_option('#sheet .csr[data-id="i-gazpacho"] select', "other")
        await page.click("#csok")
        await page.wait_for_timeout(300)
        s = await state()
        check(s["items"]["i-basmati"].get("cat") == "grains" and s["items"]["i-gazpacho"].get("cat") == "other" and s["items"]["i-garlic"].get("cat") == "veg"
              and s["items"]["i-parsley"].get("cat") == "fresh", "saving the review sets the categories")
        check(s["items"]["i-coriander"].get("cat") == "fresh", "a herb's name alone is guessed as fresh herbs")
        check("sorted" in await page.inner_text("#toast"), "sorting says how many were sorted")
        left = sum(1 for i in s["items"].values() if not i.get("cat"))
        check((left == 0) == (not await page.is_visible("#pcnote")), f"the sorting note goes once everything has a category ({left} left)")

        print("sort and filter")
        await page.click("#pfbtn")
        check("Sort and filter" in await page.inner_text("#sheet"), "Filter opens the sort and filter sheet")
        check(await page.locator("#pfst button").count() >= 3, "shop filter is in the sheet")
        await page.click('#pfc [data-fc="veg"]')
        await page.click('#pfc [data-fc="fruit"]')
        await page.click('#pfs [data-sort="soon"]')
        await page.wait_for_timeout(150)
        await page.screenshot(path=str(OUT / "10c-filter-sheet.png"))
        await page.click("#pfok")
        vis = await page.evaluate("[...document.querySelectorAll('#plist .row')].map(r => r.dataset.id)")
        cats = {s["items"][i].get("cat") for i in vis}
        check(vis and cats <= {"veg", "fruit"}, f"category filter shows only those categories {cats}")
        check("2" in await page.inner_text("#pfbtn"), "Filter button counts the filters that are on")
        acts = await page.inner_text("#pact")
        check("Veg" in acts and "Fruit" in acts and "Use first" in acts, "the filters and sort that are on show as chips")
        veg = await page.evaluate("[...document.querySelectorAll('#plist .grp[data-g=veg] .row')].map(r => r.dataset.id)")
        check(veg[:1] == ["i-garlic"], f"Use first puts the dated item first ({veg[:2]})")
        await page.screenshot(path=str(OUT / "10d-filtered.png"))
        await page.click('#pact [data-rm="c"][data-v="fruit"]')
        cats = {s["items"][i].get("cat") for i in await page.evaluate("[...document.querySelectorAll('#plist .row')].map(r => r.dataset.id)")}
        check(cats == {"veg"}, "removing a chip removes that filter")
        await page.click("#pact [data-clr]")
        check(not await page.is_visible("#pact") and await page.locator("#plist .row").count() >= 50, "Clear all shows everything again")
        veg = await page.evaluate("[...document.querySelectorAll('#plist .grp[data-g=veg] .row')].map(r => r.dataset.id)")
        check(veg[:1] != ["i-garlic"], "sorting by name again")
        await page.set_viewport_size({"width": 320, "height": 700})
        await page.screenshot(path=str(OUT / "10e-categories-320.png"))
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.emulate_media(color_scheme="dark")
        await page.click("#pfbtn")
        await page.click('#pfc [data-fc="fresh"]')
        await page.screenshot(path=str(OUT / "10f-filter-dark.png"))
        await page.click("#pfclr")
        await page.click("#pfok")
        await page.emulate_media(color_scheme="light")

        print("category on an item")
        await page.click('.row[data-id="i-gazpacho"] .nm')
        await page.wait_for_timeout(200)
        check("Other" in await page.inner_text("#sheet .mut"), "item page shows its category")
        await page.click("#dedit")
        check(await page.input_value("#ec") == "other", "Edit item shows the category")
        await page.select_option("#ec", "+")
        await page.fill("#ecn", "Soups")
        await page.screenshot(path=str(OUT / "10g-edit-category.png"))
        await page.click("#esave")
        await page.wait_for_timeout(300)
        s = await state()
        check(s["items"]["i-gazpacho"].get("cat") == "x:Soups", "a new category of the household's own is saved")
        check(any(e.get("itemId") == "i-gazpacho" and "category Soups" in (e.get("note") or "") for e in s["history"].values()), "the category change is in History")
        await page.click("#dclose")
        check(await page.locator('#plist .grp[data-g="x:Soups"] .row[data-id="i-gazpacho"]').count() == 1, "the new category is a group")
        await page.evaluate("localStorage.removeItem('pm-pgroup')")

        print("long receipt photo")
        # a very long receipt is cut into slices, never more than Claude takes in one call
        def png(w, h):
            import struct, zlib
            row = b"\x00" + b"\xff" * w
            body = zlib.compress(row * h, 9)
            chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
            return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) + chunk(b"IDAT", body) + chunk(b"IEND", b"")
        await page.evaluate("s => localStorage.setItem('pm-local', s)", json.dumps(STATE))
        await load("#add")
        await page.evaluate("window.__imgCounts = []")
        await page.set_input_files("#rf", {"name": "long.png", "mimeType": "image/png", "buffer": png(800, 12000)})
        await page.wait_for_timeout(2500)
        counts = await page.evaluate("window.__imgCounts")
        check(counts and 1 < counts[-1] <= 4, f"a very long receipt is sent as at most 4 slices ({counts})")
        check(await page.locator("#review .rl").count() == 3 and "at most" not in await page.inner_text("#rstat"), "the long receipt is read without an image error")
        await page.evaluate("() => { const s = document.querySelector('#rdis'); if (s) s.click(); }")

        print("connection indicator")
        # a second page with a simulated shared db whose snapshots the test sends by hand
        live = await ctx.new_page()
        live.on("pageerror", lambda e: errors.append(str(e)))
        await live.add_init_script("""
window.__snaps = {}; window.__canWrite = !sessionStorage.getItem('viewer');
window.claude = { use: async (name) => {
  if (name === 'db') return {
    collection: c => ({ onSnapshot: (ok, bad) => { window.__snaps[c] = { ok, bad }; return () => {}; } }),
    doc: k => ({ set: async v => { (window.__writes = window.__writes || {})[k] = v; }, delete: async () => {} }) };
  if (name === 'user') return { can: async () => window.__canWrite, id: async () => 'u-me',
    profiles: async ids => Object.fromEntries(ids.map(i => [i, { name: i === 'u-sam' ? 'Sam' : '' }])) };
  return null;
}};
window.__send = (fromCache) => { for (const c in window.__snaps) window.__snaps[c].ok({ docs: [], metadata: { fromCache } }); };
""")

        async def dot():
            await live.wait_for_timeout(150)
            return (await live.inner_text("#stats .live")).strip()

        await live.goto(URL + "#pantry")
        await live.wait_for_timeout(300)
        check(await dot() == "Connecting…", "indicator says connecting until the shared data arrives")
        await live.evaluate("__send(true)")
        check(await dot() == "Connecting…", "cached data alone doesn't count as connected")
        await live.evaluate("__send(false)")
        check(await dot() == "Shared live", "indicator says shared live once the data arrives")
        await live.screenshot(path=str(OUT / "0-live.png"), clip={"x": 0, "y": 0, "width": 390, "height": 110})
        await live.evaluate("__send(true)")
        check(await dot() == "Offline", "indicator says offline when updates come only from the cache")
        await live.evaluate("__send(false)")
        check(await dot() == "Shared live", "indicator recovers when the server is back")
        await live.context.set_offline(True)
        await live.wait_for_timeout(200)
        check(await dot() == "Offline", "indicator says offline when the device is offline")
        await live.screenshot(path=str(OUT / "0-offline.png"), clip={"x": 0, "y": 0, "width": 390, "height": 110})
        await live.context.set_offline(False)
        await live.wait_for_timeout(200)
        check(await dot() == "Shared live", "indicator recovers when the device is back online")
        await live.evaluate("window.__snaps.items.bad({ code: 'unavailable' })")
        check(await dot() == "Offline", "indicator says offline when the connection is lost")
        print("last edited by")
        await live.evaluate("""window.__snaps.items.ok({ metadata: { fromCache: false }, docs: [{ id: 'i-x',
          data: () => ({ id: 'i-x', name: 'Test oats', qty: 1, unit: 'pack', loc: 'pantry', by: 'u-sam', at: Date.now() }) }] })""")
        await live.wait_for_timeout(200)
        await live.click('.row[data-id="i-x"] .nm')
        await live.wait_for_timeout(300)
        txt = await live.inner_text("#sheet")
        check("Last edited by Sam today at" in txt, "item shows who last edited it")
        await live.screenshot(path=str(OUT / "2c-edited-by.png"))
        await live.click("#dclose")
        await live.click('#plist .row[data-id="i-x"] [data-a=inc]')
        await live.click("#sbsave")
        await live.wait_for_timeout(600)
        w = await live.evaluate("Object.entries(window.__writes || {}).filter(([k]) => k.startsWith('items/')).map(([, v]) => v)")
        check(any(v.get("id") == "i-x" and v.get("by") == "u-me" and v.get("at") for v in w), "saving stamps the editor's id and time")
        await live.evaluate("sessionStorage.setItem('viewer', '1')")
        await live.reload()
        await live.wait_for_timeout(300)
        await live.evaluate("__send(false)")
        check(await dot() == "View only", "indicator says view only for someone who can't edit")
        await live.close()

        print("a dish to a shopping list")
        await page.evaluate("s => localStorage.setItem('pm-local', s)", json.dumps(STATE))
        await load("#list")
        await page.click("#sdish")
        await page.wait_for_timeout(300)
        check(await page.is_visible("#pdish") and not await page.is_visible("#pslot"), "Shop for a dish opens the dish field on Meals")
        await page.click("#pgo")
        check("Type the dish" in await page.inner_text("#pstat"), "an empty dish is asked for")
        await page.fill("#pdish", "Lasagne")
        await page.fill("#pdsv", "4")
        await page.click("#popts > summary")
        check(await page.is_visible("#pnote") and not await page.is_visible("#puse"), "options that don't apply to a dish are hidden")
        await page.click("#popts > summary")
        await page.evaluate("scrollTo(0, 0)")
        await page.screenshot(path=str(OUT / "11a-dish.png"))
        await page.click("#pgo")
        await page.wait_for_selector("#dpgo")
        prompt = await page.evaluate("window.__prompts[window.__prompts.length-1]")
        check("Lasagne" in prompt and "Servings: 4." in prompt and '"shop":"1 pc","basic":false' in prompt, "dish prompt has the dish, servings and shopping fields")
        ticks = await page.evaluate("[...document.querySelectorAll('.dp')].map(l => [l.querySelector('span').firstChild.data, l.querySelector('input').checked])")
        check(ticks == [["Lasagne sheets", True], ["Beef mince", True], ["Onion", True], ["Dried oregano", False], ["Chopped tomatoes (tin)", False], ["Garlic", False]], f"missing things ticked, basics and stock not ({ticks!r})")
        await page.wait_for_timeout(700)
        await page.screenshot(path=str(OUT / "11b-dish-list.png"))
        await page.emulate_media(color_scheme="dark")
        await page.set_viewport_size({"width": 320, "height": 700})
        await page.screenshot(path=str(OUT / "11c-dish-list-320-dark.png"))
        await page.emulate_media(color_scheme="light")
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.click(".dp >> nth=2")
        await page.click(".dp >> nth=3")
        await page.click(".dp >> nth=5")
        check(await page.inner_text("#dpgo") == "Add 4 to the list", "button counts what is ticked")
        n0 = len((await state())["shopping"])
        await page.click("#dpgo")
        await page.wait_for_timeout(300)
        L = {x["name"]: x for x in (await state())["shopping"].values()}
        check(len(L) == n0 + 4 and "Onion" not in L, "only ticked things are added")
        check((L["Beef mince"]["qty"], L["Beef mince"]["unit"]) == (500, "g") and (L["Lasagne sheets"]["qty"], L["Lasagne sheets"]["unit"]) == (1, "pack"), "list uses shop amounts")
        check(L["Garlic"]["itemId"] == "i-garlic" and "for Lasagne" in L["Garlic"]["note"], "a kitchen item is listed as that item, with the dish as note")
        card = page.locator("#pout article >> nth=0")
        check("3 to buy" in await card.inner_text() and "Basics to check" in await card.inner_text(), "recipe card separates basics")
        await card.screenshot(path=str(OUT / "11d-dish-card.png"))
        await card.locator("[data-a=dishlist]").click()
        check(await page.locator(".dp input:disabled").count() == 4, "things already listed can't be added twice")
        await page.click("#dpx")
        check(await card.locator("ol").is_visible(), "See recipe opens the recipe")
        await card.locator("[data-a=tweak]").click()
        await page.click("#twgo")
        await page.wait_for_timeout(400)
        prompt = await page.evaluate("window.__prompts[window.__prompts.length-1]")
        check('"basic":true' in prompt and '"shop" is how much to pick up' in prompt, "tweaking a dish keeps its shopping fields")
        await page.keyboard.press("Escape")
        await load("#meals")
        check(await page.input_value("#pdish") == "Lasagne" and await page.is_visible("#pdish"), "the dish is remembered")
        await page.click("#pmode [data-m=one]")
        check(await page.inner_text("#pgo") == "Suggest meals" and not await page.is_visible("#pdish"), "One meal still works as before")
        await page.click("nav a[href='#list']")
        await page.wait_for_timeout(300)
        await page.screenshot(path=str(OUT / "11e-list-entry.png"))

        check(not errors, "no page errors " + ("" if not errors else str(errors)))
        await browser.close()

    print("\n" + ("PASSED" if not failures else f"FAILED: {len(failures)}"))
    sys.exit(1 if failures else 0)


asyncio.run(main())
