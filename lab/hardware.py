"""F103C8/CB target. No mass erase, option byte or unprotect operations."""
import hashlib, json, re, shutil, struct, subprocess as sp, tempfile, time
from datetime import datetime
from pathlib import Path
from .fsops import replace_file
from .config import find_program
from .assistant import FLAGS
from .targets import project_board

ROOT=Path(__file__).resolve().parents[1]
BASE=0x08000000
BOX=0x20000000
def stamp(): return datetime.now().strftime('%Y%m%d_%H%M%S_%f')
def digest(data): return hashlib.sha256(data).hexdigest()
def binary(name):
    path=find_program(name)
    if not path:
        key='BENCHLAB_PROGRAMMER' if name=='STM32_Programmer_CLI' else 'BENCHLAB_ARM_BIN'
        raise RuntimeError(f'找不到 {name}。安装 STM32CubeCLT 后重启，或设置 {key}，在「环境检查」重新检测。')
    return path

def run(cmd, cwd=None, timeout=55,*,stdout_only=False):
    p=sp.run([str(s) for s in cmd],cwd=cwd,capture_output=True,creationflags=FLAGS,timeout=timeout)
    out=(p.stdout+p.stderr).decode('utf8','replace').strip()
    if p.returncode: raise RuntimeError(out[-1600:] or '命令退出码 '+str(p.returncode))
    return p.stdout.decode('utf8','replace').strip() if stdout_only else out

def input_digest(project):
    """Bind a compiled image to its user sources and the shared startup files."""
    paths=[ROOT/'firmware'/name for name in ('bench.h','start.c','f103.ld')]
    src=Path(project)/'firmware'
    paths.extend(sorted(p for p in src.iterdir() if p.suffix.lower() in ('.c','.h')))
    manifest=[]
    b=project_board(project)
    if not b.legacy:
        from .target_build import shared
        manifest.append(("board",b.key))
        manifest.extend((p.name,digest(p.read_bytes())) for p in shared(b))
        paths=paths[3:]
    for i,path in enumerate(paths):
        folder=ROOT/'firmware' if b.legacy and i<3 else src
        if path.resolve().parent!=folder.resolve():raise ValueError('源文件链接无效')
        manifest.append((path.name,digest(path.read_bytes())))
    return digest(json.dumps(manifest).encode('utf8'))

def checked_sources(project):
    """Restrict build inputs to the small, documented bare-metal source format.

    A guard against accidental external dependencies. This is not a C sandbox.
    """
    source=Path(project).resolve()/'firmware'
    if source.resolve()!=source or not source.is_dir():
        raise ValueError('需要项目内独立的 firmware 文件夹，不能使用目录链接。')
    files=sorted(f for f in source.iterdir() if f.suffix.lower() in ('.h','.c'))
    if len(files)>80:raise ValueError('请将超过 80 个源文件的项目拆分为独立模块。')
    fixed={'stdint.h','stdbool.h','stddef.h','stdarg.h','limits.h','float.h','stdalign.h','stdnoreturn.h'}
    headers={f.name for f in files if f.suffix=='.h'} | {'bench.h'}
    for f in files:
        if (f.resolve()!=f or not f.is_file() or f.stat().st_size>256*1024 or
                not re.fullmatch(r'[a-zA-Z_][a-zA-Z_0-9-]{0,50}\.[ch]',f.name) or
                f.name.lower() in (fixed | {'start.c','bench.h'})):
            raise ValueError('请检查源文件名称、链接或大小。不能替换共享启动文件和系统头。')
        text=f.read_text(encoding='utf-8-sig')
        text=re.sub(r'\\[ \t]*\n','',text)
        if re.search(r'(?i)\.(?:incbin|include)\b|__has_include|(?:%:|\?\?=)|\x00',text):
            raise ValueError(f'{f.name} 含有不支持的外部文件指令，请使用独立 C 源码。')
        # C preprocessors replace comments with spaces before processing directives.
        text=re.sub(r'/\*.*?\*/|//[^\n]*',' ',text,flags=re.S)
        for line in text.splitlines():
            if not re.match(r'\s*#\s*(?:include(?:_next)?|import|embed)\b',line):continue
            match=re.fullmatch(r'\s*#\s*include\s*(?:"([A-Za-z0-9_.-]+)"|<([A-Za-z0-9_.-]+)>)\s*',line)
            if not match or not (match[1] in headers or match[2] in fixed):
                raise ValueError(f'{f.name} 的 include 需指向同级项目头、"bench.h" 或受支持的标准头。')
    return [p for p in files if p.suffix=='.c']


def current_build(project,report=None):
    out=Path(project)/'build'
    try:
        report=report or json.loads((out/'result.json').read_text(encoding='utf8'))
        b=project_board(project)
        if not b.legacy:
            from .target_build import verified
            return verified(Path(project).absolute(),b,report)
        return (report['source_sha256']==input_digest(project) and report['origin']==hex(BASE)
                and report['sha256']==digest((out/'app.bin').read_bytes())
                and report['elf_sha256']==digest((out/'app.elf').read_bytes()))
    except (OSError,ValueError,KeyError,TypeError):return False

def build(project,origin=BASE,destination=None):
    b=project_board(project)
    source=project/'firmware'
    out=destination or project/'build'
    if origin%1024 or not BASE<=origin<BASE+65536: raise ValueError('固件地址超出范围')
    if out.resolve()!=out.absolute() or not out.resolve().is_relative_to(project.resolve()):
        raise ValueError('编译输出必须在项目内部，不能使用链接。')
    out.mkdir(exist_ok=True)
    if not b.legacy:
        if origin!=BASE or destination is not None:raise ValueError('目标板不支持 ST-Link 重定位。')
        from .target_build import build as cross_build
        return cross_build(project,b,out)
    base=ROOT/'firmware'
    src=checked_sources(project)
    if not src: raise ValueError('还没有 firmware/main.c')
    inputs=input_digest(project)
    if any(f.resolve().parent!=source.resolve() for f in src): raise ValueError('源文件链接无效')
    gcc=binary('arm-none-eabi-gcc')
    obj=binary('arm-none-eabi-objcopy')
    # CreateProcess and the Arm toolchain may reject long Windows paths,
    # even when Python can open the same files. Use a short private build
    # directory and fixed relative names. The project can be on another drive.
    with tempfile.TemporaryDirectory(prefix="bl-arm-") as tmp:
        work=Path(tmp)
        private=work/"firmware"
        runtime=work/"runtime"
        private.mkdir()
        runtime.mkdir()
        for f in [*src,*source.glob("*.h")]:
            shutil.copyfile(f,private/f.name)
        for name in ("bench.h","start.c","f103.ld"):
            shutil.copyfile(base/name,runtime/name)
        if input_digest(work)!=inputs or any((base/f.name).read_bytes()!=f.read_bytes() for f in runtime.iterdir()):
            raise RuntimeError("准备编译时源码发生变化，请重新编译")
        local=[Path("firmware")/f.name for f in checked_sources(work)]
        run([gcc,'-mcpu=cortex-m3','-mthumb','-std=gnu11','-Os','-ffreestanding','-fno-builtin','-ffunction-sections','-fdata-sections',
             '-Wall','-Wextra','-Werror','-nostdlib','-Wl,--gc-sections,-Map=app.map',f'-Wl,--defsym=__flash_start={origin}','-T','runtime/f103.ld','-I','runtime','-I','firmware','runtime/start.c',*local,'-lgcc','-o','app.elf'],tmp)
        for kind,suffix in [('binary','bin'),('ihex','hex')]:
            run([obj,'-O',kind,'app.elf','app.'+suffix],tmp)
        data=(Path(tmp)/'app.bin').read_bytes()
        vectors(data,origin)
        if input_digest(project)!=inputs:raise RuntimeError('编译期间源码发生变化，请重新编译')
        with tempfile.TemporaryDirectory(dir=out) as stage:
            names=("app.elf","app.hex","app.bin","app.map")
            for name in names:shutil.copyfile(work/name,Path(stage)/name)
            if input_digest(project)!=inputs:raise RuntimeError('保存前源码发生变化，请重新编译')
            for name in names:replace_file(Path(stage)/name,out/name)
    report={'target':'STM32F103C8/CB','origin':hex(origin),'bytes':len(data),'sha256':digest(data),'at':stamp(),
            'source_sha256':inputs,'elf_sha256':digest((out/'app.elf').read_bytes())}
    tmp_report=out/('result-'+stamp()+'.tmp')
    tmp_report.write_text(json.dumps(report,indent=2),encoding='utf8')
    replace_file(tmp_report,out/'result.json')
    return '编译通过  ·  %d B / 64 KiB  ·  向量表正常  ·  SHA-256 %s'%(len(data),report['sha256'][:12])

def vectors(data,origin=BASE):
    if not 8<=len(data)<=65536: raise ValueError('固件大小超出 64 KiB')
    sp0,reset=struct.unpack_from('<II',data)
    if not (sp0==0x20005000 and reset&1 and origin<=reset-1<origin+len(data)):
        raise ValueError('中断向量或入口异常，禁止写入')

def crc8(data):
    crc=0
    for b in data:
        crc^=b
        for _ in range(8): crc=(crc>>1)^(0x8C if crc&1 else 0)
    return crc

def rom_id(raw):
    if len(raw)!=8 or raw[0]!=0x28 or crc8(raw): raise ValueError('标签族码或 CRC 错误')
    return raw.hex().upper()

def decode(data):
    if len(data) not in (24,32):raise ValueError('运行快照长度异常')
    magic,count,state,lo,hi,last=struct.unpack_from('<6I',data)
    if magic!=0x314C4245 or last!=count: raise ValueError('未发现有效的 BenchLab 心跳，请核对固件')
    if state>>16==0x494f:
        channels=dict(state=state&255,inputs=lo&65535,value=lo>>16,servo=hi&65535,leds=hi>>16,
                      online=bool(state&256),invalid=bool(state&512))
        detail=(f"应用状态 {state&255}  ·  输入 0x{lo&65535:03X}  ·  数值 {lo>>16}"
                +("  ·  输出指令越界" if channels["invalid"] else ""))
        return dict(tick=count,state=state,detail=detail,rom="",io=channels)
    if state>>24==0xb3:
        s=state&255
        return {'tick':count,'state':state,'detail':('ADC 超时，输出已关闭' if s==255 else
                f'状态 {s}  ·  输入 {lo}  ·  LED 掩码 0x{hi:02X}'),'rom':''}
    if state>>24==0xa6:
        from .telemetry import mailbox
        return dict(tick=count,state=state,rom='',**mailbox(state,lo,hi,data))
    msg={0:'固件运行中',1:'未发现标签，请查 PB5 和上拉',2:'标签 CRC 错误，请检查线长和接触',3:'总线持续低，请断电查短路',4:'非 28h 家族标签',5:'标签 CRC 正确'}
    return {'tick':count,'state':state,'detail':msg.get(state,'项目状态 '+str(state)),
            'rom':rom_id(struct.pack('<II',lo,hi)) if state==5 else ''}

def parse_target(out,uid):
    def value(expr):
        m=re.search(expr,out,re.I|re.M)
        if not m: raise RuntimeError('设备信息不完整，未允许烧录。请检查 SWD、供电和读保护')
        return m.group(1)
    ident=int(value(r'Device ID\s*:\s*(0x[\dA-F]+)'),16)
    size=int(value(r'(?:NVM|Flash)\s+size\s*:\s*(\d+)\s*K'))
    volts=float(value(r'Voltage\s*:\s*([\d.]+)\s*V'))
    if ident!=0x410 or size not in (64,128) or len(uid)!=12 or uid in (bytes(12),b'\xff'*12):
        raise RuntimeError('目标不符合 STM32F103 中容量板要求，请核对芯片丝印')
    if not 3.0<=volts<=3.6: raise RuntimeError('探针参考电压不在 3.0–3.6 V，请先检查供电')
    return dict(uid=uid.hex().upper(),size=size,volts=volts,device='0x410')

class Probe:
    def cli(self,*args):
        out=run([binary('STM32_Programmer_CLI'),*args],timeout=75)
        if re.search(r'\bError\s*:|failed to|no target found',out,re.I): raise RuntimeError(out[-650:])
        return out
    def list(self):
        out=self.cli('-l','stlink')
        sns=re.findall(r'ST-?LINK\s+SN\s*:\s*(\S+)',out,re.I)
        if not sns and not re.search(r'No ST-?Link',out,re.I):
            raise RuntimeError('无法解析 ST-Link 列表，请检查 CubeProgrammer 版本\n'+out[-260:])
        return sns
    def devices(self):
        info={'stlink':[], 'ports':[]}
        try:info['stlink']=self.list()
        except Exception as exc:info['error']=str(exc)
        try:
            from serial.tools import list_ports
            info['ports']=[p.device for p in list_ports.comports()]
        except Exception as exc:info['serial_error']='串口不可用。运行 install.cmd full 并检查驱动。'+str(exc)
        return info
    def conn(self,sn,*args):
        return self.cli('-c','port=SWD','sn='+sn,'freq=1800','mode=HOTPLUG',*args)
    def read(self,sn,address,n):
        with tempfile.TemporaryDirectory(prefix='BenchRead_') as folder:
            path=Path(folder)/'capture.bin'
            log=self.conn(sn,'-u',hex(address),str(n),path)
            if not path.exists() or path.stat().st_size!=n: raise RuntimeError('SWD 读取长度不符')
            return path.read_bytes(),log
    def identity(self):
        sns=self.list()
        if len(sns)!=1: raise RuntimeError('请只连接一个 ST-Link，实际检测到 %d 个'%len(sns))
        data,out=self.read(sns[0],0x1FFFF7E8,12)
        return dict(sn=sns[0],**parse_target(out,data))
    def probe(self):
        info=self.identity()
        info['snapshot']=digest(self.read(info['sn'],BASE,info['size']*1024)[0])
        for name,reg in [('PA',0x40010808),('PB',0x40010C08)]:
            idr,odr=struct.unpack('<II',self.read(info['sn'],reg,8)[0])
            info[name]=f'IDR {idr&65535:04X}   ODR {odr&65535:04X}'
        return info
    def monitor(self,expected=None):
        info=self.identity()
        if expected: match(info,expected)
        a=decode(self.read(info['sn'],BOX,32)[0])
        time.sleep(0.42)
        b=decode(self.read(info['sn'],BOX,32)[0])
        if not 0 < ((b['tick']-a['tick'])&0xFFFFFFFF)<100000:
            raise RuntimeError('心跳没有正常递增，检查复位、时钟和程序')
        if b['rom'] and a['rom']!=b['rom']: raise RuntimeError('两次标签读数不一致，请检查接线后重读')
        if bool(a.get('agv'))!=bool(b.get('agv')):raise RuntimeError('两次运行协议不同，请核对目标和复位情况')
        return {**b,'first':a['tick'],'uid':info['uid'],**({'previous':a['agv']} if 'agv' in a else {})}
    def deploy(self,project,selected,progress,verified=None):
        if not project_board(project).legacy:raise ValueError('该主控不能通过 STM32 SWD 流程写入。')
        if not selected: raise RuntimeError('未锁定已核对的目标板，禁止写入')
        progress(build(project))
        data=(project/'build/app.bin').read_bytes()
        vectors(data)
        report=json.loads((project/'build/result.json').read_text())
        if not current_build(project,report) or digest(data)!=report['sha256']:raise RuntimeError('编译产物改变')
        if verified and any(report[k]!=verified.get(k) for k in ('sha256','source_sha256')):
            raise RuntimeError('固件与通过自检的版本不一致，停止写入')
        return self._flash(project,selected,data,progress)
    def _flash(self,project,selected,data,progress):
        if not project_board(project).legacy:raise ValueError('目标板不支持 ST-Link。')
        match(self.identity(),selected)
        sn=selected['sn']
        n=selected['size']*1024
        backup=project/'backups'/stamp()
        backup.mkdir(parents=True)
        old,out=self.read(sn,BASE,n)
        if len(old)!=n: raise RuntimeError('备份不完整')
        before=backup/'before.bin'
        before.write_bytes(old)
        if before.read_bytes()!=old or self.read(sn,BASE,n)[0]!=old: raise RuntimeError('两次备份不一致，未烧录')
        if selected.get('snapshot')!=digest(old): raise RuntimeError('板内程序已改变，请重新读目标。未写入')
        # Link into erased pages, then switch only MSP and reset at offset 0.
        # Never replace nonblank code, even if the chip is larger than our profile.
        extent=((len(data)+1023)//1024)*1024
        offset=next((i for i in range(65536-extent,0,-1024)
                     if old[i:i+extent]==b'\xff'*extent),None)
        if offset is None: raise RuntimeError('没有足够的连续空白页。保留现有程序，未写入')
        build(project,BASE+offset,backup/'linked')
        relocated=(backup/'linked/app.bin').read_bytes()
        linked=json.loads((backup/'linked/result.json').read_text())
        report=json.loads((project/'build/result.json').read_text())
        if (report['sha256']!=digest(data) or not current_build(project,report)
                or linked['source_sha256']!=report['source_sha256'] or digest(relocated)!=linked['sha256']):
            raise RuntimeError('重定位期间源码或编译产物发生改变，未写入')
        vectors(relocated,BASE+offset)
        if len(relocated)>extent: raise ValueError('重定位固件长度异常，未写入')
        part=relocated.ljust(extent,b'\xff')
        staged=old[:offset]+part+old[offset+extent:]
        new=relocated[:8]+staged[8:]
        (backup/'record.json').write_text(json.dumps(dict(target=selected,before=digest(old),expected=digest(new),offset=offset),indent=2))
        progress('已备份并复核 '+str(before.relative_to(project)))
        for addr,blob,name,expected in [(BASE+offset,part,'free',old),(BASE,new[:1024],'boot',staged)]:
            patch=backup/(name+'.bin')
            patch.write_bytes(blob)
            match(self.identity(),selected)
            if patch.read_bytes()!=blob or self.read(sn,BASE,n)[0]!=expected: raise RuntimeError('写入前数据已改变，停止')
            progress('写入空白区域，请勿拔线' if addr!=BASE else '空白区域校验通过，切换启动向量并复位')
            log=self.conn(sn,'-w',patch,hex(addr),'-v',*(['-rst'] if addr==BASE else []))
            (backup/(name+'.log')).write_text(log,encoding='utf8')
            if not re.search('verified successfully',log,re.I): raise RuntimeError('未获得下载校验成功信息，请勿重复写入')
        actual=self.read(sn,BASE,n)[0]
        (backup/'readback.bin').write_bytes(actual)
        if actual!=new: raise RuntimeError('全片读回不一致，已保留备份与读回，停止')
        progress('烧录和全片读回通过，正在检测运行')
        try: return self.monitor(selected)
        except Exception as e: raise RuntimeError('烧录已校验，运行检测未通过。'+str(e)) from e

def match(a,b):
    if not b or any(a[k]!=b[k] for k in ('uid','sn','size','device')): raise RuntimeError('目标已变更，拒绝操作')
