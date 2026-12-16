from pathlib import Path
import datetime as dt
import hashlib, json, os, re, tempfile, yaml

SYS = Path(__file__).resolve().parents[1]
ROOT = Path(os.getenv('INSIGHTS_TEST_ROOT', SYS.parent))
HOME = ROOT/'0. Insights Framework'
RUN = ROOT/'_system/runtime'
CACHE = RUN/'cache'
CP = RUN/'checkpoints'
DB = RUN/'database/insights.sqlite'
CONFIG = yaml.safe_load((SYS/'config/settings.yaml').read_text('utf8'))
TZ = dt.timezone(dt.timedelta(hours=8))
def now():
    return dt.datetime.now(TZ)
def day():
    return now().date().isoformat()
def digest(x):
    return hashlib.sha256(str(x).encode()).hexdigest()[:24]
def read(path):
    return path.read_text('utf-8-sig') if path.exists() else ''
def save(path, text, expected=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and read(path)==text:
        return
    with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=path.parent,delete=False,suffix='.tmp',newline='\n') as f:
        f.write(text)
    tmp=Path(f.name)
    try:
        if expected is not None and read(path)!=expected:
            raise RuntimeError(f'编辑冲突，请重试 {path.name}')
        import time
        for attempt in range(8):
            try:
                if expected is not None and read(path)!=expected:
                    raise RuntimeError('文件已更新，请重试')
                tmp.replace(path)
                break
            except PermissionError:
                if attempt==7: raise
                time.sleep(.1*(attempt+1))
    finally:
        tmp.unlink(missing_ok=True)
def cached(path, make):
    if not path.exists():
        save(path,json.dumps(make(),ensure_ascii=False))
    return json.loads(read(path))
def clean(x):
    return re.sub(r'[\x00-\x1f<>:"/\\|?*#\[\]\^]', ' ', x).strip(' .')[:75].rstrip(' .') or 'Untitled'
def plain(x):
    return ' '.join(str(x).translate(str.maketrans('[]<>|','［］＜＞｜')).split())
def clock(seconds):
    n=int(seconds)
    return f'{n//3600:02}:{n//60%60:02}:{n%60:02}'
