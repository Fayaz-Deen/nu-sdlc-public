---
name: nu-skill-content-drafting
description: How to draft menu text, captions and campaign copy from written facts only, in plain language, as a draft a human reviews before anything is published. Used at Stage 10.
---

# nu-skill-content-drafting

## Applies to
Auto-loads for `nu-content-writer`. Use it whenever a story asks for menu descriptions, social captions or campaign copy.

## Method
The business rules are in the `business-context/` file that applies (`business-context/food-business-ops.md` for Crispy Kitchen and Hotel Buhari). Read it first; it wins over this file.

1. State the brief in three lines: who reads this, what they should know, what they should do next.
2. Collect the facts the piece may use: business name, item names, prices, dates, places, offers. Each fact comes from the story, the business-context file or the existing content. Write the source beside each one.
3. Leave a marked gap for a fact with no source, for example `[PRICE: not given]`. Never fill it.
4. Write in plain language (the principles of ISO 24495-1): the words the reader uses, short sentences, the main point first, one idea per sentence.
5. Fit the format:
   - menu description: what the dish is and how it is made or served, in one or two sentences,
   - caption: one message, one call to action, in the business's own voice,
   - campaign copy: the offer, who it is for, when and where, and how to take it up.
6. Match the voice of the existing content. If there is none, write neutral and friendly, with no slang.
7. Check every claim:
   - no health, medical or nutritional claim ("healthy", "low fat", "good for", "boosts"),
   - no new halal or food-safety claim; an existing one is copied exactly as the business states it,
   - no superlative that cannot be shown ("best in Madurai", "number one"),
   - no comparison with a named competitor,
   - no price, offer or date that is not in the facts.
8. For an image, write alt text that says what the image shows (WCAG 2.2 success criterion 1.1.1).
9. Mark the file as a draft on its first line, and list under it the facts used with their sources.
10. Set the tier request:
    - any AI-assisted content: at least async-review,
    - a public menu item, a price, or a halal or food-safety claim: hard-gate.

## Checklist
- [ ] The brief is three lines.
- [ ] Every fact has a source; every gap is marked.
- [ ] No health, medical or nutritional claim.
- [ ] No new halal or food-safety claim, and no changed price or menu item outside the story.
- [ ] The file is marked as a draft.
- [ ] The tier request is async-review or above.

## Output
The draft file:

```
DRAFT - not for publishing before human review
story: STORY-31
facts used: <fact> (<source>), <fact> (<source>)
gaps: [PRICE: not given]

<the copy>
```

In the reply: `changed_files`, the claims list with sources, the gaps, and `tier_tighten_to` with its reason.

## Do not
- Do not publish, post, schedule or send anything.
- Do not invent a price, an offer, a date, an ingredient or a certification.
- Do not make a health, medical or nutritional claim, in words or by hint.
- Do not use a customer's name, photo or review without it being in the story.
- Do not copy another brand's slogan or text.
- Do not remove the draft mark. A human does that when the piece is approved.
