from core.common import *
import subprocess, sys, html

def parse(text, name):
    ext=Path(name).suffix.lower()
    if ext=='.json' or text.lstrip().startswith('{'):
        data=json.loads(text)
        return [[float(x.get('startTime',x.get('start',0))),x['body'] if 'body' in x else x['text']] for x in data['segments']]
    if ext in ('.srt','.vtt') or '-->' in text:
        import pysubs2
        out=[]
        for cue in pysubs2.SSAFile.from_string(text,format_='vtt' if text.strip().startswith('WEBVTT') or ext=='.vtt' else 'srt'):
            s=re.sub(r'<v ([^>]+)>',r'\1: ',cue.plaintext)
            s=html.unescape(re.sub('<[^>]+>','',s)).strip()
            if s and (not out or out[-1][1]!=s):
                out.append([cue.start/1000,s])
        return out
    return [[None,s.strip()] for s in text.splitlines() if s.strip()]

def transcribe(file,folder,limit):
    output=folder/'speech.json'
    if not output.exists():
        subprocess.run([sys.executable,str(SYS/'speech.py'),str(file),str(folder),str(limit)],check=True)
    return json.loads(read(output))

def local(file,folder,limit):
    if file.suffix.lower() in ('.txt','.vtt','.srt','.json'):
        return parse(read(file),file.name),'import'
    return transcribe(file,folder,limit),'whisper'
