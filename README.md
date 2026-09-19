<div align="center">
  <h1>Faylo ADLC</h1>
  <p><strong>A Fully Autonomous AI-Driven Software Development Life Cycle (ADLC) Framework</strong></p>
  <p>
    <a href="https://python.org">
      <img src="https://img.shields.io/badge/python-3.10+-blue.svg" alt="Python Version" />
    </a>
    <a href="https://github.com/google/antigravity">
      <img src="https://img.shields.io/badge/powered_by-Antigravity_SDK-FF6F00.svg" alt="Antigravity SDK" />
    </a>
    <a href="#">
      <img src="https://img.shields.io/badge/status-active-success.svg" alt="Status" />
    </a>
  </p>
</div>

---

## 🚀 Overview

**Faylo ADLC** is a delivery operating system for AI-assisted engineering. Designed and built in-house, it is an execution engine where **scripts decide state, agents write prose and code, and humans sign off on the decisions that matter.**

Unlike traditional boilerplate generators, Faylo is a **Fully Autonomous Multi-Agent Orchestrator**. Once a requirement is created, a dedicated team of AI personas—from the `faylo-prd-creator` to the `faylo-architect` and `faylo-developer`—take over. They communicate independently, share memory, and progress the SDLC pipeline autonomously using the [Google Antigravity SDK](https://github.com/google/antigravity).

## ✨ Features

- 🧠 **28 Specialized AI Personas**: A robust roster of specialized agents including Frontend Engineers, Security Architects, QA Automation Engineers, and DevOps Engineers.
- ⚙️ **Autonomous Orchestrator**: The Agile Master agent loops continuously, reading the project state and deploying the right subagents to transition tickets from `open` to `in-progress` to `resolved`.
- 🔗 **Shared Memory Context**: Subagents communicate via a programmatic shared memory store, allowing context to persist seamlessly across the design, implementation, and QA phases.
- 🛡️ **Human-in-the-Loop Gates**: Built-in state invariants enforce that no code ships to production without a human-written `Operator-Signoff` (Gate Tiering).

## 🏗️ Architecture

| Component | Location | Description |
| --- | --- | --- |
| **Faylo Core** | `faylo/` | Stdlib-only Python engine. Manages IDs, index, status transitions, executable acceptance criteria, and the Continuous Orchestrator loop. |
| **Agents** | `agents/` | The 28 role definitions driving the autonomous pipeline. Endowed with Chain-of-Thought reasoning and strict output constraints. |
| **Grounding** | `business-context/`, `architecture-principles/` | The ultimate source of truth that PRDs cite and Architects enforce against. |
| **Rules** | `AGENTS.md`, `CLAUDE.md` | Non-negotiable operating rules that every agent must obey. |

---

## 🛠️ Getting Started

### Prerequisites

1. Python 3.10+
2. `google-antigravity` SDK: `pip install google-antigravity`
3. A valid Gemini API Key (`export GEMINI_API_KEY=your_key`)

### Initializing a Project

Point Faylo to a target product repository to initialize the state tracking:
```bash
export PYTHONPATH=/path/to/faylo-sdlc
cd your-product
python3 -m faylo init
```

### Creating Work

Inject a requirement into the top of the funnel:
```bash
python3 -m faylo new epic "Feature: User Authentication"
python3 -m faylo new story "JWT Login Slice" --epic EP-... --tier async-review --ac "Given valid credentials, When submitted, Then receive JWT"
```

---

## 🤖 The Autonomous Pipeline

You can kick back and let the AI team do the heavy lifting. Run the orchestrator in continuous daemon mode:

```bash
python3 -m faylo run --continuous
```

**What happens?**
1. The **Agile Master** surveys the repository.
2. It detects a new Epic/Story and dispatches the `faylo-architect` to assess blast radius and assign an autonomy tier.
3. The `faylo-developer` is summoned to implement the code.
4. The agent executes `python3 -m faylo verify run` to validate Acceptance Criteria.
5. The pipeline halts at the final Release gate, waiting for your manual `Operator-Signoff`.

### State Management (Manual CLI Override)

If you need to manually inspect or intervene:
```bash
python3 -m faylo status           # View a one-screen summary of all tickets
python3 -m faylo gate             # Run invariants check before commit
python3 -m faylo gate --release   # Run pre-release checks (requires human sign-off)
```

---

## 📜 Principles

1. **State is decided by code.** Agents never hand-write state fields (`Status:`, `Verified:`). They invoke `faylo` CLI tools to transition them.
2. **Blast radius determines autonomy.** The Security seat (`faylo-security-architect`) automatically reviews any ticket touching auth, payments, or PII.
3. **Decisions are explicitly deferred.** When an agent faces a critical ambiguity, it does not hallucinate. It uses `faylo decision defer` and blocks until a human runs `faylo decision resolve`.

---

<div align="center">
  <p>Built for the next generation of engineering.</p>
</div>
