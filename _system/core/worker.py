from core.store import *
from sources import fetch,acquired
from processors.transcription import local
from processors.translation import translate,language
from processors.summarization import summarize
import subprocess

class Waiting(Exception): pass
class Delayed(Exception): pass

def acquire(info,opt,folder,update):
    limit=opt.get('limit',0)
    file=opt.get('file') or (info['url'] if info['platform']=='Local' else '')
    official_only=info.get('provider')=='acquired' or info.get('channel')=='Acquired' or info['url'].startswith(('https://www.acquired.fm/','https://acquired.fm/'))
    if official_only and (file or '/episodes/' not in info['url']):
        raise Waiting('Acquired 仅使用官网文字稿，请提供单集页面')
    if file:
        update('读取本地素材')
        return local(Path(file),folder,limit)
    src=adapter(info['url'])
    rows=src.get_transcript(info)
    if rows and (not limit or all(t!=None for t,_ in rows)):
        return rows,'import' if src==youtube else 'official'
    if official_only:
        if rows: raise Waiting('官网文字稿没有可用于限时截取的时间戳')
        if not opt.get('waited'): raise Delayed('24 小时后再查官网，不下载音频')
        raise Waiting('等待官网文字稿')
    url=src.get_media(info)
    if isinstance(url,Path): return local(url,folder,limit)
    if not url: raise Waiting('请提供有权使用的文字稿、字幕或音视频')
    media=CACHE/(folder.name+'.media')
    if not media.exists():
        update('下载音频')
        part=media.with_suffix('.part')
        fetch(url,part)
        part.replace(media)
    update('语音识别')
    return local(media,folder,limit)

def quality(rows,translations):
    issues=[]
    seen={}
    prev=-1
    for n,(stamp,s) in enumerate(rows,1):
        k='p'+str(n)
        if stamp is not None:
            if stamp<prev: issues.append(k+' 时间倒序')
            prev=stamp
        if not translations: continue
        v=translations[k]
        def nums(text): return sorted(re.findall(r'\d+(?:\.\d+)?%?',text.replace(',','')))
        if nums(s)!=nums(v): issues.append(k+' 数字或百分比')
        if '$' in s and not re.search(r'\$|美元|美金|dollars',v,re.I): issues.append(k+' 货币')
        if len(v)>45 and v in seen and seen[v]!=s: issues.append(k+' 译文重复')
        if len(s)>150 and len(v)<len(s)*.13: issues.append(k+' 译文过短')
        if any(a in s and b not in v and a not in v for a,b in CONFIG['glossary'].items()): issues.append(k+' 专名')
        seen[v]=s
    return issues

def export(info,opt,r,rows,kind,folder,update):
    lang=language(rows)
    review=json.loads(read(folder/'review.json') or '{}')
    if review.get('source')!=digest(rows): review={}
    translations=(review.get('translations') or translate(rows,folder,lang,update)) if CONFIG['processing']['auto_translate'] else {}
    summary,points=('按设置跳过总结。',[])
    if not opt.get('skip') and CONFIG['processing']['auto_summarize']:
        try:
            summary,points=(review['summary'],review['points']) if review else summarize(rows,folder,update)
        except Exception:
            export(info,dict(opt,skip=True,pending=True),r,rows,kind,folder,update)
            raise
    if opt.get('pending'): summary='全文翻译已完成，自动摘要待重试。'
    warnings=quality(rows,translations)
    if points and not re.search('[一-鿿]',summary): warnings.append('摘要语言')
    meta=dict(title=info['title'],platform=info['platform'],channel=info['channel'],published=info['published'] or None,
        source=info['url']+('#transcript' if adapter(info['url'])==acquired else ''),episode_id=info['id'],language=lang,translation=('en' if lang=='zh' else 'zh-CN') if translations else None,
        transcript_source=kind,status='completed',topics=[info['topic']] if info.get('topic') else [],
        tags=[info['platform'].lower(),re.sub(r'\W+','-',info['channel'].lower()).strip('-') or 'insights'],
        processed=day(),model=CONFIG['models']['llm'],quality='review' if warnings else 'automatic')
    if review: meta['summary_source']='editorial'
    if info.get('rss_date'): meta['rss_date']=info['rss_date']
    if opt.get('pending'): meta['status']='summary_pending'
    if opt.get('limit'): meta['limit_seconds']=opt['limit']
    if kind=='whisper': meta['speech_model']=CONFIG['models']['whisper']
    path=ROOT/r['file'] if r['file'] else None
    if not path:
        parent={'YouTube':'2. YouTube','Podcast':'3. Podcasts','Local':'4. Other Sources'}[info['platform']]
        stem=(info['published'] or day())+' - '+clean(info['title'])
        path=ROOT/parent/clean(info['channel'])/(stem+'.md')
        if path.exists(): path=path.with_name(stem+' - '+info['id'][:10]+'.md')
    previous=read(path)
    marker='## 6. My Thoughts'
    if previous:
        if marker not in previous or info['id'] not in previous.partition('---\n#')[0]:
            raise ValueError('无法安全保留笔记，请检查原文件')
        save(folder/('backup-'+digest(previous)+'.bak'),previous)
    def ref(k): return f'[[#^{k}|{k}]]'
    lines=['---\n'+yaml.safe_dump(meta,allow_unicode=True,sort_keys=False)+'---\n# '+plain(info['title']),
           '## 1. 核心摘要',plain(summary),'## 2. 核心观点']
    if '<!-- reading-guide -->' in previous and '<!-- /reading-guide -->' in previous:
        guide=previous.split('<!-- reading-guide -->',1)[1].split('<!-- /reading-guide -->',1)[0]
        lines.insert(1,'<!-- reading-guide -->'+guide+'<!-- /reading-guide -->')
    lines.extend('- '+plain(x['point'])+' '+ref(x['ref']) for x in points)
    lines+=['## 3. 关键事实与数据','| 数据 | 含义 | 原文位置 |\n| --- | --- | --- |\n'+
        '\n'.join('| '+plain(x['fact'])+' | '+plain(x['point'])+' | '+ref(x['ref']).replace('|','\\|')+' |' for x in points if x['fact']),
        '## 4. 中英双语全文' if translations else '## 4. 原文']
    for n,(stamp,s) in enumerate(rows,1):
        key='p'+str(n)
        if n%40==1: lines.append(f'### Chapter {n//40+1:02}')
        label='**'+clock(stamp)+'** ' if stamp is not None else ''
        lines.append(label+s.replace('[[','\\[\\[').replace('![' ,'\\![')+' ^'+key)
        if translations: lines.append('> '+plain(translations[key]))
    lines+=['## 5. 原始来源与处理说明',plain(info['url']),f'来源 {kind} · 共 {len(rows)} 段 · 章节每 40 段自动划分 · AI 译文及摘要需核实。',
            '待复核 · '+'、'.join(warnings) if warnings else '自动检查无提示。',marker]
    save(path,'\n\n'.join(lines)+(previous.partition(marker)[2] or '\n'),previous)
    return path.relative_to(ROOT).as_posix(),len(warnings)

def work(db,r):
    key=r['id']
    info=json.loads(r['info'])
    opt=json.loads(r['options'])
    def update(state,note='',due=0):
        db.execute('update episodes set state=?,note=?,due=? where id=?',(state,note,due,key))
        try: dashboard(db)
        except PermissionError: logging.exception('管理页暂时被占用')
    try:
        update('获取原文')
        file=opt.get('file') or (info['url'] if info['platform']=='Local' else '')
        folder=CP/digest([key,opt.get('limit',0),file,Path(file).stat().st_mtime_ns if file else 0])
        folder.mkdir(exist_ok=True,parents=True)
        def source():
            rows,kind=acquire(info,opt,folder,update)
            if not rows: raise Waiting('没有有效正文')
            limit=opt.get('limit',0)
            if limit:
                if any(t is None for t,s in rows): raise Waiting('限时处理需要带时间戳的字幕或音视频')
                rows=[[t,s] for t,s in rows if t<limit]
                info['seconds']=min(limit,info.get('seconds') or limit)
            if not rows: raise Waiting('指定时间内无正文')
            chunks=[]
            for t,s in rows:
                while len(s)>2200:
                    boundary=max(s.rfind(x,0,2100) for x in ('. ','。','！','？',' ','\n'))
                    cut=boundary+1 if boundary>700 else 2100
                    chunks.append([t,s[:cut]])
                    s=s[cut:]
                chunks.append([t,s])
            return info,chunks,kind
        info,rows,kind=cached(folder/'source.json',source)
        db.execute('update episodes set info=? where id=?',(json.dumps(info),key))
        if kind=='official' and adapter(info['url'])==acquired and not opt.get('sample') and not r['file']:
            path=ROOT/'3. Podcasts/Acquired'/((info['published'] or day())+' - '+clean(info['title'])+'.md')
            if not path.exists():
                meta=dict(title=info['title'],episode_id=key,source=info['url']+'#transcript',published=info['published'],
                    channel='Acquired',platform='Podcast',language='en',transcript_source='official',status='translating')
                content=['---\n'+yaml.safe_dump(meta,allow_unicode=True,sort_keys=False)+'---\n# '+plain(info['title']),
                    '[官网文字稿]('+meta['source']+') · 英文原稿已保存，双语版处理中。','## 英文原文']
                content.extend(s+' ^p'+str(j) for j,(_,s) in enumerate(rows,1))
                save(path,'\n\n'.join(content+['## 6. My Thoughts'])+'\n',expected='')
                db.execute('update episodes set file=? where id=?',(path.relative_to(ROOT).as_posix(),key))
                r=db.execute('select * from episodes where id=?',(key,)).fetchone()
        if opt.get('sample'):
            size=0
            for n,(_,s) in enumerate(rows):
                size+=len(s.split())
                if size>=1700: break
            trial=rows[:n+1]
            out=translate(trial,folder,language(rows),update)
            save(folder/'sample.txt','\n\n'.join(s+'\n'+out['p'+str(j)] for j,(_,s) in enumerate(trial,1)))
            update('样本完成','已缓存前约 1700 词')
            return
        path,count=export(info,opt,r,rows,kind,folder,update)
        db.execute('update episodes set file=? where id=?',(path,key))
        update('已完成',f'{count} 项待复核' if count else '自动检查通过')
        if not CONFIG['processing']['keep_media']: (CACHE/(folder.name+'.media')).unlink(missing_ok=True)
    except Waiting as e: update('等待素材',str(e))
    except Delayed as e:
        opt['waited']=True
        db.execute('update episodes set options=? where id=?',(json.dumps(opt),key))
        update('等待官网',str(e),time.time()+86400)
    except Exception as e:
        logging.exception(key)
        attempt=r['attempt']+1
        db.execute('update episodes set attempt=? where id=?',(attempt,key))
        model='等待' in str(e) and ('模型' in str(e) or 'Ollama' in str(e))
        update('等待重试' if attempt<4 or model else '处理失败',str(e)[:220],time.time()+(300 if model else 600*attempt))
