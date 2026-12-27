"""Exercise the optional stdio server through the official Python MCP client."""
import asyncio
from pathlib import Path
import sys
import tempfile
import json

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

BASE=Path(__file__).resolve().parents[1]


async def smoke():
    with tempfile.TemporaryDirectory() as tmp:
        spec=StdioServerParameters(command=sys.executable,
            args=["-I","-B","-X","utf8",str(BASE/"integrations/bench_mcp.py")],
            cwd=tmp,env={"BENCHLAB_HOME":tmp})
        async with stdio_client(spec) as streams, ClientSession(*streams) as c:
            info=await c.initialize()
            print("MCP",info.protocolVersion,info.serverInfo.name)
            tools=(await c.list_tools()).tools
            assert {t.name for t in tools}=={"calculate","catalog","compare","inspect_circuit","boards","inspect_io"}
            assert all(t.annotations.readOnlyHint and not t.annotations.destructiveHint for t in tools)
            async def check(key,data,expected):
                response=await c.call_tool(key,data)
                assert not response.isError,response
                text="\n".join(part.text for part in response.content)
                assert expected in text,(key,expected)
                print("PASS",key)
            await check("calculate",{"question":"RC 低通，10kΩ 100nF"},"159.15")
            await check("calculate",{"question":"5 V，1 kΩ 和 2 kΩ 并联"},"666.667")
            await check("catalog",{},"crossing")
            await check("compare",dict(goal="交通灯",equipment="暂无",budget="80",level="进阶"),"timed")
            raw=(BASE/"examples/four-stage.json").read_text(encoding="utf8")
            await check("inspect_circuit",{"definition":raw},"PB8")
            result=await c.call_tool("inspect_circuit",dict(definition=raw.replace("PB8","PA3")))
            assert result.isError
            print("PASS rejects pin conflicts")
            await check("boards",dict(needs=dict(inputs=13,voltage="5V")),"mega")
            io=dict(target="pico",inputs=[dict(id="INP",label="触点",kind="contact")],oled=True)
            await check("inspect_io",dict(definition=json.dumps(io)),"GP12")
            io["inputs"][0]["pin"]="GP12"
            assert (await c.call_tool("inspect_io",dict(definition=json.dumps(io)))).isError
        assert not list(Path(tmp).glob("projects/*"))
        print("PASS no project creation")


if __name__=="__main__":
    asyncio.run(asyncio.wait_for(smoke(),45))
