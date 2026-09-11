#!/usr/bin/env python3
"""
MCP Server for Local LLM Integration
Connects to local model proxy at http://127.0.0.1:8082
"""

import json
import sys
import asyncio
import aiohttp
from typing import Any, Dict, List, Optional
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

import os

# Configuration
LOCAL_LLM_BASE_URL = os.environ.get("LOCAL_LLM_BASE_URL") or os.environ.get("ANTHROPIC_BASE_URL") or "http://127.0.0.1:8082"
AUTH_TOKEN = os.environ.get("LOCAL_LLM_AUTH_TOKEN") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
if not AUTH_TOKEN:
    raise SystemExit("LOCAL_LLM_AUTH_TOKEN or ANTHROPIC_AUTH_TOKEN environment variable is required")

# Create MCP server
server = Server("local-llm")


async def call_local_model(
    model: str, 
    prompt: str, 
    system_prompt: str = "",
    max_tokens: int = 4096
) -> Dict[str, Any]:
    """Call the local LLM via the proxy API"""
    url = f"{LOCAL_LLM_BASE_URL}/v1/messages"
    headers = {
        "Authorization": f"Bearer {AUTH_TOKEN}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "model": model,
        "max_tokens": max_tokens,
        "messages": []
    }
    
    if system_prompt:
        payload["system"] = system_prompt
    
    payload["messages"].append({
        "role": "user",
        "content": prompt
    })
    
    timeout = aiohttp.ClientTimeout(total=120)  # 2 minute timeout for inference
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(url, headers=headers, json=payload) as response:
            if response.status != 200:
                error_text = await response.text()
                raise Exception(f"API error {response.status}: {error_text}")
            return await response.json()


async def list_local_models() -> List[str]:
    """List available models from the local proxy"""
    url = f"{LOCAL_LLM_BASE_URL}/v1/models"
    headers = {
        "Authorization": f"Bearer {AUTH_TOKEN}"
    }
    
    timeout = aiohttp.ClientTimeout(total=30)  # 30 second timeout for model list
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(url, headers=headers) as response:
            if response.status != 200:
                error_text = await response.text()
                raise Exception(f"API error {response.status}: {error_text}")
            data = await response.json()
            return [model["id"] for model in data.get("data", [])]


@server.list_tools()
async def list_tools() -> List[Tool]:
    """List available MCP tools"""
    return [
        Tool(
            name="call_local_model",
            description="Call a local LLM model via the proxy. Available models include claude-fable-5-1, claude-sonnet-4-6, anthropic/cerebras/qwen-3.8-27b, anthropic/cerebras/gpt-oss-120b, and many more. Use list_local_models to see all available models.",
            inputSchema={
                "type": "object",
                "properties": {
                    "model": {
                        "type": "string",
                        "description": "Model identifier (e.g., claude-fable-5-1, anthropic/cerebras/qwen-3.8-27b)"
                    },
                    "prompt": {
                        "type": "string",
                        "description": "The user prompt to send to the model"
                    },
                    "system_prompt": {
                        "type": "string",
                        "description": "Optional system prompt for context",
                        "default": ""
                    },
                    "max_tokens": {
                        "type": "integer",
                        "description": "Maximum tokens to generate",
                        "default": 4096
                    }
                },
                "required": ["model", "prompt"]
            }
        ),
        Tool(
            name="list_local_models",
            description="List all available models from the local proxy",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": []
            }
        )
    ]


@server.call_tool()
async def call_tool(name: str, arguments: Dict[str, Any]) -> List[TextContent]:
    """Handle tool calls"""
    try:
        if name == "call_local_model":
            result = await call_local_model(
                model=arguments["model"],
                prompt=arguments["prompt"],
                system_prompt=arguments.get("system_prompt", ""),
                max_tokens=arguments.get("max_tokens", 4096)
            )
            
            # Extract the response text
            content = ""
            if "content" in result and len(result["content"]) > 0:
                content = result["content"][0].get("text", "")
            
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": True,
                    "model": arguments["model"],
                    "response": content,
                    "usage": result.get("usage", {})
                }, indent=2)
            )]
        
        elif name == "list_local_models":
            models = await list_local_models()
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": True,
                    "models": models,
                    "count": len(models)
                }, indent=2)
            )]
        
        else:
            return [TextContent(
                type="text",
                text=json.dumps({"error": f"Unknown tool: {name}"}, indent=2)
            )]
    
    except Exception as e:
        return [TextContent(
            type="text",
            text=json.dumps({
                "success": False,
                "error": str(e)
            }, indent=2)
        )]


async def main():
    """Main entry point"""
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options()
        )


if __name__ == "__main__":
    asyncio.run(main())