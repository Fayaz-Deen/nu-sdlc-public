<div align="center">
  <img src="https://raw.githubusercontent.com/google/antigravity/main/docs/assets/logo.png" width="120" alt="Antigravity Logo" />
  <h1>Faylo ADLC</h1>
  <p><strong>The Fully Autonomous AI-Driven Software Development Life Cycle Engine</strong></p>
  <p>
    <a href="https://python.org">
      <img src="https://img.shields.io/badge/python-3.10+-blue.svg?style=for-the-badge&logo=python&logoColor=white" alt="Python Version" />
    </a>
    <a href="https://github.com/google/antigravity">
      <img src="https://img.shields.io/badge/powered_by-Antigravity_SDK-FF6F00.svg?style=for-the-badge" alt="Antigravity SDK" />
    </a>
    <a href="#">
      <img src="https://img.shields.io/badge/status-active-success.svg?style=for-the-badge" alt="Status" />
    </a>
  </p>
</div>

---

## 🚀 The Vision: Beyond Code Generation

**Faylo ADLC (Autonomous Development Life Cycle)** is a complete paradigm shift for software engineering. Instead of using AI as a simple autocomplete tool, Faylo operates as an entire autonomous engineering department. 

Built in-house using the [Google Antigravity SDK](https://github.com/google/antigravity), Faylo operates on a strict separation of concerns:
- **Scripts enforce state invariants.**
- **Autonomous Subagents write the prose, design the architecture, and write the code.**
- **Humans only sign off on critical release gates.**

You provide the overarching feature request, launch the Orchestrator Daemon, and the AI handles the PRD creation, architectural tiering, implementation, and QA automation—all communicating independently and asynchronously.

---

## 🏗️ Deep Architecture

### 1. The Multi-Agent Orchestrator (Agile Master)
At the heart of Faylo is the `faylo/orchestrator.py` module. It initializes a persistent root Agent (the Agile Master) that constantly monitors the state of your project using `python3 -m faylo status`. 

```mermaid
graph TD
    A[Human User] -->|CLI: faylo new epic| B(Faylo Core State Machine)
    B --> C{Agile Master Daemon}
    
    subgraph "Antigravity SDK Delegation"
    C -->|Detects Open Epic| D[faylo-prd-creator]
    D -.->|Writes FRD/PRD| B
    
    C -->|Detects Open Story| E[faylo-architect]
    E -.->|Tiering & Design| B
    
    C -->|Detects Tiered Story| F[faylo-developer]
    F -.->|Implementation| B
    end
    
    B -->|Gate Reached| G{Human Review}
    G -->|Operator Sign-Off| H[Release]

    D -.->|Shared Memory Protocol| E
    E -.->|Shared Memory Protocol| F
```

### 2. Google Antigravity SDK Integration
Faylo parses its 28 Markdown-based agent profiles (`agents/faylo-*.md`) and dynamically transforms them into native `types.SubagentConfig` objects. 
- **Subagent Capabilities:** Every subagent is equipped with `VIEW_FILE`, `LIST_DIR`, `RUN_COMMAND`, and `GREP_SEARCH` tools, giving them direct read/write access to the repository.
- **Hierarchical Depth:** The system allows a `max_subagent_depth` of 3, meaning the Orchestrator can spawn an Architect, which in turn can spawn a Developer, creating complex delegation trees.

### 3. The Shared Memory Protocol
One of the most complex challenges in multi-agent systems is context loss. Faylo solves this by injecting custom `@agent_tool` capabilities into every agent:
- `read_shared_memory(key: str)`
- `write_shared_memory(key: str, value: str)`

This creates a global, in-memory programmatic blackboard. The `faylo-prd-creator` can write the extracted acceptance criteria to memory, which the `faylo-developer` can instantly read without having to manually parse massive markdown files, ensuring zero context loss across the pipeline.

---

## 🛣️ The Autonomous SDLC Workflow

When you run the continuous orchestrator, the following workflow executes autonomously:

1. **Stage 1: Genesis (PRD Creation)**
   - Trigger: You run `python3 -m faylo new epic "Feature Name"`.
   - Action: The Agile Master spawns the `faylo-prd-creator`.
   - Result: It generates the BRD (Business Requirements), PRD, and FRD automatically without human hand-offs, using the grounding files in `business-context/`.

2. **Stage 2: Architecture & Tiering**
   - Trigger: The Agile Master sees new stories created by the PRD.
   - Action: Spawns `faylo-architect`.
   - Result: The Architect reads `architecture-principles/`, assesses the blast radius, and assigns an autonomy tier (`autonomous`, `async-review`, or `hard-gate`). If the ticket touches PII or Auth, it escalates to the `faylo-security-architect`.

3. **Stage 3: Engineering Implementation**
   - Trigger: The Agile Master sees an architected, tiered story.
   - Action: It routes the ticket to the appropriate specialist (`faylo-frontend-engineer`, `faylo-database-engineer`, etc.).
   - Result: The agent writes the code directly into the target repository.

4. **Stage 4: QA & Verification**
   - Action: The developer agent automatically runs `python3 -m faylo verify run` to execute the Acceptance Criteria via shell commands against the new code.

5. **Stage 5: The Human Gate**
   - Action: The orchestrator halts. 
   - Result: No code is released without a human manually running `faylo gate --release` and providing an `Operator-Signoff`. The AI is strictly forbidden from bypassing this invariant.

---

## 👥 The AI Persona Roster (28 Total)

Faylo isn't just one monolithic AI; it is 28 specialized, isolated personas, including:
- **`faylo-prd-creator`**: Owns requirement authoring end-to-end.
- **`faylo-architect`**: Assesses blast radius and assigns autonomy tiers.
- **`faylo-security-architect`**: Conducts threat models on PII/Auth tickets.
- **`faylo-database-engineer`**: Specifically routed for schema-touching work.
- **`faylo-tech-lead`**: Mentors cross-cutting tickets and resolves implementation sequence ambiguity.

*All personas are equipped with enforced Chain-of-Thought reasoning (`<thinking>` blocks) and strict output formatting rules.*

---

## 🛠️ Installation & Getting Started

### Prerequisites

1. Python 3.10+
2. `google-antigravity` SDK: `pip install google-antigravity`
3. A valid Gemini API Key (`export GEMINI_API_KEY=your_key`)

### 1. Initializing a Project

Point Faylo to a target product repository to initialize the state tracking directories (`epics/`, `stories/`, `.ledger/`):
```bash
export PYTHONPATH=/path/to/faylo-sdlc
cd your-product
python3 -m faylo init
```

### 2. Creating Work

Inject a requirement into the top of the funnel. You don't need to write the tickets—the AI will do it:
```bash
python3 -m faylo new epic "Feature: User Authentication via OAuth"
```

---

## 🤖 Running the Autonomous Daemon

To start the Fully Autonomous AI-SDLC, run the orchestrator in continuous daemon mode. It will poll the state every 15 seconds, spawning agents and writing code in the background.

```bash
python3 -m faylo run --continuous
```

> [!TIP]
> **What happens under the hood?**
> You will see the Agile Master's internal logs streaming to the console. It will analyze `faylo status`, spawn a subagent, the subagent will invoke `write_shared_memory` and `RUN_COMMAND` to edit code, and then the Agile Master will transition the ticket state.

### Manual CLI Overrides & Diagnostics

Faylo strictly enforces that **state is decided by code, not prose**. You can manually interact with the state machine using the CLI:

```bash
# View a comprehensive one-screen summary of all Epics and Stories
python3 -m faylo status           

# Check all tier monotonicity invariants before a commit
python3 -m faylo gate             

# Run strict pre-release checks (This will fail unless a human has signed off)
python3 -m faylo gate --release   

# If an agent deferred a decision due to ambiguity, resolve it here
python3 -m faylo decision list
python3 -m faylo decision resolve <id> "Your answer here"
```

---

<div align="center">
  <p><i>Faylo ADLC: Code less, orchestrate more.</i></p>
</div>
