"""Compile the public fixture, check its local pages at eight widths in headless Chromium."""
from __future__ import annotations

import argparse
import html
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from forge_showcase import produce

WIDTHS = (320, 360, 390, 500, 740, 940, 1250, 1600)
ROOT = Path(__file__).resolve().parents[1]
# Keep the original page scripts and CSP intact. The local harness acts on the rendered UI.
HARNESS = """<!doctype html><meta charset="utf-8">
<style>*{margin:0;border:0}iframe{display:block}</style>
<body><div id="result"></div>
<script>
function loaded(frame){
  const d=frame.contentDocument, w=frame.contentWindow.innerWidth;
  const $=s=>d.querySelector(s), many=s=>Array.from(d.querySelectorAll(s)), click=s=>$(s).click();
  const result={w,steps:0,errors:[]};
  function check(condition,message){
    result.steps++;
    if(!condition) throw Error(message);
    if(d.documentElement.scrollWidth>w+1) throw Error('Page overflow at step '+result.steps);
  }
  try {
    if($('#switch')){
      const total=many('#list button').length;
      click('#switch button:last-child');
      const n=many('#list button').length;
      check(n>0 && total>n,'Stress filter');
      let faults=0;
      for(let j=0;j<n;j++){
        click('#list button:nth-child('+(j+1)+')');
        check($('#case').textContent.trim(),'Select case');
        if($('#abnormal').getAttribute('aria-pressed')!=='true')click('#abnormal');
        const bad=many('#rows tr.fault');
        if(bad.length){
          faults+=bad.length;bad[0].click();
          check($('#rows tr.active.fault'),'Select failed transfer');
        }
      }
      click('#switch button:first-child');
      check(faults && many('#list button').length===total,'Restore all');
    } else if($('#tabs')){
      for(const id of ['bb','pcb','sys','cost','bb']){
        click('[data-view='+id+']');
        if(id==='cost') check(many('#bill tr').length>=3,'Missing bill');
        else{
          check($('#stage').innerText.length>10,'Missing wire endpoints');
          const p=$('#pair').textContent;
          click('#next');check($('#pair').textContent!==p,'Next');
          click('#prev');check($('#pair').textContent===p,'Back');
          click('#checked');click('#layout');check($('#stage').innerText,'Change layout');
        }
      }
      for(const s of ['#panorama','#spcb','#zoom','#allwire','#sbb','#zoom']){
        click(s);check($('#sceneView').textContent.trim(),'Assembly');
      }
    } else {
      check($('.brand') && $('a[href="hardware.html"]') && $('a[href="wiring.html"]'),'Gallery links');
    }
  } catch(e){result.errors.push(String(e))}
  const out=document.createElement('output');
  out.textContent=JSON.stringify(result);document.getElementById('result').append(out);
}
</script>"""


def render(browser, folder, name):
    page = (folder / name).read_text(encoding="utf8")
    host = folder / "check.html"
    host.write_text(HARNESS + "".join(
        f'<iframe onload="loaded(this)" width="{w}" height="930" srcdoc="{html.escape(page)}"></iframe>'
        for w in WIDTHS), encoding="utf8")
    with tempfile.TemporaryDirectory(dir=folder, ignore_cleanup_errors=True) as profile:
        result = subprocess.run([
            str(browser), "--headless=new", "--no-default-browser-check", "--user-data-dir=" + profile,
            "--no-first-run", "--disable-background-networking", "--disable-extensions", "--disable-sync",
            "--window-size=1720,1030", "--virtual-time-budget=2200", "--force-device-scale-factor=1",
            "--dump-dom", host.as_uri()],
            capture_output=True, timeout=90, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        result.check_returncode()
    checks = [json.loads(html.unescape(m)) for m in re.findall(
        r"<output>(.*?)</output>", result.stdout.decode("utf8", "replace"))]
    if sorted(c["w"] for c in checks) != list(WIDTHS) or any(c["errors"] for c in checks):
        raise ValueError((name, checks))
    print(name, "PASS", len(checks), "widths", sum(c["steps"] for c in checks), "checks")


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--browser", type=Path, help="Path to Chrome or Edge")
    cli = args.parse_args()
    candidates = [cli.browser] if cli.browser else [
        Path(os.environ[root]) / sub for root in ("ProgramFiles", "ProgramFiles(x86)") if root in os.environ
        for sub in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")]
    browser = next((p for p in candidates if p.is_absolute() and p.is_file()), None)
    if browser is None:
        args.error("Supply --browser with the absolute path of Chrome or Edge")
    with tempfile.TemporaryDirectory(prefix="bl-ui-", ignore_cleanup_errors=True) as temp:
        root = Path(temp)
        os.environ["BENCHLAB_HOME"] = str(root / "work")
        produce(root)
        (root / "index.html").write_bytes((ROOT / "assets/gallery.html").read_bytes())
        for name in ("index.html", "wiring.html", "hardware.html"):
            render(browser, root, name)


if __name__ == "__main__":
    main()
