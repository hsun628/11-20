import unittest
from collections import Counter
from types import SimpleNamespace
from unittest.mock import patch

import phase2
import phase3
import phase4
import phase1
from otree.api import WaitPage
from phase4 import (
    basic_source_round_for_prediction,
    eligible_prediction_targets,
    prediction_rounds_p2_for,
)
from reasoning_rounds import (
    draw_balanced_reasoning_schedules,
    validate_reasoning_schedules,
)
from settings import DEBUG


class BalancedReasoningScheduleTests(unittest.TestCase):
    def test_debug_round_counts_cover_all_reasoning_schedules(self):
        expected_basic_rounds = 5 if DEBUG else 15
        expected_no_cycle_rounds = 5 if DEBUG else 10
        self.assertEqual(phase2.C.NUM_ROUNDS, expected_basic_rounds)
        self.assertEqual(phase3.C.NUM_ROUNDS, expected_no_cycle_rounds)
        self.assertEqual(phase4.ai_processing.C.NUM_ROUNDS, 5 if DEBUG else 15)
        self.assertEqual(phase4.C.NUM_ROUNDS, 5 if DEBUG else 15)
        self.assertEqual(
            phase2.C.REASONING_SCHEDULES,
            ((1, 3), (1, 4))
            if DEBUG
            else ((1, 3, 8, 13), (1, 4, 9, 14)),
        )
        self.assertEqual(
            phase3.C.NO_CYCLE_SCHEDULES,
            {'A': (1, 4), 'B': (1, 3)}
            if DEBUG
            else {'A': (1, 4, 7, 10), 'B': (1, 3, 6, 9)},
        )
        self.assertEqual(
            len(phase2.C.REASONING_SCHEDULES[0]),
            len(phase2.C.REASONING_SCHEDULES[1]),
        )
        self.assertEqual(
            len(phase3.C.NO_CYCLE_SCHEDULES["A"]),
            len(phase3.C.NO_CYCLE_SCHEDULES["B"]),
        )
        for schedule in phase2.C.REASONING_SCHEDULES:
            self.assertLessEqual(max(schedule), phase2.C.NUM_ROUNDS)
        self.assertLessEqual(
            max(phase3.C.NO_CYCLE_SCHEDULES["A"]), phase3.C.NUM_ROUNDS
        )
        self.assertLessEqual(
            max(phase3.C.NO_CYCLE_SCHEDULES["B"]), phase3.C.NUM_ROUNDS
        )

    def test_rejects_mismatched_schedule_lengths(self):
        with self.assertRaisesRegex(ValueError, "same number of rounds"):
            validate_reasoning_schedules(
                {"A": (1, 3, 8, 13), "B": (1, 4, 9)},
                15,
            )

    def test_assigns_exactly_half_of_groups_to_each_schedule(self):
        schedule_a = (1, 3, 8, 13)
        schedule_b = (1, 4, 9, 14)

        assignments = draw_balanced_reasoning_schedules(
            6, schedule_a, schedule_b
        )

        self.assertEqual(len(assignments), 6)
        self.assertEqual(Counter(assignments), {schedule_a: 3, schedule_b: 3})

    def test_assigns_odd_group_counts_with_at_most_one_group_difference(self):
        schedule_a = (1, 3)
        schedule_b = (1, 4)

        for num_groups in (1, 3, 5):
            with self.subTest(num_groups=num_groups):
                assignments = draw_balanced_reasoning_schedules(
                    num_groups, schedule_a, schedule_b
                )
                counts = Counter(assignments)

                self.assertEqual(len(assignments), num_groups)
                self.assertLessEqual(
                    abs(counts[schedule_a] - counts[schedule_b]), 1
                )
                self.assertEqual(
                    sorted((counts[schedule_a], counts[schedule_b])),
                    [num_groups // 2, (num_groups + 1) // 2],
                )

    def test_prediction_ordinals_align_across_basic_schedules(self):
        for schedule in (
            [1, 3, 8, 13],
            [1, 4, 9, 14],
        ):
            player = SimpleNamespace(
                participant=SimpleNamespace(
                    vars={"phase2_reasoning_rounds": schedule}
                )
            )
            prediction_rounds = prediction_rounds_p2_for(player)
            self.assertEqual(prediction_rounds, [1, 2, 3, 4])
            self.assertEqual(
                [
                    basic_source_round_for_prediction(player, ordinal)
                    for ordinal in prediction_rounds
                ],
                schedule,
            )


class ReasoningScheduleBarrierTests(unittest.TestCase):
    def test_phase_wait_pages_only_block_the_fixed_pair(self):
        for app_module in (phase2, phase3):
            for wait_page_name in (
                "DecisionWaitPage",
            ):
                wait_page = getattr(app_module, wait_page_name)
                self.assertTrue(issubclass(wait_page, WaitPage))
                self.assertFalse(wait_page.wait_for_all_groups)

    def test_decision_wait_page_is_the_only_round_wait_before_results(self):
        for app_module, end_page_name in (
            (phase2, "Phase2EndWaitPage"),
            (phase3, "Phase3EndWaitPage"),
        ):
            page_sequence = app_module.page_sequence
            decision_wait_index = page_sequence.index(
                app_module.DecisionWaitPage
            )
            results_index = page_sequence.index(app_module.Results)

            self.assertEqual(
                page_sequence.index(app_module.game_with_reason),
                page_sequence.index(app_module.game) + 1,
            )
            self.assertEqual(results_index, decision_wait_index + 1)
            self.assertEqual(
                page_sequence[results_index + 1],
                getattr(app_module, end_page_name),
            )

    def test_part_end_wait_pages_block_all_participants_only_on_final_round(self):
        for app_module, wait_page_name in (
            (phase2, "Phase2EndWaitPage"),
            (phase3, "Phase3EndWaitPage"),
        ):
            wait_page = getattr(app_module, wait_page_name)
            self.assertTrue(issubclass(wait_page, WaitPage))
            self.assertTrue(wait_page.wait_for_all_groups)
            self.assertTrue(
                wait_page.is_displayed(
                    SimpleNamespace(round_number=app_module.C.NUM_ROUNDS)
                )
            )
            self.assertFalse(
                wait_page.is_displayed(SimpleNamespace(round_number=1))
            )

    def test_no_cycle_matching_allows_odd_basic_group_counts_per_schedule(self):
        class FakeGroup:
            def __init__(self, players):
                self.players = players

            def get_players(self):
                return self.players

        class FakeSubsession:
            def __init__(self, players):
                self.round_number = 1
                self.session = SimpleNamespace(vars={})
                self.players_by_id = {
                    player.id_in_subsession: player for player in players
                }
                self.groups = []

            def get_players(self):
                return list(self.players_by_id.values())

            def set_group_matrix(self, group_matrix):
                self.groups = [
                    FakeGroup(
                        [self.players_by_id[player_id] for player_id in member_ids]
                    )
                    for member_ids in group_matrix
                ]

            def get_groups(self):
                return self.groups

        players = []
        for schedule_id, ids in (("A", range(1, 7)), ("B", range(7, 9))):
            for player_id in ids:
                players.append(
                    SimpleNamespace(
                        id_in_subsession=player_id,
                        participant=SimpleNamespace(
                            vars={
                                "phase2_reasoning_schedule_id": schedule_id
                            }
                        ),
                    )
                )
        subsession = FakeSubsession(players)

        def rotate(values):
            values.append(values.pop(0))

        with patch("phase3.random.shuffle", side_effect=rotate):
            phase3.creating_session(subsession)

        self.assertEqual(len(subsession.groups), 4)
        for group in subsession.groups:
            members = group.get_players()
            self.assertEqual(len(members), 2)
            self.assertEqual(
                len({
                    member.participant.vars["phase2_reasoning_schedule_id"]
                    for member in members
                }),
                1,
            )
        self.assertEqual(
            {
                frozenset(player.id_in_subsession for player in group.get_players())
                for group in subsession.groups
            },
            {
                frozenset((2, 3)),
                frozenset((4, 5)),
                frozenset((6, 1)),
                frozenset((7, 8)),
            },
        )


class IndependentPredictionFlowTests(unittest.TestCase):
    def test_phase1_waits_only_after_the_final_results_page(self):
        page_sequence = phase1.page_sequence
        end_wait_page = phase1.Phase1EndWaitPage

        self.assertEqual(
            page_sequence.index(phase1.Results),
            page_sequence.index(phase1.Prediction) + 1,
        )
        self.assertEqual(page_sequence[-1], end_wait_page)
        self.assertTrue(end_wait_page.wait_for_all_groups)
        self.assertTrue(
            end_wait_page.is_displayed(
                SimpleNamespace(round_number=phase1.C.NUM_ROUNDS)
            )
        )
        self.assertFalse(
            end_wait_page.is_displayed(
                SimpleNamespace(round_number=phase1.C.NUM_ROUNDS - 1)
            )
        )
        self.assertEqual(
            [
                page for page in page_sequence
                if issubclass(page, WaitPage)
            ],
            [end_wait_page],
        )

    def test_phase4_prediction_results_and_ai_results_have_no_round_wait(self):
        page_sequence = phase4.page_sequence

        self.assertEqual(
            page_sequence.index(phase4.Results),
            page_sequence.index(phase4.Prediction) + 1,
        )
        self.assertEqual(
            page_sequence.index(phase4.AIResults),
            page_sequence.index(phase4.Results) + 1,
        )
        self.assertEqual(
            [
                page for page in page_sequence
                if issubclass(page, WaitPage)
            ],
            [phase4.PrepareWaitPage],
        )
        self.assertTrue(phase4.PrepareWaitPage.wait_for_all_groups)

    def test_phase1_prediction_result_is_calculated_per_participant(self):
        player = SimpleNamespace(
            round_number=1,
            prediction=phase1.C.Correct_Prediction[0],
        )

        phase1.Prediction.before_next_page(player, False)

        self.assertTrue(player.is_correct)
        self.assertEqual(player.payoff, phase1.C.Prediction_Reward)

    def test_phase4_prediction_result_is_calculated_per_participant(self):
        target = SimpleNamespace(
            id_in_subsession=2,
            participant=SimpleNamespace(
                vars={
                    "phase2_history": [
                        {"round": 1, "winner_type": "Human"}
                    ]
                }
            ),
        )
        player = SimpleNamespace(
            round_number=1,
            tp_id=2,
            source_round=1,
            prediction="A",
            is_flipped=False,
            participant=SimpleNamespace(
                vars={"phase2_reasoning_rounds": [1]}
            ),
            subsession=SimpleNamespace(get_players=lambda: [target]),
            field_maybe_none=lambda name: getattr(player, name),
        )

        phase4.Prediction.before_next_page(player, False)

        self.assertTrue(player.is_correct)
        self.assertEqual(player.payoff, phase4.C.Prediction_Reward)


class RevisedNumberTests(unittest.TestCase):
    def test_change_choice_flag_is_derived_from_revised_number(self):
        class FakePlayer(SimpleNamespace):
            def field_maybe_none(self, field_name):
                return getattr(self, field_name)

        for app_module in (phase2, phase3):
            for revised_num, expected_choice in ((11, True), (15, True), (None, False)):
                with self.subTest(
                    app=app_module.__name__,
                    revised_num=revised_num,
                ):
                    player = FakePlayer(
                        revised_num=revised_num,
                        did_reselect=not expected_choice,
                    )

                    app_module.game_with_reason.before_next_page(player, False)

                    self.assertEqual(
                        player.did_reselect, expected_choice
                    )

    def test_reselected_numbers_and_change_choice_are_recorded(self):
        class FakePlayer(SimpleNamespace):
            def field_maybe_none(self, field_name):
                return getattr(self, field_name)

            def get_others_in_group(self):
                return self.opponents

        class FakeGroup:
            def __init__(self, players):
                self.players = players

            def get_players(self):
                return self.players

        for app_module, schedule_key, revised_key, final_key, choice_key in (
            (phase2, "phase2_reasoning_rounds", "revised_num_1",
             "num_1", "did_reselect_1"),
            (phase3, "phase3_reasoning_rounds", "revised_num_2_1",
             "num_2_1", "did_reselect_2_1"),
        ):
            with self.subTest(app=app_module.__name__):
                def make_player(initial_num, revised_num, did_reselect):
                    return FakePlayer(
                        initial_num=initial_num,
                        revised_num=revised_num,
                        did_reselect=did_reselect,
                        round_number=1,
                        reason="Reasoning",
                        participant=SimpleNamespace(
                            vars={schedule_key: [1]}
                        ),
                    )

                for revised_num, did_reselect, final_num in (
                    (11, True, 11),
                    (15, True, 15),
                    (None, False, 11),
                ):
                    with self.subTest(
                        revised_num=revised_num,
                        did_reselect=did_reselect,
                    ):
                        player = make_player(
                            11, revised_num, did_reselect
                        )
                        opponent = make_player(12, 12, True)
                        player.opponents = [opponent]
                        opponent.opponents = [player]
                        group = FakeGroup([player, opponent])
                        values = {
                            "revised_num": revised_num,
                            "did_reselect": did_reselect,
                            "reason": "Reasoning",
                        }

                        self.assertIsNone(
                            app_module.game_with_reason.error_message(
                                player, values
                            )
                        )
                        app_module.set_payoffs(group)

                        self.assertEqual(player.revised_num, revised_num)
                        self.assertEqual(player.final_num, final_num)
                        self.assertEqual(
                            player.participant.vars[revised_key], revised_num
                        )
                        self.assertEqual(
                            player.participant.vars[choice_key],
                            did_reselect,
                        )
                        self.assertEqual(
                            player.participant.vars[final_key], final_num
                        )
                        self.assertEqual(player.opp_revised_num, 12)
                        self.assertEqual(opponent.revised_num, 12)

    def test_reselection_is_null_outside_reasoning_rounds(self):
        class FakePlayer(SimpleNamespace):
            def field_maybe_none(self, field_name):
                return getattr(self, field_name)

            def get_others_in_group(self):
                return self.opponents

        class FakeGroup:
            def __init__(self, players):
                self.players = players

            def get_players(self):
                return self.players

        for app_module, schedule_key, choice_key in (
            (phase2, "phase2_reasoning_rounds", "did_reselect"),
            (phase3, "phase3_reasoning_rounds", "did_reselect_2"),
        ):
            with self.subTest(app=app_module.__name__):
                players = []
                for _ in range(2):
                    players.append(FakePlayer(
                        initial_num=11,
                        revised_num=None,
                        did_reselect=False,
                        round_number=2,
                        reason="",
                        participant=SimpleNamespace(
                            vars={schedule_key: [1]}
                        ),
                    ))
                players[0].opponents = [players[1]]
                players[1].opponents = [players[0]]

                app_module.set_payoffs(FakeGroup(players))

                for player in players:
                    self.assertIsNone(player.did_reselect)
                    self.assertIsNone(
                        player.participant.vars[f"{choice_key}_{player.round_number}"]
                    )


class PredictionTargetTests(unittest.TestCase):
    def test_selects_valid_same_schedule_target_from_entire_subsession(self):
        def candidate(subsession_id, schedule_id, rounds, entry):
            return SimpleNamespace(
                id_in_subsession=subsession_id,
                participant=SimpleNamespace(
                    vars={
                        "phase2_reasoning_schedule_id": schedule_id,
                        "phase2_reasoning_rounds": rounds,
                        "phase2_history": [entry] if entry else [],
                    }
                ),
            )

        player = candidate(
            1, "A", [1, 3, 8, 13], {"round": 1}
        )
        valid_target = candidate(
            2,
            "A",
            [1, 3, 8, 13],
            {"round": 8, "human_reason": "human", "gpt_reason": "AI"},
        )
        incomplete_same_schedule = candidate(
            3,
            "A",
            [1, 3, 8, 13],
            {"round": 8, "human_reason": "human"},
        )
        other_schedule = candidate(
            4,
            "B",
            [1, 4, 9, 14],
            {"round": 9, "human_reason": "human", "gpt_reason": "AI"},
        )
        player.subsession = SimpleNamespace(
            get_players=lambda: [
                player,
                valid_target,
                incomplete_same_schedule,
                other_schedule,
            ]
        )

        targets = eligible_prediction_targets(player, 3)

        self.assertEqual(targets, [(valid_target, 8)])


if __name__ == "__main__":
    unittest.main()
