"""Keep ad-hoc pytest runs out of shared system temp and personal workspaces."""
from pathlib import Path
import os
import uuid


def pytest_configure(config):
    sandbox=Path(__file__).resolve().parents[1]/".check"/("pytest-"+uuid.uuid4().hex)
    sandbox.mkdir(parents=True)
    if not config.option.basetemp:
        config.option.basetemp=str(sandbox/"cases")
    config._benchlab_original_home=os.environ.get("BENCHLAB_HOME")
    os.environ["BENCHLAB_HOME"]=str(sandbox/"private")


def pytest_unconfigure(config):
    old=getattr(config,"_benchlab_original_home",None)
    if old is None:os.environ.pop("BENCHLAB_HOME",None)
    else:os.environ["BENCHLAB_HOME"]=old
