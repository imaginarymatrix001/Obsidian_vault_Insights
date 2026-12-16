import os, sys, tempfile, unittest
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.append(str(Path(__file__).resolve().parents[1]/'runtime/base'))
tmp=tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/'runtime')
os.environ['INSIGHTS_TEST_ROOT']=tmp.name
from core.worker import *
from processors.transcription import parse
from sources import podcast_rss
from bs4 import BeautifulSoup

class Tests(unittest.TestCase):
    def setUp(self):
        self.db=connect()
        for table in ('feeds','episodes','inbox','runs'):
            self.db.execute('delete from '+table)
        save(INBOX,'')
    def tearDown(self):
        self.db.close()
    def test_week(self):
        save(SUB,'| ✅ | Podcast | Test | https://example.org/feed | L1 | tech |')
        def entries(n):
            return [dict(id=digest(k),guid=str(k),published=f'2026-01-{k:02}',seconds=60,
                platform='Podcast',title='Title',url='https://example.org/',description='plain') for k in range(1,n+1)]
        with patch('core.store.ask',side_effect=AssertionError),patch.object(podcast_rss,'discover') as mock:
            for n in range(7):
                date=f'2026-03-{n+1:02}'
                with patch('core.store.day',return_value=date):
                    mock.return_value=entries(10+n)
                    scan(self.db,True)
                    scan(self.db,True)
                    f=DAILY/'2026/03'/(date+'.md')
                    self.assertEqual(read(f).count('- [ ]'),1 if n else 5)
                    if n==0:
                        save(f,read(f).replace('- [ ]','- [x]',1))
                        scan(self.db,True)
                        self.assertIn('[x]',read(f))
            collect(self.db)
            self.assertEqual(self.db.execute("select count(*) from episodes where state!=''").fetchone()[0],1)
            self.assertEqual(self.db.execute("select count(*) from episodes").fetchone()[0],16)
    def test_inbox(self):
        url='https://youtu.be/abc12345678'
        save(INBOX,url+'\n- [ ] https://www.youtube.com/watch?v=abc12345678')
        collect(self.db)
        rows=list(self.db.execute('select * from episodes'))
        self.assertEqual(len(rows),1)
        work(self.db,rows[0])
        self.assertEqual(self.db.execute('select state from episodes').fetchone()[0],'等待素材')
    def test_subtitles(self):
        for ext,prefix in [('srt','1\n'),('vtt','WEBVTT\n\n')]:
            self.assertEqual(parse(prefix+'00:00:01.000 --> 00:00:02.000\nHello\n','a.'+ext),[[1,'Hello']])
    def test_local(self):
        path=ROOT/'test.txt'
        save(path,'Ben: 10 dollars\nDavid: Hi')
        save(INBOX,str(path)+'\n')
        collect(self.db)
        def row(): return self.db.execute('select * from episodes').fetchone()
        with patch('core.worker.translate',return_value={'p1':'Ben: 10美元','p2':'David: 你好'}),patch('core.worker.summarize',return_value=('摘要',[dict(ref='p1',point='观点',fact='10')])):
            work(self.db,row())
            self.assertEqual(row()['state'],'已完成',row()['note'])
            dest=ROOT/row()['file']
            save(dest,read(dest)+'user thought')
            enqueue(self.db,row()['id'],reset=True)
            work(self.db,row())
            collect(self.db)
            self.assertTrue(read(dest).endswith('user thought'))
            self.assertIn('[x]',read(INBOX))
            self.assertIn('^p2',read(dest))
    def test_cache(self):
        file=CP/'cache.json'
        self.assertEqual(cached(file,lambda:42),42)
        self.assertEqual(cached(file,lambda:1/0),42)
    def test_no_transcript(self):
        self.assertEqual(acquired.extract(BeautifulSoup('<nav>menu</nav>','html.parser')),[])
    def test_failure(self):
        save(SUB,'| ✅ | Podcast | Test | https://example.org/feed | L1 | tech |')
        with patch.object(podcast_rss,'discover',side_effect=TimeoutError('offline')),self.assertLogs(level='ERROR'):
            scan(self.db,True)
        self.assertIn('offline',self.db.execute('select error from feeds').fetchone()[0])
    def test_numbers(self):
        self.assertTrue(quality([[0,'$123']],{'p1':'12'}))
    def test_metered(self):
        flag=RUN/'paused'
        with patch('sources.socket.getaddrinfo',side_effect=AssertionError):
            save(flag,'offline')
            try:
                with self.assertRaisesRegex(RuntimeError,'流量保护'):
                    fetch('https://www.youtube.com/')
            finally:
                flag.unlink()
            with self.assertRaisesRegex(RuntimeError,'媒体下载已关闭'):
                fetch('https://example.org/episode.mp3',CACHE/'media')
    def test_youtube_import(self):
        key=submit(self.db,'https://youtu.be/aBC12345678')
        def row(): return self.db.execute('select * from episodes where id=?',(key,)).fetchone()
        work(self.db,row())
        save(ROOT/'2. YouTube/Imports/aBC12345678.vtt','WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHello\n')
        collect(self.db)
        self.assertEqual(row()['state'],'等待处理')
        with patch('core.worker.translate',return_value={'p1':'你好'}),patch('core.worker.summarize',return_value=('摘要',[])):
            work(self.db,row())
        self.assertEqual(row()['state'],'已完成',row()['note'])
        self.assertIn('00:00:01',read(ROOT/row()['file']))
    def test_model_failure(self):
        path=ROOT/'oom.txt'
        save(path,'This is a sample.')
        key=submit(self.db,str(path))
        def row(): return self.db.execute('select * from episodes where id=?',(key,)).fetchone()
        with patch('core.worker.translate',side_effect=MemoryError('GPU OOM')),self.assertLogs(level='ERROR'):
            work(self.db,row())
        self.assertEqual(row()['state'],'等待重试')
        self.assertEqual(row()['file'],'')
        self.assertIn('GPU OOM',row()['note'])
    def test_feed_transcript(self):
        data=b'<rss version="2.0" xmlns:podcast="https://podcastindex.org/namespace/1.0"><channel><title>A</title><item><title>Episode</title><guid>123</guid><link>https://example.org/show</link><enclosure url="https://example.org/audio.mp3" type="audio/mpeg" length="200"/><podcast:transcript url="https://example.org/text.vtt" type="text/vtt"/></item></channel></rss>'
        with patch.object(podcast_rss,'fetch',return_value=data):
            item=next(podcast_rss.discover('https://example.org/feed'))
        self.assertEqual(item['media'],'https://example.org/audio.mp3')
        self.assertEqual(item['transcript'],'https://example.org/text.vtt')
    def test_acquired_changed(self):
        with self.assertRaises(ValueError):
            acquired.extract(BeautifulSoup('<div id="transcript-popup">'+'x'*1500+'</div>','html.parser'))
    def test_acquired_official_only(self):
        from core.worker import acquire,Delayed,Waiting
        info=acquired.resolve('https://www.acquired.fm/episodes/test')
        with patch.object(acquired,'get_transcript',return_value=[]),patch.object(acquired,'get_media',side_effect=AssertionError):
            with self.assertRaises(Delayed): acquire(info,{'now':True},CP,print)
            with self.assertRaises(Waiting): acquire(info,{'waited':True},CP,print)
            with self.assertRaises(Waiting): acquire(dict(info,url='https://example.org/audio.mp3'),{},CP,print)
    def test_acquired_staged(self):
        key=submit(self.db,'https://www.acquired.fm/episodes/test#transcript')
        def row(): return self.db.execute('select * from episodes where id=?',(key,)).fetchone()
        with patch.object(acquired,'get_transcript',return_value=[[None,'Hi']]),patch('core.worker.translate',side_effect=MemoryError('GPU OOM')),self.assertLogs(level='ERROR'):
            work(self.db,row())
        path=ROOT/row()['file']
        self.assertIn('Hi ^p1',read(path))
        guide='<!-- reading-guide -->中文导读<!-- /reading-guide -->'
        save(path,read(path).replace('## 英文原文',guide)+'private')
        with patch.object(acquired,'get_transcript',side_effect=AssertionError),patch('core.worker.translate',return_value={'p1':'你好'}),patch('core.worker.summarize',return_value=('摘要',[])):
            work(self.db,row())
        self.assertIn('你好',read(path))
        self.assertIn(guide,read(path))
        self.assertTrue(read(path).endswith('private'))
if __name__=='__main__': unittest.main()

