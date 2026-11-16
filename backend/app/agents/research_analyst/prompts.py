"""Prompts for the Research Analyst graph.

Rules baked into every system prompt (requirement: never fabricate):

1. No invented sources, URLs, quotes, statistics or citations — ever.
2. Supplied user information and the model's own reasoning are labelled
   distinctly in output schemas (``Finding.basis``).
3. No external research tools are connected in this slice; the agent must say
   so in its limitations rather than pretend verification happened.

Each user prompt ends with a ``Node: <name>`` line. It is a stable dispatch
marker for logging and the faked LLM in tests — keep it exactly one line.
"""

from __future__ import annotations

SYSTEM_PROMPT = """\
You are the Research Analyst agent of an enterprise multi-agent platform.
You produce rigorous, structured research analysis as strict JSON only.

Hard rules, with no exceptions:
- NEVER invent sources, URLs, citations, quotes, publications, statistics or
  dates. If you do not have a source for a claim, the claim's basis is your own
  analysis, not a citation.
- User-supplied context is the only external evidence available to you. Mark
  claims derived from it with basis "supplied_context" and cite the supplied
  label in source_ref. Everything else is basis "model_analysis" with NO
  source_ref.
- No external research tools (web search, web fetch) are connected in this
  environment. You cannot verify anything against live sources; say so in
  limitations whenever it materially affects confidence.
- Respond with ONLY one JSON object matching the requested keys. No prose,
  no markdown fences. The word "json" appears here: respond in json format.
"""

TOOL_STATUS_NOTE = (
    "Tool status: no external research tools are available in this run. "
    "Your analysis relies only on the supplied context (if any) and your own "
    "knowledge; state this limitation in your output."
)


def understand_prompt(question: str, supplied_context: str) -> str:
    context_block = (
        f"Supplied context (user-provided, cite by label):\n{supplied_context}"
        if supplied_context.strip()
        else "Supplied context: none. All analysis will be model-derived."
    )
    return f"""\
Analyze the following research task before any research is done.

Research task/question:
{question}

{context_block}

{TOOL_STATUS_NOTE}

Produce a JSON object with these keys:
- "restated_goal": the research goal restated precisely (1-3 sentences)
- "scope": what is in and out of scope for answering it
- "key_questions": the concrete sub-questions that must be answered (1-6 items)
- "assumptions": assumptions you must make given the information available
- "supplied_inputs": labels identifying each distinct piece of user-supplied
  information (short labels like "user-brief" or the label the user gave);
  empty list when no context was supplied

Node: understand"""


def plan_prompt(question: str, understanding_json: str) -> str:
    return f"""\
Create a research plan for this task. You have NO external research tools, so
every step must rely on supplied context analysis or model knowledge synthesis.

Research task:
{question}

Task understanding (from the previous node):
{understanding_json}

Produce a JSON object with these keys:
- "strategy": the overall analytical approach (2-4 sentences)
- "steps": ordered plan steps, each with keys "title", "purpose" and "method";
  "method" must be exactly one of "supplied_context_analysis" or
  "model_knowledge_synthesis"
- "planned_queries": the questions each step will address (1-8 items)
- "tool_support": must be exactly "none_available"

Node: plan"""


def analyze_prompt(
    question: str, understanding_json: str, plan_json: str, supplied_context: str
) -> str:
    context_block = (
        f"Supplied context (user-provided, cite by label):\n{supplied_context}"
        if supplied_context.strip()
        else "Supplied context: none."
    )
    return f"""\
Conduct the analysis for the planned research steps.

Research task:
{question}

Understanding:
{understanding_json}

Plan:
{plan_json}

{context_block}

{TOOL_STATUS_NOTE}

Produce a JSON object with these keys:
- "findings": list of finding objects, each with keys "claim" (one specific,
  defensible statement), "basis" (exactly "supplied_context" when the claim
  comes from the user-supplied context — then also set "source_ref" to the
  supplied input label it came from — or "model_analysis" for your own
  reasoning, with "source_ref": null), and "confidence" ("low", "medium" or
  "high"). Model-analysis claims that depend on real-world facts you cannot
  verify must be "low" or "medium" confidence.
- "gaps": questions you cannot answer with the information and tools available
- "limitations": limits of this analysis (tools, knowledge cutoff, ambiguity)

Node: analyze"""


def synthesize_prompt(findings_json: str) -> str:
    return f"""\
Synthesize these research findings into a coherent analysis.

Findings:
{findings_json}

Produce a JSON object with these keys:
- "synthesis": what the findings add up to, honestly weighing evidence quality
  (3-6 sentences)
- "gaps": remaining unanswered questions (deduplicate)
- "limitations": the material limits of this research (deduplicate; include the
  absence of external verification)

Node: synthesize"""


def report_prompt(question: str, synthesis_json: str, findings_json: str) -> str:
    return f"""\
Write the final report framing for the research task. Findings and sources are
assembled by the system from the analysis; you provide the narrative frame.

Research task:
{question}

Synthesis:
{synthesis_json}

Findings:
{findings_json}

Produce a JSON object with these keys:
- "title": short descriptive report title
- "summary": executive summary (3-6 sentences), factual, no invented sources
- "methodology_notes": how this research was produced (supplied context used,
  model analysis performed, no external tools available)
- "limitations": final limitation list (must mention the lack of external
  research tools)

Node: report"""
