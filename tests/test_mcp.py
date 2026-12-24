import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def test_stdio(tmp_path):
    root = tmp_path / "allowed"
    root.mkdir()
    (root / "test.txt").write_text("hello world")
    outside = tmp_path / "secret.txt"
    outside.write_text("private")
    (root / "link.txt").symlink_to(outside)

    async def check():
        launch = StdioServerParameters(
            command=sys.executable,
            args=["-m", "docparse", "--mcp", "--root", str(root)],
            env={"XDG_CACHE_HOME": str(tmp_path / "cache")},
        )
        async with (
            stdio_client(launch) as (reader, writer),
            ClientSession(reader, writer) as s,
        ):
            await s.initialize()
            assert len((await s.list_tools()).tools) == 6
            r = await s.call_tool("read_document", {"path": "test.txt"})
            assert "hello world" in r.content[0].text
            for path in ["link.txt", "../secret.txt", str(outside)]:
                assert (await s.call_tool("read_document", {"path": path})).isError

    asyncio.run(check())
