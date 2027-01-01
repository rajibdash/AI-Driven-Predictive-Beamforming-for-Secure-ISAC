# AI safety and guardrails

[Back to the main README](../README.md)

**Contents**

- [Principle](#principle)
- [Guardrails in operation](#guardrails-in-operation)
- [Guardrails in development](#guardrails-in-development)
- [What is not covered](#what-is-not-covered)

This page lists what limits the AI model when it is wrong, late, attacked, or used outside its training data. Limits and values stay on the linked pages. **Status:** SG1, SG3, SG10, SG11, and SG12 are built for P1 and tested in simulation (M1.5). The table shows the status of each guardrail.

## Principle

**The model forecasts, and fixed rules decide.** The model returns a mean and a deviation for 64 beams. It cannot choose a beam, form a new beam, change the transmit power, or switch off ciphering. The worst effect of a wrong forecast is therefore a poor or exposed choice among 64 known beams, until the next measurement corrects it.

If a check fails, the system falls back in this order:

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 28, "wrappingWidth": 400, "padding": 10}}}%%
flowchart TB
    A["New forecast"] --> B{{"Valid and in time?"}}
    B -->|yes| C{{"Is a beam secure? (P3 only)"}}
    B -->|no| D{{"Older forecast for the same time?"}}
    D -->|yes| C
    D -->|no| E["Keep best active beam until next measurement"]
    C -->|yes| F["Use best allowed beam"]
    C -->|no| G{{"Is ciphering on?"}}
    G -->|yes| H["P0 beam with ciphered data"]
    G -->|no| I["Pause user data"]
```

## Guardrails in operation

| ID | Danger | Guardrail | Defined in | Tested by | Status |
| --- | --- | --- | --- | --- | --- |
| **SG1** | The model takes an action that nobody checked | Only the beam policy selects, from 64 fixed beams | [ML requirements](ml-requirements.md#learning-task) | Import rule in the [code layout](../src/README.md) | Built |
| **SG2** | The model is too sure of itself | Limits on the stated uncertainty | [ML12, ML13](ml-requirements.md#requirements-for-a-valid-model) | M1.4, M1.5 | Built in part: deviation (M1.4) and [probability](../src/secure_isac/policies/README.md#calibration-of-the-probability) (M1.5) are calibrated. The GRU is not judged yet |
| **SG3** | The forecast arrives too late | Older forecast, or best active beam | [Policy](specs/policy.md#steps-at-each-decision) | CC9 | Built (M1.5) |
| **SG4** | A strong beam exposes the user | Secrecy test before the rate is compared. Data is paused if neither a secure beam nor ciphering exists | [Secrecy test](specs/policy.md#secrecy-test) | CC1, CC15, ML5 | Specified |
| **SG5** | Sensing data is old, wrong, or belongs to another vehicle | Trust gate. If it rejects, the output equals P1 | [Trust gate](specs/sensing.md#tracking-and-trust-gate) | CC3, CC4, CC5, ML14 | Specified |
| **SG6** | Sensing or SRS is forged | Comparison of angle and track | [CC6](use-cases.md#corner-cases) | M4.7 | Planned for v2.0 |
| **SG7** | The site differs from the training data | Calibration check, and return to P0 | [CC13](use-cases.md#corner-cases) | M2.3 | Planned for v1.1 |
| **SG8** | Model file or data was changed | Fixed versions, checksums, and `safetensors` only | [Security architecture](architecture.md#security-architecture) | R1.3 | Built in part: checksums of data and weights (M1.4) |
| **SG9** | Positions or beam records reveal a person's path | Simulated users only. Records are deleted after the evaluation | [Exposure](signalling.md#exposure-of-beam-signalling) | UC8 in v2.0 | Proposed |
| **SG10** | The output is not a number, or outside its range | Reject the forecast, use a reason code `INVALID`, and treat it like a late one | [Model guardrails](specs/policy.md#model-guardrails) | CC17 | Built (M1.5) |
| **SG11** | The model becomes worse during operation | Compare each forecast with the next measurement, and return to P0 if the error leaves the limits of ML12 | [Model guardrails](specs/policy.md#model-guardrails) | CC18 | Built (M1.5). The window is not checked yet |
| **SG12** | A person must be able to stop the AI | One setting returns all users to P0 at the next measurement, without a model | [Model guardrails](specs/policy.md#model-guardrails) | CC19 | Built (M1.5) |

SG10 to SG12 were added by [decision D21](decisions/README.md). The window of SG11 is a starting value, to be checked on validation data.

## Guardrails in development

| Danger | Guardrail | Where |
| --- | --- | --- |
| An AI agent changes limits, tests, or results to look better | Fixed rules, and a limit of 20 training configurations per work item | [AGENTS](../AGENTS.md#rules-for-honest-results) |
| An AI agent acts without permission | List of actions that need the owner first | [AGENTS](../AGENTS.md#stop-and-ask-the-owner) |
| A model looks good because it saw the answer | No future data, no shared trajectories, and one test run per frozen model | [ML7, ML8](ml-requirements.md#requirements-for-a-valid-model) |
| Secrets or unsafe code enter the repository | Automatic checks on every change | [CI pipeline](../tools/README.md) |
| Failures are hidden | Every run is logged, and rejected hypotheses are published | [Roadmap](roadmap.md#release-strategy) |

## What is not covered

- **No live network.** All guardrails are tested in simulation only. They are no approval for use in a real network.
- **Human exposure to radio waves** is not studied. The model does not change the power, but a real product needs its own exposure check.
- **Guardrails do not prevent all secrecy outages.** The limit is statistical, and it has known [limitations](limitations.md#list-of-limitations) (L16 to L19).
- **No legal assessment** of AI or privacy rules has been made.
- **New weights in v2.0** (M4.5) need their own limits, because the beam is then no longer one of 64 fixed beams.
