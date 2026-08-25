# Arazzo Specification

**Current: 1.1.0** (May 2026). Previously 1.0.0 / 1.0.1.

Arazzo describes **sequences of API calls** — the workflows a consumer must perform to achieve an outcome. OpenAPI tells you what endpoints exist; Arazzo tells you that "purchase a pet" means *search*, then *select*, then *place order*, then *poll for confirmation*, with these values threaded between the steps and this recovery behaviour when a step fails.

It is deterministic and machine-readable, which makes it usable for generating SDK convenience methods, driving end-to-end tests, producing tutorials, and giving agents a reliable script instead of leaving them to infer call order from endpoint names.

As of 1.1, workflows can span **both HTTP (OpenAPI) and event-driven (AsyncAPI)** APIs in a single document.

## Contents

- [Document structure](#document-structure)
- [Source Descriptions](#source-descriptions)
- [Workflow Object](#workflow-object)
- [Step Object](#step-object)
- [Criterion Object](#criterion-object)
- [Success and Failure Actions](#success-and-failure-actions)
- [Runtime expressions](#runtime-expressions)
- [Selector Object [1.1]](#selector-object-11)
- [AsyncAPI steps [1.1]](#asyncapi-steps-11)
- [Components and reuse](#components-and-reuse)
- [Worked example](#worked-example)
- [What's new in 1.1](#whats-new-in-11)
- [Practical notes](#practical-notes)

---

## Document structure

Root fields: `arazzo` (version, required), `$self` **[1.1]**, `info` (required), `sourceDescriptions` (required), `workflows` (required), `components`.

```yaml
arazzo: 1.1.0
$self: https://api.example.com/workflows/pet-purchase.arazzo.yaml   # [1.1]
info:
  title: Pet purchasing workflow
  summary: Search for, select and purchase a pet
  version: 1.0.0
sourceDescriptions:
  - name: petStore
    url: ./openapi.yaml
    type: openapi
workflows:
  - workflowId: purchasePet
    steps: [...]
```

Data types follow JSON Schema 2020-12. Media types: `application/vnd.oai.arazzo+json` / `+yaml`; conventional filename `*.arazzo.yaml`.

## Source Descriptions

`name` (required, the handle used in runtime expressions), `url` (required), `type` — `openapi`, `arazzo`, or **[1.1]** `asyncapi`.

```yaml
sourceDescriptions:
  - { name: petStore,   url: ./petstore.openapi.yaml,    type: openapi }
  - { name: payments,   url: ./payments.openapi.yaml,    type: openapi }
  - { name: eventBus,   url: ./events.asyncapi.yaml,     type: asyncapi }   # [1.1]
  - { name: shared,     url: ./common.arazzo.yaml,       type: arazzo }
```

Resolution ordering across multiple sources is formally defined in 1.1 — an ambiguity that caused real trouble in the 1.0 cycle.

## Workflow Object

| Field | Notes |
|---|---|
| `workflowId` | **Required**, unique. |
| `summary`, `description` | |
| `inputs` | A JSON Schema describing what the caller must supply. Referenced as `$inputs.x`. |
| `dependsOn` | Workflow IDs that must complete first. |
| `steps` | **Required**, ordered array. Sequential by default. |
| `successActions`, `failureActions` | Defaults inherited by every step. |
| `outputs` | Map of name → runtime expression (or Selector Object **[1.1]**). |
| `parameters` | Parameters applied to every step. |

## Step Object

| Field | Notes |
|---|---|
| `stepId` | **Required**, unique within the workflow. |
| `description` | |
| `operationId` | The operation to call. May be a plain `operationId` or `$sourceDescriptions.<name>.<operationId>` when disambiguating across sources. |
| `operationPath` | Alternative: a JSON Pointer into a source description, for operations without an `operationId`. |
| `workflowId` | Alternative: call another workflow instead of an operation. |
| `channelPath` | **[1.1]** AsyncAPI channel reference. |
| `action` | **[1.1]** `send` or `receive` for AsyncAPI steps. |
| `correlationId` | **[1.1]** Links a sent message to its expected response. |
| `timeout` | **[1.1]** Milliseconds to wait before aborting (AsyncAPI receive). |
| `dependsOn` | **[1.1]** Steps that must complete first. Declares prerequisites; does not trigger them. |
| `parameters` | Array of Parameter Objects or Reusable Objects. |
| `requestBody` | `contentType`, `payload`, `replacements`. |
| `successCriteria` | Array of Criterion Objects. **All** must pass. |
| `onSuccess` / `onFailure` | Arrays of Success/Failure Action Objects or Reusable Objects. |
| `outputs` | Map of name → runtime expression or Selector Object. |

`operationId`, `operationPath`, `workflowId` and (1.1) `channelPath` are mutually exclusive — exactly one per step.

**Parameter Object**: `name` (required), `in` (`path`, `query`, `header`, `cookie`, or **[1.1]** `querystring`), `value` (required — a literal or a runtime expression).

**Request Body Object**: `contentType`, `payload` (literal, or a structure containing embedded runtime expressions), `replacements` (array of `{ target: <JSON Pointer>, value: <literal or expression> }` for surgical edits to a payload).

```yaml
- stepId: placeOrder
  operationId: placeOrder
  parameters:
    - { name: Authorization, in: header, value: $inputs.token }
  requestBody:
    contentType: application/json
    payload:
      petId: $steps.selectPet.outputs.petId
      quantity: 1
  successCriteria:
    - condition: $statusCode == 201
    - context: $response.body
      condition: $.status == "confirmed"
      type: jsonpath
  outputs:
    orderId: $response.body#/id
```

## Criterion Object

`context` (a runtime expression naming what to evaluate against), `condition` (required), `type`.

Types: `simple` (literals, operators, loose comparisons combined with runtime expressions — the default), `regex`, `jsonpath`, `xpath`, and **[1.1]** the Expression Type Object for pinning a version.

`context` is required for `jsonpath`, `xpath` and `regex`; for `simple` the expression is embedded in the condition itself.

```yaml
successCriteria:
  - condition: $statusCode == 200                       # simple
  - context: $response.body
    condition: $.pets.length() > 0
    type: jsonpath
  - context: $response.header.Content-Type
    condition: ^application/json.*$
    type: regex
  - context: $response.body                             # [1.1] versioned
    condition: /root/item
    type:
      type: xpath
      version: xpath-30
```

**[1.1]** also specifies truthy/falsy evaluation semantics explicitly — 1.0 left this to implementations, and they disagreed.

## Success and Failure Actions

**Success Action**: `name` (req), `type` (req: `end` | `goto`), `workflowId`, `stepId`, `criteria`, and **[1.1]** `parameters`.

**Failure Action**: `name` (req), `type` (req: `end` | `retry` | `goto`), `workflowId`, `stepId`, `retryAfter` (seconds), `retryLimit`, `criteria`, and **[1.1]** `parameters`.

Actions with `criteria` fire only when those criteria match — so a step can have several failure actions handling different failure modes.

```yaml
onFailure:
  - name: refreshThenRetry
    type: retry
    retryAfter: 1
    retryLimit: 3
    workflowId: refreshTokenFlow          # call another workflow to recover
    parameters:                           # [1.1] typed inputs to that workflow
      - { name: refreshToken, value: $inputs.refreshToken }
    criteria:
      - condition: $statusCode == 401
  - name: backoff
    type: retry
    retryAfter: 5
    retryLimit: 5
    criteria:
      - condition: $statusCode == 429
  - name: giveUp
    type: end
```

**[1.1]**'s `parameters` on actions is what makes composition work properly: token refresh, rate-limit backoff and similar recovery patterns become their own workflows called from wherever they apply, instead of being duplicated inside every flow.

## Runtime expressions

The glue that threads values between steps. 1.1 gives them a complete ABNF grammar, including how they embed inside strings.

| Expression | Yields |
|---|---|
| `$url`, `$method`, `$statusCode` | Request/response basics |
| `$request.header.<name>` / `.query.<name>` / `.path.<name>` / `.body#/<pointer>` | Outgoing request |
| `$response.header.<name>` / `.body#/<pointer>` | Incoming response |
| `$inputs.<name>` | Workflow input |
| `$outputs.<name>` | Current workflow output |
| `$steps.<stepId>.outputs.<name>` | Another step's output |
| `$workflows.<workflowId>.outputs.<name>` | Another workflow's output |
| `$sourceDescriptions.<name>.<field>` | Source description reference |
| `$components.<type>.<name>` | Components entry |
| `$message.payload...` **[1.1]** | AsyncAPI message content |

Embedded in a string, expressions use braces:

```yaml
- name: fullQuery
  in: querystring                                       # [1.1], mirrors OAS 3.2
  value: "category={$inputs.category}&inStock=true"
```

In sequential execution (no `dependsOn`), referencing the outputs of a step that appears *later* in the array is a forward reference implementations should reject.

## Selector Object [1.1]

Precise extraction from structured data, replacing the JSON-Pointer-only approach where more power is needed.

```yaml
outputs:
  userEmail:
    context: $response.body
    selector: $.user.profile.email
    type: jsonpath
```

`context` sets the root node, `selector` is the expression, `type` is the syntax. Available in workflow outputs, step outputs, request body payloads, parameter values and payload replacements.

Supported expression types and versions: `jsonpath` (`rfc9535` default, or `draft-goessner-dispatch-jsonpath-00`), `xpath` (`xpath-31` default, plus `-30`, `-20`, `-10`), `jsonpointer` (`rfc6901`).

The **Expression Type Object** (renamed from Criterion Expression Type Object in 1.1) pins both:

```yaml
type:
  type: xpath
  version: xpath-30
```

## AsyncAPI steps [1.1]

```yaml
sourceDescriptions:
  - { name: eventBus, url: ./events.asyncapi.yaml, type: asyncapi }

steps:
  - stepId: publishRequest
    operationId: $sourceDescriptions.eventBus.sendUserRequest
    action: send
    requestBody:
      contentType: application/json
      payload:
        userId: $inputs.userId

  - stepId: waitForAck
    operationId: $sourceDescriptions.eventBus.receiveUserAck
    action: receive
    correlationId: $steps.publishRequest.outputs.correlationId
    timeout: 10000
    successCriteria:
      - condition: $message.payload.status == "ok"
```

Semantics worth knowing: a `send` step completes as soon as the message is sent — Arazzo does not model broker acknowledgment or delivery confirmation. A `receive` step completes on message receipt, subject to `timeout`. Because an AsyncAPI channel may carry several message types, and a payload may represent success *or* failure, always write `successCriteria` on receive steps rather than treating "a message arrived" as success.

## Components and reuse

`components` holds `inputs`, `parameters`, `successActions`, `failureActions`.

Two referencing mechanisms, and mixing them up is a common error:

- **Input Objects use standard JSON Schema `$ref`.**
- **Everything else uses the Reusable Object**, an expression-based mechanism: `{ reference: $components.failureActions.retryOn429, value: ... }`. It cannot be extended; extra properties are ignored.

## Worked example

```yaml
arazzo: 1.1.0
$self: https://api.example.com/workflows/pet-purchase.arazzo.yaml
info:
  title: Pet purchase
  version: 1.0.0
sourceDescriptions:
  - { name: petStore, url: ./petstore.openapi.yaml, type: openapi }
components:
  failureActions:
    retryOn429:
      name: retryOn429
      type: retry
      retryAfter: 5
      retryLimit: 3
      criteria:
        - condition: $statusCode == 429
workflows:
  - workflowId: purchasePet
    summary: Find an available pet and buy it
    inputs:
      type: object
      required: [token, breed]
      properties:
        token: { type: string }
        breed: { type: string }
    failureActions:
      - { reference: $components.failureActions.retryOn429 }
    steps:
      - stepId: findPets
        operationId: findPetsByStatus
        parameters:
          - { name: status, in: query, value: available }
          - { name: breed,  in: query, value: $inputs.breed }
        successCriteria:
          - condition: $statusCode == 200
          - context: $response.body
            condition: $.length() > 0
            type: jsonpath
        outputs:
          petId: $response.body#/0/id
        onFailure:
          - name: noPets
            type: goto
            stepId: joinWaitingList
            criteria:
              - context: $response.body
                condition: $.length() == 0
                type: jsonpath

      - stepId: placeOrder
        operationId: placeOrder
        parameters:
          - { name: Authorization, in: header, value: $inputs.token }
        requestBody:
          contentType: application/json
          payload:
            petId: $steps.findPets.outputs.petId
            quantity: 1
        successCriteria:
          - condition: $statusCode == 201
        outputs:
          orderId: $response.body#/id

      - stepId: joinWaitingList
        operationId: joinWaitingList
        parameters:
          - { name: Authorization, in: header, value: $inputs.token }
        successCriteria:
          - condition: $statusCode == 202

    outputs:
      orderId: $steps.placeOrder.outputs.orderId
```

## What's new in 1.1

- **AsyncAPI support** — `type: asyncapi` sources, `channelPath`, `action: send|receive`, `correlationId`, `timeout`, `$message.*`.
- **Chained workflow execution** — `parameters` on Success and Failure Actions calling a `workflowId`.
- **Selector Object** — jsonpath / xpath / jsonpointer extraction across outputs, payloads, parameter values and replacements.
- **Expression Type Object** — renamed from Criterion Expression Type Object; pins type *and* version.
- **`$self`** at the root, mirroring OAS 3.2.
- **`in: querystring`** on Parameter Objects, mirroring OAS 3.2.
- **`dependsOn` at step level.**
- **Clarifications** — full ABNF for runtime expressions and string embedding; formal source-description resolution ordering; explicit truthy/falsy semantics for criteria.

The roadmap beyond 1.1 mentions gRPC, GraphQL, SOAP, MCP and A2A steps, human/agent-in-the-loop, transformers and loops — none of which exist yet. Don't describe them as available.

## Practical notes

- **When Arazzo earns its keep**: multi-step flows a consumer will otherwise get wrong (auth handshakes, order placement, async job submission and polling), end-to-end test definitions that stay in sync with the API, SDK convenience methods, and giving an agent a deterministic script rather than letting it guess call order.
- **When it doesn't**: a single call, or an internal orchestration concern that consumers never perform themselves. Arazzo describes what the *consumer* does.
- **Tooling is younger than OpenAPI's.** Editors, validators, parsers, resolvers, generators and execution engines exist — the Arazzo repository README and openapi.tools list them — but check current support before building a pipeline on it.
- Keep `$self` set in any multi-document setup. It removes exactly the class of ambiguity that makes cross-document references break when files move.
