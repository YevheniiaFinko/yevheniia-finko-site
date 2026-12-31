#!/usr/bin/env python3
"""Збирає статичні українські сторінки в ua/ з EN-сторінок і їхнього ?lang=ua.

Навіщо: пошук і AI-боти (GPTBot, ClaudeBot, PerplexityBot) часто не виконують JS,
тож українська версія мусить лежати в HTML. Запускати після БУДЬ-ЯКОЇ зміни
сторінок або перекладів, і комітити ua/ разом зі зміною:

    python3 prerender.py

Потрібен Google Chrome. Скрипт піднімає локальний сервер, бере DOM після JS
для <page>?lang=ua, ставить українські мета-теги і виправляє шляхи.
"""
import http.server, json, re, socketserver, subprocess, sys, threading, functools, pathlib

ROOT = pathlib.Path(__file__).resolve().parent
SITE = 'https://yevheniia-finko-site.vercel.app'
CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'

PAGES = {
    'code.html': {
        'title': 'Євгенія Фінко · Засновниця, операторка та стратегиня AI-систем',
        'desc': 'Знайдіть, де бізнес втрачає гроші, і виправте це однією AI-системою, якою керує команда. Засновниця, операторка та стратегиня AI-систем, Барселона.',
    },
    'service.html': {
        'title': 'Profit Leak Audit і Money on the Table · Євгенія Фінко',
        'desc': 'Profit Leak Audit і Money on the Table: знайти, де бізнес втрачає гроші, і виправити один процес AI-системою, якою керує команда.',
    },
    'ai-roles.html': {
        'title': 'AI-ролі · Євгенія Фінко',
        'desc': 'Приклади AI-ролей під один процес і один бізнес-результат: фінанси, постачання і склад, робота з клієнтами, маркетинг, операції.',
    },
    'courses.html': {
        'title': 'Курси: збудуй свою AI-систему з Claude · Євгенія Фінко',
        'desc': 'Курси Євгенії Фінко: безкоштовний Старт, Mastery (Claude, який веде весь твій тиждень) і Рілс-система. Українською й англійською.',
    },
}
PAGE_NAMES = set(PAGES)
ROOT_ONLY = {'privacy.html'}  # обидві мови вже в HTML, лишається в корені

# Перед усіма скриптами: на /ua/... без ?lang=ua додаємо його, щоб скрипти сторінки
# (форма, кроки методу) теж працювали українською.
FORCE_UA = ('<script>if(!/[?&]lang=ua/.test(location.search)){var s=location.search?location.search+"&lang=ua":"?lang=ua";'
            'history.replaceState(null,"",location.pathname+s+location.hash)}</script>')


def serve():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    handler = functools.partial(Quiet, directory=str(ROOT))
    httpd = socketserver.TCPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def dump(url):
    out = subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--no-first-run',
                          '--virtual-time-budget=8000', '--dump-dom', url],
                         capture_output=True, text=True, timeout=90)
    if '<html' not in out.stdout:
        sys.exit(f'Chrome не віддав DOM для {url}:\n{out.stderr[-800:]}')
    return out.stdout


def set_meta(html, attr, key, value):
    pat = re.compile(r'<meta\s+(?:name|property)="%s"\s+content="[^"]*"\s*/?>' % re.escape(key))
    tag = f'<meta {attr}="{key}" content="{value}"/>'
    return pat.sub(tag, html, count=1) if pat.search(html) else html.replace('</title>', '</title>\n' + tag, 1)


def fix(page, html, meta):
    ua_url = f'{SITE}/ua/{page}'
    # Те, що Tailwind CDN і аналітика вставили під час рендеру, сторінка згенерує сама.
    html = re.sub(r'<style>[^<]*?tailwindcss[^<]*?</style>', '', html, flags=re.S)
    html = re.sub(r'<html([^>]*)\slang="[^"]*"', r'<html\1 lang="uk"', html, count=1)
    html = re.sub(r'<title>.*?</title>', f'<title>{meta["title"]}</title>', html, count=1, flags=re.S)
    for attr, key, val in [('name', 'description', meta['desc']), ('property', 'og:title', meta['title']),
                           ('property', 'og:description', meta['desc']), ('property', 'og:url', ua_url),
                           ('property', 'og:locale', 'uk_UA'), ('property', 'og:locale:alternate', 'en_US'),
                           ('name', 'twitter:title', meta['title']), ('name', 'twitter:description', meta['desc'])]:
        if key.startswith('twitter') and f'name="{key}"' not in html:
            continue
        html = set_meta(html, attr, key, val)
    # FAQ-розмітка англійською не має стояти на українській сторінці.
    def drop_faq(m):
        data = json.loads(m.group(1))
        if '@graph' in data:
            data['@graph'] = [g for g in data['@graph'] if g.get('@type') != 'FAQPage']
        return '<script type="application/ld+json">\n' + json.dumps(data, ensure_ascii=False, indent=2) + '\n</script>'
    html = re.sub(r'<script type="application/ld\+json">(.*?)</script>', drop_faq, html, flags=re.S)
    html = re.sub(r'<link rel="canonical"[^>]*>', f'<link rel="canonical" href="{ua_url}"/>', html, count=1)
    # Відносні шляхи до файлів: з /ua/ на корінь.
    html = re.sub(r'(\ssrc=")(?!https?:|/|data:|#)', r'\1/', html)
    # Посилання: EN-сторінки (без lang=ua) ведуть у корінь, UA лишаються в /ua/.
    def href(m):
        url = m.group(2)
        if url.startswith('?lang=en'):
            return f'{m.group(1)}/{page}"'
        if url.startswith('?lang=ua'):
            return f'{m.group(1)}{page}"'
        name = re.split(r'[?#]', url, maxsplit=1)[0]
        if name in ROOT_ONLY:
            return f'{m.group(1)}/{url}"'
        if name in PAGE_NAMES and 'lang=ua' not in url:
            return f'{m.group(1)}/{url}"'
        if name in PAGE_NAMES:
            return f'{m.group(1)}{url}"'
        if re.match(r'^(?!https?:|/|#|mailto:|tel:)[\w.-]+\.(jpg|jpeg|png|webp|svg|pdf|js)$', url):
            return f'{m.group(1)}/{url}"'
        return m.group(0)
    html = re.sub(r'(\shref=")([^"]*)"', href, html)
    html = html.replace('<head>', '<head>\n' + FORCE_UA, 1)
    html = re.sub(r'^\s*<!doctype[^>]*>\s*', '', html, flags=re.I)
    return '<!DOCTYPE html>\n' + html


def main():
    httpd = serve()
    port = httpd.server_address[1]
    (ROOT / 'ua').mkdir(exist_ok=True)
    for page, meta in PAGES.items():
        html = dump(f'http://127.0.0.1:{port}/{page}?lang=ua')
        (ROOT / 'ua' / page).write_text(fix(page, html, meta), encoding='utf-8')
        print('ua/' + page)
    httpd.shutdown()


if __name__ == '__main__':
    main()
