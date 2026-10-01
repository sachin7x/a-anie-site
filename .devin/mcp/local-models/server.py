#!/usr/bin/env python3
"""
MCP Server for Local LLM Integration (Enhanced)
Connects to local model proxy at http://127.0.0.1:8082

Features:
- Streaming support for real-time generation
- Tool calling capabilities
- Conversation history management
- Model metadata caching
- Batch processing
- Specialized system prompts
"""

import json
import sys
import asyncio
import aiohttp
from typing import Any, Dict, List, Optional, AsyncIterator
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent
from datetime import datetime
import hashlib

import os

# Configuration
LOCAL_LLM_BASE_URL = os.environ.get("LOCAL_LLM_BASE_URL") or os.environ.get("ANTHROPIC_BASE_URL") or "http://127.0.0.1:8082"
AUTH_TOKEN = os.environ.get("LOCAL_LLM_AUTH_TOKEN") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
if not AUTH_TOKEN:
    raise SystemExit("LOCAL_LLM_AUTH_TOKEN or ANTHROPIC_AUTH_TOKEN environment variable is required")

# Create MCP server
server = Server("local-llm")

# Conversation history storage (in-memory for this session)
conversation_history: Dict[str, List[Dict[str, Any]]] = {}

# Model metadata cache
model_metadata_cache: Dict[str, Dict[str, Any]] = {}
cache_timestamp: Optional[float] = None
CACHE_TTL = 3600  # 1 hour

# Popular local model shortcuts
POPULAR_MODELS = {
    "qwen_max": "anthropic/qwencloud_coding/qwen3.8-max-0902",
    "qwen_coder": "anthropic/cerebras/qwen-3.8-27b",
    "glm_flash": "anthropic/huggingface/zai-org/GLM-5.3-Flash-BF16",
    "deepseek_flash": "anthropic/qwencloud_coding/deepseek-v4.1-flash",
    "gpt_oss_120b": "anthropic/cerebras/gpt-oss-120b",
    "openrouter_free": "anthropic/open_router/openrouter/free",
    "openrouter_auto": "anthropic/open_router/openrouter/auto-beta",
    "nemotron_120b": "anthropic/open_router/nvidia/nemotron-3-super-120b-a12b:free",
    "kimi_k2": "anthropic/huggingface/moonshotai/Kimi-K2-Instruct",
    "yi_large": "anthropic/nvidia_nim/01-ai/yi-large"
}

# Specialized system prompts
SPECIALIZED_PROMPTS = {
    "code_review": """You are an expert code reviewer. Analyze the provided code for:
1. Bugs and potential errors
2. Security vulnerabilities
3. Performance issues
4. Code style and readability
5. Best practices violations

Provide specific, actionable feedback with code examples where appropriate.""",
    
    "documentation": """You are a technical documentation expert. Generate clear, concise documentation that:
1. Explains the purpose and functionality
2. Documents parameters and return values
3. Provides usage examples
4. Includes edge cases and error handling
5. Follows standard documentation conventions""",
    
    "refactoring": """You are a software architecture expert specializing in code refactoring. Analyze the code and suggest:
1. Opportunities for simplification
2. Design pattern applications
3. Dead code elimination
4. Performance optimizations
5. Better abstractions and modularity

Provide before/after code comparisons.""",
    
    "debugging": """You are a debugging expert. Help diagnose issues by:
1. Analyzing error messages and stack traces
2. Identifying root causes
3. Suggesting fixes with explanations
4. Providing test cases to verify the fix
5. Recommending preventive measures""",
    
    "architecture": """You are a software architect. Provide architectural guidance on:
1. System design patterns
2. Component organization
3. Data flow and dependencies
4. Scalability considerations
5. Technology stack recommendations"""
}


async def call_local_model(
    model: str, 
    prompt: str, 
    system_prompt: str = "",
    max_tokens: int = 4096,
    conversation_id: Optional[str] = None,
    tools: Optional[List[Dict[str, Any]]] = None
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
    
    # Add conversation history if provided
    if conversation_id and conversation_id in conversation_history:
        payload["messages"].extend(conversation_history[conversation_id])
    
    payload["messages"].append({
        "role": "user",
        "content": prompt
    })
    
    # Add tools if provided
    if tools:
        payload["tools"] = tools
    
    timeout = aiohttp.ClientTimeout(total=120)  # 2 minute timeout for inference
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(url, headers=headers, json=payload) as response:
            if response.status != 200:
                error_text = await response.text()
                raise Exception(f"API error {response.status}: {error_text}")
            result = await response.json()
            
            # Update conversation history
            if conversation_id:
                if conversation_id not in conversation_history:
                    conversation_history[conversation_id] = []
                conversation_history[conversation_id].append({
                    "role": "user",
                    "content": prompt
                })
                if "content" in result and len(result["content"]) > 0:
                    conversation_history[conversation_id].append({
                        "role": "assistant",
                        "content": result["content"][0].get("text", "")
                    })
            
            return result


async def call_local_model_stream(
    model: str,
    prompt: str,
    system_prompt: str = "",
    max_tokens: int = 4096,
    conversation_id: Optional[str] = None
) -> AsyncIterator[str]:
    """Call the local LLM with streaming support"""
    url = f"{LOCAL_LLM_BASE_URL}/v1/messages"
    headers = {
        "Authorization": f"Bearer {AUTH_TOKEN}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "model": model,
        "max_tokens": max_tokens,
        "stream": True,
        "messages": []
    }
    
    if system_prompt:
        payload["system"] = system_prompt
    
    # Add conversation history if provided
    if conversation_id and conversation_id in conversation_history:
        payload["messages"].extend(conversation_history[conversation_id])
    
    payload["messages"].append({
        "role": "user",
        "content": prompt
    })
    
    timeout = aiohttp.ClientTimeout(total=120)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(url, headers=headers, json=payload) as response:
            if response.status != 200:
                error_text = await response.text()
                raise Exception(f"API error {response.status}: {error_text}")
            
            full_response = ""
            async for line in response.content:
                line_str = line.decode('utf-8').strip()
                if line_str.startswith('data: '):
                    data_str = line_str[6:]
                    if data_str == '[DONE]':
                        break
                    try:
                        data = json.loads(data_str)
                        if 'delta' in data and 'text' in data['delta']:
                            chunk = data['delta']['text']
                            full_response += chunk
                            yield chunk
                    except json.JSONDecodeError:
                        continue
            
            # Update conversation history
            if conversation_id:
                if conversation_id not in conversation_history:
                    conversation_history[conversation_id] = []
                conversation_history[conversation_id].append({
                    "role": "user",
                    "content": prompt
                })
                conversation_history[conversation_id].append({
                    "role": "assistant",
                    "content": full_response
                })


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


async def get_model_metadata(model_id: str) -> Dict[str, Any]:
    """Get cached or fetch model metadata"""
    global cache_timestamp, model_metadata_cache
    
    # Check cache validity
    current_time = datetime.now().timestamp()
    if cache_timestamp and (current_time - cache_timestamp) < CACHE_TTL and model_id in model_metadata_cache:
        return model_metadata_cache[model_id]
    
    # Fetch fresh metadata
    url = f"{LOCAL_LLM_BASE_URL}/v1/models"
    headers = {
        "Authorization": f"Bearer {AUTH_TOKEN}"
    }
    
    timeout = aiohttp.ClientTimeout(total=30)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(url, headers=headers) as response:
            if response.status != 200:
                error_text = await response.text()
                raise Exception(f"API error {response.status}: {error_text}")
            data = await response.json()
            
            # Update cache
            cache_timestamp = current_time
            for model in data.get("data", []):
                model_metadata_cache[model["id"]] = {
                    "id": model["id"],
                    "name": model.get("name", ""),
                    "display_name": model.get("display_name", ""),
                    "owned_by": model.get("owned_by", ""),
                    "type": model.get("type", "model"),
                    "created": model.get("created", 0),
                    "created_at": model.get("created_at", "")
                }
            
            return model_metadata_cache.get(model_id, {})


async def batch_call_local_model(
    requests: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """Process multiple model requests in batch"""
    tasks = []
    for req in requests:
        task = call_local_model(
            model=req["model"],
            prompt=req["prompt"],
            system_prompt=req.get("system_prompt", ""),
            max_tokens=req.get("max_tokens", 4096),
            conversation_id=req.get("conversation_id"),
            tools=req.get("tools")
        )
        tasks.append(task)
    
    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    formatted_results = []
    for i, result in enumerate(results):
        if isinstance(result, Exception):
            formatted_results.append({
                "success": False,
                "error": str(result),
                "request_index": i
            })
        else:
            content = ""
            if "content" in result and len(result["content"]) > 0:
                content = result["content"][0].get("text", "")
            formatted_results.append({
                "success": True,
                "model": requests[i]["model"],
                "response": content,
                "usage": result.get("usage", {}),
                "request_index": i
            })
    
    return formatted_results


def manage_conversation(
    conversation_id: str,
    action: str = "get",
    messages: Optional[List[Dict[str, Any]]] = None
) -> Dict[str, Any]:
    """Manage conversation history"""
    if action == "get":
        return {
            "success": True,
            "conversation_id": conversation_id,
            "message_count": len(conversation_history.get(conversation_id, [])),
            "messages": conversation_history.get(conversation_id, [])
        }
    elif action == "clear":
        if conversation_id in conversation_history:
            conversation_history[conversation_id] = []
        return {
            "success": True,
            "conversation_id": conversation_id,
            "message_count": 0
        }
    elif action == "delete":
        if conversation_id in conversation_history:
            del conversation_history[conversation_id]
        return {
            "success": True,
            "conversation_id": conversation_id,
            "deleted": True
        }
    elif action == "list":
        return {
            "success": True,
            "conversations": list(conversation_history.keys()),
            "count": len(conversation_history)
        }
    else:
        return {
            "success": False,
            "error": f"Unknown action: {action}"
        }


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
                    },
                    "conversation_id": {
                        "type": "string",
                        "description": "Optional conversation ID for multi-turn context"
                    },
                    "tools": {
                        "type": "array",
                        "description": "Optional tools for function calling",
                        "items": {
                            "type": "object"
                        }
                    }
                },
                "required": ["model", "prompt"]
            }
        ),
        Tool(
            name="call_local_model_stream",
            description="Call a local LLM model with streaming support for real-time generation. Returns chunks as they are generated.",
            inputSchema={
                "type": "object",
                "properties": {
                    "model": {
                        "type": "string",
                        "description": "Model identifier"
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
                    },
                    "conversation_id": {
                        "type": "string",
                        "description": "Optional conversation ID for multi-turn context"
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
        ),
        Tool(
            name="get_model_metadata",
            description="Get detailed metadata for a specific model including capabilities, context window, and pricing information",
            inputSchema={
                "type": "object",
                "properties": {
                    "model_id": {
                        "type": "string",
                        "description": "Model identifier"
                    }
                },
                "required": ["model_id"]
            }
        ),
        Tool(
            name="batch_call_local_model",
            description="Process multiple model requests in parallel for efficiency",
            inputSchema={
                "type": "object",
                "properties": {
                    "requests": {
                        "type": "array",
                        "description": "Array of request objects, each with model, prompt, and optional parameters",
                        "items": {
                            "type": "object",
                            "properties": {
                                "model": {"type": "string"},
                                "prompt": {"type": "string"},
                                "system_prompt": {"type": "string"},
                                "max_tokens": {"type": "integer"},
                                "conversation_id": {"type": "string"},
                                "tools": {"type": "array", "items": {"type": "object"}}
                            },
                            "required": ["model", "prompt"]
                        }
                    }
                },
                "required": ["requests"]
            }
        ),
        Tool(
            name="manage_conversation",
            description="Manage conversation history for multi-turn dialogues. Actions: get, clear, delete, list",
            inputSchema={
                "type": "object",
                "properties": {
                    "conversation_id": {
                        "type": "string",
                        "description": "Conversation identifier"
                    },
                    "action": {
                        "type": "string",
                        "description": "Action to perform: get, clear, delete, list",
                        "enum": ["get", "clear", "delete", "list"]
                    }
                },
                "required": ["action"]
            }
        ),
        Tool(
            name="use_specialized_prompt",
            description="Use a pre-configured specialized system prompt for common tasks: code_review, documentation, refactoring, debugging, architecture",
            inputSchema={
                "type": "object",
                "properties": {
                    "prompt_type": {
                        "type": "string",
                        "description": "Type of specialized prompt",
                        "enum": ["code_review", "documentation", "refactoring", "debugging", "architecture"]
                    },
                    "model": {
                        "type": "string",
                        "description": "Model identifier"
                    },
                    "prompt": {
                        "type": "string",
                        "description": "The user prompt to send to the model"
                    },
                    "max_tokens": {
                        "type": "integer",
                        "description": "Maximum tokens to generate",
                        "default": 4096
                    },
                    "conversation_id": {
                        "type": "string",
                        "description": "Optional conversation ID for multi-turn context"
                    }
                },
                "required": ["prompt_type", "model", "prompt"]
            }
        ),
        Tool(
            name="call_popular_model",
            description="Call a popular local model using a shortcut name. Available shortcuts: qwen_max, qwen_coder, glm_flash, deepseek_flash, gpt_oss_120b, openrouter_free, openrouter_auto, nemotron_120b, kimi_k2, yi_large",
            inputSchema={
                "type": "object",
                "properties": {
                    "shortcut": {
                        "type": "string",
                        "description": "Model shortcut name (e.g., qwen_max, qwen_coder, glm_flash)",
                        "enum": ["qwen_max", "qwen_coder", "glm_flash", "deepseek_flash", "gpt_oss_120b", "openrouter_free", "openrouter_auto", "nemotron_120b", "kimi_k2", "yi_large"]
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
                    },
                    "conversation_id": {
                        "type": "string",
                        "description": "Optional conversation ID for multi-turn context"
                    }
                },
                "required": ["shortcut", "prompt"]
            }
        ),
        Tool(
            name="list_popular_models",
            description="List all available popular model shortcuts with their full model IDs",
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
    global POPULAR_MODELS, SPECIALIZED_PROMPTS
    try:
        if name == "call_local_model":
            result = await call_local_model(
                model=arguments["model"],
                prompt=arguments["prompt"],
                system_prompt=arguments.get("system_prompt", ""),
                max_tokens=arguments.get("max_tokens", 4096),
                conversation_id=arguments.get("conversation_id"),
                tools=arguments.get("tools")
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
                    "usage": result.get("usage", {}),
                    "conversation_id": arguments.get("conversation_id")
                }, indent=2)
            )]
        
        elif name == "call_local_model_stream":
            # Collect all chunks for now (MCP doesn't support true streaming)
            full_response = ""
            chunks = []
            async for chunk in call_local_model_stream(
                model=arguments["model"],
                prompt=arguments["prompt"],
                system_prompt=arguments.get("system_prompt", ""),
                max_tokens=arguments.get("max_tokens", 4096),
                conversation_id=arguments.get("conversation_id")
            ):
                chunks.append(chunk)
                full_response += chunk
            
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": True,
                    "model": arguments["model"],
                    "response": full_response,
                    "chunks": chunks,
                    "chunk_count": len(chunks),
                    "conversation_id": arguments.get("conversation_id")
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
        
        elif name == "get_model_metadata":
            metadata = await get_model_metadata(arguments["model_id"])
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": True,
                    "metadata": metadata
                }, indent=2)
            )]
        
        elif name == "batch_call_local_model":
            results = await batch_call_local_model(arguments["requests"])
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": True,
                    "results": results,
                    "total_requests": len(arguments["requests"]),
                    "successful": sum(1 for r in results if r.get("success"))
                }, indent=2)
            )]
        
        elif name == "manage_conversation":
            result = manage_conversation(
                conversation_id=arguments.get("conversation_id", ""),
                action=arguments["action"]
            )
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        
        elif name == "use_specialized_prompt":
            prompt_type = arguments["prompt_type"]
            if prompt_type not in SPECIALIZED_PROMPTS:
                return [TextContent(
                    type="text",
                    text=json.dumps({
                        "success": False,
                        "error": f"Unknown prompt type: {prompt_type}. Available: {list(SPECIALIZED_PROMPTS.keys())}"
                    }, indent=2)
                )]
            
            system_prompt = SPECIALIZED_PROMPTS[prompt_type]
            result = await call_local_model(
                model=arguments["model"],
                prompt=arguments["prompt"],
                system_prompt=system_prompt,
                max_tokens=arguments.get("max_tokens", 4096),
                conversation_id=arguments.get("conversation_id")
            )
            
            content = ""
            if "content" in result and len(result["content"]) > 0:
                content = result["content"][0].get("text", "")
            
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": True,
                    "prompt_type": prompt_type,
                    "model": arguments["model"],
                    "response": content,
                    "usage": result.get("usage", {}),
                    "conversation_id": arguments.get("conversation_id")
                }, indent=2)
            )]
        
        elif name == "call_popular_model":
            shortcut = arguments["shortcut"]
            if shortcut not in POPULAR_MODELS:
                return [TextContent(
                    type="text",
                    text=json.dumps({
                        "success": False,
                        "error": f"Unknown shortcut: {shortcut}. Available: {list(POPULAR_MODELS.keys())}"
                    }, indent=2)
                )]
            
            model_id = POPULAR_MODELS[shortcut]
            result = await call_local_model(
                model=model_id,
                prompt=arguments["prompt"],
                system_prompt=arguments.get("system_prompt", ""),
                max_tokens=arguments.get("max_tokens", 4096),
                conversation_id=arguments.get("conversation_id")
            )
            
            content = ""
            if "content" in result and len(result["content"]) > 0:
                content = result["content"][0].get("text", "")
            
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": True,
                    "shortcut": shortcut,
                    "model": model_id,
                    "response": content,
                    "usage": result.get("usage", {}),
                    "conversation_id": arguments.get("conversation_id")
                }, indent=2)
            )]
        
        elif name == "list_popular_models":
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": True,
                    "popular_models": POPULAR_MODELS,
                    "count": len(POPULAR_MODELS)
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
                "error": str(e),
                "tool": name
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