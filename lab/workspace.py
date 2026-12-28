"""Local evidence, parts catalogue and project operations exposed to Codex."""
import json, re, os, shutil, threading, sys, subprocess, datetime, uuid
from pathlib import Path
from . import case_edits
from .fsops import replace_file
from .config import HOME as ROOT, BASE, PYTHON, install_hint
from .hardware import build, Probe, stamp, rom_id, FLAGS
from .board import design

def read_json(f,default=None):
    return json.loads(f.read_text(encoding='utf-8-sig')) if f.is_file() else default
def _atomic_text(path, text, *, encoding='utf8', newline=None):
    """Retry only transient Windows sharing failures, never truncate the destination."""
    temp=path.with_suffix('.temp-'+uuid.uuid4().hex)
    try:
        temp.write_text(text,encoding=encoding,newline=newline)
        replace_file(temp,path)
    finally:
        # A third-party scanner can also keep the scratch file open temporarily.
        try:temp.unlink(missing_ok=True)
        except PermissionError:pass

def save_json(f,data):
    f.parent.mkdir(parents=True,exist_ok=True)
    _atomic_text(f,json.dumps(data,ensure_ascii=False,indent=2))
def files():
    result=[]
    for item in (ROOT/'projects').glob('*/project.json'):
        if not item.parent.name.isdecimal() or item.parent.resolve().parent!=(ROOT/'projects').resolve(): continue
        try:
            if isinstance(read_json(item).get('name'),str):result.append(item)
        except (OSError,ValueError,AttributeError):continue
    return sorted(result,key=lambda f:int(f.parent.name))
def create(title,goal,key="f103"):
    if not title.strip(): raise ValueError('需要项目名称')
    if key!='f103':
        from .pipeline import materialise
        from .targets import board
        b=board(key)
        return materialise(dict(title=title.strip(),goal=goal),dict(name=b.name,target=b.key),ROOT)
    folder=ROOT/'projects'/('%03d'%(1+max((int(x.parent.name) for x in files()),default=0)))
    (folder/'firmware').mkdir(parents=True)
    shutil.copyfile(BASE/'firmware/default.c',folder/'firmware/main.c')
    save_json(folder/'project.json',dict(name=title.strip(),goal=goal,target='STM32F103C8 / CB',kind='generic',version=3))
    return folder
def lookup(text):
    if not re.fullmatch(r'[\u4e00-\u9fffA-Za-z0-9Ωμ×+/_ .-]{2,60}',text) or re.search(r'\d{10,}|https?|\.\.|[0-9A-Fa-f]{16}',text):
        raise ValueError('仅可查询公开器件型号和简短规格')
    script=Path(os.environ.get('BENCHLAB_SEARCH_SCRIPT',''))
    if not script.is_absolute() or not script.is_file() or script.suffix.lower()!='.py':
        raise ValueError('未设置器件检索脚本 BENCHLAB_SEARCH_SCRIPT。可使用内置资料与官方链接。')
    result=subprocess.run([PYTHON,'-X','utf8',str(script),text],creationflags=FLAGS,capture_output=True,timeout=40)
    if result.returncode: raise RuntimeError('检索服务暂不可用，请核对检索脚本或额度')
    records=json.loads(result.stdout)['results']
    return '搜索线索，须核对原厂或商家页面，不得称已核实。'+json.dumps([{k:str(r.get(k,''))[:340] for k in ('title','date','url','passage')} for r in records[:7]],ensure_ascii=False)

def get_parts():
    from .targets import BOARDS
    cards={}
    for b in BOARDS.values():
        if b.legacy:continue
        title=b.name+(" · "+b.chip if b.chip not in b.name else "")
        cards[title]=dict(type="主控 · "+b.cpu+" · "+b.tool,voltage=b.volts+" 逻辑，USB 输入，板端 "+b.rail_pin,
            pins="工作台分配。输入 "+" / ".join(b.pins)+"。灯 "+" / ".join(b.lamps)+
                 f"。位置舵机 {b.pwm}，SCL {b.scl}，SDA {b.sda}。",note=b.fit+" "+b.boot,url=b.source,pdf="")
    if (ROOT/'data'/'hardware-v1').is_dir():
        from .forge_store import catalogue
        cards.update(catalogue(ROOT))
    return {**read_json(BASE/'parts.json',{}),**cards,**read_json(ROOT/'data/custom.json',{})}
def add_part(name,part):
    if not name.strip(): raise ValueError('请输入型号')
    f=ROOT/'data/custom.json'
    book=read_json(f,{})
    book[name]=part
    save_json(f,book)
def bind(rom,part):
    key=rom_id(bytes.fromhex(rom))
    if part not in get_parts(): raise ValueError('请先添加器件')
    f=ROOT/'data/tags.json'
    tags=read_json(f,{})
    tags[key]=part
    save_json(f,tags)
def identify(rom):
    return read_json(ROOT/'data/tags.json',{}).get(rom,'')
def manual(name,page):
    rec=get_parts().get(name,{})
    pdf=ROOT/'manuals'/Path(rec.get('pdf','')).name
    if not rec.get('pdf') or not pdf.is_file():
        raise ValueError('尚未导入手册。请在「器件资料」打开资料网页，下载后点「关联 PDF」。'+rec.get('url',''))
    try: from pypdf import PdfReader
    except ImportError as exc:raise ValueError(install_hint('读取手册','pypdf')) from exc
    with pdf.open('rb') as f:
        doc=PdfReader(f)
        if doc.is_encrypted:raise ValueError('此手册带加密保护，请直接用已获授权的阅读器查看。')
        if not 1<=page<=len(doc.pages):raise ValueError(f'页码超过范围 1–{len(doc.pages)}')
        value=doc.pages[page-1].extract_text() or '未发现可提取文字，可能为扫描图。'
        return f'{name}  p.{page}/{len(doc.pages)}\n'+value[:8000]

SPEC="""项目内工具说明。项目文件名使用相对路径。read 每次 16000 字，offset 为字符位置。
write 可以写 firmware/*.c、*.h、根目录 *.md、bom.csv、board.json、assembly.json、prices.json，自动留存旧版。
固件仅限 STM32F103C8/CB，复位后 8 MHz，固定启动和链接，保留原库，入口 int main(void)。
#include "bench.h" 提供 uint32_t、REG(地址)及 bench_report(0,0,0)，约每 250ms 调用报告运行，勿占用 RAM 前 32 字节。寄存器级开发，无 HAL。不要更改 SWD。build 自动编译 firmware/ 下的 .c。
BOM 文件 bom.csv，首行必须是 名称,规格,数量,渠道,链接,备注。链接用 https，不填假价。
设计小型单面低压直插板时生成 board.json 再 design。坐标为元件面左上原点，单位 mm，y 向下。示例 {"size":[26,18],"parts":{"J1":["排针",["GND",3,4,1],["DQ",3,6.54,1]],"J2":["排针",["GND",20,4,1],["DQ",20,6.54,1]]},"tracks":[["GND",[3,4],[20,4]],["DQ",[3,6.54],[20,6.54]]],"silk":[["J1",2,10]]}
parts 中按物理脚号从1顺序列出[网络,x,y,孔径]。走线宽0.4，焊盘直径1.8，不支持跨层、贴片、复杂板。生成真实网表、网络标号原理图、嘉立创EDA PCB 源文件和预览。务必核实具体封装。无完整 DRC，不得称可直接下单。"""
VISUAL_SPEC="""可写 checks.json 扩展现场数值检查，每项如 [{"name":"输出电压","unit":"V","low":3.2,"high":3.4}]。只定义与实际规格相符的标准，不得生成或确认实测值。\n推荐通过 wiring 先看两版连通、预算、已备材料、模块编号和网络，指定 name 可追线。支持仿真的工程先 build，再 simulate。仿真不是真机。仓储车的 build/last-run.json 为虚拟运行记录。
已有图纸项目的材料与预算以 prices.json 为准，保持 bom.csv 一致。新项目生成交互图时依次写 board.json、prices.json、assembly.json，最后 design、wiring。面包板 A-E 同列相连，F-J 在另一侧。若无法可靠确认接线，先写未决问题并等待可验证证据。
assembly.json 为 {"version":2,"kind":"generic","cols":17,"modules":{"panel":{"label":"信号板","title":"...","pins":"引脚","role":"作用","check":"怎么验证","url":""},"host":{"label":"主控","title":"...","pins":"","role":"","check":"","url":""}},"pads":{"A1":"J1.1"},"leads":[{"group":"供电","net":"GND","src":"host:GND","dst":"@A1","tip":"检查通断","scope":"both","op":"接线"}]}。示例只展示结构，实际要补齐全板。每个焊盘唯一映射一个孔，同一物理孔只能使用一次。跨列跳线 scope=bb。导线直接接模块名:脚名，孔位以 @ 开头。跨电阻时 via 指模块编号，other 指另一端网络。
prices.json 是数组，记录如 {"code":"r1","item":"电阻","spec":"1 kΩ","qty":1,"lo":0.1,"hi":0.5,"source":"估算","url":"","note":"核对阻值","scope":"both","owned":false}。范围为单价人民币，scope 为 bb、pcb 或 both。未核实的购买材料不能标成已有。"""

class Workspace:
    def __init__(self,folder,changed=lambda *a:None):
        self.path=Path(folder).resolve()
        self.info=read_json(self.path/'project.json')
        if not self.info.get('kind') and (self.path/'assembly.json').is_file():
            try:
                if read_json(self.path/'assembly.json',{}).get('kind')=='tag':self.info['kind']='tag'
            except (OSError,ValueError,AttributeError):pass
        self.changed=changed
        self.probe=Probe()
        self.lock=threading.RLock()
        self.events=threading.Lock()
        self.target=None
        self.can_write=False
        self.can_search=False
        self.searches=0
        self.drafts={}
        self.case_draft_base=None
        self.history=read_json(self.path/'chat.json',[])
    def log(self,text):
        line=datetime.datetime.now().strftime('%m-%d  %H:%M:%S')+'   '+str(text).replace('\n',' ').strip()
        with self.events:
            with (self.path/'activity.log').open('a',encoding='utf8') as f: f.write(line+'\n')
        self.changed('log',line)
    def logs(self):
        f=self.path/'activity.log'
        return '\n'.join(f.read_text(encoding='utf8').splitlines()[-100:]) if f.is_file() else ''
    def record(self,role,message):
        self.history.append({'role':role,'text':message})
        save_json(self.path/'chat.json',self.history)
    def file(self,name,write=False):
        if name in ('bench.h','firmware/bench.h') and not write: return BASE/'firmware/bench.h'
        path=(self.path/name).resolve()
        if not path.is_relative_to(self.path) or ':' in name or '\\' in name or '..' in name or path.is_reserved():
            raise ValueError('路径必须在项目内')
        if write and (name.casefold() in ("firmware/start.c","firmware/bench.h","交接说明.md") or
                      (name.startswith("firmware/") and self.info.get("kind") in ("study","passive"))):
            raise ValueError('此文件为共享启动文件或超出当前项目范围。')
        io=(self.path/'io.json').exists()
        if write and io:
            from .io_plan import FIXED
            if name.casefold() in FIXED or (name.startswith('firmware/') and name!='firmware/logic.c'):
                raise ValueError('I/O 驱动与接线联动，应用层请改 firmware/logic.c，硬件配置请用 io_plan。')
        if name=='scenarios.json' and io:return path
        if not write and name=='io.json':return path
        if write and self.info.get('kind') in ('controller','passive') and name.casefold() in ('board.json','prices.json','assembly.json','firmware/pins.h','bom.csv'):
            raise ValueError('这些文件与 circuit.json 联动。请通过「修改电路」创建新版本，保留旧图纸和程序。')
        if re.fullmatch(r'(?:firmware/[a-zA-Z_][a-zA-Z_0-9-]{0,50}\.[ch]|[\w-]{1,60}\.md|(?:assembly|board|prices|checks)\.json|bom\.csv)',name): return path
        if not write and name in ('circuit.json','firmware/pins.h','decision.json','build/workflow.json','build/trace.csv','build/receipt.json','project.json','build/result.json','design/netlist.json','design/pads.csv','build/simulation.json','build/last-run.json','inventory.json','quotes.json','assembly-check.json'): return path
        raise ValueError('不支持该文件，请用 list 查看')
    def agv_check(self):
        from .hardware import run,current_build,digest,ROOT as runtime_root
        from .assembly import Model
        from .inspect_board import confirm
        m=Model(self.path)
        self.log('软件自检  双版接线与信号板网络一致')
        board=confirm(self.path,m)
        self.log('图纸自检  '+board['description'])
        self.log(build(self.path))
        report=read_json(self.path/'build/result.json')
        def test(name):
            # Code lives with the launcher. Projects can be separate work copies.
            return json.loads(run([Path(sys.executable).with_name('python.exe'),'-X','utf8','-m','lab.'+name,self.path],runtime_root,timeout=180,stdout_only=True))
        data=test('agv')
        self.log('ARM 软件在环  '+str(len(data['cases']))+' 项通过，开始虚拟烧录、重启和完整试车')
        data['offline_flash']=test('dryrun')
        if (not current_build(self.path,report) or data['sha256']!=report['sha256']
                or Model(self.path).key!=m.key):raise ValueError('仿真期间构建或接线已更新，请重试。')
        data['source_sha256']=report['source_sha256']
        drive=data['offline_flash']['result'].pop('drive')
        data['cases'].extend(drive['cases'])
        data['drive']={k:drive[k] for k in ('clock_ms','heartbeats','display_frames','uart_frames','phases','motion','model')}
        data['drive']['check_count']=len(drive['cases'])
        drive['sha256']=report['sha256']
        path=self.path/'build/drive.json'
        save_json(path,drive)
        data['drive']['file_sha256']=digest(path.read_bytes())
        self.log('主循环试车通过   含障碍 %.2f s  ·  %s 次心跳  ·  %s 帧 OLED'%(drive['clock_ms']/1000,drive['heartbeats'],drive['display_frames']))
        data.update(at=stamp(),board=board,wiring=m.report())
        save_json(self.path/'build/simulation.json',data)
        return f"ARM 仿真通过  ·  {len(data['cases'])} 项  ·  返航 {data['nominal'][-1][0]/1000:.2f} s  ·  虚拟写入与启动通过"
    def software(self,action):
        kind=self.info.get('kind','generic')
        if kind not in ('tag','controller','generic','agv') and action in ('build','probe','monitor','deploy'):
            raise ValueError('未声明可构建的目标板，已禁用固件与目标板操作。')
        if action in ('build','probe','monitor','deploy'):
            from .targets import project_board
            b=project_board(self.path)
            if action!='build' and not b.legacy:
                raise ValueError(b.name+' 不使用工作台的 ST-Link 流程，仅生成固件文件。未操作设备。')
        with self.lock:
            io=kind=='generic' and (self.path/'io.json').is_file()
            if io and action in ('build','design'):
                from .io_plan import confirm_io
                confirm_io(self.path,complete=False)
            if action=='verify' or (action=='simulate' and (io or kind in ('controller','passive','tag','agv'))):
                from .pipeline import run_pipeline
                state=run_pipeline(self.path,self.log)
                msg=state['summary']
                if state['status']!='verified':msg='partial · 未通过完整软件验收 · '+msg
            elif action=='build':
                if kind=='controller':
                    from .pipeline import validate_consistency
                    validate_consistency(self.path)
                msg=build(self.path)
            elif action=='design':
                if kind in ('controller','passive'):
                    from .pipeline import validate_consistency
                    validate_consistency(self.path)
                if (self.path/'assembly.json').exists():
                    from .assembly import Model
                    Model(self.path)
                msg=design(self.path)
            elif action=='simulate':
                raise ValueError('此项目没有声明匹配的仿真夹具，请先编译并提供专用信号模型。')
            elif action=='devices': return self.probe.devices()
            elif action=='probe':
                data=self.probe.probe()
                self.log('目标读取  '+str(data))
                self.changed('probe',data)
                return data
            elif action in ('monitor','deploy'):
                if action=='deploy':
                    if not self.can_write or not self.target: raise ValueError('未指定目标或本轮未请求烧录，已阻止写入。请在烧录页核对实物')
                    self.can_write=False
                    target,self.target=self.target,None
                    self.changed('disarm',None)
                    if io or kind in ('controller','tag','agv'):
                        from .pipeline import run_pipeline
                        run_pipeline(self.path,self.log)
                        res=self.probe.deploy(self.path,target,self.log,verified=read_json(self.path/'build/simulation.json'))
                    else:res=self.probe.deploy(self.path,target,self.log)
                    if 'tick' in res and 'first' in res:
                        from .evidence import hardware_evidence
                        hardware_evidence(self.path,res)
                else: res=self.probe.monitor(self.target)
                res['part']=identify(res['rom']) if res['rom'] else ''
                if 'agv' in res and self.info.get('kind')=='agv':
                    samples=[res['previous'],res['agv']] if 'previous' in res else [res['agv']]
                    save_json(self.path/'samples'/(stamp()+'-BL2.json'),{'source':'SWD','frames':samples})
                self.log('运行读回  '+str({k:v for k,v in res.items() if k not in ('uid','previous')}))
                self.changed('sample',res)
                return res
            else: raise ValueError('不支持的操作')
            self.log(msg)
            self.changed(action,msg)
            return msg
    def tool(self,arg):
        a=arg['action']; name=arg.get('name','');offset=max(0,int(arg.get('offset',0)))
        if a=='challenge':
            from .challenge import run
            with self.lock:return run(self.path)["summary"]
        if a in ('io_help','io_plan'):
            from .io_plan import helper,apply
            from .targets import project_board
            if a=='io_help':return helper(project_board(self.path))+'\n'+case_edits.GUIDE
            value=arg.get('content')
            if not isinstance(value,str) or len(value)>60000:raise ValueError('请将 I/O 方案写入 content JSON 字符串。')
            dry=name=='dry'
            if name and not dry:raise ValueError('仅试算使用 name=dry，实际生成省略 name。')
            with self.lock:
                try:msg=apply(self.path,json.loads(value),dry=dry)
                except (ValueError,TypeError,KeyError,IndexError) as err:
                    self.drafts['io.json']=value
                    raise ValueError(str(err)+'。可用 draft 读取 io.json 草稿后修正。') from err
                self.drafts.pop('io.json',None)
                if not dry:
                    self.log('更新 I/O 方案 · '+msg)
                    self.changed('file','assembly.json')
                    self.changed('file','bom.csv')
                return msg
        if a=='list':
            names=[]
            for path in self.path.rglob('*'):
                if path.is_file():
                    rel=path.relative_to(self.path).as_posix()
                    try: self.file(rel)
                    except ValueError: continue
                    names.append(rel)
            profile=self.info.get('kind')
            guide='此研究项目没有固定固件或仿真夹具，使用设计、说明、BOM 与校核工具。' if profile=='study' else SPEC
            if profile in ('controller','passive'):
                guide=('电路、物料和 pins.h 由 circuit.json 同源生成，修改电路请在界面开新版本。先 read circuit.json，改完运行 verify，禁止擅自更改电源或引脚。'+
                    ('无固件目标。按 circuit.json 类型做 RC、分压或无源转接板通断检查。' if profile=='passive' else SPEC))
            if profile=='generic':
                from .targets import project_board,limits
                b=project_board(self.path)
                guide=(limits(b)+"先 read decision.json（如有），用 io_help 核对支持范围，再 io_plan 生成两版图、预算、驱动。"
                       "io_plan 后仅写 firmware/logic.c、scenarios.json、项目说明和可选 checks.json。verify 已含设计读回、编译和回放。"
                       +case_edits.GUIDE+
                       "没有图纸前不要 wiring。已有 io.json 则 read 后继续，未获用户同意不可丢失功能。"+
                       ("只有超出 io_plan 能力时才用以下手工方式，手工工程不保证自动仿真。\n"+guide if b.legacy else
                        "禁止探测、烧录及手写入口。超出能力说明缺口。"))
            return guide+'\n'+VISUAL_SPEC+'\n'+str(self.info)+'\n'+str(names)
        if a=='measurements':
            from .telemetry import recent_sample
            data=recent_sample(self.path)
            data['frames']=data['frames'][-20:]
            return json.dumps(data,ensure_ascii=False)
        if a=='wiring':
            from .assembly import Model,TYPES,ident
            m=Model(self.path)
            data=m.report()
            data['modules']={k:v['label'] for k,v in m.modules.items()}
            data['nets']=list(m.by_net)
            data['checked']={v:len(m.done(v)) for v in TYPES}
            data['owned']=[ident(r) for r in m.budget.prices if m.budget.stock(r)]
            data['cost_basis']='total 为全套，needed 已扣除当前 owned。可能按器材描述预填，兼容性需现场确认。请勿沿用本轮之前的库存快照。'
            data['quotes']=m.budget.overrides
            if name:
                ids=m.by_module.get(name) or m.by_net.get(name) or []
                data['steps']={v:[{'step':j,'connection':m.desc(i,v,True),'note':m.lines[i]['tip'],'op':m.lines[i]['op']} for j,i in enumerate(m.active(v),1) if i in ids] for v in TYPES}
            return json.dumps(data,ensure_ascii=False)[:24000]
        if a=='trace':
            self.file('scenarios.json',True)
            with self.lock:
                return case_edits.excerpt(self.path,name,int(arg.get('offset',0)))
        if a=='cases':
            path=self.file('scenarios.json',True)
            return case_edits.describe(read_json(path,[]),name)[offset:offset+16000]
        if a=='edit_text':
            with self.lock:
                return self._edit_text(name,arg.get('content'))
        if a=='draft':
            if name not in self.drafts:raise ValueError('当前工作区没有该文件的失败草稿。')
            return self.drafts[name][offset:offset+16000]
        if a=='read':
            f=self.file(name)
            if not f.is_file():raise ValueError("工程内未找到该文件，请用 list 核对相对路径或先生成。")
            return f.read_text(encoding='utf-8-sig')[offset:offset+16000]
        if a=='verify':
            result=self.software(a)
            if result.startswith("partial"):raise ValueError(result)
            return result
        if a in ('write','append_cases','revise_case'):
            with self.lock:
                return self._edit(a,name,arg.get('content'))
        if a=='parts': return json.dumps(get_parts(),ensure_ascii=False)
        if a=='manual': return manual(name,offset or 1)
        if a=='log':
            return re.sub(r'(?i)\b[0-9a-f]{16,}\b','[本地标识]',self.logs()[-4800:])
        if a=='search':
            if not self.can_search or self.searches>=3: raise ValueError('本轮未启用器件联网检索或已达 3 次上限。可用本地资料')
            self.searches+=1
            self.log('器件检索  '+name)
            return lookup(name)
        res=self.software(a)
        if isinstance(res,dict):
            return {k:v for k,v in res.items() if k not in ('uid','rom','sn','snapshot')}
        return res

    def _edit_text(self,name,content):
        """Apply one or more unique literal matches against the same original file."""
        path=self.file(name,True)
        if path.suffix not in ('.c','.h','.md') or not path.is_file():
            raise ValueError('仅可局部修订已存在且可编辑的 C、头文件或 Markdown。')
        edits=case_edits.parse(content)
        if not isinstance(edits,list) or not 1<=len(edits)<=20:
            raise ValueError('请提供 1–20 项 [{"before":"原文","after":"新文"}]。')
        old=path.read_text(encoding='utf-8-sig')
        ranges=[]
        for i,item in enumerate(edits,1):
            if (not isinstance(item,dict) or set(item)!={'before','after'}
                    or not all(isinstance(s,str) for s in item.values())):
                raise ValueError(f'第 {i} 项需要 before、after 两个字符串。')
            before,after=(item[k].replace('\r\n','\n') for k in ('before','after'))
            index=old.find(before)
            if not before or before==after or index<0 or old.rfind(before)!=index:
                raise ValueError(f'第 {i} 项无变化或原文不唯一。请 read 当前文件，加足上下文后重试。')
            ranges.append((index,index+len(before),after))
        output=old
        end=len(old)
        for left,right,text in sorted(ranges,reverse=True):
            if right>end:raise ValueError('替换片段重叠。请合并相关修改，原文件不变。')
            output=output[:left]+text+output[right:]
            end=left
        return self.write_file(name,output,f'Codex 局部修改 {len(edits)} 处')

    def _edit(self,action,name,value):
        draft=action=='append_cases' and name=='draft'
        if action!='write' and not draft and name not in ('','scenarios.json'):
            raise ValueError('仅支持编辑 scenarios.json。')
        if action!='write':name='scenarios.json'
        dest=self.file(name,True)
        source='Codex'
        iscases=name=='scenarios.json'
        current=dest.read_bytes() if iscases and dest.is_file() else None
        old=case_edits.parse(current.decode('utf-8-sig')) if current is not None else []
        if action=='append_cases':
            if draft:
                if value or name not in self.drafts or self.case_draft_base!=current:
                    raise ValueError('请确认本次有未恢复的整稿且原文件未变化。name=draft 时不要提供 content。')
                value=self.drafts[name]
            value,source=case_edits.append(old,value,draft=draft)
        if action=='revise_case':
            value,source=case_edits.revise(old,value)
        try:
            if iscases and action=='write':case_edits.protect(old,value)
            msg=self.write_file(name,value,source)
        except (ValueError,TypeError,KeyError,IndexError) as err:
            if action!='write' or not isinstance(value,str) or not 0<len(value)<128000:raise
            # Ephemeral only. Never compile, export, or display invalid input as a real file.
            if len(self.drafts)>=12:self.drafts.pop(next(iter(self.drafts)))
            self.drafts[name]=value
            if iscases:self.case_draft_base=current
            raise ValueError(str(err).rstrip('。')+'。未覆盖正式文件。使用 draft 和相同 name 读取失败草稿。') from err
        self.drafts.pop(name,None)
        if iscases:self.case_draft_base=None
        return msg if action=='write' else source+'。'+msg+'。请重新 verify。'

    def write_file(self,name,data,source='Codex'):
        dest=self.file(name,True)
        if not (isinstance(data,str) and 0<len(data)<128000): raise ValueError('内容长度错误')
        if name.endswith('.json'):
            d=json.loads(data)
            from .assembly import Model,validate_prices
            if name=='scenarios.json':
                from .io_fixture import validate
                from .io_plan import normalize
                validate(normalize(read_json(self.path/'io.json')),d)
            if name=='prices.json':validate_prices(d)
            if name=='checks.json':
                from .field import validate_checks
                validate_checks(d)
            if name=='assembly.json':Model(self.path,data=d)
            if name=='board.json':
                from .board import layout
                layout(d)
        if name=='bom.csv':
            import csv,io
            rows=list(csv.reader(io.StringIO(data)))
            if not rows or rows[0]!=['名称','规格','数量','渠道','链接','备注'] or any(len(r)!=6 or any(c.lstrip().startswith(('=','+','-','@')) for c in r) for r in rows):
                raise ValueError('请按 list 约定的 6 列纯文本 CSV 保存')
        with self.lock:
            if dest.exists():
                old=self.path/'revisions'/stamp()/name
                old.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(dest,old)
            dest.parent.mkdir(exist_ok=True)
            old_bytes=dest.read_bytes() if dest.exists() else b""
            endings="\r\n" if b"\r\n" in old_bytes else "\n"
            encoding='utf-8-sig' if name.endswith('.csv') or old_bytes.startswith(b'\xef\xbb\xbf') else 'utf8'
            _atomic_text(dest,data.replace("\r\n","\n"),encoding=encoding,newline=endings)
            self.log(source+' 保存  '+name)
            self.changed('file',name)
        return '已写入 '+name+'  '+str(len(data))+' 字'
