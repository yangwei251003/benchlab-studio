"""Bounded Lua protocol fixtures. The guest has no host objects, imports, I/O or devices."""
from __future__ import annotations

GUIDE = """交付一个 Lua 5.4 纯文本文件，每个场景以如下形式独立注册。只用 case/check、基础数学、string、table、utf8、pairs、ipairs、select、tonumber、type、tostring、assert、error，不提供 require/os/debug/io/print/随机/时间/Python。
case("场景名", 500, 5, function()
  local writes=0
  local function bus(op,a,b,data,n,t,path)
    -- op 是下表的字符串。t 是从场景开始算的毫秒（非绝对），data 为原始发送字节串，n 为最大接收字节数，path 为文件名或空串。
    if op=="serialRead" and a==1 and t==10 then return ("A\\n"):sub(1,n) end
    if op=="serialWrite" then writes=writes+1 end
    -- 无返回值采用默认应答。返回 -1 模拟失败。
  end
  local function finish(files)
    check(writes>0,"应该有串口输出") -- 仅说明语法，实际须检查业务数据、字节序、时序等
  end
  return bus,finish
end, 0)
参数依次为场景名、结束时刻毫秒、步长、工厂函数、可选开机绝对毫秒（0..4294967295）。appBegin 在 t=0，appTick 在 step,2*step,...<=结束时刻调用。传给应用的 now=(开机绝对毫秒+t)模2^32。步长为正整数且不小于生产 period；大于它代表轮询欠时，精确测试建议相同。每个场景有独立冷启动、虚拟存储。每组 2–28 场景，合计最多 160000 次 Tick、800000 笔端口事务。用尽量少的拍数覆盖真实边界，只有关键时序需要密集轮询，避免海量无效空转。check 的第一项必须为布尔比较的结果，第二项为非空说明字符串，建议简短。例 check(line:find('ok',1,true)~=nil,'未见 ok')。Lua 的 match/find 返回字符或数字或 nil，and/or 可返回非布尔值。不要用 check(匹配结果,...)。失败会报具体位置。每场景结尾用一个或更多 check 验证观察到的实际输出；工作台会自动让应用不运行以检验断言敏感性。要有明确可观察结果，勿用恒真检查或仅验证自己的输入。
接口回调 op / a / b，默认操作成功，出错返回整数 -1。读操作务必返回实际原始字节串（Lua string.char / string.pack），不可返回 table 或 bool。
wireBegin / Hz / 0。i2c / 7位地址 / 0，data=写入内容，n>0 时须返回 n 个字节，缺省失败，短读失败，n=0 为写默认成功。
serialBegin / 端口 / 波特率。serialRead / 端口 / 0，返回 0..n 字节，缺省空串，分包时按消费量推进不能按时间重复投递。serialWrite / 端口 / 0，data 为实际写字节，默认返回 #data。端口 0=USB，1=硬件 UART。
spiBegin。transfer / CS+256*mode / Hz，MSB first，n>0 时返回 n 字节。
mode / 引脚 / 方向(0输入 1输出 2上拉)。read / 引脚，返回 0 或 1，默认 1；adc 默认 0。write / 引脚 / 电平。pwm / 引脚 / duty。
sdMount / CS(-1为板载) / 0。sdAppend / 0 / 0。sdRead / 文件偏移 / 0。sdSize。虚拟文件系统默认成功挂载、追加、读取、长度，未挂载失败；不存在时 Read/Size 返回 -1。Append 可返回 0..#data 注入短写，仅写入该前缀。finish(files) 中 files["文件名"] 取到实际写入的全量原始字节串或 nil。没有主机文件。单场景不超过 1MiB。不得假设实现内部状态，按有据的外部协议回应并容忍合法轮询。"""

# The untrusted chunk receives only the table below, not the loader or the
# LuaRuntime object. No guest-supplied Python callbacks, binary chunks or paths.
_LOADER = rb"""
return function(source)
  local total=0
  local cases={}
  local function register(name,duration,step,make,start)
    assert(type(name)=='string' and #name>=1 and #name<=240, 'case name')
    assert(math.type(duration)=='integer' and math.type(step)=='integer' and
           duration>=step and step>=1 and duration<=4294967295,'case duration/step')
    assert(type(make)=='function' and #cases<28,'case count/factory')
    assert(start==nil or (math.type(start)=='integer' and start>=0 and start<=4294967295),'case start')
    for _,row in ipairs(cases) do assert(name~=row[1],'duplicate case name') end
    cases[#cases+1]={name,duration,step,make,start or 0}
  end
  local function verify(v,msg)
    if type(v)~='boolean' or type(msg)~='string' or #msg<1 then
      local hint=type(msg)=='string' and string.sub(msg,1,150) or '<missing message>'
      error('check expects (boolean, nonempty message), got '..type(v)..', '..type(msg)..' at '..hint,2)
    end
    if not v then
      if #msg>600 then msg=string.sub(msg,1,512)..' ... ('..tostring(#msg)..' bytes)' end
      error('CHECK: '..msg,2)
    end
    total=total+1
  end
  local m={}
  for k,v in pairs(math) do if k~='random' and k~='randomseed' then m[k]=v end end
  local env={case=register, check=verify, assert=assert, error=error, type=type,
             string=string, table=table, math=m, select=select, tostring=tostring,
             tonumber=tonumber, utf8=utf8, next=next, pairs=pairs, ipairs=ipairs}
  local f,e=load(source,'fixture','t',env)
  if not f then error(e) end
  f()
  assert(#cases>=2,'need >= 2 cases')
  env.case=nil
  if total~=0 then error('put checks inside each case') end
  return cases,function() return total end
end
"""


def program(text, period):
    from lupa.lua54 import LuaRuntime
    if not isinstance(text, str) or not 100<=len(text.encode())<=74000 or "\0" in text:
        raise ValueError("测试文件须为 100–74000 字节的纯文本。")
    lua = LuaRuntime(encoding=None,unpack_returned_tuples=True,max_memory=12<<20,
                     register_eval=False,register_builtins=False)
    # No infinite loop can outlive the independent host-side worker deadline.
    lua.execute(b"debug.sethook(function() error('fixture instruction limit') end,'',70000000)")
    raw,counter = lua.execute(_LOADER)(text.encode("utf8"))
    cases = []
    for i in range(1,len(raw)+1):
        n,d,s,make,start=[raw[i][j] for j in range(1,6)]
        if s<period:
            raise ValueError("场景的 step 不能小于应用 period "+str(period))
        name=n.decode("utf8")
        if any(ord(c)<32 for c in name):
            raise ValueError("场景名不能含换行等控制符。")
        cases.append((name,d,s,make,start))
    if sum(d//s for _,d,s,_,_ in cases)>160000:
        raise ValueError("整组 Tick 超过 160000 次。请缩短重复场景或调整欠时步长。")
    return lua, cases, counter
