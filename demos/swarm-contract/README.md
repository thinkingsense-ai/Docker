# Swarm contract (slice 0)

The first slice of the ABBA for CyberSecurity Risk plan: the rules every step of a workflow must meet, written as code with tests. Pure Python
standard library. No model, no Server, no network.

```
python3 -m unittest discover -s demos/swarm-contract/tests
```

| File | What it does |
|---|---|
| `contract.py` | `validate_definition(defn)` returns every reason a workflow may not load. Checks each step declares all eleven fields and the six rules: hand off to the next step only, read as the owner, cite or it does not count, rules gate and models propose, fail closed, nothing leaves the system. |
| `envelope.py` | The envelope every step returns, the digest an approver is bound to, `drop_uncited` (an uncited claim is dropped, never softened), and `next_step`, which holds the run on anything but `ok`. |
| `edition.py` | The free-edition cap: workflows a customer builds (straw man 3), open runs (straw man 5), shipped workflows not counted, an unreadable edition treated as free, write-back dry run only. |
| `critic_gold.json`, `critic_score.py` | The Critic's planted-error gold set (15 cases) and a scorer for it. The Critic is a model, so its verdicts come in as data. |
| `definitions/external-signal-review.json` | The eight-step external-signal review, as a draft. It loads. |

## What is decided in the code

- **A rules gate must sit after the last model step, or the person step must name the gate it re-runs.** The specification puts the Judge before the Draft
  step, so the last model step comes after it. The person step therefore carries `rechecks_gate: "judge"`: the workflow re-runs the Judge when the person
  acts, as the specification says ("The workflow re-runs the Judge itself at the gate").
- **`draft` and `ready`.** A draft may leave model ids, prompt hashes and rules versions unset. A ready workflow may not. The shipped definition is a draft
  because none of its steps exists yet.
- **A Critic catch is any verdict but `supported`.** `unclear` keeps a finding out of the proposal's wording as much as `unsupported` does.
  The false-flag rate is reported, not gated.

## Not here

- The agents themselves, the Server wiring and the case page (slices 1 and 2).
- Any enforcement on the Server. The cap here is the validator's half; the Server must enforce it too (ask 4 in Server#269).
- Measured bars. The bars in the definition are the proposals from the specification, to agree with Leo.
