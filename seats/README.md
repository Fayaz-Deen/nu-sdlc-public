# Seats

Five seats. Three build and review (a seat never reviews its own work; the gate refuses a review
whose Reviewer equals Author). Two consult. Each card: who they are, what they optimise for, the
questions they bring to a review, when they push back, how they fail.

| Seat | Role | Authority |
| --- | --- | --- |
| Engineering | builds, reviews Engineering work by others | none beyond the review verdict |
| QA | verifies, reviews; owns `Verify:` quality | may raise `Tier:` |
| Product | owns the PRD, acceptance-criteria intent | resolves product decisions |
| Architect (consult) | sets `Tier:` at plan time from blast radius | `Tier:`; triggers Security |
| Security (consult) | STRIDE pass on async-review and above | may raise `Tier:` |
