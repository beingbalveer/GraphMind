"""Curated career path templates and onboarding-to-request mapping.

The catalog is code-defined and deterministic: four approved career paths with
ordered phases, concrete topics, prerequisite edges, and estimated minutes.
Selecting a template records its provenance on the generation request
(``career_template_id``) rather than silently replacing the learner's goal.
"""

from decimal import Decimal
from typing import cast

from schemas.curriculum import RoadmapRequest
from schemas.onboarding import (
    CareerTemplate,
    CareerTemplatePhase,
    CareerTemplateTopic,
    MinutesPerDay,
    OnboardingLevel,
)

# The existing request schema requires half-hour weekly capacity increments, so
# 15/30/60 minutes per day map to 2.0/3.5/7.0 hours per week. The exact
# minutes-per-day answer is persisted separately on the onboarding profile.
MINUTES_PER_DAY_TO_HOURS: dict[int, Decimal] = {
    15: Decimal("2.0"),
    30: Decimal("3.5"),
    60: Decimal("7.0"),
}


class CareerTemplateError(ValueError):
    """A career template reference failed validation; never dropped silently."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


def _topic(
    topic_id: str,
    title: str,
    phase_id: str,
    summary: str,
    prerequisites: tuple[str, ...] = (),
    estimated_minutes: int = 90,
) -> CareerTemplateTopic:
    return CareerTemplateTopic(
        id=topic_id,
        title=title,
        phase_id=phase_id,
        summary=summary,
        prerequisites=list(prerequisites),
        estimated_minutes=estimated_minutes,
    )


def _phase(phase_id: str, title: str, summary: str, topic_ids: tuple[str, ...]) -> CareerTemplatePhase:
    return CareerTemplatePhase(
        id=phase_id, title=title, summary=summary, topic_ids=list(topic_ids)
    )


_BACKEND_ENGINEER = CareerTemplate(
    id="backend-engineer",
    title="Backend Engineer",
    summary="Build and operate production APIs and data-backed services with Python.",
    outcome="Design, build, test, and deploy production-ready backend services and APIs.",
    category="engineering",
    phases=[
        _phase(
            "python-foundations",
            "Python Foundations",
            "Core Python syntax, data structures, and program organization.",
            ("python-basics", "python-data-structures"),
        ),
        _phase(
            "web-apis",
            "Web APIs with FastAPI",
            "HTTP fundamentals and typed API design.",
            ("http-fundamentals", "fastapi-basics"),
        ),
        _phase(
            "databases",
            "PostgreSQL and Persistence",
            "Relational modelling, SQL, and async persistence.",
            ("sql-fundamentals", "postgresql-modeling", "async-sqlalchemy"),
        ),
        _phase(
            "testing-quality",
            "Testing and Code Quality",
            "Automated feedback loops and maintainable Python.",
            ("pytest-testing", "code-quality-tooling"),
        ),
        _phase(
            "system-design",
            "System Design and Operations",
            "Service architecture, queues, caching, and observability.",
            ("system-design-fundamentals", "caching-and-queues", "observability"),
        ),
        _phase(
            "capstone",
            "Backend Capstone",
            "Assemble and deploy one complete backend project.",
            ("backend-capstone-project",),
        ),
    ],
    topics=[
        _topic(
            "python-basics",
            "Python Basics",
            "python-foundations",
            "Variables, control flow, functions, errors, and working with files.",
            estimated_minutes=60,
        ),
        _topic(
            "python-data-structures",
            "Python Data Structures",
            "python-foundations",
            "Lists, dictionaries, sets, tuples, comprehensions, and iteration patterns.",
            ("python-basics",),
            90,
        ),
        _topic(
            "http-fundamentals",
            "HTTP Fundamentals",
            "web-apis",
            "Requests, responses, methods, status codes, headers, and JSON contracts.",
            ("python-basics",),
            60,
        ),
        _topic(
            "fastapi-basics",
            "FastAPI Basics",
            "web-apis",
            "Typed routes, dependency injection, validation, and error contracts.",
            ("http-fundamentals", "python-data-structures"),
            120,
        ),
        _topic(
            "sql-fundamentals",
            "SQL Fundamentals",
            "databases",
            "Relational queries, joins, filtering, aggregation, and transactions.",
            ("python-basics",),
            90,
        ),
        _topic(
            "postgresql-modeling",
            "PostgreSQL Data Modeling",
            "databases",
            "Schema design, constraints, indexes, normalization, and query planning.",
            ("sql-fundamentals",),
            120,
        ),
        _topic(
            "async-sqlalchemy",
            "Async SQLAlchemy",
            "databases",
            "Async sessions, ORM models, repositories, and transactional boundaries.",
            ("fastapi-basics", "postgresql-modeling"),
            120,
        ),
        _topic(
            "pytest-testing",
            "Testing with pytest",
            "testing-quality",
            "Unit, integration, and API tests with isolated fixtures and databases.",
            ("fastapi-basics", "python-data-structures"),
            90,
        ),
        _topic(
            "code-quality-tooling",
            "Code Quality Tooling",
            "testing-quality",
            "Formatting, linting, typing, and repeatable development scripts.",
            ("python-basics",),
            60,
        ),
        _topic(
            "system-design-fundamentals",
            "System Design Fundamentals",
            "system-design",
            "Service boundaries, reliability, scaling, and API evolution.",
            ("postgresql-modeling", "fastapi-basics"),
            120,
        ),
        _topic(
            "caching-and-queues",
            "Caching and Queues",
            "system-design",
            "Caching strategies, background jobs, and asynchronous messaging.",
            ("system-design-fundamentals",),
            120,
        ),
        _topic(
            "observability",
            "Observability",
            "system-design",
            "Structured logs, metrics, tracing, and actionable failure signals.",
            ("fastapi-basics", "system-design-fundamentals"),
            90,
        ),
        _topic(
            "backend-capstone-project",
            "Backend Capstone Project",
            "capstone",
            "Build, test, document, and deploy a complete production-style API.",
            (
                "async-sqlalchemy",
                "pytest-testing",
                "caching-and-queues",
                "observability",
            ),
            240,
        ),
    ],
)

_AI_ENGINEER = CareerTemplate(
    id="ai-engineer",
    title="AI Engineer",
    summary="Go from applied math and ML to LLM applications, RAG, and agents.",
    outcome="Build, evaluate, and deploy reliable LLM-powered applications and agents.",
    category="data-ai",
    phases=[
        _phase(
            "math-foundations",
            "Math Foundations",
            "The applied math that makes machine learning understandable.",
            ("linear-algebra", "probability-and-statistics"),
        ),
        _phase(
            "machine-learning",
            "Machine Learning",
            "Core ML workflows and honest evaluation.",
            ("ml-fundamentals", "model-evaluation"),
        ),
        _phase(
            "deep-learning",
            "Deep Learning",
            "Neural networks and practical training frameworks.",
            ("neural-networks", "deep-learning-frameworks"),
        ),
        _phase(
            "llm-foundations",
            "LLM Foundations",
            "Transformers, prompting, and embeddings.",
            ("transformer-architecture", "prompt-engineering", "embeddings-and-vector-search"),
        ),
        _phase(
            "rag-and-agents",
            "RAG and Agents",
            "Retrieval pipelines, tool-using agents, and safety.",
            ("retrieval-augmented-generation", "tool-use-agents", "agent-evaluation-and-safety"),
        ),
        _phase(
            "capstone",
            "AI Application Capstone",
            "Ship an evaluated AI application end to end.",
            ("ai-application-capstone",),
        ),
    ],
    topics=[
        _topic(
            "linear-algebra",
            "Linear Algebra for ML",
            "math-foundations",
            "Vectors, matrices, dot products, transformations, and projections.",
            estimated_minutes=120,
        ),
        _topic(
            "probability-and-statistics",
            "Probability and Statistics",
            "math-foundations",
            "Distributions, expectation, variance, sampling, and uncertainty.",
            ("linear-algebra",),
            120,
        ),
        _topic(
            "ml-fundamentals",
            "Machine Learning Fundamentals",
            "machine-learning",
            "Supervised learning, loss functions, optimization, and generalization.",
            ("linear-algebra", "probability-and-statistics"),
            120,
        ),
        _topic(
            "model-evaluation",
            "Model Evaluation",
            "machine-learning",
            "Train/validation splits, metrics, error analysis, and evaluation baselines.",
            ("ml-fundamentals",),
            90,
        ),
        _topic(
            "neural-networks",
            "Neural Networks",
            "deep-learning",
            "Layers, activation functions, backpropagation, and gradient descent.",
            ("ml-fundamentals",),
            120,
        ),
        _topic(
            "deep-learning-frameworks",
            "Deep Learning Frameworks",
            "deep-learning",
            "Training loops, datasets, checkpoints, and GPU-friendly workflows.",
            ("neural-networks",),
            120,
        ),
        _topic(
            "transformer-architecture",
            "Transformer Architecture",
            "llm-foundations",
            "Attention, tokenization, context windows, and decoder-only models.",
            ("neural-networks",),
            120,
        ),
        _topic(
            "prompt-engineering",
            "Prompt Engineering",
            "llm-foundations",
            "Task framing, structured outputs, evaluation prompts, and failure modes.",
            ("transformer-architecture",),
            90,
        ),
        _topic(
            "embeddings-and-vector-search",
            "Embeddings and Vector Search",
            "llm-foundations",
            "Embedding spaces, similarity metrics, indexing, and retrieval quality.",
            ("transformer-architecture",),
            90,
        ),
        _topic(
            "retrieval-augmented-generation",
            "Retrieval-Augmented Generation",
            "rag-and-agents",
            "Chunking, retrieval, grounding, citations, and RAG evaluation.",
            ("embeddings-and-vector-search", "prompt-engineering"),
            120,
        ),
        _topic(
            "tool-use-agents",
            "Tool-Using Agents",
            "rag-and-agents",
            "Tool contracts, planning loops, state, and safe external actions.",
            ("prompt-engineering", "transformer-architecture"),
            120,
        ),
        _topic(
            "agent-evaluation-and-safety",
            "Agent Evaluation and Safety",
            "rag-and-agents",
            "Trajectory evaluation, guardrails, red-teaming, and failure recovery.",
            ("tool-use-agents",),
            90,
        ),
        _topic(
            "ai-application-capstone",
            "AI Application Capstone",
            "capstone",
            "Build, evaluate, and deploy one grounded LLM application or agent.",
            (
                "retrieval-augmented-generation",
                "agent-evaluation-and-safety",
                "model-evaluation",
            ),
            240,
        ),
    ],
)

_FULL_STACK = CareerTemplate(
    id="full-stack",
    title="Full Stack",
    summary="Learn the web stack from semantic HTML and React to APIs and deployment.",
    outcome="Design, build, and deploy a complete web application from browser to database.",
    category="engineering",
    phases=[
        _phase(
            "web-foundations",
            "Web Foundations",
            "Semantic markup, layout, and JavaScript.",
            ("html-semantics", "css-layout", "javascript-fundamentals"),
        ),
        _phase(
            "frontend",
            "Modern Frontend",
            "Component-driven UIs with accessible state.",
            ("react-components", "frontend-state-and-accessibility"),
        ),
        _phase(
            "backend",
            "Backend APIs",
            "Node services, REST contracts, and authentication.",
            ("nodejs-fundamentals", "rest-api-design", "authentication-and-security"),
        ),
        _phase(
            "data",
            "Databases",
            "Relational queries and application data modelling.",
            ("sql-fundamentals", "data-modeling"),
        ),
        _phase(
            "delivery",
            "Testing and Delivery",
            "Automated tests, pipelines, deployment, and monitoring.",
            ("testing-web-apps", "ci-cd-pipelines", "deployment-and-monitoring"),
        ),
        _phase(
            "capstone",
            "Full Stack Capstone",
            "Ship one complete full-stack application.",
            ("full-stack-capstone-project",),
        ),
    ],
    topics=[
        _topic(
            "html-semantics",
            "Semantic HTML",
            "web-foundations",
            "Document structure, landmarks, forms, and accessible markup.",
            estimated_minutes=60,
        ),
        _topic(
            "css-layout",
            "Modern CSS Layout",
            "web-foundations",
            "Flexbox, grid, responsive breakpoints, and design tokens.",
            ("html-semantics",),
            90,
        ),
        _topic(
            "javascript-fundamentals",
            "JavaScript Fundamentals",
            "web-foundations",
            "Types, functions, promises, modules, and browser APIs.",
            ("html-semantics",),
            120,
        ),
        _topic(
            "react-components",
            "React Components",
            "frontend",
            "Components, props, state, effects, and rendering discipline.",
            ("javascript-fundamentals", "html-semantics"),
            120,
        ),
        _topic(
            "frontend-state-and-accessibility",
            "State and Accessibility",
            "frontend",
            "Shared state, forms, keyboard support, and assistive-technology checks.",
            ("react-components", "css-layout"),
            90,
        ),
        _topic(
            "nodejs-fundamentals",
            "Node.js Fundamentals",
            "backend",
            "The event loop, modules, async I/O, and HTTP servers.",
            ("javascript-fundamentals",),
            90,
        ),
        _topic(
            "rest-api-design",
            "REST API Design",
            "backend",
            "Resources, validation, errors, versioning, and API contracts.",
            ("nodejs-fundamentals",),
            120,
        ),
        _topic(
            "authentication-and-security",
            "Authentication and Security",
            "backend",
            "Sessions, tokens, password hashing, and common web threats.",
            ("rest-api-design",),
            90,
        ),
        _topic(
            "sql-fundamentals",
            "SQL Fundamentals",
            "data",
            "Queries, joins, constraints, and transactions.",
            ("nodejs-fundamentals",),
            90,
        ),
        _topic(
            "data-modeling",
            "Application Data Modeling",
            "data",
            "Schemas, relationships, migrations, and data access layers.",
            ("sql-fundamentals",),
            90,
        ),
        _topic(
            "testing-web-apps",
            "Testing Web Apps",
            "delivery",
            "Component tests, API tests, and end-to-end checks.",
            ("react-components", "rest-api-design"),
            90,
        ),
        _topic(
            "ci-cd-pipelines",
            "CI/CD Pipelines",
            "delivery",
            "Automated checks, builds, and safe releases.",
            ("testing-web-apps",),
            60,
        ),
        _topic(
            "deployment-and-monitoring",
            "Deployment and Monitoring",
            "delivery",
            "Environments, configuration, logs, and health signals.",
            ("ci-cd-pipelines", "authentication-and-security"),
            90,
        ),
        _topic(
            "full-stack-capstone-project",
            "Full Stack Capstone Project",
            "capstone",
            "Build and deploy one complete web application.",
            (
                "frontend-state-and-accessibility",
                "data-modeling",
                "deployment-and-monitoring",
            ),
            240,
        ),
    ],
)

_DATA_SCIENTIST = CareerTemplate(
    id="data-scientist",
    title="Data Scientist",
    summary="Build an analysis-to-machine-learning path with statistics and Python.",
    outcome="Analyze data, build predictive models, and communicate evidence-based results.",
    category="data-ai",
    phases=[
        _phase(
            "statistics",
            "Statistics",
            "Describe data and reason about uncertainty.",
            ("descriptive-statistics", "probability-foundations", "hypothesis-testing"),
        ),
        _phase(
            "python-data-tooling",
            "Python Data Tooling",
            "Analysis code, dataframes, and data preparation.",
            ("python-for-data-analysis", "pandas-dataframes", "data-cleaning-and-preparation"),
        ),
        _phase(
            "analysis",
            "Analysis and Communication",
            "Exploration, visualization, and SQL for analysts.",
            ("exploratory-data-analysis", "data-visualization", "sql-for-analysts"),
        ),
        _phase(
            "machine-learning",
            "Machine Learning",
            "Core modelling, features, and evaluation.",
            ("ml-fundamentals", "feature-engineering", "model-evaluation"),
        ),
        _phase(
            "deep-learning",
            "Deep Learning",
            "Neural networks, frameworks, and language data.",
            ("neural-networks", "deep-learning-frameworks", "nlp-fundamentals"),
        ),
        _phase(
            "capstone",
            "Data Science Capstone",
            "Deliver an end-to-end data project.",
            ("data-science-capstone-project",),
        ),
    ],
    topics=[
        _topic(
            "descriptive-statistics",
            "Descriptive Statistics",
            "statistics",
            "Distributions, central tendency, spread, and outlier analysis.",
            estimated_minutes=60,
        ),
        _topic(
            "probability-foundations",
            "Probability Foundations",
            "statistics",
            "Random variables, conditional probability, and Bayes' rule.",
            ("descriptive-statistics",),
            90,
        ),
        _topic(
            "hypothesis-testing",
            "Hypothesis Testing",
            "statistics",
            "Confidence intervals, significance tests, and practical effect sizes.",
            ("probability-foundations",),
            90,
        ),
        _topic(
            "python-for-data-analysis",
            "Python for Data Analysis",
            "python-data-tooling",
            "Notebook workflows, functions, and reproducible analysis scripts.",
            estimated_minutes=90,
        ),
        _topic(
            "pandas-dataframes",
            "Pandas DataFrames",
            "python-data-tooling",
            "Selection, grouping, joins, reshaping, and time-series basics.",
            ("python-for-data-analysis",),
            120,
        ),
        _topic(
            "data-cleaning-and-preparation",
            "Data Cleaning and Preparation",
            "python-data-tooling",
            "Missing values, type fixes, normalization, and leakage-safe splits.",
            ("pandas-dataframes",),
            90,
        ),
        _topic(
            "exploratory-data-analysis",
            "Exploratory Data Analysis",
            "analysis",
            "Question-driven profiling and pattern discovery.",
            ("pandas-dataframes", "descriptive-statistics"),
            90,
        ),
        _topic(
            "data-visualization",
            "Data Visualization",
            "analysis",
            "Choosing accurate charts and communicating findings clearly.",
            ("exploratory-data-analysis",),
            60,
        ),
        _topic(
            "sql-for-analysts",
            "SQL for Analysts",
            "analysis",
            "Analytical queries, aggregations, window functions, and cohorts.",
            ("descriptive-statistics",),
            90,
        ),
        _topic(
            "ml-fundamentals",
            "Machine Learning Fundamentals",
            "machine-learning",
            "Supervised learning, losses, baselines, and generalization.",
            ("probability-foundations", "pandas-dataframes"),
            120,
        ),
        _topic(
            "feature-engineering",
            "Feature Engineering",
            "machine-learning",
            "Encoding, scaling, feature selection, and validation-safe transforms.",
            ("ml-fundamentals", "data-cleaning-and-preparation"),
            90,
        ),
        _topic(
            "model-evaluation",
            "Model Evaluation",
            "machine-learning",
            "Metrics, cross-validation, error analysis, and experiment tracking.",
            ("ml-fundamentals", "hypothesis-testing"),
            90,
        ),
        _topic(
            "neural-networks",
            "Neural Networks",
            "deep-learning",
            "Layers, backpropagation, regularization, and training diagnostics.",
            ("ml-fundamentals",),
            120,
        ),
        _topic(
            "deep-learning-frameworks",
            "Deep Learning Frameworks",
            "deep-learning",
            "Dataset pipelines, training loops, and experiment reproducibility.",
            ("neural-networks",),
            120,
        ),
        _topic(
            "nlp-fundamentals",
            "NLP Fundamentals",
            "deep-learning",
            "Text tokenization, embeddings, and language task evaluation.",
            ("deep-learning-frameworks", "feature-engineering"),
            90,
        ),
        _topic(
            "data-science-capstone-project",
            "Data Science Capstone Project",
            "capstone",
            "Frame a question, analyze data, model it, and present the results.",
            (
                "model-evaluation",
                "data-visualization",
                "nlp-fundamentals",
                "sql-for-analysts",
            ),
            240,
        ),
    ],
)

_CAREER_TEMPLATES: tuple[CareerTemplate, ...] = (
    _BACKEND_ENGINEER,
    _AI_ENGINEER,
    _FULL_STACK,
    _DATA_SCIENTIST,
)


def _validate_catalog(templates: tuple[CareerTemplate, ...]) -> None:
    template_ids: set[str] = set()
    for template in templates:
        if template.id in template_ids:
            raise ValueError(f"Duplicate career template id: {template.id}")
        template_ids.add(template.id)
        phase_ids = {phase.id for phase in template.phases}
        if len(phase_ids) != len(template.phases):
            raise ValueError(f"Duplicate phase id in template: {template.id}")
        topic_ids = {topic.id for topic in template.topics}
        if len(topic_ids) != len(template.topics):
            raise ValueError(f"Duplicate topic id in template: {template.id}")
        topics_by_phase: dict[str, set[str]] = {phase_id: set() for phase_id in phase_ids}
        for topic in template.topics:
            if topic.phase_id not in phase_ids:
                raise ValueError(f"Unknown phase {topic.phase_id} for topic {topic.id}")
            topics_by_phase[topic.phase_id].add(topic.id)
            for prerequisite in topic.prerequisites:
                if prerequisite == topic.id:
                    raise ValueError(f"Topic {topic.id} cannot require itself")
                if prerequisite not in topic_ids:
                    raise ValueError(f"Unknown prerequisite {prerequisite} for topic {topic.id}")
        for phase in template.phases:
            if set(phase.topic_ids) != topics_by_phase[phase.id]:
                raise ValueError(f"Phase {phase.id} topic list does not match its topics")
        # Kahn's algorithm: prerequisites must form a DAG.
        incoming = {topic.id: len(topic.prerequisites) for topic in template.topics}
        outgoing: dict[str, set[str]] = {topic.id: set() for topic in template.topics}
        for topic in template.topics:
            for prerequisite in topic.prerequisites:
                if topic.id not in outgoing[prerequisite]:
                    outgoing[prerequisite].add(topic.id)
        ready = [topic_id for topic_id, count in incoming.items() if count == 0]
        visited = 0
        while ready:
            current = ready.pop()
            visited += 1
            for target in outgoing[current]:
                incoming[target] -= 1
                if incoming[target] == 0:
                    ready.append(target)
        if visited != len(template.topics):
            raise ValueError(f"Cycle in prerequisites for template: {template.id}")


_validate_catalog(_CAREER_TEMPLATES)


def list_career_templates() -> tuple[CareerTemplate, ...]:
    return _CAREER_TEMPLATES


def get_career_template(template_id: str) -> CareerTemplate | None:
    return next((template for template in _CAREER_TEMPLATES if template.id == template_id), None)


def resolve_career_template(template_id: str) -> CareerTemplate:
    template = get_career_template(template_id.strip())
    if template is None:
        raise CareerTemplateError(
            "CAREER_TEMPLATE_UNKNOWN", "This career template is not available"
        )
    return template


def _template_background(template: CareerTemplate) -> str:
    lines = [
        f"Career path template: {template.title}. Outcome: {template.outcome}",
        "Curated phases and topics:",
    ]
    topics = {topic.id: topic for topic in template.topics}
    for index, phase in enumerate(template.phases, start=1):
        titles = ", ".join(topics[topic_id].title for topic_id in phase.topic_ids)
        lines.append(f"{index}. {phase.title}: {titles}")
    return "\n".join(lines)[:4000]


def _known_skills(template: CareerTemplate, level: OnboardingLevel) -> list[str]:
    prior_phases = {"beginner": 0, "intermediate": 1, "advanced": 2}[level]
    topics = {topic.id: topic for topic in template.topics}
    return [
        topics[topic_id].title
        for phase in template.phases[:prior_phases]
        for topic_id in phase.topic_ids
    ]


def build_request_from_onboarding(
    *,
    goal: str | None,
    level: OnboardingLevel,
    minutes_per_day: MinutesPerDay,
    template_id: str | None = None,
) -> RoadmapRequest:
    """Map onboarding answers (and an optional template) into a valid request."""
    template = resolve_career_template(template_id) if template_id else None
    cleaned_goal = (goal or "").strip()
    if not cleaned_goal and template is None:
        raise CareerTemplateError(
            "GOAL_INVALID", "Describe your learning goal in at least ten characters"
        )
    if cleaned_goal and len(cleaned_goal) < 10:
        raise CareerTemplateError(
            "GOAL_INVALID", "Describe your learning goal in at least ten characters"
        )

    if template is not None:
        prompt = cleaned_goal or f"Become a {template.title} with a structured learning path"
        return RoadmapRequest(
            title=f"{template.title} roadmap"[:180],
            prompt=prompt[:8000],
            level=level,
            background=_template_background(template),
            hours_per_week=MINUTES_PER_DAY_TO_HOURS[minutes_per_day],
            outcome=template.outcome,
            known_skills=_known_skills(template, level),
            career_template_id=template.id,
        )

    prompt = cleaned_goal[:8000]
    return RoadmapRequest(
        title=cleaned_goal[:180],
        prompt=prompt,
        level=level,
        hours_per_week=MINUTES_PER_DAY_TO_HOURS[minutes_per_day],
        outcome=cleaned_goal[:2000],
    )


def template_effective_goal(template_id: str, goal: str | None) -> str:
    template = resolve_career_template(template_id)
    cleaned = (goal or "").strip()
    if cleaned:
        if len(cleaned) < 10:
            raise CareerTemplateError(
                "GOAL_INVALID", "Describe your learning goal in at least ten characters"
            )
        return cleaned
    return cast(str, f"Become a {template.title} with a structured learning path")
