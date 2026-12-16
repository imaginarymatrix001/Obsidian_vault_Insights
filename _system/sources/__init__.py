import requests, re, ipaddress, socket
from urllib.parse import urlsplit, urljoin
from bs4 import BeautifulSoup

def fetch(url, dest=None):
    from core.common import RUN,CONFIG
    if (RUN/'paused').exists():
        raise RuntimeError('流量保护已开启，禁止联网')
    if dest is not None and not CONFIG.get('network',{}).get('allow_media_download',False):
        raise RuntimeError('媒体下载已关闭，请提供本地文件')
    for _ in range(6):
        u=urlsplit(url)
        if u.scheme not in ('http','https') or not u.hostname or u.username:
            raise ValueError('需要公开 HTTP 地址')
        # Local TUN DNS returns synthetic addresses for public hostnames.
        ips=[ipaddress.ip_address(i[4][0]) for i in socket.getaddrinfo(u.hostname,443)]
        trusted={'feeds.transistor.fm','www.youtube.com','www.acquired.fm'}
        if any(not ip.is_global and not (u.scheme=='https' and u.hostname in trusted and u.port in (None,443)
                and (ip in ipaddress.ip_network('198.18.0.0/15') or ip in ipaddress.ip_network('2001:2::/48'))) for ip in ips):
            raise ValueError('不读取内网地址')
        with requests.get(url,timeout=(12,60),stream=True,allow_redirects=False) as r:
            if r.is_redirect:
                url=urljoin(url,r.headers['Location'])
                continue
            r.raise_for_status()
            data=bytearray()
            size=0
            f=dest.open('wb') if dest else None
            try:
                for part in r.iter_content(131072):
                    size+=len(part)
                    if size>(2_000_000_000 if dest else 20_000_000):
                        raise ValueError('文件过大')
                    if f: f.write(part)
                    else: data.extend(part)
            finally:
                if f: f.close()
            return bytes(data)
    raise ValueError('重定向过多')

def page(url):
    return BeautifulSoup(fetch(url),'html.parser',from_encoding='utf-8')

def description(raw):
    s=BeautifulSoup(raw,'html.parser').get_text(' ',strip=True) if '<' in raw else raw
    s=re.sub(r'https?://\S+','',s)
    return ' '.join(dict.fromkeys(line.strip() for line in s.splitlines()
        if not re.match(r'(?i)^\s*(sponsors?:|subscribe|follow us|sign up|广告|关注我们)',line)))[:300]

def adapter(url):
    from sources import acquired, podcast_rss, youtube
    host=urlsplit(url).hostname or ''
    if host in ('acquired.fm','www.acquired.fm') or url.rstrip('/')=='https://feeds.transistor.fm/acquired':
        return acquired
    if host.endswith('.youtube.com') or host in ('youtube.com','youtu.be'):
        return youtube
    return podcast_rss
