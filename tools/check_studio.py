"""Run a synthetic offline studio replay in a clean headless desktop browser."""
from __future__ import annotations

import argparse
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

HARNESS="""<!doctype html><meta charset="utf-8"><script>
function loaded(frame) {
 const d=frame.contentDocument,win=frame.contentWindow;
 const $=s=>d.querySelector(s),all=s=>Array.from(d.querySelectorAll(s)),click=s=>$(s).click();
 const report={width:win.innerWidth,steps:0,error:""};
 function check(v,message) {
   report.steps++;
   if(!v)throw new Error(message);
   if(d.documentElement.scrollWidth>win.innerWidth+1)throw new Error("overflow at step "+report.steps)
 }
 function scope(mode){
   $('#scope').value=mode;
   $('#scope').dispatchEvent(new win.Event("change"));
   return all('#events button:not([hidden])');
 }
 try{
   const data=JSON.parse($('#record').textContent);
   const canvas=$('#room');
   check(canvas.dataset.ready==="true","room not loaded");
   const rgb=canvas.getContext("2d").getImageData(0,0,canvas.width,canvas.height).data;
   const colors=new Set();
   for(let i=0;i<rgb.length;i+=1248)if(rgb[i+3])colors.add(rgb[i]*65536+rgb[i+1]*256+rgb[i+2]);
   check(colors.size>150,"blank canvas");
   check(!d.body.innerText.includes("undefined"),"missing title");
   check(all("#names button").length===6,"roster");
   for(const b of all('#names button')){
      b.click();check(b.classList.contains('on') && $('#title').textContent.includes(b.querySelector("strong").textContent),"focus")
   }
   const events=scope("all");
   check(events.length===data.events.length&&events.every(b=>!b.textContent.includes("undefined")),"missing event");
   const keys=scope("key");
   check(keys.length && keys.length<=events.length,"milestone filter");
   const repairs=scope("fix");
   check(repairs.length>0 && repairs.length<events.length,"repair filter");
   repairs[0].click();
   check($('#follow').getAttribute('aria-pressed')==="false" && $('#summary').textContent,"repair jump");
   check(scope("review").length>=7,"review");
   const steps=all("#lineup button");
   for(const b of steps){check(!b.disabled,"button disabled");b.click();check(b.classList.contains("done"),"approval jump")}
   $('#scrub').value=$('#scrub').max;
   $('#scrub').dispatchEvent(new win.Event('input'));
   check($('#stat').textContent.startsWith("7 / 7")&&$('#play').textContent==="重播","end");
   click("#play");check($('#play').textContent==="暂停","replay");
   click("#play");check($('#play').textContent==="播放","pause");
   click("#rain");click("#light");click("#zoom");
   check($('#rain').getAttribute("aria-pressed")==="true" && $('#light').textContent==="夜景" && $('#zoom').textContent==="全景","scene");
   click("#motion");
   check(['动起来','静帧'].includes($('#motion').textContent),'motion');
 }catch(e){report.error=e.message}
 let out=document.createElement("output");out.textContent=JSON.stringify(report);document.body.append(out);frame.remove();
}
</script>"""


def inspect(browser, page, widths=(390,1300)):
    payload=page.read_text(encoding="utf8")
    with tempfile.TemporaryDirectory(prefix="bl-studio-",ignore_cleanup_errors=True) as tmp:
        root=Path(tmp)
        host=root/"check.html"
        host.write_text(HARNESS+"".join(
            f'<iframe onload="loaded(this)" width="{w}" height="980" srcdoc="{html.escape(payload)}"></iframe>'
            for w in widths),encoding="utf8")
        result=subprocess.run([str(browser),"--headless=new","--no-default-browser-check",
            "--user-data-dir="+str(root/"profile"),"--no-first-run","--disable-background-networking",
            "--disable-extensions","--disable-sync","--window-size=1720,1030","--virtual-time-budget=2200",
            "--force-device-scale-factor=1","--dump-dom",host.as_uri()],capture_output=True,
            timeout=160,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        result.check_returncode()
        outputs=re.findall(r"<output>(.*?)</output>",result.stdout.decode("utf8","replace"))
    reports=[json.loads(html.unescape(m)) for m in outputs]
    if sorted(c["width"] for c in reports)!=list(widths) or any(c["error"] for c in reports):
        raise ValueError((page.name,reports))
    print(page.name,"PASS",len(reports),"widths",sum(c["steps"] for c in reports),"checks",flush=True)


def main():
    from PySide6.QtWidgets import QApplication
    from lab.team_replay import EVENT_TITLES,export_replay
    from lab.team_store import SECTIONS
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser",type=Path,help="Absolute path to a local Chrome or Edge executable")
    args=parser.parse_args()
    choices=[args.browser] if args.browser else [
        Path(os.environ[env])/sub for env in ("ProgramFiles","ProgramFiles(x86)") if env in os.environ
        for sub in ("Google/Chrome/Application/chrome.exe","Microsoft/Edge/Application/msedge.exe")]
    browser=next((b for b in choices if b.is_absolute() and b.is_file()),None)
    if browser is None:parser.error("Supply --browser with the absolute path of Chrome or Edge")
    app=QApplication.instance() or QApplication([])
    events=[]
    for k in EVENT_TITLES:
        if k not in ("finish","approve","catalogued"):
            events.append(dict(ms=len(events)*1081,role="lead",kind=k,phase="checking",note="PRIVATE_TEST_NOTE"))
    for section in SECTIONS:
        events.append(dict(ms=len(events)*1081,role="lead",kind="approve",phase="approved",section=section))
    for kind in ("finish","catalogued"):
        events.append(dict(ms=len(events)*1081,role="lead",kind=kind,phase="completed"))
    with tempfile.TemporaryDirectory() as tmp:
        page=Path(tmp)/"studio.html"
        export_replay(dict(events=events),page)
        if "PRIVATE_TEST_NOTE" in page.read_text("utf8"):raise ValueError("Replay contains event notes")
        inspect(browser,page,(320,390,740,1300))


if __name__=="__main__":
    main()
