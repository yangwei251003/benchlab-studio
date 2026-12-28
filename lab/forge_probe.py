"""A non-publishing smoke test for the exact toolchain a user wants to evaluate."""
from __future__ import annotations

from pathlib import Path
import tempfile

from . import forge_sdk as sdk, forge_firmware as fw, forge_trial as trial


# A host-defined byte loopback, deliberately independent of all product drivers.
_SOURCE = """void appBegin(uint32_t now){
  B::wireBegin(100000);
  B::serialBegin(0,115200);
}
void appTick(uint32_t now){
  uint8_t data[5]={uint8_t(now),uint8_t(now>>8),uint8_t(now>>16),uint8_t(now>>24),0};
  uint8_t index=0x11;
  if(!B::i2c(0x49,&index,1,&data[4],1)) data[4]=0xff;
  B::serialWrite(0,data,5);
}
"""
_FIXTURE = r"""
for idx=1,4 do
  local origin=idx==4 and 4294967256 or 0
  case("transport "..idx,120,10,function()
    local opens,frames=0,0
    return function(op,a,b,d,n,t,path)
      if op=="wireBegin" then check(a==100000,"Wire speed"); opens=opens+1 end
      if op=="serialBegin" then check(a==0 and b==115200,"serial"); opens=opens+1 end
      if op=="i2c" then
        check(opens==2 and a==73 and d=="\x11" and n==1,"combined read")
        if idx==3 and t==60 then return -1 end
        return string.char((idx*t)%251)
      end
      if op=="serialWrite" then
        local v=idx==3 and t==60 and 255 or (idx*t)%251
        check(a==0 and d==string.pack("<I4B",(origin+t)&0xffffffff,v),"timestamp and data")
        frames=frames+1
      end
    end,function() check(frames==12,"all frames") end
  end,origin)
end
"""


def exercise(fqbn, version="", *, online=False, notify=lambda s:None, cancel=None):
    """Never opens a device, project, Codex session or library write handle."""
    tools=sdk.ensure(fqbn,version,online=online,notify=notify,cancel=cancel)
    if fqbn.startswith("arduino:avr:"):
        from . import forge_avr
        if online:
            forge_avr.ensure(notify)
        else:
            forge_avr.runtime()
    spec=dict(fqbn=fqbn,version=tools["version"],features=["i2c","usb"],period=10)
    with tempfile.TemporaryDirectory(prefix="benchlab-probe-") as root:
        target=Path(root)
        meta,_=fw.compile_target(spec,[],_SOURCE,target,notify=notify,cancel=cancel)
        notify("回放 4 组虚拟收发，检查时间回绕及通信恢复…")
        result=trial.trial(target,meta,spec,_FIXTURE,cancel=cancel)
        if not result["passed"] or result["sensitive"]!=4:
            raise ValueError("工具链自检失败 · "+" / ".join(result["failed"])[:600])
        return dict(fqbn=fqbn,version=meta["version"],name=meta["name"],mcu=meta["mcu"],
                    flash=meta["flash"],ram=meta["ram"],image_bytes=meta["flash_used"],
                    sha256=meta["image_sha256"],physical=False,published=False,
                    scenarios=result["scenarios"],checks=result["checks"],
                    transactions=result["transactions"],ticks=result["ticks"],passed=True)
