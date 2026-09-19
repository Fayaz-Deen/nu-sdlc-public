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

## 🚀 The Vision

**Faylo ADLC** is a next-generation delivery operating system for AI-assisted engineering. Designed and built in-house, it is an execution engine where **scripts enforce state invariants, autonomous agents write the prose and code, and humans only sign off on the decisions that matter.**

Unlike traditional boilerplate generators, Faylo is a **Fully Autonomous Multi-Agent Orchestrator**. Once a requirement is created, a dedicated team of AI personas—from the `faylo-prd-creator` to the `faylo-architect` and `faylo-developer`—take over. They communicate independently, share memory, and progress the SDLC pipeline autonomously using the [Google Antigravity SDK](https://github.com/google/antigravity).

---

## ✨ Key Features

- 🧠 **28 Specialized AI Personas**: A robust roster of specialized agents including Frontend Engineers, Security Architects, QA Automation Engineers, and DevOps Engineers.
- ⚙️ **Autonomous Agile Master**: The root orchestrator acts as a Scrum Master, continuously looping to read the project state and deploying the right subagents to transition tickets from `open` to `in-progress` to `resolved`.
- 🔗 **Shared Memory Context**: Subagents communicate via a programmatic shared memory store. Context persists seamlessly across the design, implementation, and QA phases without dropping context windows.
- 🛡️ **Human-in-the-Loop Gates**: Built-in state invariants enforce that no code ships to production without a human-written `Operator-Signoff` (Gate Tiering).

---

## 🏗️ Architecture

```mermaid
graph TD
    A[Human User] -->|CLI: faylo new epic| B(Faylo State Machine)
    B --> C{Agile Master Daemon}
    
    C -->|Detects Open Epic| D[faylo-prd-creator]
    D -->|Writes PRD & Stories| B
    
    C -->|Detects Open Story| E[faylo-architect]
    E -->|Assigns Autonomy Tier| B
    
    C -->|Detects Tiered Story| F[faylo-developer]
    F -->|Writes Code & Runs Tests| B
    
    B -->|Gate Reached| G{Human Review}
    G -->|Sign-Off| H[Release]

    subgraph "Antigravity SDK"
    D -.->|Shared Memory| E
    E -.->|Shared Memory| F
    end
```

| Component | Location | Description |
| :--- | :--- | :--- |
| **Faylo Core** | `faylo/` | Stdlib-only Python engine. Manages IDs, index, status transitions, executable acceptance criteria, and the Continuous Orchestrator loop (`orchestrator.py`). |
| **Agents** | `agents/` | The 28 role definitions driving the autonomous pipeline. Endowed with Chain-of-Thought reasoning and strict output constraints. |
| **Grounding** | `business-context/`, `architecture-principles/` | The ultimate source of truth that PRDs cite and Architects enforce against. |
| **Rules** | `AGENTS.md`, `CLAUDE.md` | Non-negotiable operating rules that every agent must obey. |

---

## 🛠️ Getting Started

### Prerequisites

1. Python 3.10+
2. `google-antigravity` SDK: `pip install google-antigravity`
3. A valid Gemini API Key (`export GEMINI_API_KEY=your_key`)

### 1. Initializing a Project

Point Faylo to a target product repository to initialize the state tracking:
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

## 🤖 Running the Autonomous Pipeline

You can kick back and let the AI team do the heavy lifting. Run the orchestrator in continuous daemon mode:

```bash
python3 -m faylo run --continuous
```

> [!TIP]
> **What happens under the hood?**
> The orchestrator starts a background loop. It assesses the project via `faylo status`, spawns subagents using the Antigravity SDK, writes to shared memory, generates code, runs `faylo verify run`, and advances the ticket state. It will only pause when a strict manual gate is reached.

### Manual Override & State Management

If you need to manually inspect the state or intervene:
```bash
python3 -m faylo status           # View a one-screen summary of all tickets
python3 -m faylo gate             # Run invariants check before commit
python3 -m faylo gate --release   # Run pre-release checks (requires human sign-off)
```

---

## 📜 Core Principles

1. **State is decided by code.** Agents never hand-write state fields (e.g. `Status:`, `Verified:`). They invoke `faylo` CLI tools to transition them, ensuring the invariants remain sound.
2. **Blast radius determines autonomy.** The Security seat (`faylo-security-architect`) automatically reviews any ticket touching auth, payments, or PII.
3. **Decisions are explicitly deferred.** When an agent faces a critical ambiguity, it does not hallucinate. It uses `faylo decision defer` and blocks the pipeline until a human runs `faylo decision resolve`.

---

<div align="center">
  <p><i>Built for the next generation of engineering. Code less, orchestrate more.</i></p>
</div>
