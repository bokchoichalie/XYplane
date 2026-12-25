"""Talk to a built xyplane-cli over stdio: python packaging/smoke_mcp.py <path to xyplane-cli>"""

import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main(command):
    server = StdioServerParameters(command=command, args=["--mcp"])
    async with stdio_client(server) as (read, write), ClientSession(read, write) as session:
        await session.initialize()

        async def call(tool, **arguments):
            result = await session.call_tool(tool, arguments)
            if result.isError:
                raise SystemExit(f"{tool} failed: {result.content}")
            return result

        await call("add_data", name="Data", columns={"x": [1, 2, 3], "y": [2, 4, 5]})
        graph = await call("make_graph", book="Data", x="x", y="y")
        picture = await call("show_graph", graph=graph.structuredContent["graph"])
        if not any(part.type == "image" for part in picture.content):
            raise SystemExit("show_graph returned no picture")
    print("The MCP server works")


asyncio.run(main(sys.argv[1]))
