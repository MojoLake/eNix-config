import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import tutor


def assessment(verdict, hint=""):
    return {"verdict": verdict, "feedback": "Specific feedback.", "hint": hint,
            "misconception": "" if verdict == "correct" else "Missed a dependency."}


class FakeEvaluator:
    def __init__(self, results):
        self.results = iter(results)
        self.offline = False
        self.calls = 0

    def assess(self, exercise, recent, prior_answers=None):
        self.calls += 1
        if self.offline:
            return None
        result = next(self.results)
        if isinstance(result, Exception):
            raise result
        return result


class TutorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = tutor.Store(Path(self.tmp.name))
        self.curriculum = json.loads((tutor.HERE / "curriculum.json").read_text())
        self.state = self.store.load()
        self.state["active"] = tutor.new_session(self.state, self.curriculum)
        self.store.save(self.state)

    def run_task(self, task, answers, results):
        answers = iter(answers)
        output = []
        evaluator = FakeEvaluator(results)
        tutor.run_task(task, self.state, self.store, evaluator, lambda: next(answers), output.append)
        return output, evaluator

    def test_independent_transfer_advances_without_repeating_known_question(self):
        for task in self.state["active"]["tasks"]:
            self.run_task(task, ["A fully reasoned answer"], [assessment("correct")])
        completed, log = tutor.finish(self.state, self.store)
        self.assertTrue(completed["advanced"])
        self.assertTrue(log.exists())
        state = self.store.load()
        self.assertEqual(state["cursor"], 1)
        self.assertIsNone(state["active"])
        next_session = tutor.new_session(state, self.curriculum)
        self.assertEqual(next_session["tasks"][0]["concept"], "batching")
        self.assertEqual([t["kind"] for t in next_session["tasks"]], ["main", "transfer"])
        self.assertEqual(next_session["lesson"], "batching")

    def test_hint_then_correct_is_not_independent(self):
        task = self.state["active"]["tasks"][-1]
        self.run_task(task, ["wrong", "/hint", "corrected"],
                      [assessment("partial", "Think about causal dependence."), assessment("correct")])
        self.assertTrue(task["done"])
        self.assertTrue(task["assisted"])
        self.assertFalse(task["independent"])

    def test_correct_after_clarification_advances_but_stays_assisted(self):
        for task in self.state["active"]["tasks"]:
            self.run_task(task, ["initial reasoning", "clarified reasoning"],
                          [assessment("partial", "Clarify the dependency."), assessment("correct")])
        completed, _ = tutor.finish(self.state, self.store)
        self.assertTrue(completed["advanced"])
        self.assertEqual(self.state["cursor"], 1)
        self.assertTrue(all(e["understood"] and not e["independent"]
                            for e in self.state["recent"][-1]["evidence"]))
        self.assertEqual([t["kind"] for t in tutor.new_session(self.state, self.curriculum)["tasks"]],
                         ["main", "transfer"])

    def test_skip_replaces_and_saves_without_completing_or_evaluating(self):
        exercise = self.state["active"]["tasks"][0]
        original = copy.deepcopy(exercise)
        answers = iter(["/skip"])
        def read():
            try:
                return next(answers)
            except StopIteration:
                raise KeyboardInterrupt
        evaluator = FakeEvaluator([])
        with self.assertRaises(KeyboardInterrupt):
            tutor.run_task(exercise, self.state, self.store, evaluator, read, lambda _: None)
        saved = self.store.load()
        replacement = saved["active"]["tasks"][0]
        self.assertNotEqual(replacement["question"], original["question"])
        self.assertEqual(replacement["kind"], original["kind"])
        self.assertEqual(replacement["concept"], original["concept"])
        self.assertFalse(replacement["done"])
        self.assertFalse(replacement["independent"])
        self.assertEqual(evaluator.calls, 0)
        self.assertEqual(saved["cursor"], 0)
        self.assertEqual(saved["concepts"], {})
        self.assertEqual(saved["active"]["skipped_tasks"][0]["question"], original["question"])
        with self.assertRaises(ValueError):
            tutor.finish(saved, self.store)
        self.run_task(exercise, ["answer to replacement"], [assessment("correct")])
        self.assertTrue(exercise["done"])

    def test_skipping_every_question_never_completes_session(self):
        for exercise in self.state["active"]["tasks"]:
            output = []
            tutor.replace_question(exercise, self.state, self.store, self.curriculum, output.append)
            replacement = copy.deepcopy(exercise)
            for _ in range(5):
                tutor.replace_question(exercise, self.state, self.store, self.curriculum, output.append)
            self.assertEqual(exercise, replacement)
            self.assertTrue(any("No unused alternative" in line for line in output))
        self.assertFalse(any(t["done"] for t in self.state["active"]["tasks"]))
        with self.assertRaises(ValueError):
            tutor.finish(self.state, self.store)

    def test_correct_alternative_explanation_is_not_reasked_on_retry(self):
        main, transfer = self.state["active"]["tasks"]
        self.run_task(main, ["/skip", "reasoned alternative answer"], [assessment("correct")])
        self.run_task(transfer, ["attempt", "reflection"], [None])
        tutor.finish(self.state, self.store)
        # Simulate this topic returning later in the rotation.
        with patch.object(tutor, "next_lesson", return_value=self.curriculum["lessons"][0]):
            retry = tutor.new_session(self.state, self.curriculum)
        self.assertEqual([item["kind"] for item in retry["tasks"]], ["transfer"])

    def test_skip_after_feedback_or_reveal_preserves_attempts_and_requires_new_answer(self):
        for revealed in (False, True):
            with self.subTest(revealed=revealed):
                self.state["active"] = tutor.new_session(self.state, self.curriculum)
                exercise = self.state["active"]["tasks"][0]
                exercise.update(assisted=True, revealed=revealed, attempts=[
                    {"answer": "old reasoning", "assessment": assessment("partial")}])
                self.run_task(exercise, ["/skip", "new attempt", "new reflection"], [None])
                skipped = self.state["active"]["skipped_tasks"][-1]
                self.assertEqual(skipped["attempts"][0]["answer"], "old reasoning")
                self.assertEqual(exercise["attempts"][0]["answer"], "new attempt")
                self.assertTrue(exercise["done"])
                self.assertFalse(tutor.understood(exercise))
                self.assertFalse(exercise["independent"])

    def test_retry_rotates_problem_and_does_not_rotate_again_on_resume(self):
        for exercise in self.state["active"]["tasks"]:
            self.run_task(exercise, ["attempt", "reflection"], [None])
        original = self.state["active"]["tasks"][-1]["question"]
        tutor.finish(self.state, self.store)
        # Simulate this topic returning later in the rotation.
        with patch.object(tutor, "next_lesson", return_value=self.curriculum["lessons"][0]):
            retry = tutor.new_session(self.state, self.curriculum)
        self.assertNotEqual(retry["tasks"][-1]["question"], original)
        before = copy.deepcopy(retry)
        self.assertFalse(tutor.rotate_repeated_questions(self.state, retry, self.curriculum))
        self.assertEqual(retry, before)

    def test_old_untouched_retry_rotates_but_pending_answer_is_preserved(self):
        for exercise in self.state["active"]["tasks"]:
            self.run_task(exercise, ["attempt", "reflection"], [None])
        tutor.finish(self.state, self.store)
        session = {"tasks": [tutor.task(self.curriculum["lessons"][0], "transfer")]}
        original = copy.deepcopy(session)
        self.assertTrue(tutor.rotate_repeated_questions(self.state, session, self.curriculum))
        original["tasks"][0]["attempts"] = [{"answer": "saved answer", "assessment": "pending"}]
        before = copy.deepcopy(original)
        self.assertFalse(tutor.rotate_repeated_questions(self.state, original, self.curriculum))
        self.assertEqual(original, before)

    def test_retry_practices_transfer_without_reasking_correct_explanation(self):
        main, transfer = self.state["active"]["tasks"]
        self.run_task(main, ["reasoned answer"], [assessment("correct")])
        self.run_task(transfer, ["attempt", "reflection"], [None])
        tutor.finish(self.state, self.store)
        self.assertEqual(self.state["cursor"], 0)
        # Simulate this topic returning later in the rotation.
        with patch.object(tutor, "next_lesson", return_value=self.curriculum["lessons"][0]):
            retry = tutor.new_session(self.state, self.curriculum)
        self.assertEqual([t["kind"] for t in retry["tasks"]], ["transfer"])
        self.assertEqual(retry["skipped_tasks"][0]["kind"], "main")
        self.state["active"] = retry
        self.run_task(retry["tasks"][0], ["correct transfer"], [assessment("correct")])
        tutor.finish(self.state, self.store)
        next_session = tutor.new_session(self.state, self.curriculum)
        self.assertEqual([t["concept"] for t in next_session["tasks"]], ["batching", "batching"])

    def test_weak_previous_topic_does_not_follow_into_unrelated_session(self):
        main, transfer = self.state["active"]["tasks"]
        self.run_task(main, ["attempt", "reflection"], [None])
        self.run_task(transfer, ["correct application"], [assessment("correct")])
        tutor.finish(self.state, self.store)
        next_session = tutor.new_session(self.state, self.curriculum)
        self.assertEqual([t["kind"] for t in next_session["tasks"]], ["main", "transfer"])
        self.assertEqual(next_session["tasks"][0]["concept"], "batching")
        self.assertFalse(self.state["concepts"]["reuse"]["explanation_understood"])

    def test_old_queued_recall_is_removed_without_touching_evidence(self):
        for task in self.state["active"]["tasks"]:
            self.run_task(task, ["correct answer"], [assessment("correct")])
        tutor.finish(self.state, self.store)
        # Simulate the persisted task list created by the old version.
        self.state["active"] = tutor.new_session(self.state, self.curriculum)
        self.state["active"]["tasks"].insert(0, tutor.task(self.curriculum["lessons"][0], "recall"))
        evidence = copy.deepcopy((self.state["concepts"], self.state["recent"]))
        self.assertTrue(tutor.skip_redundant_questions(self.state, self.state["active"]))
        self.assertFalse(tutor.skip_redundant_questions(self.state, self.state["active"]))
        self.assertEqual((self.state["concepts"], self.state["recent"]), evidence)
        self.assertEqual(self.state["active"]["tasks"][0]["concept"], "batching")
        self.store.save(self.state)
        self.assertEqual(self.store.load()["active"]["tasks"][0]["concept"], "batching")

    def test_migration_keeps_pending_attempts_and_latest_failed_evidence(self):
        exercise = tutor.task(self.curriculum["lessons"][0], "recall")
        self.state["recent"] = [{"lesson": "reuse", "advanced": True,
                                 "evidence": [{"concept": "reuse", "kind": "main", "independent": True}]}]
        session = {"lesson": "shape", "tasks": [exercise]}
        exercise["attempts"] = [{"answer": "saved attempt", "assessment": "pending"}]
        self.assertFalse(tutor.skip_redundant_questions(self.state, session))
        exercise["attempts"] = []
        self.state["recent"].append({"lesson": "shape", "advanced": False,
                                     "evidence": [{"concept": "reuse", "kind": "recall", "independent": False}]})
        self.assertFalse(tutor.skip_redundant_questions(self.state, session))

    def test_evaluator_receives_prior_reasoning_without_reference_answers(self):
        main, transfer = self.state["active"]["tasks"]
        self.run_task(main, ["My causal explanation. Why not cache queries?"], [assessment("correct")])
        captured = []
        class Capture(FakeEvaluator):
            def assess(self, exercise, recent, prior_answers=None):
                captured.extend(prior_answers)
                return assessment("correct")
        tutor.run_task(transfer, self.state, self.store, Capture([]), lambda: "As above, causality.", lambda _: None)
        self.assertEqual(captured[0]["answers"], ["My causal explanation. Why not cache queries?"])
        self.assertNotIn("reference", captured[0])
        self.assertNotIn(transfer["question"], str(captured))

    def test_prior_answer_context_is_bounded(self):
        main, transfer = self.state["active"]["tasks"]
        main["attempts"] = [{"answer": "a" * 6000} for _ in range(5)]
        context = tutor.earlier_answers(self.state["active"], transfer)
        self.assertEqual(sum(len(a) for t in context for a in t["answers"]), 16000)

    def test_two_failed_attempts_reveal_and_reflect_with_bounded_calls(self):
        task = self.state["active"]["tasks"][0]
        _, evaluator = self.run_task(task, ["wrong", "still wrong", "I missed causality."],
                                     [assessment("incorrect"), assessment("partial")])
        self.assertEqual(evaluator.calls, 2)
        self.assertTrue(task["done"])
        self.assertEqual(task["reflection"], "I missed causality.")
        self.assertFalse(task["independent"])

    def test_offline_completes_without_advancing_or_inventing_mastery(self):
        for task in self.state["active"]["tasks"]:
            self.run_task(task, ["my attempt", "my comparison"], [None])
        completed, _ = tutor.finish(self.state, self.store)
        self.assertFalse(completed["advanced"])
        self.assertEqual(self.store.load()["cursor"], 0)
        self.assertEqual(self.state["concepts"]["reuse"]["independent"], 0)

    def test_network_failure_preserves_answer_and_continues_offline(self):
        task = self.state["active"]["tasks"][0]
        output, evaluator = self.run_task(task, ["a real attempt", "self reflection"], [ValueError("bad JSON")])
        self.assertTrue(evaluator.offline)
        self.assertTrue(any("unavailable" in line for line in output))
        self.assertEqual(task["attempts"][0]["answer"], "a real attempt")
        self.assertIsNone(task["attempts"][0]["assessment"])

    def test_cancel_during_evaluation_resumes_pending_answer(self):
        task = self.state["active"]["tasks"][0]
        class Interrupted(FakeEvaluator):
            def assess(self, exercise, recent, prior_answers=None):
                raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            tutor.run_task(task, self.state, self.store, Interrupted([]), lambda: "saved answer", lambda _: None)
        resumed = self.store.load()
        self.assertEqual(resumed["active"]["tasks"][0]["attempts"][0]["assessment"], "pending")
        def no_new_input():
            self.fail("Pending answer should be evaluated without asking again")
        task = resumed["active"]["tasks"][0]
        tutor.run_task(task, resumed, self.store, FakeEvaluator([assessment("correct")]), no_new_input, lambda _: None)
        self.assertTrue(task["independent"])

    def test_resume_after_reveal_does_not_reevaluate(self):
        task = self.state["active"]["tasks"][0]
        task["revealed"] = True
        task["assisted"] = True
        self.store.save(self.state)
        self.run_task(task, ["my reflection"], [])
        self.assertTrue(task["done"])
        self.assertFalse(task["independent"])

    def test_refuses_incomplete_finish_and_preserves_corrupt_state(self):
        with self.assertRaises(ValueError):
            tutor.finish(self.state, self.store)
        self.store.path.write_text("corrupt")
        with self.assertRaises(ValueError):
            self.store.load()
        self.assertEqual(self.store.path.read_text(), "corrupt")

    def test_concurrent_sessions_refused(self):
        with self.store.locked():
            with self.assertRaises(ValueError):
                with tutor.Store(self.store.directory).locked():
                    pass

    def test_invalid_model_output_cannot_grant_credit(self):
        for value in ({}, {"verdict": "correct"}, assessment("pass"), {**assessment("correct"), "extra": "yes"}):
            with self.assertRaises(ValueError):
                tutor.validate_assessment(value)
        self.assertEqual(tutor.clean("hello\x1b[2J\u202eworld"), "hello[2Jworld")

    def test_curriculum_unique_complete_and_numeric_examples(self):
        lessons = self.curriculum["lessons"]
        self.assertEqual(len({item["id"] for item in lessons}), len(lessons))
        for lesson in lessons:
            for field in ("question", "reference", "rubric", "transfer", "transfer_reference", "transfer_rubric", "hints"):
                self.assertTrue(lesson[field])
            for kind in ("main", "recall", "transfer"):
                options = tutor.question_options(tutor.task(lesson, kind), self.curriculum)
                self.assertGreaterEqual(len(options), 2)
                self.assertEqual(len({o["question"] for o in options}), len(options))
                for option in options:
                    for field in ("question", "reference", "rubric", "hints"):
                        self.assertTrue(option[field])
        per_token = 2 * 32 * 8 * 128 * 2
        self.assertEqual(per_token * 4096 / 2**20, 512)
        self.assertEqual(per_token * (1024 + 2048 + 4096) / 2**20, 896)
        self.assertEqual((4 * 2**30) // (6144 * per_token), 5)
        self.assertEqual((512 * 2**20) / (32 * 2**30) * 1000, 15.625)
        # Alternative exercises: independently calculate the stated numeric answers.
        self.assertEqual(2 * 12 * 4 * 64 * 50, 307200)
        self.assertEqual(2 * 6 * 2 * 16 * (20 + 50 + 70), 53760)
        self.assertEqual(2 * 6 * 2 * 16 * (3 * 70 - 140), 26880)
        variant_per_token = 2 * 16 * 4 * 128 * 2
        self.assertEqual(variant_per_token * 2048, 67108864)
        self.assertEqual(variant_per_token * 4096 / 2**20, 128)
        self.assertEqual(variant_per_token * 2 * 8 / 2**10, 512)
        self.assertEqual((256 * 2**20) / (512 * 2**30) * 1000, 0.48828125)
        self.assertEqual((3 * 2**30) // (5120 * per_token), 4)
        self.assertEqual((3 * 256 * 2**20) / (16 * 2**30) * 1000, 46.875)

    def test_preflight_invalid_site_and_old_install_never_runs_sudo(self):
        policy = Path(self.tmp.name) / "policy.json"
        policy.write_text(json.dumps({"sites": {"youtube": []}, "defaultMinutes": 20, "maxMinutes": 30}))
        with patch.object(tutor, "GUARD", policy), patch.object(tutor, "POLICY", policy), patch.object(tutor.subprocess, "run") as run:
            with self.assertRaises(ValueError):
                tutor.preflight("badsite", None)
            run.assert_not_called()
            with self.assertRaises(ValueError):
                tutor.preflight("youtube", 31)
            run.assert_not_called()
            run.return_value.returncode = 1
            with self.assertRaises(ValueError):
                tutor.preflight("youtube", 20)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args[0][0][-1], "capabilities")

    def test_multi_site_preflight_validates_entire_selection_and_installed_capability(self):
        policy = Path(self.tmp.name) / "policy.json"
        policy.write_text(json.dumps({"sites": {"linkedin": [], "x": []}, "defaultMinutes": 20, "maxMinutes": 30}))
        with patch.object(tutor, "GUARD", policy), patch.object(tutor, "POLICY", policy), patch.object(tutor.subprocess, "run") as run:
            for selection in ("linkedin,badsite", "linkedin,", ",x", "x,x", ""):
                with self.subTest(selection=selection), self.assertRaises(ValueError):
                    tutor.preflight(selection, 5)
            run.assert_not_called()
            run.return_value.returncode = 0
            run.return_value.stdout = "tutor-v1\n"
            with self.assertRaisesRegex(ValueError, "multi-site update"):
                tutor.preflight("linkedin,x", 5)
            self.assertEqual(run.call_count, 1)
            run.reset_mock()
            run.return_value.stdout = "tutor-v1 multi-site-v1\n"
            for minutes, expected in ((None, 20), (5, 5)):
                self.assertEqual(tutor.preflight("linkedin,x", minutes), expected)
                run.assert_called_with(["/usr/bin/sudo", str(tutor.GUARD), "check-unlock", "linkedin,x", str(expected)], check=True)

    def test_rotation_and_arithmetic_limit_across_multiple_cycles_and_outcomes(self):
        for outcome in ("correct", "incorrect", None):
            with self.subTest(outcome=outcome):
                state = {"version": 1, "cursor": 0, "concepts": {}, "recent": [], "active": None}
                sessions = []
                for _ in range(120):
                    state["active"] = tutor.new_session(state, self.curriculum)
                    session = state["active"]
                    for exercise in session["tasks"]:
                        exercise.update(done=True, independent=outcome == "correct", attempts=[{
                            "answer": "test reasoning", "assessment": assessment(outcome) if outcome else None}])
                    tutor.finish(state, self.store)
                    # Check real persistence rather than only the in-memory selector.
                    state = self.store.load()
                    sessions.append(session)
                    self.assertLessEqual(sum(s["kv_arithmetic"] for s in sessions[-5:]), 1)
                    if len(sessions) > 1:
                        self.assertNotEqual(session["family"], sessions[-2]["family"])
                    self.assertFalse(any(t["kind"] == "recall" for t in session["tasks"]))
                # All topics, including gaps and arithmetic, eventually return.
                for lesson in self.curriculum["lessons"]:
                    self.assertGreaterEqual(sum(s["lesson"] == lesson["id"] for s in sessions), 2)
                if outcome != "correct":
                    self.assertEqual(state["cursor"], 0)
                    self.assertTrue(all(c["independent"] == 0 for c in state["concepts"].values()))

    def test_old_arithmetic_history_and_recall_trigger_cooldown(self):
        # A session's main topic can be non-arithmetic while its old recall wasn't.
        self.state["recent"] = [{"lesson": "debug", "advanced": False,
                                 "evidence": [{"concept": "capacity", "kind": "recall", "independent": False}]}]
        self.state["active"] = None
        for _ in range(4):
            session = tutor.new_session(self.state, self.curriculum)
            self.assertFalse(session["kv_arithmetic"])
            self.state["active"] = session
            for exercise in session["tasks"]:
                exercise.update(done=True, attempts=[{"answer": "reflection", "assessment": None}])
            tutor.finish(self.state, self.store)
        self.assertFalse(any(h["kv_arithmetic"] for h in tutor.practice_history(self.state, self.curriculum)[-4:]))

    def test_legacy_concepts_outside_eight_summary_window_are_not_unseen(self):
        self.state["concepts"]["reuse"] = {"independent": 3, "assisted": 1}
        self.state["recent"] = [{"lesson": "capacity", "advanced": False, "evidence": []}]
        self.assertEqual(tutor.next_lesson(self.state, self.curriculum)["id"], "batching")
        self.state["recent"].append({"lesson": "batching", "advanced": False, "evidence": []})
        self.assertEqual(tutor.next_lesson(self.state, self.curriculum)["id"], "chunked-prefill")

    def test_upgrade_archives_pending_work_once_without_awarding_credit(self):
        capacity = next(l for l in self.curriculum["lessons"] if l["id"] == "capacity")
        old = copy.deepcopy(self.state["active"])
        old.update(lesson="capacity", title=capacity["title"], curriculum_version=2,
                   tasks=[tutor.task(capacity, "transfer")])
        old["tasks"][0]["attempts"] = [{"answer": "my pending answer", "assessment": "pending"}]
        old["skipped_tasks"] = [{"question": "earlier skipped question"}]
        self.state["active"] = old
        before = copy.deepcopy(self.state)
        self.assertTrue(tutor.prepare_session(self.state, self.store, self.curriculum))
        saved = self.store.load()
        archived = json.loads((self.store.directory / "sessions" / (old["id"] + ".json")).read_text())
        self.assertEqual(archived["tasks"], before["active"]["tasks"])
        self.assertEqual(archived["skipped_tasks"], old["skipped_tasks"])
        self.assertIsNone(archived["completed"])
        self.assertEqual(archived["status"], "deferred")
        self.assertNotIn("advanced", archived)
        self.assertIsNone(saved["active"])
        for key in ("cursor", "concepts", "recent"):
            self.assertEqual(saved[key], before[key])
        self.assertFalse(tutor.prepare_session(saved, self.store, self.curriculum))
        self.assertEqual(tutor.new_session(saved, self.curriculum)["lesson"], "batching")

    def test_new_curriculum_resume_preserves_pending_answer_and_rotation(self):
        exercise = self.state["active"]["tasks"][0]
        exercise["attempts"] = [{"answer": "saved reasoning", "assessment": "pending"}]
        self.store.save(self.state)
        before = copy.deepcopy(self.state)
        self.assertFalse(tutor.prepare_session(self.state, self.store, self.curriculum))
        self.assertEqual(self.state, before)
        self.assertEqual(self.store.load(), before)

    def test_understood_explanation_survives_history_truncation(self):
        for exercise in self.state["active"]["tasks"]:
            self.run_task(exercise, ["reasoned answer"], [assessment("correct")])
        tutor.finish(self.state, self.store)
        self.state["recent"] = []
        with patch.object(tutor, "next_lesson", return_value=self.curriculum["lessons"][0]):
            revisit = tutor.new_session(self.state, self.curriculum)
        self.assertEqual([t["kind"] for t in revisit["tasks"]], ["transfer"])

    def test_new_curriculum_metadata_and_numeric_fixtures(self):
        lessons = self.curriculum["lessons"]
        self.assertEqual(len(lessons), 18)
        self.assertGreaterEqual(len({l["family"] for l in lessons}), 7)
        arithmetic = {l["id"] for l in lessons if l["kv_arithmetic"]}
        self.assertEqual(arithmetic, {"shape", "bytes", "gqa", "bandwidth", "capacity", "offload"})
        for lesson in lessons:
            self.assertTrue(lesson["sources"])
            self.assertIs(type(lesson["kv_arithmetic"]), bool)
        self.assertEqual([140 - 120, 160 - 140], [20, 20])
        self.assertEqual(8 * (10 + 1), 88)
        self.assertEqual(10 + 8, 18)
        self.assertEqual(100 * .9, 90)
        self.assertEqual(140 * .5, 70)

    def test_unlock_requires_completed_study_before_privileged_grant(self):
        for selection in ("youtube", "linkedin,x"):
            with patch.object(tutor.sys, "argv", ["tutor.py", "unlock", selection, "5"]), \
                 patch.object(tutor.sys.stdin, "isatty", return_value=True), \
                 patch.object(tutor.os, "geteuid", return_value=501), \
                 patch.object(tutor, "Store", return_value=self.store), \
                 patch.object(tutor, "preflight", return_value=5), \
                 patch.object(tutor, "study", side_effect=KeyboardInterrupt) as study, \
                 patch.object(tutor.subprocess, "run") as run:
                with self.assertRaises(KeyboardInterrupt):
                    tutor.main()
                run.assert_not_called()
                study.side_effect = None
                tutor.main()
                run.assert_called_once_with(["/usr/bin/sudo", str(tutor.GUARD), "unlock-tutored", selection, "5"], check=True)


if __name__ == "__main__":
    unittest.main()
