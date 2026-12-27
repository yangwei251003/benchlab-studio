import random
import numpy as np
import pytest
from lab.lesson import solve
from lab.intake import Conversation
from lab.resistive import BRIDGE,question


def test_wheatstone_and_recalculation(tmp_path):
    s=Conversation(tmp_path)
    s.receive(BRIDGE)
    note=s.local()
    assert "1400" in note and "0.714" in note and "R5 | A | B" in note
    network=Conversation(tmp_path,s.key).data["answer"]["network"]
    assert network["volts"]["A"]==pytest.approx(20/7)
    assert network["volts"]["B"]==pytest.approx(15/7)
    assert network["mw"]==pytest.approx(125/7)
    answer=solve(question(network,5,"R3",500))
    assert answer.network["ohm"]==1000 and answer.network["branches"][-1][5:]==[0,0]
    reversed_=solve(BRIDGE.replace("R5 A B","R5 B A"))
    assert reversed_.network["branches"][-1][5]==pytest.approx(-5/7)
    s.tool({"action":"calculate","content":BRIDGE})
    assert not list((tmp_path/"projects").iterdir())


@pytest.mark.parametrize("question_,target",[
    ("5 V，1 kΩ 和 2 kΩ 并联",2000/3),
    ("两个10kΩ并联电阻是多少",5000),
    ("三个2k串联",6000),
    ("12 个 2 kΩ 电阻串联，等效值",24000),
    ("1.2 kΩ 与 470 Ω 串联",1670),
    ("两个 2 kΩ，并联后接 3.3 V 直流",1000),
    ("电阻网络 1 V；R1 A GND 10k；R2 VCC A 90 kΩ",100000),
])
def test_resistor_language(question_,target):
    answer=solve(question_)
    assert answer.network["ohm"]==pytest.approx(target)
    assert ("1 V 测试源" in answer.markdown())==answer.network["reference"]


@pytest.mark.parametrize("issue",[
    "电阻网络 5V\nR1 A B 1k\nR2 VCC GND 1k",
    "电阻网络 3V\nR1 VCC A 1Ω\nR2 A B 1k",
    "电阻网络 2V\nR1 VCC GND 1Ω\nR1 VCC GND 8k",
    "电阻网络 5V\nR1 VCC GND 0Ω\nR2 VCC GND 1k",
    "电阻网络 5V\nR1 VCC VCC 1Ω\nR2 VCC GND 1k",
    "电阻网络 5V\nR1 VCC A 1mΩ\nR2 A GND 1k",
    "电阻网络 5V\nR1 VCC A 10\nR2 A GND 1k",
    "电阻网络 5V\nR1 VCC GND 1 kΩ",
    "电阻网络 5V\nR1 VCC GND 1 kΩ\nR2 VCC GND 1 kΩ\n.import extra",
    "13个 2kΩ 并联","三个电阻 5kΩ 与 10kΩ 串联","5V 0Ω 10Ω 并联",
])
def test_invalid_network(issue):
    with pytest.raises(ValueError):solve(issue)


@pytest.mark.parametrize("text",[
    "两个LED并联，电源5V，正向2V，哪种限流方式好",
    "1 kΩ、2 kΩ、3 kΩ 串并联",
    "1 kΩ、2 kΩ 串联再与 3 kΩ 并联",
    "5 V 交流，1 kΩ 及 2 kΩ 并联",
])
def test_ambiguous_not_simplified(text):
    assert solve(text) is None


def test_compare_with_branch_current_equations():
    """Independently solve all branch currents and internal potentials together."""
    rng=random.Random(4013)
    for case in range(120):
        nodes=["VCC",*[f"N{i}" for i in range(rng.randrange(0,7))],"GND"]
        links=list(zip(nodes,nodes[1:]))
        links.extend(rng.sample(nodes,2) for _ in range(rng.randint(1,12-len(links))))
        N=len(nodes)-2
        B=len(links)
        voltage=rng.randint(1,12)
        rows=[f"电阻网络 {voltage} V"]
        matrix=np.zeros((N+B,N+B))
        rhs=np.zeros(N+B)
        fixed={"VCC":voltage,"GND":0.}
        for i,(a,b) in enumerate(links):
            r=rng.choice([100,270,680,1500,3300,5600,8200,10000,33000])
            matrix[i,i]=r
            rows.append(f"R{i+1} {a} {b} {r} Ω")
            for node,sign in ((a,1),(b,-1)):
                if node in fixed:rhs[i]+=sign*fixed[node]
                else:
                    j=B+nodes.index(node)-1
                    matrix[i,j]=-sign
                    matrix[j,i]=sign
        result=np.linalg.solve(matrix,rhs)
        model=solve("\n".join(rows)).network
        np.testing.assert_allclose([x[5] for x in model["branches"]],result[:B]*1000,rtol=1e-8,atol=1e-9)
        assert model["mw"]==pytest.approx(sum(row[6] for row in model["branches"]))
        for node,expect in zip(nodes[1:-1],result[B:]):assert model["volts"][node]==pytest.approx(expect,abs=1e-9)


def test_requested_ohm_value_prominent():
    assert "500 Ω" in solve("5 V 10 mA 求电阻").value
    assert "3.3 V" in solve("330 Ω 10 mA 求电压").value


@pytest.mark.parametrize("text,load",[
    ("5 V，10 kΩ 和 15 kΩ 串联",0),
    ("电阻网络 5V；R1 A VCC 10k；R2 A GND 15k；R3 GND A 10k",10000)
])
def test_known_divider_transfer(text,load,tmp_path,monkeypatch):
    from lab.intake import local_options
    from lab.pipeline import materialise,run_pipeline
    from lab.workspace import read_json
    monkeypatch.setenv("BENCHLAB_EDA","off")
    brief=dict(title="带原值",goal=text,level="入门",equipment="万用表",budget="70")
    choice,control=local_options(brief)
    assert choice["spec"]==dict(version=1,type="divider",mv=5000,top=10000,bottom=15000,load=load)
    assert control["spec"]["load"]!=load
    project=materialise(brief,choice,tmp_path)
    assert run_pipeline(project)["status"]=="verified"
    assert read_json(project/"build/simulation.json")["vout"]==pytest.approx(1.875 if load else 3.)


def test_explicit_study_only_no_invented_supply():
    from lab.intake import local_options
    for text in ("两个 10 kΩ 串联",BRIDGE,"5 V，100 Ω 和 200 Ω 串联"):
        choices=local_options(dict(goal=text,level="进阶",equipment="万用表",budget="50"))
        assert len(choices)==2 and all(o["target"]=="study" for o in choices)
        assert "改值对照" in choices[1]["calculation"]
        if "两个" in text:assert "归一化" in choices[0]["risk"]
