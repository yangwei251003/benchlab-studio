"""Record pinned distributions only. No paths, usernames, download URLs or secrets."""
import importlib.metadata as meta
from pathlib import Path
import re
import sys

BASE=Path(__file__).resolve().parents[1]
PLANS={"core":"requirements-core.txt","lab":"requirements-lab.txt","dev":"requirements.txt","mcp":"requirements-mcp.txt"}


def inventory():
    result={}
    for key,f in PLANS.items():
        for line in (BASE/f).read_text(encoding="utf8").splitlines():
            line=line.partition(";")[0].strip()
            if not line or line.startswith(("#","-r")):continue
            name,pin=line.split("==")
            assertions=meta.metadata(name)
            installed=meta.version(name)
            if installed!=pin:raise ValueError(f"{name} pinned {pin}, installed {installed}")
            labels=[s.split(" :: ")[-1] for s in assertions.get_all("Classifier",[]) if s.startswith("License ::")]
            label=assertions.get("License-Expression") or assertions.get("License") or (labels[-1] if labels else "review")
            short=" ".join(label.strip().splitlines()[0].split())[:155]
            if name not in result:result[name]=[installed,short,[]]
            result[name][2].append(key)
    lines=["package\tinstalled\tdeclared_by\tmetadata_only"]
    for name in sorted(result,key=str.lower):
        ver,lic,profiles=result[name]
        lines.append("\t".join([name,ver,",".join(profiles),lic]))
    return "\n".join(lines)+"\n"


if __name__=="__main__":
    table=inventory()
    if sys.argv[1:]==["--write"]:
        (BASE/"docs/dependencies.tsv").write_text(table,encoding="utf8",newline="\n")
    elif sys.argv[1:]==["--check"]:
        if (BASE/"docs/dependencies.tsv").read_text(encoding="utf8")!=table:raise SystemExit("Snapshot differs")
        print("PASS",len(table.splitlines())-1,"pinned Python distributions")
    else:print(table,end="")
