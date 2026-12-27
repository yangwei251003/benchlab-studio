"""Read back the design file and compare the exported copper with the current plan."""
from .board import easyeda
from .hardware import run,digest
import json,shutil
from pathlib import Path
def records(text):
    result=[]
    for row in text.splitlines():
        k,v=(json.loads(s) for s in row[:-1].split('||',1))
        if k['type']=='DOCHEAD':v.pop('uuid',None)
        result.append((k,v))
    return result
def confirm(project,model):
    folder=Path(project)/'design';source=folder/'board.epcb2'
    if not source.exists():raise ValueError('缺少 PCB 源文件，请在电路设计页重新生成')
    expected=records(easyeda(model.pcb,model.contacts,model.traces,model.nets))
    if records(source.read_text(encoding='utf-8-sig'))!=expected or json.loads((folder/'netlist.json').read_text(encoding='utf8'))!=model.nets:
        raise ValueError('PCB 输出与当前项目不一致。先核对更改，再重新生成。')
    ret={'format':None,'sha256':digest(source.read_bytes())}
    note=f'{len(model.contacts)} 个焊盘及 {len(model.traces)} 段铜线读回一致'
    from .config import find_program
    exe=find_program('lceda-pro')
    if exe:
        result=json.loads(run([exe,'format','validate','--file',source.resolve().as_posix()]))
        if not result['ok'] or not result['value']['ok']:raise ValueError('嘉立创 EDA 格式检查未通过')
        ret['format']=result['value']['summary']
        note+='，嘉立创格式通过'
    ret['description']=note+'。不含完整 DRC'
    return ret
