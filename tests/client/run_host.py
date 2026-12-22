#!/usr/bin/env python3
"""Режим ведучої: мітки під час слухання, нотатки, зсув на сусідній абзац, план випуску, збереження після видалення книги."""
import functools, http.server, json, os, sys, tempfile, threading

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
from helpers import make_epub, page, run_tool  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

SHOTS = os.environ.get('SHOTS')   # тека для знімків екрана (необов'язково)
fails = []
def check(name, ok, detail=''):
    print(('ok   ' if ok else 'FAIL ') + name + ('' if ok else '  -> %s' % (detail,)))
    if not ok: fails.append(name)

tmp = tempfile.mkdtemp()
par = lambda c, n: f'Абзац {c}-{n}. ' + 'Вечір повільно спускався на дахи старого міста, і ніхто не помічав цього. ' * 24
epub = make_epub(os.path.join(tmp, 'book.epub'), [(f'c{c}.xhtml', page(f'Розділ {c}', *[par(c, n) for n in range(1, 7)])) for c in (1, 2, 3)],
                 title='Тестова книга', author='Автор Тестовий')
r = run_tool(epub, '--out', tmp)
assert r.returncode == 0, r.stdout + r.stderr
book_zip = os.path.join(tmp, 'book.audiobook.zip')

class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a, **k): pass
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=os.path.join(ROOT, 'site')))
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = 'http://127.0.0.1:%d/' % srv.server_address[1]
errors = []

with sync_playwright() as p:
    browser = p.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
    ctx = browser.new_context(viewport={'width': 390, 'height': 844}, has_touch=True)
    ctx.grant_permissions(['clipboard-read', 'clipboard-write'])
    pg = ctx.new_page()
    pg.on('pageerror', lambda e: errors.append(str(e)))
    pg.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
    def shot(n):
        if SHOTS: pg.wait_for_timeout(300); pg.screenshot(path=os.path.join(SHOTS, n + '.png'))
    def mark(k): pg.click(f'#hostRow [data-k={k}]')
    def items(): return pg.evaluate("marks.items")
    def stored(): return pg.evaluate("async () => { const r = await getBlob(marksKey(cur.id)); return r ? r.items : null; }")
    def seek(ch, i, plus=0.03):   # на абзац i розділу ch (з запасом на 2 с реакції)
        pg.evaluate("([c, i, d]) => { audio.pause(); seekTo(offs[c] + chapterText(c)[i][0] + 2 * speed + d); }", [ch, i, plus]); pg.wait_for_timeout(150)
    def start():
        pg.goto(URL); pg.wait_for_selector('.book')
        pg.click('.book'); pg.wait_for_function("ready && marks !== null"); pg.evaluate("audio.pause()")
    pg.goto(URL)
    pg.set_input_files('#fileInput', book_zip)
    pg.wait_for_function("document.getElementById('importStatus').textContent.includes('додано')", timeout=20000)
    check('без міток розділу «Плани випусків» немає', pg.inner_text('#plans') == '')
    start()
    lens = pg.evaluate("cur.chapters.map((c, i) => chapterText(i).length)")
    check('у тестовій книзі є абзаци', all(n >= 4 for n in lens), lens)
    check('за замовчуванням режим вимкнено, кнопок немає', not pg.is_visible('#hostRow'))
    pg.click('#moreBtn'); check('у меню «Ще» є перемикач', 'вимкнено' in pg.inner_text('#hostBtn')); shot('0-more')
    pg.click('#hostBtn')
    check('після ввімкнення видно 4 мітки й «План»', pg.is_visible('#hostRow') and pg.locator('#hostRow button').count() == 5)
    over = pg.evaluate("[...document.querySelectorAll('#hostRow button')].filter(b => b.scrollWidth > b.clientWidth).length")
    check('підписи кнопок вміщаються', over == 0, over)
    pg.wait_for_timeout(1900); shot('1-player')

    # --- мітка: абзац, що щойно звучав ---
    seek(0, 2); mark('talk')
    m = items()
    check('мітка запам\'ятала тип, розділ і абзац', len(m) == 1 and m[0]['k'] == 'talk' and m[0]['ch'] == 0 and m[0]['p'] == 2, m)
    check('у мітці текст абзацу', m[0]['q'] == pg.evaluate("chapterText(0)[2][1]"), m)
    check('після мітки видно плашку', pg.is_visible('#markBar') and 'Обговорити' in pg.inner_text('#markBar'))
    check('лічильник на кнопці «План»', pg.inner_text('#marksBtn b') == '1'); shot('2-bar')
    seek(0, 3, -1.5); mark('fun')
    check('реакція ≈2 с: мітка на початку нового абзацу лягає на попередній', items()[1]['p'] == 2, items()[1])
    pg.click('#markBar button:has-text("Скасувати")')
    check('«Скасувати» прибирає мітку', len(items()) == 1 and not pg.is_visible('#markBar'))
    seek(1, 0); mark('quote')
    pg.click('#markBar button:has-text("Раніше")')
    m = items()[1]
    check('«Раніше» переходить у кінець попереднього розділу', m['ch'] == 0 and m['p'] == lens[0] - 1, m)
    pg.click('#markBar button:has-text("Нотатка")')
    check('поле нотатки одразу активне', pg.evaluate("document.activeElement.id") == 'dlgInput')
    pg.fill('#dlgInput', 'Аня буде проти <b>'); shot('3-note'); pg.click('#dlgOk'); pg.wait_for_function("marks.items[1].note !== ''")
    playing = pg.evaluate("async () => { await audio.play(); return !audio.paused; }"); mark('argue')
    check('мітка не зупиняє книгу', playing and not pg.evaluate("audio.paused")); pg.evaluate("audio.pause()")
    pg.wait_for_timeout(700); seek(2, 1); mark('fun'); pg.wait_for_timeout(200)
    check('мітки записано у сховище', len(stored()) == 4, stored())
    pg.click('#hostRow [data-k=fun]', click_count=2, delay=10); check('випадковий подвійний дотик не дає зайвих міток', len(items()) <= 5, len(items()))
    if len(items()) == 5: pg.click('#markBar button:has-text("Скасувати")')

    # --- перезапуск ---
    start()
    check('після перезапуску режим і мітки на місці', pg.is_visible('#hostRow') and len(items()) == 4 and items()[1]['note'] == 'Аня буде проти <b>')

    # --- план ---
    pg.click('#marksBtn')
    heads = lambda: pg.locator('#marksList .vh').all_inner_texts()
    check('план за розділами', len(heads()) == 3 and 'РОЗДІЛ 1' in heads()[0].upper(), heads()); shot('4-plan')
    pg.click('#marksByType'); check('план за мітками', len(heads()) == 4 and 'ЦИТАТА' in heads()[0].upper(), heads())
    pg.click('#marksByCh')
    pg.click('#marksList .mk >> nth=0'); check('мітка розгортається', pg.locator('.mk.open .mbtns').count() == 2)
    pg.click('.mk.open .top'); pg.click('#marksList .mk >> nth=1'); shot('5-open')
    n0 = [x for x in items() if x['k'] == 'quote'][0]['p']
    pg.click('.mk.open button:has-text("‹ Абзац")'); check('зсув абзацу в плані', [x for x in items() if x['k'] == 'quote'][0]['p'] == n0 - 1)
    pg.click('.mk.open button[aria-label="Змінити на: Смішне"]'); check('зміна типу', sum(x['k'] == 'fun' for x in items()) == 2)
    pg.click('.mk.open button[aria-label="Змінити на: Цитата"]')
    pg.click('#marksCopy'); pg.wait_for_timeout(200)
    t = pg.evaluate("navigator.clipboard.readText()")
    check('текст плану', all(x in t for x in ['«Тестова книга», Автор Тестовий', '4 мітки', '— Розділ 1 —', '✏️ Аня буде проти <b>', '💬 Цитата', '😂 Смішне']), t)
    if SHOTS: open(os.path.join(SHOTS, 'plan.txt'), 'w').write(t)
    pg.evaluate("navigator.share = async d => { window.__shared = d; }")
    pg.click('#marksShare'); check('«Поділитися» віддає той самий план', pg.evaluate("window.__shared.text") == t)

    # --- слухати з мітки й повернутись ---
    pg.evaluate("audio.currentTime = 5"); pg.click('#marksList .mk >> nth=3'); pg.click('.mk.open button:has-text("Слухати")')
    pg.wait_for_function("!audio.paused && audio.currentTime > 30")
    check('«Слухати» переходить до мітки', abs(pg.evaluate("audio.currentTime - offs[2] - marks.items[3].t")) < 2)
    shot('6-back'); pg.click('#markBar button:has-text("Назад на")'); pg.wait_for_timeout(200)
    check('«Назад» повертає на місце', 4 < pg.evaluate("audio.currentTime") < 9, pg.evaluate("audio.currentTime")); pg.evaluate("audio.pause()")

    # --- бібліотека, видалення книги ---
    pg.click('#backBtn'); pg.wait_for_selector('#plans .vrow')
    check('у бібліотеці є план', '4 мітки' in pg.inner_text('#plans')); shot('7-library')
    pg.click('.book'); pg.wait_for_selector('#player', state='visible')
    pg.click('#moreBtn'); pg.click('#delBtn'); check('попередження про мітки', 'Мітки' in pg.inner_text('#dlgText')); pg.click('#dlgOk')
    pg.wait_for_selector('.empty'); pg.wait_for_selector('#plans .vrow')
    pg.click('#plans .vrow'); check('план доступний без книги', pg.locator('#marksList .mk').count() == 4)
    pg.click('#marksList .mk >> nth=0'); pg.click('.mk.open button:has-text("Слухати")'); pg.wait_for_timeout(200)
    check('без книги «Слухати» пояснює причину', 'вже немає' in pg.inner_text('#toast'))
    pg.click('.mk.open button:has-text("Видалити")'); pg.wait_for_function("document.getElementById('plans').textContent.includes('3 мітки')")
    check('видалення однієї мітки', pg.locator('#marksList .mk').count() == 3)
    pg.click('#sheetMarks .bg', position={'x': 5, 'y': 5})
    pg.set_input_files('#fileInput', book_zip); pg.wait_for_selector('.book', timeout=20000)
    start(); check('книгу додано знову: мітки повернулись', len(items()) == 3)
    pg.click('#marksBtn'); pg.click('#marksClear'); pg.click('#dlgOk'); pg.wait_for_function("marks.items.length === 0"); pg.wait_for_timeout(200)
    check('«Видалити всі» очищує сховище', stored() is None)

    # --- мітки не прочитались: старі не можна перезаписати ---
    mark('fun'); pg.wait_for_timeout(200)
    pg.goto(URL); pg.wait_for_selector('.book')
    pg.evaluate("(() => { const g = IDBObjectStore.prototype.get; IDBObjectStore.prototype.get = function (k) { if (String(k).startsWith('marks/')) throw new Error('тест'); return g.apply(this, arguments); }; })()")
    pg.click('.book'); pg.wait_for_function("ready"); mark('talk'); pg.wait_for_timeout(200)
    check('якщо мітки не прочитано, нова не стирає старі', pg.evaluate("marks") is None and len(pg.evaluate("tx('blobs','readonly', s => s.getAll(IDBKeyRange.bound('marks/', 'marks/~')))")[0]['items']) == 1)

    start()
    for w, h in ((375, 667), (393, 852), (430, 932)):
        pg.set_viewport_size({'width': w, 'height': h}); pg.wait_for_timeout(150)
        b = pg.evaluate("document.querySelector('.tools').getBoundingClientRect().bottom")
        o = pg.evaluate("[...document.querySelectorAll('#hostRow button')].filter(b => b.scrollWidth > b.clientWidth).length + (document.documentElement.scrollWidth > innerWidth ? 1 : 0)")
        check(f'{w}×{h}: усе вміщається без прокрутки', b <= h and o == 0, (b, o, pg.evaluate("[...document.querySelectorAll('#hostRow button')].map(b => [b.scrollWidth, b.clientWidth])")))
        mark('quote'); q = pg.evaluate("document.getElementById('markBar').getBoundingClientRect().top"); check(f'{w}×{h}: плашка не вилазить за верх', q >= 40, q)
        shot(f'8-{w}'); pg.click('#markBar button:has-text("Скасувати")')
    pg.click('#moreBtn'); pg.click('#hostBtn'); check('вимкнення прибирає кнопки', not pg.is_visible('#hostRow'))
    browser.close()

real = [e for e in errors if 'Failed to load resource' not in e]
print('ERRORS:', real)
if fails: print('FAILED:', fails); sys.exit(1)
print('усе гаразд')
