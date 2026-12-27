"""Friendly field editor for the declarative circuit format."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLineEdit,QComboBox,QSpinBox,
                              QCheckBox,QGridLayout,QDoubleSpinBox,QSizePolicy,QButtonGroup)
from .spec import validate, SUPPORTED_PINS, SENSORS, COLORS, DEVICE
from .style import label, button, row, box, scroll

RULES={"after":"延时","pressed":"按下","released":"松开","above":"ADC ≥","below":"ADC ≤"}


def choice(values,current,caption):
    w=QComboBox()
    w.setAccessibleName(caption)
    for key,v in values.items():w.addItem(v,key)
    w.setCurrentIndex(max(0,w.findData(current)))
    w.setMaxVisibleItems(12)
    return w


def number(lo,hi,v,title,step=1):
    w=QSpinBox()
    w.setAccessibleName(title);w.setRange(lo,hi);w.setSingleStep(step)
    w.setValue(v);w.setMinimumHeight(31);w.setMinimumWidth(109 if hi>100 else 58)
    return w


def entry(value,caption):
    w=QLineEdit(value)
    w.setAccessibleName(caption);w.setMaxLength(18)
    return w


class Parameters(QWidget):
    def __init__(self,definition):
        super().__init__()
        self.d=validate(definition)
        l=QVBoxLayout(self)
        l.setContentsMargins(0,0,0,0)
        page,grid=box("bg",12,10)
        if self.d["type"]=="harness":
            self.carrier=CarrierEditor(self.d)
            grid.addWidget(self.carrier)
        elif self.d["type"]=="rc":self.rc(grid)
        elif self.d["type"]=="divider":self.divider(grid)
        else:self.controller(grid)
        grid.addStretch()
        l.addWidget(scroll(page))

    def rc(self,grid):
        grid.addWidget(label("一阶 RC 低通","section"))
        grid.addWidget(label("输入经 R1 接输出，C1 从输出接地。修改参数会同时改变材料和仿真结果。","muted",True))
        self.r=number(100,1000000,self.d["r"],"R1 电阻")
        self.r.setSuffix(" Ω")
        self.c=number(1,10000,self.d["nf"],"C1 电容")
        self.c.setSuffix(" nF")
        grid.addLayout(row(label("R1","h3"),self.r,20,label("C1","h3"),self.c,None))
        self.preview=label("","h2",True)
        grid.addWidget(self.preview)
        def update():
            from .lesson import rc
            answer=rc(self.r.value(),self.c.value()*1e-9)
            self.preview.setText(answer.value+"\n"+answer.derivation[2])
        self.r.valueChanged.connect(update);self.c.valueChanged.connect(update)
        update()

    def divider(self,grid):
        from .fixture import sweep
        grid.addWidget(label("电阻分压与负载","section"))
        grid.addWidget(label("R1 从输入接中点，R2 从中点接地。可加 R3 与 R2 并联。负载留空时请选「不安装」，不可短接。","muted",True))
        self.resistors={}
        def update():
            try:
                result=sweep(self.data())
                self.preview.setText(f"空载 {result['no_load']:.5g} V   /   当前输出 {result['vout']:.5g} V   /   等效源电阻 {result['source_ohms']:.5g} Ω")
            except ValueError as e:self.preview.setText(str(e))
        for key,title in (("mv","输入电压"),("top","R1 上臂"),("bottom","R2 下臂"),("load","R3 负载")):
            spin=number(100 if key=="mv" else 0 if key=="load" else 1000,5000 if key=="mv" else 1000000,self.d[key],title,100 if key=="mv" else 1000)
            spin.setSuffix(" mV" if key=="mv" else " Ω")
            if key=="load":spin.setSpecialValueText("不安装")
            spin.valueChanged.connect(update)
            self.resistors[key]=spin
            grid.addLayout(row(label(title,"h3"),spin,None))
        self.preview=label("","h2",True)
        grid.addWidget(self.preview);update()

    def controller(self,grid):
        d=self.d
        grid.addLayout(row(label("控制与输入","h2"),None,label(DEVICE+"   /   10 ms","quiet")))
        self.sensor=choice(SENSORS,d["input"]["kind"],"输入类型")
        self.pin=choice({k:k for k in SUPPORTED_PINS},d["input"]["pin"],"输入引脚")
        grid.addLayout(row(label("输入器件","h3"),self.sensor,label("引脚","h3"),self.pin,None,
                            label("引脚不可重复，ADC 选 PA0–PA7。","muted",True)))
        def pins():
            mode=self.sensor.currentData()
            self.pin.setVisible(mode!="none")
            for i in range(self.pin.count()):
                enabled=mode not in ("light","pot") or i<8
                self.pin.model().item(i).setEnabled(enabled)
            if mode in ("light","pot") and self.pin.currentIndex()>=8:self.pin.setCurrentIndex(0)
        self.sensor.currentIndexChanged.connect(pins);pins()
        def panel(title,add,remove):
            grid.addLayout(row(label(title,"h2"),None,button("移除末行",remove,"plain"),
                            button("添加一行",add,"","plus")))
        panel("输出   ·   每路单独串联 1 kΩ",lambda:self.add_output(),lambda:self.minus(True))
        self.leds=[];self.states=[]
        self.outputs=QVBoxLayout()
        self.tracks=QVBoxLayout()
        grid.addLayout(self.outputs)
        for led in d["outputs"]:self.add_output(led)
        panel("状态顺序   ·   完整走一圈回到 1",lambda:self.add_state(),lambda:self.minus(False))
        grid.addWidget(label("在亮灯栏勾选每一步要亮的灯。时间填毫秒，按 10 ms 递增。ADC 阈值填 1–4094。下一步填左侧行号。","muted",True))
        grid.addLayout(self.tracks)
        for state in d["states"]:self.add_state(state)

    def add_output(self,item=None):
        if len(self.leds)>=5:return
        i=len(self.leds)
        if not item:
            used={r["pin"].currentData() for r in self.leds}|{self.pin.currentData()}
            pin=next(k for k in reversed(SUPPORTED_PINS) if k not in used)
            item=dict(label=f"指示灯 {i+1}",color="red",pin=pin)
        w,t=box("card",5,7,True)
        title="D"+str(i+1)
        name=entry(item["label"],title+" 名称")
        pin=choice({k:k for k in SUPPORTED_PINS},item["pin"],title+" 脚号")
        tone=choice({k:v[0]+"灯" for k,v in COLORS.items()},item["color"],title+" 颜色")
        t.addLayout(row(label(title,"number"),name,pin,tone))
        self.outputs.addWidget(w)
        self.leds.append(dict(w=w,name=name,pin=pin,tone=tone))
        for s in self.states:s["bits"][i].show()

    def minus(self,led):
        items=self.leds if led else self.states
        if len(items)<=(1 if led else 2):return
        old=items.pop()["w"];old.hide();old.deleteLater()
        if led:
            for s in self.states:
                bit=s["bits"][len(items)]
                bit.setChecked(False);bit.hide()
        else:
            for s in self.states:
                if s["jump"].value()>len(items):s["jump"].setValue(1)

    def add_state(self,item=None):
        i=len(self.states)
        if i>=16:return
        if not item:
            if i>0 and self.states[-1]["jump"].value()==1:self.states[-1]["jump"].setValue(i+1)
            item=dict(label=f"阶段 {i+1}",when="after",value=500,on=[],goto=0)
        w,t=box("card",7,8,True)
        head=str(i+1)
        name=entry(item["label"],head+" 状态名")
        name.setMinimumWidth(71);name.setMaximumWidth(174)
        kind=choice(RULES,item["when"],head+" 触发条件")
        value=number(1,60000,item["value"],head+" 时间或阈值")
        jump=number(1,16,item["goto"]+1,head+" 下一步")
        bits=[]
        bpanel=QGridLayout();bpanel.setSpacing(4)
        for k in range(5):
            cb=QCheckBox("D"+str(k+1))
            cb.setChecked(k in item["on"])
            cb.setAccessibleName(head+" 亮灯 D"+str(k+1))
            cb.setVisible(k<len(self.leds))
            bpanel.addWidget(cb,k//3,k%3)
            bits.append(cb)
        t.addLayout(row(label(f"{i+1:02d}","number"),name,bpanel,None,kind,value,label("→","ok"),jump,gap=6))
        def suffix():
            adc=kind.currentData() in ("above","below")
            value.setSuffix(" 码" if adc else " ms")
            value.setSingleStep(1 if adc else 10)
        kind.currentIndexChanged.connect(suffix);suffix()
        self.tracks.addWidget(w)
        self.states.append(dict(w=w,name=name,bits=bits,kind=kind,value=value,jump=jump))

    def data(self):
        if self.d["type"]=="harness":return self.carrier.data()
        if self.d["type"]=="divider":
            return validate(dict(type="divider",version=1,**{k:v.value() for k,v in self.resistors.items()}))
        if self.d["type"]=="rc":
            return validate(dict(type="rc",version=1,r=self.r.value(),nf=self.c.value()))
        mode=self.sensor.currentData()
        return validate(dict(type="controller",version=1,device=DEVICE,
           input=dict(kind=mode,pin="" if mode=="none" else self.pin.currentData()),
           outputs=[dict(label=r["name"].text().strip(),pin=r["pin"].currentData(),color=r["tone"].currentData()) for r in self.leds],
           states=[dict(label=r["name"].text().strip(),when=r["kind"].currentData(),value=r["value"].value(),
                        on=[i for i,b in enumerate(r["bits"]) if b.isChecked()],goto=r["jump"].value()-1)
                   for r in self.states]))



class CarrierEditor(QWidget):
    """Edit arbitrary pin lists by module, retaining invalid drafts while switching."""
    def __init__(self,definition):
        super().__init__()
        from PySide6.QtWidgets import QStackedWidget
        l=QVBoxLayout(self)
        l.setContentsMargins(0,0,0,0)
        self.modules=[]
        self.select=QComboBox()
        self.select.setAccessibleName("正在编辑的模块")
        self.select.setMinimumWidth(181)
        self.stack=QStackedWidget()
        self.add=button("增加模块",self.insert,"plain","plus")
        self.remove=button("移除当前模块",self.drop,"plain")
        l.addLayout(row(label("低压转接板","h2"),self.select,None,self.add,self.remove))
        l.addWidget(label("相同网络会自动连通。先为每块模块指定 GND 和 VCC，整板只设一个供电端。仅核对无源转接，模块固件和协议另行验证。","muted",True))
        l.addWidget(self.stack)
        self.select.currentIndexChanged.connect(self.stack.setCurrentIndex)
        for item in definition["modules"]:self.insert(item)
        self.select.setCurrentIndex(0)

    def insert(self,item=None):
        if len(self.modules)>=5:return
        i=len(self.modules)
        if not item:
            n=next(k for k in range(1,7) if f"模块{k}" not in [o["name"].text() for o in self.modules])
            item=dict(name=f"模块{n}",model="待核对型号",role="待说明模块作用",
                mv=self.modules[0]["mv"].currentData(),ma=5,lo=1,hi=10,
                pins=[["GND","GND","gnd"],["VCC","VCC","load"]])
        from .harness import LEVELS
        card,body=box("card",13,10)
        data={}
        self.modules.append(data)
        for name,desc,n in (("name","模块短名",8),("model","产品及型号",48),("role","本项目中的作用",120)):
            data[name]=QLineEdit(item[name])
            data[name].setMaxLength(n);data[name].setAccessibleName(desc)
        data["name"].setMaximumWidth(135)
        body.addLayout(row(label("短名","h3"),data["name"],label("规格","h3"),data["model"]))
        body.addLayout(row(label("作用","h3"),data["role"]))
        data["mv"]=choice({x:f"{x/1000:g} V" for x in LEVELS},item["mv"],"标称接口电平")
        data["ma"]=number(1,100,item["ma"],"供电可用或负载需求");data["ma"].setSuffix(" mA")
        for k,title in (("lo","最低单价"),("hi","最高单价")):
            val=QDoubleSpinBox();val.setAccessibleName(title)
            val.setDecimals(2);val.setRange(0,9999);val.setPrefix("¥ ")
            val.setValue(item[k]);val.setMinimumWidth(109);data[k]=val
        body.addLayout(row(label("电平","muted"),data["mv"],label("电流","muted"),data["ma"],None,
                           label("估价","muted"),data["lo"],label("–","muted"),data["hi"]))
        body.addWidget(label("供电模块填能分配到本板的电流，负载模块填工作峰值预算。数值需要按实际器件复核。","tip",True))
        data.update(cols=[],layout=QGridLayout())
        for j,t in enumerate(["引脚丝印","接入网络","引脚方向",""]):
            data["layout"].addWidget(label(t,"muted"),0,j)
        body.addLayout(data["layout"])
        data["plus"]=button("增加引脚",lambda:self.pin(data),"plain","plus")
        body.addLayout(row(data["plus"],None,label("按实际端子顺序填写，未使用的脚留空不接并从表中移除。","small",True)))
        body.addStretch()
        for pin in item["pins"]:self.pin(data,pin)
        self.stack.addWidget(card)
        self.select.addItem("")
        data["name"].textChanged.connect(self.refresh)
        self.select.setCurrentIndex(i)
        self.refresh()

    def refresh(self):
        self.remove.setEnabled(len(self.modules)>2)
        self.add.setEnabled(len(self.modules)<5)
        for i,m in enumerate(self.modules):self.select.setItemText(i,f"U{i+1}   "+m["name"].text())

    def drop(self):
        i=self.select.currentIndex()
        if i<0 or len(self.modules)<=2:return
        card=self.stack.widget(i)
        self.stack.removeWidget(card)
        self.modules.pop(i)
        self.select.removeItem(i)
        self.stack.setCurrentIndex(self.select.currentIndex())
        card.deleteLater()
        self.refresh()

    def pin(self,card,values=None):
        from .harness import MODES
        if len(card["cols"])>=10:return
        pin,net,mode=values or ("","","in")
        widgets=[entry(pin,"引脚丝印"),entry(net,"网络名"),choice(MODES,mode,"端点方向")]
        widgets[0].setMaxLength(9);widgets[1].setMaxLength(8)
        widgets[0].setPlaceholderText("如 PB6")
        widgets[1].setPlaceholderText("如 SCL")
        def remove():
            if len(card["cols"])<=2:return
            card["cols"].remove(widgets)
            for w in widgets:
                card["layout"].removeWidget(w)
                w.deleteLater()
            self.arrange(card)
        widgets.append(button("移除",remove,"plain"))
        card["cols"].append(widgets)
        self.arrange(card)

    def arrange(self,card):
        for i,widgets in enumerate(card["cols"],1):
            for j,f in enumerate(widgets):
                card["layout"].removeWidget(f);card["layout"].addWidget(f,i,j)
            widgets[-1].setEnabled(len(card["cols"])>2)
        card["plus"].setEnabled(len(card["cols"])<10)

    def data(self):
        modules=[]
        for d in self.modules:
            props={k:d[k].text().strip() for k in ("name","model","role")}
            props.update({k:d[k].value() for k in ("ma","lo","hi")})
            props["mv"]=d["mv"].currentData()
            props["pins"]=[[r[0].text().strip(),r[1].text().strip().upper(),r[2].currentData()] for r in d["cols"]]
            modules.append(props)
        return validate(dict(type="harness",version=1,modules=modules))
