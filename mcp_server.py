"""MCP server ให้ AI ภายนอกเรียกเจนรูป GenJab ได้ — stdio (Claude Desktop / Muse ฯลฯ)."""
import os
import time

from mcp.server.mcpserver import MCPServer

import generate

mcp = MCPServer("genjab")


@mcp.tool()
def generate_image(
    prompt: str,
    negative: str = "",
    model: str = "sd-turbo",
    steps: int = 4,
    cfg: float = 1.0,
    seed: int | None = None,
    size: str | int = 512,
    ratio: str = "1:1",
    output: str = "",
) -> dict:
    """เจนรูปจากข้อความ คืน path + seed ที่ใช้จริง"""
    os.makedirs("out", exist_ok=True)
    if not output:
        output = f"out/mcp_{int(time.time())}.png"
    img, used_seed = generate.txt2img(
        prompt,
        steps=steps,
        guidance=cfg,
        size=size,
        seed=seed,
        negative=negative,
        model=model,
        ratio=ratio,
    )
    img.save(output)
    return {"path": os.path.abspath(output), "seed": used_seed}


@mcp.tool()
def list_models() -> list:
    """รายชื่อโมเดลรูปที่ generate.py รองรับ"""
    return [
        "sd-turbo", "sdxl-turbo", "sdxl-base", "anima-turbo", "anima-base",
        "anima-aesthetic", "qwen21-turbo", "iris-turbo", "flux2-dev",
    ]


if __name__ == "__main__":
    mcp.run()
