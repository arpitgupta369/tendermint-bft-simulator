#!/usr/bin/env python3
"""
tendermint.py
Educational simulator of the Tendermint / CometBFT BFT consensus algorithm.

A single block *height* is decided over one or more *rounds*. Every round has
three steps -- PROPOSE, PREVOTE, PRECOMMIT -- and a value becomes *committed*
(final and irreversible: "instant finality") the moment a validator observes a
+2/3 quorum of PRECOMMITs for it. Safety and liveness hold as long as the number
of Byzantine validators f satisfies f < n/3, i.e. n >= 3f + 1.

This is a TEACHING model, not CometBFT:
  * Rounds run synchronously; we do not model wall-clock time, network delay,
    timeouts or real gossip. Honest validators deliver each message to everyone.
  * Byzantine validators may stay silent, vote nil, or EQUIVOCATE -- send
    conflicting messages to different peers -- which is exactly how a > 1/3
    adversary breaks the protocol (either stalling it or splitting agreement).
  * Cryptographic signatures are omitted; a "vote" is just (sender, value).
    Real Tendermint signs every vote so equivocation is publicly attributable.

See README.md for the full explanation. Uses the Python standard library only.
"""
from __future__ import annotations
from collections import Counter
import argparse

NIL = None  # the special 'nil' vote -> "I vote for no value this round"


def quorum_size(n: int) -> int:
    """Size of a +2/3 quorum: strictly more than two thirds of n validators.
    For the canonical n = 3f + 1 this equals 2f + 1. Two such quorums always
    overlap in at least one *correct* validator, which is what makes the
    protocol safe when f < n/3."""
    return 2 * n // 3 + 1


class Validator:
    """One participant's local state. Byzantine nodes ignore these rules; the
    Network object generates their (possibly conflicting) messages instead."""

    def __init__(self, vid, byzantine=False):
        self.vid = vid
        self.byzantine = byzantine
        # --- locking: Tendermint's core safety mechanism ---
        self.locked_value = NIL    # value we precommitted and must defend
        self.locked_round = -1
        # --- valid value: latest value we saw reach a +2/3 PREVOTE quorum ---
        self.valid_value = NIL
        self.valid_round = -1
        # --- decision for this height; once committed it never changes ---
        self.decision = NIL
        self.decided_round = -1

    # ---- PROPOSE step: how an honest node reacts to a proposal ----------
    def honest_prevote(self, proposal, proposal_round):
        """Value this honest validator PREVOTEs given the proposal it received.
        `proposal` is a value or NIL (nothing / invalid); `proposal_round` is the
        proposal's valid-round (-1 for a fresh block).

        Rules (Tendermint paper, propose step, lines 22-33):
          * no valid proposal                -> prevote NIL
          * fresh proposal (vr == -1)        -> prevote it iff we are not locked,
                                                or locked on the same value
          * proposal justified by valid round vr -> prevote it iff our lock is no
                                                newer than vr, or locks the same value
        The locking rule is what stops a correct node from prevoting a conflicting
        value after it has already helped commit one -- preserving agreement."""
        if proposal is NIL:
            return NIL
        if proposal_round == -1:
            if self.locked_round == -1 or self.locked_value == proposal:
                return proposal
            return NIL
        if self.locked_round <= proposal_round or self.locked_value == proposal:
            return proposal
        return NIL

    # ---- PREVOTE step: tally prevotes, maybe LOCK, choose precommit -----
    def process_prevotes(self, rnd, view, quorum):
        """Tally the PREVOTEs this validator received (`view`: sender -> value).
        On a +2/3 quorum for some value: LOCK on it and PRECOMMIT it.
        Otherwise PRECOMMIT nil (nil reached quorum, or a timeout)."""
        counts = Counter(v for v in view.values() if v is not NIL)
        for value, cnt in counts.items():
            if cnt >= quorum:
                self.locked_value = value
                self.locked_round = rnd
                self.valid_value = value
                self.valid_round = rnd
                return value
        return NIL

    # ---- PRECOMMIT step: tally precommits, maybe COMMIT -----------------
    def process_precommits(self, rnd, view, quorum):
        """A +2/3 quorum of PRECOMMITs for a value -> commit it (final)."""
        counts = Counter(v for v in view.values() if v is not NIL)
        for value, cnt in counts.items():
            if cnt >= quorum and self.decision is NIL:
                self.decision = value
                self.decided_round = rnd
                return value
        return NIL


class Network:
    """Drives all validators through synchronous rounds and delivers messages.
    `behavior` controls how Byzantine validators misbehave:
      'honest'     -> nobody is Byzantine
      'nil'        -> Byzantine nodes always vote nil (withhold support)
      'silent'     -> Byzantine nodes send nothing at all
      'equivocate' -> Byzantine nodes send value 'A' to even peers and 'B' to
                      odd peers, trying to split the honest set."""

    def __init__(self, n, byzantine_ids=(), behavior='honest', max_rounds=6):
        self.n = n
        self.quorum = quorum_size(n)
        self.f_max = (n - 1) // 3          # max Byzantine nodes still tolerable
        self.behavior = behavior
        self.max_rounds = max_rounds
        byz = set(byzantine_ids)
        self.validators = [Validator(i, i in byz) for i in range(n)]
        self.block = 'BLOCK-H1'            # the honest block proposed this height

    def honest(self):
        return [v for v in self.validators if not v.byzantine]

    def proposer_for(self, rnd):
        return self.validators[rnd % self.n]

    # ---- Byzantine message generator (used for both vote phases) --------
    def _byz_vote(self, v, view):
        if self.behavior == 'silent':
            return                                       # send nothing
        if self.behavior == 'nil':
            for obs in self.validators:
                view[obs.vid][v.vid] = NIL
            return
        if self.behavior == 'equivocate':                # split the network
            for obs in self.validators:
                view[obs.vid][v.vid] = 'A' if obs.vid % 2 == 0 else 'B'

    # ---- one full round -------------------------------------------------
    def run_round(self, rnd, log):
        q = self.quorum
        proposer = self.proposer_for(rnd)
        log.append("  Round %d  (proposer = v%d%s)" %
                   (rnd, proposer.vid, " [BYZ]" if proposer.byzantine else ""))

        # -------- PROPOSE --------
        proposal_view = {}    # observer id -> (value, valid_round)
        if proposer.byzantine and self.behavior == 'equivocate':
            for v in self.validators:
                proposal_view[v.vid] = ('A' if v.vid % 2 == 0 else 'B', -1)
            log.append("    v%d EQUIVOCATES: proposes 'A' to even peers, 'B' to odd"
                       % proposer.vid)
        elif proposer.byzantine and self.behavior in ('silent', 'nil'):
            for v in self.validators:
                proposal_view[v.vid] = (NIL, -1)
            log.append("    v%d (Byzantine) sends no valid proposal" % proposer.vid)
        else:
            if proposer.locked_round >= 0:               # must re-propose our lock
                pv, pvr = proposer.valid_value, proposer.valid_round
            else:
                pv, pvr = self.block, -1
            for v in self.validators:
                proposal_view[v.vid] = (pv, pvr)
            log.append("    v%d proposes %r (valid_round=%d)" % (proposer.vid, pv, pvr))

        # -------- PREVOTE --------
        prevote_view = {v.vid: {} for v in self.validators}
        for v in self.validators:
            if v.byzantine:
                self._byz_vote(v, prevote_view)
            else:
                pv, pvr = proposal_view[v.vid]
                vote = v.honest_prevote(pv, pvr)
                for obs in self.validators:              # honest -> broadcast
                    prevote_view[obs.vid][v.vid] = vote

        precommit_out = {}
        for v in self.honest():                          # tally own view -> precommit
            precommit_out[v.vid] = v.process_prevotes(rnd, prevote_view[v.vid], q)

        # -------- PRECOMMIT --------
        precommit_view = {v.vid: {} for v in self.validators}
        for v in self.validators:
            if v.byzantine:
                self._byz_vote(v, precommit_view)
            else:
                vote = precommit_out[v.vid]
                for obs in self.validators:
                    precommit_view[obs.vid][v.vid] = vote

        for v in self.honest():                          # tally own view -> commit?
            v.process_precommits(rnd, precommit_view[v.vid], q)

        # -------- per-round report --------
        for v in self.honest():
            lock = ("locked %r@r%d" % (v.locked_value, v.locked_round)
                    if v.locked_round >= 0 else "unlocked")
            dec = ("COMMIT %r" % v.decision) if v.decision is not NIL else "-"
            log.append("    v%d: %-18s precommit=%-9r %s"
                       % (v.vid, lock, precommit_out[v.vid], dec))

    # ---- run the height until committed / split / rounds exhausted ------
    def run(self, verbose=True):
        log = []
        for rnd in range(self.max_rounds):
            self.run_round(rnd, log)
            if self._all_committed() or self._safety_violated():
                break
        if verbose:
            print("\n".join(log))
        return self.summary()

    def _all_committed(self):
        return all(v.decision is not NIL for v in self.honest())

    def _safety_violated(self):
        vals = {v.decision for v in self.honest() if v.decision is not NIL}
        return len(vals) > 1

    def summary(self):
        decisions = {v.vid: v.decision for v in self.honest()}
        decided = {d for d in decisions.values() if d is not NIL}
        return {
            'n': self.n,
            'quorum': self.quorum,
            'f_max': self.f_max,
            'byzantine': sorted(v.vid for v in self.validators if v.byzantine),
            'decisions': decisions,
            'committed': self._all_committed() and len(decided) == 1,
            'safety_violated': self._safety_violated(),
            'agreed_value': next(iter(decided)) if len(decided) == 1 else None,
        }


# ------------------------------------------------------------------ demo ----
def _banner(title):
    print("=" * 72)
    print(title)
    print("=" * 72)


def demo():
    # 1 -- all honest: commits immediately in round 0
    _banner("Scenario 1: n=4, 0 Byzantine  (f_max=1)  -> commits in round 0")
    r = Network(4, byzantine_ids=(), behavior='honest').run()
    print("  => committed=%s  value=%r\n" % (r['committed'], r['agreed_value']))

    # 2 -- f Byzantine tolerated: 1 <= f_max, honest 2f+1 still form a quorum
    _banner("Scenario 2: n=4, 1 Byzantine votes nil  (f=1 <= f_max=1)  -> still commits")
    r = Network(4, byzantine_ids=(3,), behavior='nil').run()
    print("  => committed=%s  value=%r\n" % (r['committed'], r['agreed_value']))

    # 3 -- > 1/3 faulty, LIVENESS failure: no +2/3 quorum is reachable
    _banner("Scenario 3: n=4, 2 Byzantine stay silent  (f=2 > f_max=1)  -> CANNOT commit")
    r = Network(4, byzantine_ids=(2, 3), behavior='silent', max_rounds=3).run()
    print("  => committed=%s  (network stalls: honest 2 < quorum 3)\n" % r['committed'])

    # 4 -- > 1/3 faulty, SAFETY failure: equivocation splits the honest nodes
    _banner("Scenario 4: n=4, 2 Byzantine EQUIVOCATE  (f=2 > f_max=1)  -> SAFETY BREAK")
    r = Network(4, byzantine_ids=(0, 1), behavior='equivocate', max_rounds=1).run()
    print("  => decisions=%s" % r['decisions'])
    print("  => safety_violated=%s  (honest nodes committed DIFFERENT blocks!)\n"
          % r['safety_violated'])

    # 5 -- the locking rule keeps a correct node consistent across rounds
    _banner("Scenario 5: the LOCKING rule protects a validator across rounds")
    v = Validator(0)
    v.locked_value, v.locked_round = 'X', 1
    v.valid_value, v.valid_round = 'X', 1
    print("  v0 is locked on 'X' at round 1.")
    print("  fresh proposal 'Y'  (vr=-1) -> prevote %r  (refuses to abandon lock)"
          % v.honest_prevote('Y', -1))
    print("  proposal 'X'        (vr=-1) -> prevote %r  (matches the lock)"
          % v.honest_prevote('X', -1))
    print("  proposal 'Y' w/ valid_round 0 (< lock) -> prevote %r  (stale, refused)"
          % v.honest_prevote('Y', 0))
    print("  proposal 'Y' w/ valid_round 2 (>= lock) -> prevote %r  (safe to unlock)"
          % v.honest_prevote('Y', 2))
    print()


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description="Tendermint / CometBFT BFT consensus simulator")
    ap.add_argument('--demo', action='store_true', help="run all demonstration scenarios")
    args = ap.parse_args()
    if args.demo:
        demo()
    else:
        ap.print_help()
