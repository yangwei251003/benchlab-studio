"""Small bounded Boolean expression grammar, intentionally independent of Python eval."""
from __future__ import annotations
from dataclasses import dataclass
from itertools import product
import re


@dataclass
class Truth:
    header:list[str]
    rows:list[list[int]]
    on:list[int]
    expression:str


def solve_logic(question):
    if not re.search(r"真值表|布尔表达式|逻辑表达式",question):
        if not re.fullmatch(r"\s*[YyFf]\s*[=＝][a-zA-Z01!~¬∧∨⊕&|^()（）\s]+[？?。]?",question):
            return None
    text=re.sub(r"^[^=]*?(?:真值表|逻辑表达式|布尔表达式)[为：: ]*","",question)
    text=re.sub(r"的?(?:真值表|布尔表达式|逻辑表达式)[？?。]*$","",text.strip())
    text=re.sub(r"^(?:求|列出|请列出|画出|请计算|计算)\s*","",text).rstrip("。，？?")
    text=re.sub(r"\s+","",text.upper()).translate(str.maketrans("！~¬∧∨⊕（）＝","!!!&|^()="))
    if not text:return None
    output="Y"
    if re.match("[A-Z]=",text):output,text=text[0],text[2:]
    if not text or len(text)>120 or not re.fullmatch(r"[A-Z01|^&!()]+",text):
        raise ValueError("使用单个英文字母、0/1、!、&、^、| 和括号。例  Y = (A & !B) | C")
    inputs=sorted(set(re.findall("[A-Z]",text)))
    if not 1<=len(inputs)<=6 or output in inputs:raise ValueError("支持 1–6 个输入，输出名不可作为输入。")
    pos=0
    def parse(level=0):
        nonlocal pos
        if pos>=len(text):raise ValueError("表达式缺少输入变量。")
        token=text[pos];pos+=1
        if token=="(":
            node=parse()
            if pos>=len(text) or text[pos]!=")":raise ValueError("括号不匹配。")
            pos+=1
        elif token=="!":node=("!",parse(4))
        elif token in inputs or token in "01":node=token
        else:raise ValueError("运算符位置不正确。")
        while pos<len(text):
            key=text[pos]
            order={"|":1,"^":2,"&":3}.get(key,0)
            if not order or order<=level:break
            pos+=1
            node=(key,node,parse(order))
        return node
    root=parse()
    if pos!=len(text):raise ValueError("检查括号或相邻字母。逻辑与写作 A & B。")
    def calc(node,values):
        if isinstance(node,str):return values[node]
        v=calc(node[1],values)
        if node[0]=="!":return 1-v
        w=calc(node[2],values)
        return {"&":v&w,"^":v^w,"|":v|w}[node[0]]
    rows=[];on=[]
    for i,bits in enumerate(product((0,1),repeat=len(inputs))):
        values={"0":0,"1":1,**dict(zip(inputs,bits))}
        out=calc(root,values)
        rows.append([*bits,out])
        if out:on.append(i)
    return Truth(inputs+[output],rows,on,text)
