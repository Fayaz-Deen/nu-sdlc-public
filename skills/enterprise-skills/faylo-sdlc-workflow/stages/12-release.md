# Stage 12 — Release

`faylo-release-agent` enacts whichever tier is current, coordinating `faylo-devops-engineer` (pipeline/containers), `faylo-cloud-engineer` (only if new infrastructure is needed), `faylo-release-manager` (versioning, changelog), `faylo-data-engineer` (analytics/instrumentation the BRD's success metric requires), and `faylo-technical-writer` (finalizes the Stage 06 doc stub). Autonomous ships silently; async-review ships and opens a review; hard-gate blocks on explicit approval.
