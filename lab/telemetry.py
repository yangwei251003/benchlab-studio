"""Decode the 002 wire protocol. No tool or device calls here."""
from .agv import STAGES,FAULTS,CAUSES
from collections import Counter
import re,struct
FIELDS=('ms','stage','fault','flags','distance','mask','left','right','servo','markers','oled','adc0','adc1','adc2','adc3','adc4','pause','blocked','ready','word')
def validate(d):
    limits=dict(ms=0xffffffff,stage=8,fault=len(FAULTS)-1,flags=255,distance=2000,mask=31,left=1000,right=1000,servo=2400,markers=3,oled=1,pause=1,blocked=1,ready=1,word=255)
    for k,x in d.items():
        if x<0 or x>limits.get(k,4095):raise ValueError('BL2 数值越界 '+k)
    if bool(d['fault'])!=(d['stage']==7):raise ValueError('状态与故障码不一致')
    if d['fault'] and (d['left'] or d['right'] or d['servo']):raise ValueError('故障时仍有输出，立即切断执行器')
    return d
def desc(d):
    status='E%02d '%d['fault']+FAULTS[d['fault']] if d['fault'] else '按键暂停' if d.get('pause') else '避障停车' if d.get('blocked') else STAGES[d['stage']]
    distance='无目标' if d['distance']==2000 else str(d['distance'])+' mm' if d['distance'] else '脉宽无效'
    mask=''.join('■' if d['mask']&(1<<i) else '□' for i in range(5))
    drive='左 %.1f%%    右 %.1f%%'%(d['left']*.1,d['right']*.1)
    servo=str(d['servo'])+' µs' if d['servo'] else '无脉冲'
    summary='搬运车   '+status+'    ·    OLED '+('已响应' if d['oled'] else '未应答')+'    ·    过站 '+str(d['markers'])
    lines=[f'前方 {distance}     循迹 {mask}     {drive}     升降 {servo}']
    if 'adc0' in d:lines.append('PA0–4 原始值    '+'    '.join(str(d['adc'+str(i)]) for i in range(5)))
    if 'flags' in d:
        flags='    '.join(name+' '+str((d['flags']>>i)&1) for i,name in enumerate(('启停','下限','上限','载物','急停')))
        lines.append('有效为 1     '+flags)
    if d['fault']:lines.append(CAUSES[d['fault']])
    return summary,'\n'.join(lines)
def mailbox(state,lo,hi,data):
    d=dict(stage=state&255,fault=(state>>8)&255,oled=(state>>16)&1,distance=lo&65535,mask=(lo>>16)&31,markers=(lo>>24)&3,
           left=hi&1023,right=(hi>>10)&1023,servo=hi>>20)
    if state&0x800000:
        d.update(ready=(state>>19)&1,blocked=(state>>18)&1,pause=(state>>17)&1,flags=((lo>>21)&7)|((lo>>23)&248))
        if len(data)>=32:
            raw=struct.unpack_from('<Q',data,24)[0]
            for j in range(5):d['adc'+str(j)]=(raw>>(j*12))&4095
    brief,body=desc(validate(d))
    return dict(agv=d,agv_text=body,detail=brief)
def parse_lines(text):
    records=[];skipped=0
    for line in text.splitlines():
        words=line.strip().split(',')
        if words[0]!='BL2' or len(words)-1 not in (11,len(FIELDS)) or not all(re.fullmatch('[0-9]{1,10}',n) for n in words[1:]):
            if line.strip():skipped+=1
            continue
        try:records.append(validate(dict(zip(FIELDS,map(int,words[1:])))))
        except ValueError as err:
            if '立即' in str(err):raise
            skipped+=1
    if not records:raise ValueError('没有完整 BL2 帧，请检查 115200 8N1、PA9 → RX、共地和固件版本。')
    if len(records)>1:
        for a,b in zip(records,records[1:]):
            if not 0<((b['ms']-a['ms'])&0xffffffff)<10000:raise ValueError('BL2 时间戳异常，检查复位与串口。')
    brief,body=desc(records[-1])
    return {'frames':records,'summary':f'收到 {len(records)} 帧  ·  跳过 {skipped} 条残帧  ·  '+brief,'detail':body}
def calibration_range(frames):
    """Observed envelopes, not nominal sensor specs. Never modify firmware here."""
    if not frames:raise ValueError('先读一次实物数据。')
    samples=frames[-10:]
    for f in samples:
        if f['stage']!=0 or f['left'] or f['right'] or f['servo'] or f['fault'] or f['flags']&17:
            raise ValueError('请先物理断开动力，保持静止、松开按键，在无故障待命状态重新采样。')
        if any('adc'+str(i) not in f for i in range(5)):raise ValueError('固件没有五路 ADC 原始值')
    channels=[[f['adc'+str(i)] for f in samples] for i in range(5)]
    return {'min':[min(c) for c in channels],'max':[max(c) for c in channels],'count':len(samples)}
def compare_contrast(white,black):
    hi=max(white['max']);lo=min(black['min']);gap=lo-hi
    bad=[f'PA{i}' for i in range(5) if black['min'][i]-white['max'][i]<400]
    recommendation=(hi+lo)//2 if gap>=400 else None
    line=f'白底最高 {hi}  ·  黑面最低 {lo}  ·  公共间隔 {gap} / 4095'
    if recommendation:line+=f'  ·  可试阈值 {recommendation}。先复测，再评估转向参数。'
    elif bad:line+='  ·  '+'、'.join(bad)+' 对比度小或方向相反，先查高度和接线。'
    else:line+='  ·  各路差异较大，先调平或分别标定。'
    return {'summary':line,'threshold':recommendation,'weak':bad,'gap':gap,'white':white,'black':black}

def recent_sample(folder):
    from .workspace import read_json
    for path in sorted((folder/'samples').glob('*-BL2.json'),reverse=True):
        if path.is_symlink() or path.resolve().parent!=folder.resolve()/'samples' or path.stat().st_size>300000:continue
        try:
            data=read_json(path)
            if data.get('source') not in ('SWD','UART'):continue
            frames=data['frames']
            if not isinstance(frames,list) or not 0<len(frames)<=200:continue
            # SWD publishes the heartbeat counter outside its payload. Only UART includes ms.
            required=set(FIELDS[:11] if data['source']=='UART' else FIELDS[1:11])
            if any(not required.issubset(f) or any(k not in FIELDS or type(z)!=int for k,z in f.items()) for f in frames):continue
            for f in frames:validate(f)
            return {'source':data['source'],'at':path.stem.split('-')[0],'frames':frames}
        except (KeyError,OSError,ValueError,TypeError,AttributeError):continue
    raise ValueError('还没有实物 BL2 采样。可先使用虚拟读回，或在接线完成后读取心跳。')
