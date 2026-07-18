# Tendermint BFT Simulator

**A from-scratch, readable model of Tendermint / CometBFT consensus: propose -> prevote -> precommit, +2/3 quorums, value locking, and instant finality while Byzantine f < n/3.**

## What this is

Tendermint (the engine behind CometBFT, the Cosmos SDK, and dozens of app-chains) is a
**Byzantine-fault-tolerant (BFT) state-machine-replication** protocol. Unlike Nakamoto/PoW
consensus, where a block is only ever *probabilistically* final, Tendermint gives **instant,
deterministic finality**: once a block is committed it can never be reverted, as long as fewer
than one third of the validators are Byzantine (malicious or buggy). This repo is a small,
dependency-free simulator that implements the actual round structure and the **locking** safety
mechanism, then demonstrates all three regimes: an all-honest commit, tolerance of `f` faults,
and what breaks when more than `1/3` of the validators are faulty.

## How it works

A single block **height** is agreed over one or more numbered **rounds**. Each round has three
steps and a deterministic proposer (round-robin here):

1. **PROPOSE** - the round's proposer broadcasts a candidate block. If it is already *locked* on
   a value (see below) it must re-propose that value, tagged with the round in which it locked.
2. **PREVOTE** - every validator broadcasts a prevote. An honest validator prevotes the proposed
   value *only if* it is not locked, is locked on that same value, or the proposal is justified by
   a `valid_round` no older than its lock; otherwise it prevotes `nil`.
3. **PRECOMMIT** - if a validator observes a **+2/3 quorum** of prevotes for a value, it **locks**
   on that value (records `locked_value`, `locked_round`) and precommits it; otherwise it
   precommits `nil`.

**Commit / finality:** the instant a validator sees a **+2/3 quorum of precommits** for a value,
it **commits** it. That decision is final and never revisited.

**Why f < n/3 is the exact threshold.** A +2/3 quorum has `floor(2n/3)+1` validators (`= 2f+1`
when `n = 3f+1`). Any two such quorums must overlap in at least one *correct* validator, so two
different values can never both gather a precommit quorum -> **safety**. The locking rule extends
this guarantee across rounds: a correct node that helped commit `v` stays locked on `v` and will
not prevote a conflicting value later. With `f >= n/3` both guarantees collapse: `2f+1` honest
validators no longer exist (liveness stalls), and an equivocating adversary can feed two honest
nodes two different "quorums", making them commit different blocks (safety break). This simulator
reproduces both failures directly.

## Features

- Faithful three-step round state machine (propose / prevote / precommit) with round advancement.
- The real Tendermint **locking rule** (`locked_value` / `locked_round`, `valid_round`
  justification) implemented and unit-tested for the fresh, matching, stale, and safe-unlock cases.
- **Per-validator message views**, so Byzantine **equivocation** (sending different votes to
  different peers) is modelled honestly - not just a global vote tally.
- Four Byzantine behaviours: `honest`, `nil` (withhold), `silent`, and `equivocate`.
- Five demo scenarios: all-honest commit, `f`-fault tolerance, `>1/3` liveness stall, `>1/3`
  equivocation safety break, and a focused walk-through of the locking rule.
- `+2/3` quorum math (`floor(2n/3)+1`) verified for `n = 3, 4, 7, 10`.
- Zero external dependencies; pure Python standard library; ASCII-only console output.

## Tech stack

- **Python 3.8+** - standard library only (`collections.Counter`, `argparse`). No third-party
  packages, no `requirements.txt` needed.

## Installation

```bash
git clone https://github.com/arpitgupta369/tendermint-bft-simulator.git
cd tendermint-bft-simulator
python --version   # 3.8 or newer
# no dependencies to install
```

## Usage

Run all demonstration scenarios:

```bash
python tendermint.py --demo
```

Expected output (abridged):

```text
========================================================================
Scenario 2: n=4, 1 Byzantine votes nil  (f=1 <= f_max=1)  -> still commits
========================================================================
  Round 0  (proposer = v0)
    v0 proposes 'BLOCK-H1' (valid_round=-1)
    v0: locked 'BLOCK-H1'@r0 precommit='BLOCK-H1' COMMIT 'BLOCK-H1'
    v1: locked 'BLOCK-H1'@r0 precommit='BLOCK-H1' COMMIT 'BLOCK-H1'
    v2: locked 'BLOCK-H1'@r0 precommit='BLOCK-H1' COMMIT 'BLOCK-H1'
  => committed=True  value='BLOCK-H1'

========================================================================
Scenario 3: n=4, 2 Byzantine stay silent  (f=2 > f_max=1)  -> CANNOT commit
========================================================================
  ...
  => committed=False  (network stalls: honest 2 < quorum 3)

========================================================================
Scenario 4: n=4, 2 Byzantine EQUIVOCATE  (f=2 > f_max=1)  -> SAFETY BREAK
========================================================================
  Round 0  (proposer = v0 [BYZ])
    v0 EQUIVOCATES: proposes 'A' to even peers, 'B' to odd
    v2: locked 'A'@r0      precommit='A'       COMMIT 'A'
    v3: locked 'B'@r0      precommit='B'       COMMIT 'B'
  => decisions={2: 'A', 3: 'B'}
  => safety_violated=True  (honest nodes committed DIFFERENT blocks!)
```

Run the correctness test suite:

```bash
python test_consensus.py
```

Expected output (abridged):

```text
test_liveness_stall (__main__.TestByzantineOverThreshold...) ... ok
test_safety_break_equivocation (__main__.TestByzantineOverThreshold...) ... ok
test_all_honest_commits_round_zero (__main__.TestCommit...) ... ok
...
----------------------------------------------------------------------
Ran 13 tests in 0.005s

OK
```

## Project structure

```text
tendermint-bft-simulator/
|-- tendermint.py        # core: Validator state machine + Network simulator + --demo
|-- test_consensus.py    # 13 unittest checks: quorum math, commit, locking, BFT failures
|-- README.md
|-- LICENSE              # MIT
`-- .gitignore
```

## Simplifications (read before drawing conclusions)

This is a **teaching model**, deliberately smaller than CometBFT:

- **Synchronous rounds.** Messages are delivered in lock-step phases; there is no wall-clock time,
  no network delay, no propose/prevote/precommit **timeouts**, and no real gossip layer. Real
  Tendermint's liveness argument depends on those timeouts and partial synchrony.
- **No cryptography.** A "vote" is just `(sender, value)` - there are no signatures, so
  equivocation is not cryptographically attributable here. Real Tendermint signs every vote,
  which is what makes double-signing slashable evidence.
- **Single height.** The simulator decides one block; it does not chain heights or persist state.
- **Small validator sets** (`n = 4, 7, 10`) with equal voting power, chosen so the `n = 3f+1`
  arithmetic is easy to follow. CometBFT uses weighted stake and much larger sets.

The **demonstrated pipeline is correct**: quorum intersection, locking, instant finality, and the
`f < n/3` boundary all behave exactly as in the protocol - that is the point of the model.

## Security / Educational disclaimer

This project is an **educational / reference implementation for learning how BFT consensus works**.
It is **NOT audited, NOT constant-time, NOT hardened, and NOT suitable for production or for
securing real funds or real networks.** It omits cryptographic vote signing, real networking,
timeouts, and many liveness/edge-case rules of the full protocol. The Byzantine-attack scenarios
(silent, nil, equivocation) are included **for authorized security research and education ONLY**,
to illustrate why the `f < n/3` bound exists. Do not deploy this code, and do not treat its
simplified parameters as security guarantees.

---

Built by **Arpit Gupta** - [GitHub](https://github.com/arpitgupta369) . [LinkedIn](https://linkedin.com/in/arpit-gupta-060b302a7/)
