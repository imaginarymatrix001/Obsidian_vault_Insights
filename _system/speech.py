from core.common import *
import sys, subprocess, imageio_ffmpeg
import site
for base in site.getsitepackages():
    for p in Path(base).glob('nvidia/*/bin'):
        os.environ['PATH']=str(p)+os.pathsep+os.environ['PATH']
from faster_whisper import WhisperModel

def run(file,folder,limit):
    model=WhisperModel(CONFIG['models']['whisper'],device=CONFIG['models']['device'],
        compute_type='int8_float16' if CONFIG['models']['device']=='cuda' else 'int8',
        download_root=str(RUN/'whisper'),local_files_only=True)
    offset=0
    rows=[]
    wav=folder/'part.wav'
    try:
        while not limit or offset<limit:
            duration=min(300,limit-offset) if limit else 300
            def chunk():
                subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-loglevel','error','-y','-ss',str(offset),
                    '-i',file,'-t',str(duration),'-ar','16000','-ac','1',str(wav)],check=True)
                if wav.stat().st_size<=100: return None
                segments,_=model.transcribe(str(wav),vad_filter=True)
                return [[offset+s.start,s.text.strip()] for s in segments if s.text.strip()]
            result=cached(folder/f'audio-{offset}.json',chunk)
            if result is None: break
            rows.extend(result)
            offset+=duration
        if not rows: raise ValueError('没有检测到语音')
        save(folder/'speech.json',json.dumps(rows,ensure_ascii=False))
    finally:
        wav.unlink(missing_ok=True)
if __name__=='__main__':
    run(sys.argv[1],Path(sys.argv[2]),int(sys.argv[3]))
