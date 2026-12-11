# LLM Usage

Last reviewed: 2026-12-10

These principles cover a product feature that calls a large language model, not the agents of this repository.

- Model output must be treated as untrusted input: validated against a schema before use, and never run as code or a query without a check.
- Text from users or documents must be kept apart from instructions in the prompt, and a feature must state what it does when that text tries to change its instructions.
- A call must have a timeout, a token limit and a cost limit; the feature must state its behavior when any of them is hit.
- Personal or client data must not be sent to a model provider unless the engagement's `business-context/` file allows that provider for that data.
- A feature whose answer a user acts on must have an evaluation set with a pass threshold, run before release and after any change of model or prompt.
- The model and prompt version must be recorded with each answer, so a result can be traced to what produced it.
