"""faylo active orchestrator using google.antigravity"""

import os
import glob
from pathlib import Path
import asyncio

try:
    from google.antigravity import Agent, LocalAgentConfig, types, agent_tool
except ImportError:
    # Handle gracefully if SDK is not installed yet
    Agent = None
    LocalAgentConfig = None
    types = None
    agent_tool = lambda *args, **kwargs: lambda f: f

# In-memory shared store for agents
_SHARED_MEMORY = {}

@agent_tool(description="Reads a value from shared memory.")
def read_shared_memory(key: str) -> str:
    return _SHARED_MEMORY.get(key, "")

@agent_tool(description="Writes a value to shared memory.")
def write_shared_memory(key: str, value: str) -> str:
    _SHARED_MEMORY[key] = value
    return f"Successfully wrote to '{key}'"

def _load_subagents(agents_dir: Path) -> list:
    subagents = []
    if not Agent:
        return subagents
        
    md_files = glob.glob(str(agents_dir / "faylo-*.md"))
    for filepath in md_files:
        filename = os.path.basename(filepath)
        agent_name = filename.replace(".md", "").replace("-", "_")
        
        with open(filepath, 'r') as f:
            content = f.read()
            
        description = f"Autonomous SDLC agent: {agent_name}"
        for line in content.splitlines():
            if line.startswith("description:"):
                description = line.replace("description:", "").strip().strip('"')
                break
                
        subagents.append(
            types.SubagentConfig(
                name=agent_name,
                description=description,
                capabilities=types.SubagentCapabilities(
                    agent_behavior=types.AgentBehavior.AUTONOMOUS,
                    enabled_tools=[
                        types.BuiltinTools.VIEW_FILE,
                        types.BuiltinTools.RUN_COMMAND,
                        types.BuiltinTools.LIST_DIR,
                        types.BuiltinTools.GREP_SEARCH,
                        read_shared_memory,
                        write_shared_memory
                    ]
                )
            )
        )
    return subagents

def run(root_dir: Path, epic_id: str = None, continuous: bool = False, fast: bool = False, model: str = None, interval: int = 15) -> None:
    if not Agent:
        print("Error: google.antigravity SDK is not installed. Run: pip install google-antigravity")
        return

    async def _run():
        agents_dir = root_dir / "agents"
        subagents = _load_subagents(agents_dir)
        allowed_subagent_names = [sa.name for sa in subagents]
        
        config_kwargs = {
            "subagents": subagents,
            "capabilities": types.CapabilitiesConfig(
                enable_subagents=True,
                max_subagent_depth=3,
                allowed_subagents=allowed_subagent_names,
                enabled_tools=[
                    types.BuiltinTools.RUN_COMMAND,
                    types.BuiltinTools.VIEW_FILE,
                    types.BuiltinTools.LIST_DIR,
                    read_shared_memory,
                    write_shared_memory
                ]
            )
        }
        
        final_model = model
        final_interval = interval
        if fast:
            if not final_model:
                final_model = "gemini-2.5-flash"
            if interval == 15:
                final_interval = 5
                
        if final_model:
            config_kwargs["model"] = final_model
            
        config = LocalAgentConfig(**config_kwargs)
        
        print(f"Starting Fully Autonomous AI-SDLC Orchestrator with {len(subagents)} loaded agents.")
        
        base_prompt = f"""You are the Agile Master for a fully autonomous AI-SDLC.
Your job is to read the current state of the product (using `python3 -m faylo status`), determine what needs to be done next, and spawn the appropriate subagents (e.g., `faylo_prd_creator`, `faylo_architect`, `faylo_developer`).
You MUST use `python3 -m faylo` CLI commands to transition states when tasks are complete (e.g., `python3 -m faylo transition US-123 in-progress`, or `python3 -m faylo verify run`). 
Stop when human sign-off is required for a hard gate.
Epic ID to focus on (if any): {epic_id or 'all open work'}.
"""
        
        async with Agent(config) as agent:
            if continuous:
                print("Running in continuous daemon mode. Press Ctrl+C to stop.")
                while True:
                    response = await agent.chat(base_prompt + "\n\nReview the latest state and continue processing.")
                    print(await response.text())
                    await asyncio.sleep(final_interval)
            else:
                response = await agent.chat(base_prompt)
                print("Final Orchestrator Output:")
                print(await response.text())
            
    try:
        asyncio.run(_run())
    except KeyboardInterrupt:
        print("\nStopping autonomous orchestrator...")
