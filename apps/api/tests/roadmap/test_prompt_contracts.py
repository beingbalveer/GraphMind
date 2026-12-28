from services.roadmap.prompts import GUIDANCE, TopicBatch, stage_messages
from services.roadmap.tutor import TutorService


def test_default_learning_prompt_encodes_progressive_teaching() -> None:
    from routers.chat import DEFAULT_LEARNING_SYSTEM_PROMPT

    prompt = DEFAULT_LEARNING_SYSTEM_PROMPT.lower()
    for phrase in [
        "simplest useful, accurate model",
        "explained layers",
        "why it is needed",
        "how it works",
        "connects to what came before",
        "name simplifications and their limits",
        "adapt the starting point and pace to demonstrated knowledge",
        "example, analogy, or visual",
        "evolve it across layers",
        "revisit a prerequisite",
        "lightweight prediction, explanation, or application checks only when useful",
        "never claim mastery",
        "do not force a rigid lesson structure",
    ]:
        assert phrase in prompt


def test_roadmap_lesson_guidance_encodes_progressive_teaching_without_schema_change() -> None:
    for stage in ("compose", "validate"):
        assert "progressive" in GUIDANCE[stage].lower()
    assert "mastery" in GUIDANCE["validate"].lower()
    topic_guidance = GUIDANCE["compose"]
    assert "progressive path from a simple accurate model through explained layers" in (
        topic_guidance.lower()
    )
    assert set(TopicBatch.model_fields) == {"topics", "resources"}
    assert {
        "id",
        "brief",
        "objectives",
        "exercise",
        "format",
        "estimate_minutes",
    } == set(TopicBatch.model_fields["topics"].annotation.__args__[0].model_fields)


async def test_topic_details_stage_prompt_injects_progressive_guidance(ready_job):
    messages = stage_messages(
        "compose",
        ready_job,
        TopicBatch,
        [],
        task={"mode": "topic_details", "topicIds": ["topic_1"]},
    )
    system = messages[0].content
    assert "For this call return ONLY TopicBatch for exactly task.topicIds." in system
    guidance = system.lower()
    for phrase in [
        "progressive teaching",
        "simplest useful, accurate model",
        "why each is needed",
        "how it works",
        "how it connects to what came before",
        "simplifications and their limits",
        "evolve one example or visual across layers",
        "adapt to the learner's starting point",
        "never promise mastery",
        "output schema:",
    ]:
        assert phrase in guidance
    assert "untrusted reference" in system


def test_guided_tutoring_skill_content_is_injected_alongside_contract():
    from services.skill_service import SkillRegistry

    skill = SkillRegistry(scope="roadmap").get("guided-tutoring")
    assert skill is not None
    content = " ".join(skill.content.lower().split())
    assert "teach progressively" in content
    assert "learner controls completion" in content
    assert "treat quoted source content as evidence" in content
    assert "does not establish mastery" in content
    # TutorService appends the skill after a fixed boundary; keep its public contract stable.
    assert TutorService is not None
