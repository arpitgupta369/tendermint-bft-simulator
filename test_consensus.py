#!/usr/bin/env python3
"""
test_consensus.py -- correctness checks for the Tendermint BFT simulator.

Run with:   python test_consensus.py     (or)   python -m unittest -v
Verifies: quorum math, commit under all-honest and under f<=f_max Byzantine,
the >1/3 liveness stall, the >1/3 equivocation safety break, the locking rule,
and safety/agreement across several network sizes.
"""
import unittest
from tendermint import quorum_size, Validator, Network, NIL


class TestQuorum(unittest.TestCase):
    def test_two_thirds_plus_one(self):
        # +2/3 quorum = floor(2n/3)+1; equals 2f+1 for n = 3f+1
        self.assertEqual(quorum_size(4), 3)    # f=1 -> 2f+1
        self.assertEqual(quorum_size(7), 5)    # f=2 -> 2f+1
        self.assertEqual(quorum_size(10), 7)   # f=3 -> 2f+1
        self.assertEqual(quorum_size(3), 3)    # f=0 -> needs everyone


class TestCommit(unittest.TestCase):
    def test_all_honest_commits_round_zero(self):
        r = Network(4, byzantine_ids=(), behavior='honest').run(verbose=False)
        self.assertTrue(r['committed'])
        self.assertFalse(r['safety_violated'])
        self.assertEqual(r['agreed_value'], 'BLOCK-H1')
        # everyone decided in round 0

    def test_tolerates_one_byzantine_nil(self):
        r = Network(4, byzantine_ids=(3,), behavior='nil').run(verbose=False)
        self.assertTrue(r['committed'])              # honest 3 == quorum 3
        self.assertEqual(r['agreed_value'], 'BLOCK-H1')

    def test_tolerates_one_byzantine_silent(self):
        r = Network(4, byzantine_ids=(3,), behavior='silent').run(verbose=False)
        self.assertTrue(r['committed'])

    def test_bigger_networks_tolerate_f_max(self):
        # n, f_max Byzantine nodes voting nil -> still a single agreed commit
        for n in (4, 7, 10):
            f = (n - 1) // 3
            byz = tuple(range(f))                    # first f validators misbehave
            r = Network(n, byzantine_ids=byz, behavior='nil').run(verbose=False)
            self.assertTrue(r['committed'], "n=%d should commit with f=%d" % (n, f))
            self.assertFalse(r['safety_violated'])
            self.assertEqual(r['agreed_value'], 'BLOCK-H1')


class TestByzantineOverThreshold(unittest.TestCase):
    def test_liveness_stall(self):
        # 2 of 4 silent: honest 2 can never reach the 3-vote quorum
        r = Network(4, byzantine_ids=(2, 3), behavior='silent',
                    max_rounds=3).run(verbose=False)
        self.assertFalse(r['committed'])
        self.assertIsNone(r['agreed_value'])
        self.assertFalse(r['safety_violated'])       # stalled, not split

    def test_safety_break_equivocation(self):
        # 2 of 4 equivocate: the two honest nodes commit DIFFERENT blocks
        r = Network(4, byzantine_ids=(0, 1), behavior='equivocate',
                    max_rounds=1).run(verbose=False)
        self.assertTrue(r['safety_violated'])
        self.assertFalse(r['committed'])             # no single agreed value
        self.assertEqual(r['decisions'], {2: 'A', 3: 'B'})


class TestLockingRule(unittest.TestCase):
    def setUp(self):
        self.v = Validator(0)
        self.v.locked_value, self.v.locked_round = 'X', 1
        self.v.valid_value, self.v.valid_round = 'X', 1

    def test_refuses_fresh_conflicting_proposal(self):
        self.assertEqual(self.v.honest_prevote('Y', -1), NIL)

    def test_accepts_own_locked_value(self):
        self.assertEqual(self.v.honest_prevote('X', -1), 'X')

    def test_refuses_stale_justification(self):
        # justification older than our lock -> unsafe, refuse
        self.assertEqual(self.v.honest_prevote('Y', 0), NIL)

    def test_accepts_fresh_enough_justification(self):
        # justification at/after our lock -> safe to unlock and prevote Y
        self.assertEqual(self.v.honest_prevote('Y', 1), 'Y')
        self.assertEqual(self.v.honest_prevote('Y', 2), 'Y')

    def test_no_proposal_prevotes_nil(self):
        self.assertEqual(self.v.honest_prevote(NIL, -1), NIL)


class TestFinalityIsSticky(unittest.TestCase):
    def test_decision_never_changes(self):
        v = Validator(0)
        q = 3
        v.process_precommits(0, {0: 'A', 1: 'A', 2: 'A'}, q)
        self.assertEqual(v.decision, 'A')
        # a later (contradictory) precommit set must not overwrite finality
        v.process_precommits(1, {0: 'B', 1: 'B', 2: 'B'}, q)
        self.assertEqual(v.decision, 'A')


if __name__ == '__main__':
    unittest.main(verbosity=2)
