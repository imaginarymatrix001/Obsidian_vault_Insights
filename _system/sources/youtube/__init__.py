import re
from urllib.parse import urlsplit,parse_qs
from sources import fetch,page,description
from core.common import digest,ROOT,read
from xml.etree import ElementTree as ET

def discover(url):
    m=re.search(r'(?:/channel/|channel_id=)(UC[\w-]{22})',url)
    if not m:
        m=re.search(r'(?:channel_id=|/channel/|"externalId":")(UC[\w-]{22})',str(page(url)))
    if not m: raise ValueError('请使用 YouTube /channel/UC… 地址')
    root=ET.fromstring(fetch('https://www.youtube.com/feeds/videos.xml?channel_id='+m[1]))
    entries=root.findall('{*}entry')
    if not entries: raise ValueError('频道无记录')
    for e in entries:
        code=e.findtext('{*}videoId')
        if not re.fullmatch(r'[\w-]{11}',code or ''): continue
        yield dict(id=digest('yt:'+code),guid=code,url='https://www.youtube.com/watch?v='+code,
            platform='YouTube',channel=root.findtext('{*}title'),title=e.findtext('{*}title'),
            published=e.findtext('{*}published','')[:10],seconds=0,
            description=description(e.findtext('.//{*}description','')))

def resolve(url):
    u=urlsplit(url)
    code=parse_qs(u.query).get('v',[u.path.rstrip('/').split('/')[-1]])[0]
    if not re.fullmatch(r'[\w-]{11}',code): raise ValueError('无效视频 ID')
    return dict(id=digest('yt:'+code),guid=code,url='https://www.youtube.com/watch?v='+code,
                platform='YouTube',channel='YouTube',title=code,published='',seconds=0)

def get_transcript(info):
    from processors.transcription import parse
    for ext in ('.vtt','.srt','.txt'):
        path=ROOT/'2. YouTube/Imports'/(info['guid']+ext)
        if path.is_file(): return parse(read(path),path.name)
    return []
def get_media(info):
    for ext in ('.mp3','.mp4','.m4a','.wav'):
        path=ROOT/'2. YouTube/Imports'/(info['guid']+ext)
        if path.is_file(): return path
    return None
