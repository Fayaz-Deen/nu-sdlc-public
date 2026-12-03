---
name: nu-skill-api-contract
description: How to tell a breaking change from a compatible one in a shared contract (HTTP API, event, GraphQL or protobuf schema), and how a contract is deprecated. Used at Stage 11.
---

# nu-skill-api-contract

## Applies to
Auto-loads for `nu-api-contract-engineer`. Use it whenever a diff touches a contract another service, team or client consumes.

## Method
1. Find the contract's written form: an OpenAPI document (OpenAPI Specification), a GraphQL schema, a `.proto` file, a JSON Schema or AsyncAPI document for events, or the public types of a shared library. With no written form, the route handlers and their tests are the contract; say so.
2. Compare it with the version on the base branch. List every difference.
3. Class each difference. A change is breaking when a consumer written against the old contract can fail against the new one.

   | Breaking | Compatible |
   |---|---|
   | Remove or rename an endpoint, operation, field, event or enum value | Add an endpoint, operation or event |
   | Change a field's type or format, or its meaning | Add an optional request field |
   | Add a required request field, or make an optional one required | Add a response field |
   | Narrow what a request accepts (shorter length, fewer enum values) | Widen what a request accepts |
   | Remove a response field, or make a guaranteed one nullable | Add a new optional header |
   | Change a status code, an error shape or the auth a call needs | Fix wording in a description |
   | Change a default value or the default order of a list | |

4. Treat a new enum value in a response as breaking unless the contract tells consumers to accept unknown values.
5. Apply the rules of the format:
   - Protobuf: never change a field's number or type, and never reuse a number. A removed field's number and name are marked `reserved`.
   - GraphQL: a field is marked `@deprecated(reason: ...)` before it is removed. Changing a field from nullable to non-null is compatible in a response and breaking in an input.
   - Events: a consumer may be reading old messages. A change must let old and new messages be read together.
6. Map the result to Semantic Versioning 2.0.0: a breaking change is MAJOR, a compatible addition is MINOR. Set `breaking` to match.
7. For a breaking change, check the deprecation path: the old form stays for a stated time, the new form is added beside it (a new version or a new field), and for HTTP the old form answers with the `Deprecation` header (RFC 9745) and the `Sunset` header (RFC 8594).
8. Find the consumers: search the workspace for each changed name. Run the consumer-driven contract tests (for example Pact) if the repo has them.

## Checklist
- [ ] Every difference in the contract is listed and classed.
- [ ] `breaking` matches the classes.
- [ ] Each breaking change names its consumers, or says which were not checked.
- [ ] A breaking change has a deprecation path, or the lack of one is a finding.
- [ ] The contract's written form was updated with the code.

## Output
In the reply:

```
| contract | change | class | consumers |
|---|---|---|---|
| openapi.yaml GET /orders/{id} | response field `total` renamed `amount` | breaking | web-app, billing-service |

contract tests: pass | fail | not run
breaking: true, response field renamed
tier_tighten_to: async-review, shared contract changed
```

## Do not
- Do not call a change compatible because the product's own tests pass. Its consumers decide that.
- Do not report "no consumers" for a contract used outside the workspace.
- Do not accept a code change to a contract whose written form was not changed with it.
- Do not decide that a breaking change may ship. Report it; a human decides.
- Do not rewrite the contract. State the fix; the developer makes it.
