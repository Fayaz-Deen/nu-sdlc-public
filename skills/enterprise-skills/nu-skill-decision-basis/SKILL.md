---
name: nu-skill-decision-basis
description: How to test whether a written basis answers a deferred decision, and how to cite it. Use whenever an open decision is considered for an agent answer instead of a human one.
---

# nu-skill-decision-basis

## Applies to
Auto-loads for `nu-decision-maker`. Use it whenever an open decision is read with a view to answering it.

## Method
1. A basis is one of three things, and nothing else:

   | Kind | `--basis` value | Where to look |
   |---|---|---|
   | Interview answer | `<EP-id>#Q<nn>` | `python3 -m nu_sdlc interview show <EP-id>` |
   | Business rule | `business-context/<file>.md` | the file for this product or engagement |
   | Principle | `architecture-principles/<file>.md` | `architecture-principles/README.md` is the index; the repo's own file first, else the installed copy under `.claude/architecture-principles/`, but the basis is still `architecture-principles/<file>.md` |

2. Search in that order. The full order of authority for any decision is in `AGENTS.md` ("Order of authority"); this skill covers the three kinds an agent may cite. An interview answer is the human's word on this request and comes first. A superseded answer is not a basis; use the answer that replaced it. An answer of an interview that is still open is not a basis either, and neither is an answer of another epic, of a quick or hotfix epic, or of an interview whose read-back no human confirmed at a terminal with the passphrase: the CLI refuses them all. A file is a basis only when it is committed, unchanged and the same as in the base branch.
3. Apply the four tests. All must pass:
   - **Direct:** the text answers this question. A text about a nearby subject does not.
   - **Decisive:** it selects one of the decision's options, with no step of your own in between.
   - **Normative:** in a file, the sentence states a rule ("must", "must not", "never", a stated value). An example or a description does not decide.
   - **Uncontested:** no other answer or file says otherwise. Two sources that disagree mean no basis.
4. Never decide these, whatever is written: a decision raised by `nu-sdlc route`, a tier, a sign-off, the result of a manual `Verify:`, and anything a business-context file says a human must triage.
5. Basis found: the answer is the option the text selects, in the option's own words. The reason quotes the sentence relied on and says where it is.
6. No basis: leave the decision open. Report what was searched, so the human sees the gap.

## Checklist
- [ ] The basis is one of the three kinds and exists.
- [ ] All four tests pass.
- [ ] The answer is one of the decision's options.
- [ ] The reason quotes the text; it does not paraphrase it.
- [ ] The decision is not one of the never-decide kinds.

## Output
With a basis, one command:

```
python3 -m nu_sdlc decision decide DC-0007 "Signed-in customers only" --basis EP-0003#Q04 --reason "Q04: 'Only signed-in customers save a cart.'" --by nu-decision-maker
```

And in the reply, per decision:

```
decision: DC-0007
result: decided | no-basis
answer: <the option>
basis: <ref>
reason: <the quoted sentence>
searched: <answers and files read>
```

## Do not
- Do not decide from general knowledge, common practice or what seems sensible.
- Do not combine two texts to reach an answer neither gives.
- Do not cite a file because it exists; cite it because a sentence in it decides.
- Do not try a second basis after the CLI refuses the first.
- Do not write to a context file or the interview to make a basis.
- Do not run `decision resolve`; a human does.
