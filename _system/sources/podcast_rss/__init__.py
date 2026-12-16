import feedparser, calendar, datetime, re
from urllib.parse import urljoin, urlsplit
from sources import fetch, description, page
from core.common import digest

def seconds(value):
    result=0
    try:
        for n in str(value).split(':'):
            result=result*60+int(float(n))
        return result
    except ValueError:
        return 0

def discover(url):
    feed=feedparser.parse(fetch(url))
    if not feed.entries:
        raise ValueError('订阅源无可解析条目')
    for e in feed.entries:
        published=e.get('published_parsed') or e.get('updated_parsed')
        date=datetime.date(*published[:3]).isoformat() if published else ''
        audio=next((x.get('href') for x in e.enclosures if x.get('href')), '')
        transcript=e.get('podcast_transcript') or {}
        link=e.get('link') or audio
        if not link: continue
        yield dict(id=digest((url,e.get('id') or link)),guid=e.get('id',''),url=urljoin(url,link),
            title=e.get('title','Untitled'),channel=feed.feed.get('title','Podcast'),platform='Podcast',
            published=date,seconds=seconds(e.get('itunes_duration')),description=description(e.get('summary','')),
            media=urljoin(url,audio) if audio else '',transcript=transcript.get('url','') if isinstance(transcript,dict) else '')

def resolve(url):
    title=urlsplit(url).path.rsplit('/',1)[-1] or 'Podcast'
    info=dict(id=digest(url),url=url,platform='Podcast',title=title,channel=urlsplit(url).hostname,published='',seconds=0)
    if re.search(r'\.(mp3|mp4|m4a|wav|ogg)$',urlsplit(url).path,re.I):
        return dict(info,media=url)
    html=page(url)
    if html.title: info['title']=html.title.get_text(strip=True)
    for field,selector,attr in [('media','audio[src],audio source[src],meta[property="og:audio"]','src'),
                                ('transcript','track[kind="captions"],track[kind="subtitles"]','src')]:
        tag=html.select_one(selector)
        if tag: info[field]=urljoin(url,tag.get(attr) or tag.get('content',''))
    return info

def get_transcript(info):
    url=info.get('transcript')
    if not url: return []
    from processors.transcription import parse
    text=fetch(url).decode('utf-8-sig')
    if text.lstrip().startswith('<'):
        return []
    return parse(text,urlsplit(url).path)

def get_media(info):
    return info.get('media')
