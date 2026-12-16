import sys, os, argparse, logging
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent/'runtime/base'))
from core.worker import *

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['run','tick','scan','queue','add','retry','sample','status'])
    parser.add_argument('source',nargs='?')
    parser.add_argument('--minutes',type=int,default=0)
    parser.add_argument('--no-summary',action='store_true')
    parser.add_argument('--now',action='store_true')
    parser.add_argument('--file')
    parser.add_argument('--reset',action='store_true')
    args=parser.parse_args()
    if args.action in ('tick','scan','run') and (RUN/'paused').exists():
        print('流量保护已开启，已跳过联网扫描')
        return
    db=connect()
    logging.basicConfig(filename=RUN/'logs/insights.log',encoding='utf8',level=logging.INFO)
    if CONFIG['budget']['paid_api_enabled'] or CONFIG['budget']['monthly_api_limit_usd'] or not CONFIG['processing']['require_selection']:
        raise ValueError('仅支持本地、手动选择模式')
    if args.action=='tick':
        logging.info('tick %s',now().isoformat())
        if now().strftime('%H:%M')>=CONFIG['schedule']['daily_scan']:
            if not db.execute('select 1 from runs where day=?',(day(),)).fetchone() or db.execute(
                    "select 1 from feeds where error!='' and retry>0 and retry<=?",(time.time(),)).fetchone(): scan(db)
    if args.action in ('scan','run'): scan(db,True)
    if args.action not in ('status','scan'): collect(db)
    if args.action in ('sample','add','retry'):
        if not args.source or args.minutes<0: parser.error('请提供链接或 ID，分钟数不得为负')
        if args.action=='retry':
            r=db.execute('select * from episodes where id=?',(args.source,)).fetchone()
            if not r: parser.error('找不到 ID')
            opt=json.loads(r['options'])
            opt.update(now=args.now or opt.get('now'),sample=False)
            if args.file: opt['file']=args.file
            enqueue(db,args.source,opt,True)
        else:
            print(submit(db,args.source,dict(limit=args.minutes*60,skip=args.no_summary,now=args.now,file=args.file,sample=args.action=='sample'),args.reset))
    if args.action not in ('status','scan'):
        for r in list(db.execute("""select * from episodes where state not in
            ('','已完成','处理失败','等待素材','样本完成') and due<=? order by started""",(time.time(),))):
            work(db,r)
        collect(db)
    dashboard(db)
    print(read(QUEUE))

if __name__=='__main__':
    if sys.stdout: sys.stdout.reconfigure(encoding='utf-8')
    import msvcrt
    RUN.mkdir(exist_ok=True,parents=True)
    with (RUN/'runner.lock').open('a+b') as lock:
        try: msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            print('已有任务运行，稍后再试')
            sys.exit(2)
        try: main()
        except Exception:
            logging.exception('runner')
            raise
