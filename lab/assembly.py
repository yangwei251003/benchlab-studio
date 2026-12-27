"""One wiring graph drives the diagram, build guide, checklist and costing.
An @A1 endpoint means one hole, not an arbitrary position on a bus.
"""
from __future__ import annotations
import collections, csv, hashlib, json, re, math
from urllib.parse import quote,urlsplit
from pathlib import Path
from .board import layout
from .workspace import read_json,save_json

TYPES={'bb':'面包板','pcb':'PCB'}
BUY_GROUPS={
    '先核对现有件':('host','link','display','key'),
    '关键传感器':('line','range'),
    '逻辑与保护':('power','fuse','cap','stop','switch','bread','leads'),
    '驱动与结构':('drive','motors','roller','lift','mount','site'),
    'PCB 定型':('pcb','harness'),
    '费用预留':('freight',)}
SHOP_WORDS={'line':'Pololu 4245 QTR-MD-05A 模拟','range':'Pololu 4071 130cm PWM',
            'drive':'TB6612FNG 双路 STBY 电机驱动 模块','lift':'TowerPro MG90S 金属 位置舵机',
            'bread':'400孔 面包板 30列','cap':'直插电阻 1K 104 陶瓷 470uF 10V','host':'STM32F103C8T6 最小系统板'}
def batch(r):
    return next((k for k,v in BUY_GROUPS.items() if r['code'] in v),'其他')
def comparison(r):
    # Only fixed, public part numbers. Never use project text or photo metadata.
    words=SHOP_WORDS.get(r['code'])
    if r['code']=='host':
        from .targets import BOARDS
        words=next((b.name+" "+b.chip for b in BOARDS.values() if r.get('item')==b.name),
                   words if 'F103' in str(r.get('item',''))+str(r.get('spec','')) else None)
    return 'https://s.taobao.com/search?q='+quote(words) if words else ''
def supplier(r):
    host=urlsplit(r['url']).hostname
    return {'item.szlcsc.com':'立创商城','www.jlc.com':'嘉立创','s.taobao.com':'淘宝搜索',
            'www.pololu.com':'原厂资料','towerpro.com.tw':'原厂资料'}.get(host,'采购链接' if host else '费用预留')
SWATCH={'GND':'#41546a','3V3':'#d94354','5V':'#b83832','5V_F':'#dc4d21','ACT':'#cd4a1d','SDA':'#7653bf','SCL':'#197abf',
 'STOP':'#b42a63','KEY':'#04745b','LOW':'#405ab3','HIGH':'#8051bb','LOAD':'#13896e','RANGE':'#1e80b3','LIFT':'#bc6307',
 'PWM_S':'#bc6307','SWCLK':'#1279af','SWDIO':'#7057c4','UART':'#376ace','DQ':'#176dcb','STBY':'#be3e6c','USB':'#434e6b'}
def color(net):
    choices=('#078c70','#5e62ba','#cc740e','#078aac','#ac4f89','#1168ac','#698323')
    return SWATCH.get(net,choices[sum(map(ord,net))%len(choices)])
def read_money(x):
    v=float(x)
    if not math.isfinite(v) or v<0 or v>1e7:raise ValueError('无效金额')
    return round(v,2)
def fmt(v):
    return ('%.2f'%v).rstrip('0').rstrip('.')
def cost(pair):
    lo,hi=pair
    return '¥'+fmt(lo)+(' – '+fmt(hi) if abs(lo-hi)>.001 else '')
def ident(row):return row['item']+' '+row['spec']
def mkey(port):return 'panel' if port.startswith('@') else port.split(':',1)[0]
def signature(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()[:24]
def validate_prices(rows):
    codes=set();ids=set()
    if not isinstance(rows,list) or len(rows)>500:raise ValueError('材料表条数异常')
    for row in rows:
        for k in ('item','spec','code','note','url','source','scope'):
            if not isinstance(row[k],str) or len(row[k])>1024 or row[k].lstrip().startswith(('=','+','-','@')):raise ValueError('材料字段无效 '+k)
        if row['code'] in codes or ident(row) in ids:raise ValueError('重复物料 '+row['code'])
        codes.add(row['code']);ids.add(ident(row))
        if not re.fullmatch(r'[\w.-]{1,48}',row['code']) or not row['item']:raise ValueError('物料缺少编号或名称')
        if row['scope'] not in ('both','bb','pcb') or type(row['qty'])!=int or not 1<=row['qty']<=100000:raise ValueError('数量或版本无效')
        if not (type(row['lo']) in (int,float) and type(row['hi']) in (int,float)) or read_money(row['lo'])>read_money(row['hi']):raise ValueError('请检查估价')
        if row['url']:
            url=row['url']
            parsed=urlsplit(url)
            if (not url.startswith('https://') or not parsed.hostname or parsed.username is not None
                   or parsed.port==0 or re.search(r'[\x00-\x20\\\x7f]',url)):
                raise ValueError('请提供完整的 HTTPS 采购链接')
    return rows

class Budget:
    def __init__(self,path):
        self.path=Path(path)
        self.prices=validate_prices(read_json(self.path/'prices.json',[]))
        self.owned=read_json(self.path/'inventory.json',{})
        self.overrides=read_json(self.path/'quotes.json',{})
        self.by_code={r['code']:r for r in self.prices}
        self.agv=read_json(self.path/'project.json',{}).get('kind')=='agv'
    def rows(self,kind):
        return [r for r in self.prices if r['scope'] in ('both',kind)]
    def quantity(self,r):
        return r['qty']
    def stock(self,r):
        return self.owned.get(ident(r),r.get('owned',False))
    def unit(self,r):
        override=self.overrides.get(ident(r))
        if override is not None:return (override,override)
        return r['lo'],r['hi']
    def total(self,kind,missing=True):
        rows=[r for r in self.rows(kind) if not missing or not self.stock(r)]
        return self.subtotal(rows)
    def risk(self,key=None):
        """Use the same stock and quote arithmetic as the material list, even for a zero cap."""
        from .intake import budget_limit
        decision=read_json(self.path/'decision.json',{})
        brief=decision.get('brief') if isinstance(decision,dict) else None
        if not isinstance(brief,dict):return ''
        try:limit=budget_limit(brief.get('budget','未定'))
        except ValueError:return ''
        if limit is None:return ''
        risks=[]
        for v in ([key] if key else TYPES):
            lo,hi=self.total(v)
            if hi<=limit:continue
            needed=[r for r in self.rows(v) if not self.stock(r)]
            largest=max(needed,key=lambda r:self.subtotal([r])[1])
            diff='最低也超 ¥'+fmt(lo-limit) if lo>limit else '高估价超 ¥'+fmt(hi-limit)
            risks.append(f"{TYPES[v]}补购最高 ¥{fmt(hi)}，{diff}，大项 {largest['item']} {cost(self.subtotal([largest]))}")
        return '预算 ¥'+fmt(limit)+'　'+'。'.join(risks)+'。请复核单价或调整选型。' if risks else ''
    def upgrade(self):
        return self.subtotal([r for r in self.rows('pcb') if (r['scope']=='pcb' or r['code']=='freight') and not self.stock(r)])
    def subtotal(self,rows):
        return tuple(round(sum(r['qty']*self.unit(r)[i] for r in rows),2) for i in (0,1))
    def mark(self,r,value):
        updated=read_json(self.path/'inventory.json',{})
        updated[ident(r)]=bool(value)
        save_json(self.path/'inventory.json',updated);self.owned=updated
    def quote(self,r,value):
        updated=self.overrides.copy()
        if value is None:updated.pop(ident(r),None)
        else:updated[ident(r)]=read_money(value)
        save_json(self.path/'quotes.json',updated);self.overrides=updated
    def export(self,path,kind,missing=False,rows=None):
        with path.open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f)
            w.writerow(['版型','备齐','物料','规格','数量','单价低','单价高','小计低','小计高','依据','链接','采购提示','渠道']+(['批次','国内比价入口'] if self.agv else []))
            selected=[r for r in (self.rows(kind) if rows is None else rows) if not missing or not self.stock(r)]
            if self.agv:selected.sort(key=lambda r:list(BUY_GROUPS).index(batch(r)) if batch(r) in BUY_GROUPS else 99)
            for r in selected:
                lo,hi=self.unit(r)
                w.writerow([TYPES[kind],'是' if self.stock(r) else '否',r['item'],r['spec'],r['qty'],lo,hi,
                             fmt(r['qty']*lo),fmt(r['qty']*hi),'手填' if ident(r) in self.overrides else r['source'],r['url'],r['note'],supplier(r)]
                           +([batch(r),comparison(r)] if self.agv else []))
            w.writerow([TYPES[kind],'待购' if missing else '筛选' if rows is not None else '整套','合计','','','','',*self.subtotal(selected)])
class Model:
    def __init__(self,path,data=None,board=None):
        self.path=Path(path)
        self.data=read_json(self.path/'assembly.json') if data is None else data
        self.pcb=read_json(self.path/'board.json') if board is None else board
        d=self.data
        if not d or not self.pcb:raise ValueError('请同时提供 assembly.json 与 board.json')
        if d.get('version')!=2 or d.get('kind') not in ('generic','agv','tag'):raise ValueError('未知接线图版本或项目类型')
        expected=read_json(self.path/'project.json',{}).get('kind')
        if expected=='agv' and d['kind']!='agv':raise ValueError('搬运车必须保留引脚约束')
        if d['kind']=='agv' and expected!='agv':raise ValueError('此项目没有声明搬运车控制接口')
        self.kind=d['kind'];self.modules=d['modules'];self.cols=d['cols'];self.pads=d['pads'];self.lines=d['leads']
        if not isinstance(self.cols,int) or not 1<=self.cols<=70:raise ValueError('面包板列数无效')
        if not 1<=len(self.modules)<=80 or not 1<=len(self.lines)<=500:raise ValueError('模块或接线数量异常')
        if 'panel' not in self.modules:raise ValueError('缺少信号板 panel')
        for key,m in self.modules.items():
            if not re.fullmatch(r'[a-zA-Z]\w{0,25}',key):raise ValueError('模块编号无效 '+key)
            if any(not isinstance(m[k],str) or len(m[k])>1600 for k in ('label','title','pins','role','check','url')):raise ValueError('缺少模块说明')
            if m['url'] and not m['url'].startswith('https://'):raise ValueError('链接须为 HTTPS')
        if self.kind=='agv' and not {'pallet','host','power','link','uart','filter'}.issubset(self.modules):raise ValueError('缺少搬运车部件')
        if self.kind=='tag' and not {'host','tag','link','pull','cap','power'}.issubset(self.modules):raise ValueError('缺少标签板部件')
        self.contacts,self.traces,self.nets=layout(self.pcb)
        self.pin_info={f'{ref}.{i}':(n,x,y,d) for n,x,y,d,ref,i in self.contacts}
        if set(self.pin_info)!=set(self.pads.values()) or len(self.pin_info)!=len(self.pads):raise ValueError('面包板与 PCB 映射缺失或重复')
        self.holes={v:k for k,v in self.pads.items()}
        self.bridge={}
        self.relation={}
        self.by_net=collections.defaultdict(list)
        self.by_module=collections.defaultdict(list)
        for i,w in enumerate(self.lines):
            for k in ('src','dst','op','net','group','scope','tip'):
                if not isinstance(w[k],str) or len(w[k])>500:raise ValueError('接线字段异常 '+k)
            if w['src']==w['dst'] or w['scope'] not in ('both','bb','pcb'):raise ValueError('检查接线 '+str(i+1))
            if not w['net']:raise ValueError('接线缺少网络名')
            if bool(w.get('other'))!=bool(w.get('via')):raise ValueError('跨网络元件必须同时声明 via 与 other')
            for k in ('net','other'):
                if w.get(k):
                    if not re.fullmatch('[A-Za-z0-9_+./-]{1,26}',w[k]):raise ValueError('网络名无效')
                    self.by_net[w[k]].append(i)
            for k in self.ends(i):
                if k not in self.modules:raise ValueError('未知模块 '+k)
                self.by_module[k].append(i)
        for v in TYPES:
            if not self.active(v):raise ValueError(TYPES[v]+' 缺少接线')
            self._verify(v)
        if self.kind=='agv':self._agv_check()
        self.progress=read_json(self.path/'assembly-check.json',{})
        self.key=signature([self.pcb,self.data])
        self.budget=Budget(self.path)
    def ends(self,i):
        w=self.lines[i]
        return set([mkey(w['src']),mkey(w['dst'])]+([w['via']] if w.get('via') else []))
    def _strip(self,h):
        m=re.fullmatch('([A-J])([1-9][0-9]?)',h)
        if not m or int(m[2])>self.cols:raise ValueError('孔位超出面包板 '+h)
        return m[2]+('A' if m[1]<'F' else 'F')
    def _verify(self,v):
        # Collapse only physical strips, wire pairs and verified PCB copper.
        used={};nodes={};name={};groups=collections.defaultdict(list)
        def root(k):
            while nodes.get(k,k)!=k:
                nodes[k]=nodes.get(nodes[k],nodes[k]);k=nodes[k]
            return k
        def union(a,b): nodes[root(b)]=root(a)
        def add(end,net):
            if end.startswith('@'):
                h=end[1:];strip=self._strip(h)
                if h in used:raise ValueError(TYPES[v]+' 重复占孔 '+h)
                used[h]=net
                if v=='pcb' and h not in self.pads:raise ValueError('未关联焊盘 '+h)
                if h in self.pads and self.pin_info[self.pads[h]][0]!=net:raise ValueError('网络不符 '+end+' ↔ '+self.pads[h])
                union(end,'@strip'+strip if v=='bb' else '@copper'+net)
            else:
                if not re.fullmatch(r'[a-zA-Z]\w{0,25}:[^:\r\n]{1,50}',end):raise ValueError('端点格式错误 '+end)
                old=name.get(end)
                if old and old!=net:raise ValueError('端点冲突 '+end)
                name[end]=net
            groups[net].append(end)
        for idx in self.active(v):
            w=self.lines[idx];a=w['src'];b=w['dst'];net=w['net']
            add(a,net);add(b,w.get('other',net))
            if not w.get('via'):union(a,b)
        seen={}
        for net,points in groups.items():
            roots={root(n) for n in points}
            if len(roots)!=1:raise ValueError(TYPES[v]+' 断路 '+net)
            endpoint=roots.pop()
            if endpoint in seen:raise ValueError(TYPES[v]+' 短路 '+net+' / '+seen[endpoint])
            seen[endpoint]=net
        self.relation[v]=(used,name)
        if v=='pcb':
            if self.relation['bb'][1]!=name:raise ValueError('两种接法的模块终点不同')
            for h,p in self.pads.items():
                if h not in self.relation['bb'][0]:raise ValueError('面包板缺少端点 '+h)
                if h not in used and self.pin_info[p][0] not in used.values():raise ValueError('网络没有外接点 '+h)
    def _agv_check(self):
        required={'PA'+str(i):'IR'+str(i+1) for i in range(5)}
        required.update(PB5='STOP',PB6='SCL',PB7='SDA',PB8='RANGE',PB9='LOAD',PB10='STBY',PB11='KEY',
                        PB12='BIN1',PB13='BIN2',PB14='LOW',PB15='HIGH',PA6='PWMA',PA7='PWMB',PA8='LIFT',PA9='UART',
                        PB0='AIN1',PB1='AIN2',PA13='SWDIO',PA14='SWCLK',GND='GND',**{'3V3':'3V3','5V':'5V_F'})
        pins={'host:'+p:n for p,n in required.items()}
        pins.update({'line:OUT'+str(i):'IR'+str(i) for i in range(1,6)})
        pins.update({'drive:'+p:p for p in ('PWMA','AIN1','AIN2','PWMB','BIN1','BIN2','STBY')})
        pins.update({'display:SCL':'SCL','display:SDA':'SDA','range:OUT':'RANGE','range:VIN':'3V3','lift:S':'PWM_S',
         'stop:A · COM':'5V_F','stop:A · NC':'ACT','stop:B · COM':'STOP','stop:B · NC':'GND','drive:VM':'ACT','lift:V+':'ACT',
         'drive:VCC':'3V3','line:VCC':'3V3','display:VCC':'3V3','low:NO':'LOW','high:NO':'HIGH','weight:NO':'LOAD','key:一端':'KEY',
         'power:+5V':'5V','fuse:IN':'5V','fuse:OUT':'5V_F','power:星形 GND':'GND','cap:C1 +':'ACT','cap:C1 −':'GND'})
        pins.update({k:'GND' for k in ('drive:GND','lift:GND','line:GND','display:GND','range:GND',
                    'weight:COM','low:COM','high:COM','key:另一端','link:GND','uart:GND')})
        pins.update({'link:VTref 输入':'3V3','link:SWDIO':'SWDIO','link:SWCLK':'SWCLK','uart:RX':'UART'})
        for ch,side,cap in [('A','L',2),('B','R',3)]:
            for i,sign in enumerate((' +',' −'),1):
                net=ch+str(i)
                for port in ('drive:'+ch+'O'+str(i),'motor'+side+':前进'+sign,f'cap:C{cap}.{i}'):pins[port]=net
        for v,(used,p) in self.relation.items():
            for port,n in pins.items():
                if p.get(port)!=n:raise ValueError('002 引脚约束 '+port+' 应接 '+n)
            if set(used.values()).intersection(('5V','5V_F','ACT','A1','A2','B1','B2')):raise ValueError('动力支路不得经过信号板')
            if set(p)!=set(pins):raise ValueError('002 出现未声明的端点 '+str(sorted(set(p)-set(pins))))
            filters=[w for i in self.active(v) if (w:=self.lines[i]).get('via')=='filter']
            if len(filters)!=1 or {filters[0]['net'],filters[0]['other']}!={'LIFT','PWM_S'}:raise ValueError('缺少串联 R1')
            direct={frozenset((w['src'],w['dst'])) for i in self.active(v) if not (w:=self.lines[i]).get('via')}
            for a,b in [('drive:GND','power:星形 GND'),('lift:GND','power:星形 GND'),('host:GND','power:星形 GND'),
                        ('power:+5V','fuse:IN'),('fuse:OUT','stop:A · COM'),('stop:A · NC','drive:VM'),('stop:A · NC','lift:V+')]:
                if frozenset((a,b)) not in direct:raise ValueError('必须直接接线 '+a+' → '+b)
    def active(self,v):
        return [i for i,w in enumerate(self.lines) if w['scope'] in ('both',v)]
    def display(self,end,v,long=False):
        if end.startswith('@'):
            h=end[1:]
            if v=='bb':return ('孔 ' if long else '')+h
            return self.pads[h]+(' · '+h if long and self.kind=='agv' else '')
        key,pin=end.split(':',1)
        return self.modules[key]['label']+' '+pin
    def desc(self,index,v,long=False):
        w=self.lines[index]
        return '  →  '.join(self.display(w[k],v,long) for k in ('src','dst'))
    def title(self,key,v):
        return TYPES[v] if key=='panel' else self.modules[key]['label']
    def done(self,v):
        return set(self.progress.get(self.key,{}).get(v,[])).intersection(self.active(v))
    def set_done(self,v,items,value):
        done=self.done(v)
        if value:done.update(items)
        else:done.difference_update(items)
        self.progress.setdefault(self.key,{})[v]=sorted(done)
        save_json(self.path/'assembly-check.json',self.progress)
    def report(self):
        return {'modules':len(self.modules),'wire_steps':{v:len(self.active(v)) for v in TYPES},
          'pads':len(self.contacts),'net_count':len(self.nets),'traces':len(self.traces),
          'system_nets':len(self.by_net),'versions':{v:{'total':self.budget.total(v,False),'needed':self.budget.total(v)} for v in TYPES},'wiring_id':self.key}
