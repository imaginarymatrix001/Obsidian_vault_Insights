from processors.translation import ask,batches
import re

def summarize(rows,folder,progress):
    notes=[]
    for batch in batches(rows,4200):
        schema=dict(type='array',items=dict(type='object',properties={
            'ref':dict(type='string',enum=list(batch)),'point':dict(type='string'),'fact':dict(type='string')},
            required=['ref','point','fact']),minItems=1,maxItems=3)
        items=ask(folder,'用中文提炼1至3个核心观点。point不超过70字，ref指向具体原文。fact仅摘录该段最重要的数字及单位，没有则留空。跳过推广。',batch,schema,
                  lambda items:all(i['ref'] in batch and i['point'] for i in items))
        for i in items:
            if not i['fact'].strip() or i['fact'] not in batch[i['ref']] or not re.search(r'\d',i['fact']):
                i['fact']=''
        notes.extend(items)
        progress('总结中 '+list(batch)[-1])
    while len(notes)>36:
        reduced=[]
        for start in range(0,len(notes),36):
            group=notes[start:start+36]
            schema=dict(type='array',items=dict(type='integer',minimum=0,maximum=len(group)-1),maxItems=8,minItems=1)
            ids=ask(folder,'选出最重要且互补的至多8条，返回编号，优先保留关键数据。',dict(enumerate(group)),schema,
                    lambda ids:all(0<=n<len(group) for n in ids))
            reduced.extend(group[j] for j in dict.fromkeys(ids))
        notes=reduced
    schema=dict(type='object',properties={'summary':dict(type='string')},required=['summary'])
    summary=ask(folder,'根据材料撰写300至500字连贯中文摘要，短材料可缩短。专注主要观点和因果，不虚构，省略推广。不加标题。',notes,schema,
        lambda x:0<len(x['summary'])<=650 and re.search('[一-鿿]',x['summary']) and not re.search('用户要求|首先，用户|<think>',x['summary']))['summary']
    return summary,notes
