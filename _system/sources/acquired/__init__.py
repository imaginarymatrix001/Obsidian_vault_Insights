from sources import podcast_rss, page
from core.common import digest
from urllib.parse import urlsplit
import re
FEED='https://feeds.transistor.fm/acquired'

def discover(url):
    for item in podcast_rss.discover(FEED):
        item['provider']='acquired'
        if not urlsplit(item['url']).path.strip('/') and item['media']:
            item['url']=item['media']
        yield item

def resolve(url):
    slug=urlsplit(url).path.rstrip('/').split('/')[-1]
    return dict(id=digest(url),url=url,platform='Podcast',channel='Acquired',
                title=slug.replace('-',' ').title(),seconds=0,published='')

def extract(html):
    box=html.select_one('#transcript-popup .episode-rich-text, .episode-transcript .w-richtext')
    if not box:
        if html.select_one('#transcript-popup') and len(html.select_one('#transcript-popup').get_text(strip=True))>1000:
            raise ValueError('官网结构变化，检查文字稿区域')
        return []
    lines=[p.get_text(' ',strip=True).replace('\u200d','').strip() for p in box.select('p,li,blockquote:not(:has(p))')]
    lines=[x for x in lines if x]
    if len(' '.join(lines))<500:
        return []
    if len(' '.join(lines))<0.85*len(box.get_text(' ',strip=True)):
        raise ValueError('正文提取不完整')
    return [[None,x] for x in lines]

def get_transcript(info):
    html=page(info['url'])
    date=re.search(r'"datePublished"\s*:\s*"(\d{4}-\d\d-\d\d)',str(html))
    if date:
        info.setdefault('rss_date',info['published'])
        info['published']=date[1]
    title=html.select_one('#transcript-popup h2')
    if title: info['title']=title.get_text(strip=True)
    return extract(html)
def get_media(info):
    return None
