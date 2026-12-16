from core.common import *
from sources import adapter,youtube
from processors.translation import ask
import sqlite3,time,logging
from urllib.parse import urlsplit

SUB=HOME/'02. Subscriptions.md'
INBOX=HOME/'04. Manual Inbox.md'
DAILY=ROOT/'1. Daily Feed'
QUEUE=HOME/'03. Processing Queue.md'
def connect():
    (ROOT/'2. YouTube/Imports').mkdir(exist_ok=True,parents=True)
    if not SUB.exists():
        save(SUB,'# 订阅清单\n\n| 启用 | 平台 | 频道 | 订阅地址 | 每日展示 | 分类 |\n| --- | --- | --- | --- | --- | --- |\n| ✅ | Podcast | Acquired | https://feeds.transistor.fm/acquired | L1 | 商业 |\n')
    if not INBOX.exists(): save(INBOX,'# 手动指定节目\n\n')
    for d in (HOME,DB.parent,CP,CACHE,RUN/'logs',DAILY,ROOT/'2. YouTube',ROOT/'3. Podcasts/Acquired',ROOT/'4. Other Sources',ROOT/'5. My Insights'):
        d.mkdir(exist_ok=True,parents=True)
    db=sqlite3.connect(DB,timeout=15,isolation_level=None)
    db.row_factory=sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS episodes(
      id TEXT PRIMARY KEY,url TEXT,info TEXT,shown TEXT,state TEXT DEFAULT '',note TEXT DEFAULT '',
      options TEXT DEFAULT '{}',file TEXT DEFAULT '',due REAL DEFAULT 0,attempt INTEGER DEFAULT 0,started REAL DEFAULT 0);
    CREATE INDEX IF NOT EXISTS addresses ON episodes(url);
    CREATE TABLE IF NOT EXISTS feeds(url TEXT PRIMARY KEY, scanned TEXT,error TEXT, retry REAL);
    CREATE TABLE IF NOT EXISTS inbox(line TEXT PRIMARY KEY,id TEXT);
    CREATE TABLE IF NOT EXISTS runs(day TEXT PRIMARY KEY);
    """)
    return db

def subscriptions():
    for line in read(SUB).splitlines():
        cells=[x.strip() for x in line.strip().strip('|').split('|')]
        if len(cells)==6 and cells[0].lower() in ('✅','1','是','true','x'):
            yield cells[1:]

def canonical(url):
    if not url.startswith(('https://','http://')): return url
    if adapter(url)==youtube: return youtube.resolve(url)['url']
    return re.sub(r'[?#].*$','',url).rstrip('/') if urlsplit(url).hostname in ('www.acquired.fm','acquired.fm') else url.split('#')[0]

def add(db,item,date=''):
    url=canonical(item['url'])
    item['url']=url
    old=db.execute('select * from episodes where id=?',(item['id'],)).fetchone()
    if not old and item.get('guid'):
        old=db.execute("select * from episodes where url=? and json_extract(info,'$.guid') is null",(url,)).fetchone()
    if old:
        if not old['state']:
            item['id']=old['id']
            db.execute('update episodes set info=?,url=? where id=?',(json.dumps(item),url,old['id']))
        return old['id']
    db.execute('insert into episodes(id,url,info,shown) values(?,?,?,?)',(item['id'],url,json.dumps(item),date))
    return item['id']

def scan(db,force=False):
    for platform,channel,url,mode,topic in subscriptions():
        old=db.execute('select * from feeds where url=?',(url,)).fetchone()
        if old and not force and (old['scanned']==day() or old['retry']>time.time()): continue
        try:
            src=youtube if platform.lower()=='youtube' else adapter(url)
            items=sorted(src.discover(url),key=lambda x:x['published'],reverse=True)
            if not items: raise ValueError('没有有效记录')
            for n,i in enumerate(items):
                show=bool(old and old['scanned']) or n<CONFIG['discovery']['initial_display_limit']
                i.update(channel=channel,mode=mode or CONFIG['discovery']['default_mode'],topic=topic)
                if mode=='L2' and show and i.get('description') and not db.execute('select 1 from episodes where id=?',(i['id'],)).fetchone():
                    try: i['brief']=ask(CP/'brief','仅根据简介写100字以内中文概要。',i['description'])
                    except Exception: logging.exception('L2')
                add(db,i,day() if show else '')
            db.execute('replace into feeds values(?,?,?,0)',(url,day(),''))
        except Exception as e:
            logging.exception('scan')
            db.execute('replace into feeds values(?,?,?,?)',(url,old['scanned'] if old else '',channel+' · '+str(e)[:160],time.time()+3600))
    db.execute('insert or ignore into runs values(?)',(day(),))
    daily(db)

def daily(db):
    path=DAILY/day()[:4]/day()[5:7]/(day()+'.md')
    previous=read(path)
    rows=list(db.execute('select * from episodes where shown=?',(day(),)))
    entries=[json.loads(r['info']) for r in rows]
    yt=sum(i['platform']=='YouTube' for i in entries)
    out=[f'# {day()}｜Daily Feed',f'> 今日新增 {len(entries)} 期 · YouTube {yt} 期 · Podcasts {len(entries)-yt} 期',
         '[[00. Dashboard|总览]] · [[03. Processing Queue|处理进度]] · [[04. Manual Inbox|手动指定]]']
    out.extend('> ⚠ '+plain(r[0]) for r in db.execute("select error from feeds where error!=''"))
    if not entries: out.append('暂无新增节目。')
    group=None
    def similar(i):
        if not i['published']: return False
        other=db.execute("""select info from episodes where json_extract(info,'$.platform')!=?
            and abs(julianday(json_extract(info,'$.published'))-julianday(?))<=2""",(i['platform'],i['published']))
        from difflib import SequenceMatcher
        for r in other:
            j=json.loads(r[0])
            if i['seconds'] and j['seconds'] and abs(i['seconds']-j['seconds'])>180: continue
            if SequenceMatcher(None,i['title'].casefold(),j['title'].casefold()).ratio()>.88: return True
        return False
    for i in sorted(entries,key=lambda x:(x['platform'],x['channel'])):
        key=i['id']
        if group!=(i['platform'],i['channel']):
            group=i['platform'],i['channel']
            out.append('## '+plain(group[0])+' · '+plain(group[1]))
        checked=bool(re.search(r'^- \[[xX]\].*<!-- '+key+' -->',previous,re.M))
        desc=i.get('description','')
        link=i['url'].replace(')','%29').replace(' ','%20')
        line=f"- [{'x' if checked else ' '}] **{plain(i['title'])}** [来源]({link}) <!-- {key} -->"
        line+='\n  - '+i['published']+(' · '+clock(i['seconds']) if i['seconds'] else '')
        if similar(i): line+='\n  - ⚠ 跨平台疑似重复，请核对'
        if i['mode'] not in ('L0','仅标题') and desc:
            line+='\n  - '+('基于节目简介生成 · '+plain(i['brief']) if i.get('brief') else '原始简介 · '+plain(desc))
        out.append(line)
    marker='## 我的记录'
    save(path,'\n\n'.join(out)+'\n\n'+marker+(previous.partition(marker)[2] or '\n'),previous)

def enqueue(db,key,options=None,reset=False):
    db.execute("update episodes set state='等待处理',options=?,note='',attempt=0,due=0,started=? where id=?"+
               ('' if reset else " and state=''"),(json.dumps(options or {}),time.time(),key))

def submit(db,url,options=None,reset=False):
    url=canonical(url)
    old=db.execute('select id from episodes where url=?',(url,)).fetchone()
    if old: key=old[0]
    elif url.startswith(('http://','https://')):
        key=add(db,adapter(url).resolve(url))
    else:
        path=Path(url)
        if not path.is_absolute() or not path.is_file(): raise ValueError('请提供有效的绝对文件路径')
        key=add(db,dict(id=digest(url),url=url,platform='Local',channel='Local',title=path.stem,published='',seconds=0))
    enqueue(db,key,options,reset)
    return key

def collect(db):
    db.execute("delete from feeds where url like 'manual:%'")
    for r in db.execute("select * from episodes where state='等待素材' and json_extract(info,'$.platform')='YouTube'"):
        code=json.loads(r['info'])['guid']
        if any((ROOT/'2. YouTube/Imports'/(code+ext)).is_file() for ext in ('.srt','.vtt','.txt','.mp3','.mp4','.m4a','.wav')):
            enqueue(db,r['id'],json.loads(r['options']),True)
    for file in DAILY.glob('*/*/*.md'):
        for key in re.findall(r'^- \[[xX]\].*?<!-- ([a-f0-9]{24}) -->',read(file),re.M):
            enqueue(db,key)
    old=read(INBOX)
    updated=[]
    for line in old.splitlines(keepends=True):
        raw=re.sub(r'^- \[ \]\s*','',line.strip())
        if not re.match(r'^(https?://|[a-zA-Z]:[\\/])',raw):
            updated.append(line)
            continue
        try:
            known=db.execute('select id from inbox where line=?',(raw,)).fetchone()
            if not known:
                parts=re.split(r'\s+(?=前\d+分钟|立即转写|不总结|\|\s*)',raw,maxsplit=1)
                mins=re.search(r'前(\d+)分钟',raw)
                options=dict(limit=int(mins[1])*60 if mins else 0,skip='不总结' in raw,now='立即转写' in raw)
                if ' | ' in raw: options['file']=raw.split(' | ',1)[1].strip()
                key=submit(db,parts[0],options,bool(options.get('file') or options['now']))
                db.execute('insert into inbox values(?,?)',(raw,key))
            else: key=known[0]
            r=db.execute('select file,state from episodes where id=?',(key,)).fetchone()
            if r['state']=='已完成': line=f"- [x] {raw} → [[{r['file']}]]\n"
        except Exception as e:
            logging.exception('inbox')
            db.execute('replace into feeds values(?,?,?,0)',('manual:'+digest(raw),'','手动输入 · '+str(e)[:120]))
        updated.append(line)
    if old: save(INBOX,''.join(updated),old)

def dashboard(db):
    jobs=list(db.execute("select * from episodes where state!='' order by started desc"))
    done=[r for r in jobs if r['state']=='已完成']
    failed=[r for r in jobs if r['state'] in ('等待重试','处理失败','等待素材')]
    seconds=sum(json.loads(r['info'])['seconds'] for r in done)
    docs=['# 处理队列','[[00. Dashboard]] · [[04. Manual Inbox]]','在日报打勾或粘贴链接即可加入。等待素材时，在手动入口填写原链接、竖线与文件路径。']
    for r in jobs:
        i=json.loads(r['info'])
        link='[['+r['file']+']]' if r['file'] else plain(i['title'])
        docs.append(f"- **{r['state']}** · {link} · {plain(r['note'])} \n  - ID {r['id']}")
    save(QUEUE,'\n\n'.join(docs)+'\n')
    errors=[plain(r[0]) for r in db.execute("select error from feeds where error!=''")]
    dates=list(db.execute('select day from runs order by day desc limit 7'))
    content=['# Insights',' · '.join('[[%s]]'%n for n in ['01. Project Guide','02. Subscriptions','03. Processing Queue','04. Manual Inbox','05. Cost & Statistics']),
        f"> 订阅 {len(list(subscriptions()))} · 待处理 {sum(r['state'] not in ('已完成','样本完成','等待重试','处理失败','等待素材') for r in jobs)} · 已完成 {len(done)} · 异常或等待素材 {len(failed)}",
        '已完成已知时长 '+clock(seconds)+' · 付费 API 关闭','## 最近日报',' · '.join('[['+r[0]+']]' for r in dates) or '等待首次扫描',
        '## 需要关注','\n'.join(['- '+x for x in errors]+['- '+plain(json.loads(r['info'])['title'])+' · '+plain(r['note']) for r in failed]) or '暂无异常',
        '## 最近完成','\n'.join('- [['+r['file']+']]' for r in done[:15]) or '暂无已完成节目']
    if (RUN/'paused').exists():
        content.insert(1,'> [!warning] 流量保护已开启\n> 已暂停自动扫描与模型安装。可离线查看已有日报。')
    save(HOME/'00. Dashboard.md','\n\n'.join(content)+'\n')
    usage=[json.loads(s) for s in read(RUN/'usage.jsonl').splitlines() if s.strip()]
    save(HOME/'05. Cost & Statistics.md',f"""# 成本与统计

[[00. Dashboard]] · 本地推理 · 付费 API 调用 0 · API 费用 $0

| 累计指标 | 数值 |
| --- | ---: |
| 已登记节目（含历史） | {db.execute('select count(*) from episodes').fetchone()[0]} |
| 完成 | {len(done)} |
| 已知时长 | {clock(seconds)} |
| 输入 Token | {sum(x[2] for x in usage)} |
| 输出 Token | {sum(x[3] for x in usage)} |
| 本地生成耗时 | {clock(sum(x[4] for x in usage)/1e9)} |
| 日报运行天数 | {db.execute('select count(*) from runs').fetchone()[0]} |

统计包括本地简介、翻译与总结，不含电费和存储费用。
""")
