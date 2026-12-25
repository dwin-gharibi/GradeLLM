from __future__ import annotations

import pytest

from gradellm.judges.base import JudgeError, JudgeRequest
from gradellm.judges.providers.openrouter import LiquidFreeJudge
from gradellm.llmcache.base import ModelCompletion


def _request() -> JudgeRequest:
    return JudgeRequest(
        tenant_slug="t",
        criterion_key="correctness",
        criterion_title="Correctness",
        criterion_description="",
        instructions="",
        excerpts=[],
        max_score=100.0,
    )


def _completion(text: str, finish_reason: str) -> ModelCompletion:
    return ModelCompletion(
        text=text,
        tokens_used=400,
        cost_usd=0,
        raw={"finish_reason": finish_reason, "model": "liquid/lfm-2.5-2.6b:free"},
    )


class TestAModelThatRunsOutOfRoom:
    def test_a_reasoning_model_that_never_answers_says_why(self):
        judge = LiquidFreeJudge()

        with pytest.raises(JudgeError) as caught:
            judge._verdict(_completion("", "length"), _request())

        message = str(caught.value)
        assert "reasoning model" in message, (
            "these free models spend the whole budget thinking and return an "
            "empty answer; 'could not parse a verdict from None' sends an "
            "operator looking at the wrong thing"
        )
        assert "max_tokens" in message

    def test_an_answer_cut_off_part_way_says_so(self):
        judge = LiquidFreeJudge()

        with pytest.raises(JudgeError) as caught:
            judge._verdict(
                _completion('{"score": 85, "reasoning": "the code cor', "length"), _request()
            )

        assert "cut off" in str(caught.value)

    def test_a_truncated_verdict_is_never_scored(self):
        judge = LiquidFreeJudge()

        with pytest.raises(JudgeError):
            judge._verdict(_completion('{"score": 8', "length"), _request())

    def test_an_ordinary_parse_failure_is_left_alone(self):
        judge = LiquidFreeJudge()

        with pytest.raises(JudgeError) as caught:
            judge._verdict(_completion("I think it is fine.", "stop"), _request())

        assert "could not parse" in str(caught.value)
        assert "reasoning model" not in str(caught.value)

    def test_a_good_answer_still_comes_back(self):
        judge = LiquidFreeJudge()

        verdict = judge._verdict(
            _completion('{"score": 85, "reasoning": "sound"}', "stop"), _request()
        )

        assert verdict.score == 85.0
        assert verdict.reasoning == "sound"


class TestTheFreeJudgesAsShipped:
    @pytest.mark.parametrize(
        "judge_class",
        [
            "or-liquid-free",
            "or-ling-free",
            "or-nemotron-free",
            "or-nemotron-super-free",
            "or-gemma-free",
            "or-flint-free",
            "or-glm-free",
        ],
    )
    def test_each_free_judge_leaves_room_for_an_answer_after_thinking(self, judge_class: str):
        from gradellm.judges.base import judge_registry

        judge = judge_registry.get(judge_class)
        reserve = judge.max_tokens - judge.reasoning_max_tokens

        assert reserve >= 2048, (
            f"{judge_class} reserves {reserve} tokens for the answer once "
            f"{judge.reasoning_max_tokens} have gone on reasoning. Measured "
            "against the live models, a verdict needs about 2000; below that "
            "the call returns an empty answer and the criterion goes unjudged"
        )

    @pytest.mark.parametrize(
        "judge_class",
        [
            "or-liquid-free",
            "or-ling-free",
            "or-nemotron-free",
            "or-nemotron-super-free",
            "or-gemma-free",
            "or-flint-free",
            "or-glm-free",
        ],
    )
    def test_each_free_judge_names_a_model_that_is_free(self, judge_class: str):
        from gradellm.judges.base import judge_registry

        judge = judge_registry.get(judge_class)

        assert judge.model.endswith(":free"), (
            f"{judge_class} is offered as free but points at {judge.model}, "
            "which bills the account"
        )
        assert judge.price_per_mtok_in == 0.0
        assert judge.price_per_mtok_out == 0.0
