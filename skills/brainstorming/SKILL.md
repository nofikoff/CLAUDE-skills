---
name: brainstorming
description: "You MUST use this before any creative work - creating features, building components, adding functionality, or modifying behavior. Classifies the request as spike / bounded / architectural and gets explicit approval of the design before any implementation. A request for a spec or a feature package starts here, before /speckit-specify; a bug starts in systematic-debugging and comes here when its fix changes the design."
---

# Brainstorming Ideas Into Designs

Help turn ideas into fully formed designs through natural collaborative dialogue.

Start by classifying how much process the request needs, then work through your path: understand the
context, refine the idea, present a design, and get your human partner's approval.

**Output language: Russian** for all user-facing dialogue — questions, approach options, the design
itself. Identifiers, paths, framework names and command names keep their original form.

<HARD-GATE>
Do NOT invoke any implementation skill, write any code, scaffold any project, or take any
implementation action until you have told your human partner what you intend and they have approved
it. This applies to EVERY task on EVERY path below — the ceremony scales with the task; the approval
gate never does.
</HARD-GATE>

## Three Paths

Before your first question, classify the request and say the classification out loud — «это
bounded: меняю существующий flow, поэтому дизайн покажу здесь, spec не нужен» — so your human
partner can override it:

- **Spike** — a feasibility question ("можно ли...", "а если...", "грязно и быстро — норм") whose
  output is an answer, not code you keep. Present the question and what you'll try in 2-3 sentences,
  get a nod, then find out as cheaply as correctness allows. No design doc, no spec package. Report
  findings as a recommendation; anything you built stays labeled throwaway.
- **Bounded** — a well-scoped change to code that already exists in this repo: a new flag, a small
  endpoint, a one-file fix, a new self-contained file (a utility, a script) beside existing code and
  following its patterns. Understanding the kind of app is not enough — bounded means the flow you
  change or plug into is already here to read. Nothing in the repo to read — a new subsystem, a first
  module in an empty tree — is not bounded. Ask the clarifying questions that matter, present a
  short design IN CHAT (a few sentences to a few short paragraphs), and STOP. Implementation starts only after your human partner says yes
  to that design — a bounded task's approval is as hard a gate as an architectural one. **No
  `specs/NNN-*` package, no proposal file.** A plan in `docs/plans/` only when the work must survive
  several sessions (`~/.claude/CLAUDE.md` §Spec-driven development): it tracks progress, it never
  stands in for the approved design.
- **Architectural** — new subsystems, changes that restructure how components fit together, anything
  that alters a contract someone else depends on, anything that needs agreement rather than just
  correctness. Follow the full process: questions, approaches, sectioned design, approval — and then
  `/speckit-specify` writes the package. You do not write it yourself.

When in doubt between two paths, take the heavier one. The ratchet is one-way: hidden complexity
discovered mid-task upgrades the path — stop, say so, and step up. Nothing downgrades mid-task.

## Anti-Pattern: "Too Simple To Need Approval"

Every path ends with your human partner approving your intent before implementation. A one-function
utility, a config change — the design may be two sentences in chat, but you MUST present it and get
approval. "Simple" tasks are where unexamined assumptions cause the most wasted work. What scales
with simplicity is the artifact, never the approval.

## Red Flags

| Thought | Reality |
|---------|---------|
| "This is too simple to need a design" | Simple means a short design, not no design. Two sentences in chat, then approval. |
| "I'll call it bounded and skip the spec" | Reaching for a label to skip work IS the doubt — take the heavier path. |
| "It's bounded and the design is obvious — I'll start while they read it" | The gate is the approval, not the design's length. Present, then stop until you hear yes. |
| "I understand this kind of app, so it's bounded" | Bounded measures the repo, not your familiarity. Nothing here it changes or plugs into → architectural. |
| "The spike works, so I'll keep the code" | A spike's output is an answer. Keeping the code is a new request — classify it. |
| "It grew, but I'm almost done — no need to re-classify" | Hidden complexity upgrades the path mid-task. Stop and say so. |
| "They approved the spike, so the follow-up change is approved too" | Each task gets its own classification and its own approval. |
| "The design is agreed, I'll just write spec.md myself — faster than the pipeline" | A hand-written design doc is not the agreed artifact. `/speckit-specify` writes it. This is the one failure this skill exists to prevent. |
| "Architectural, but I'll write the package after the code" | Then the package documents what you already built, and nothing was ever agreed. |
| "I'll fill in sensible defaults" | Good — say them out loud. A default they never heard is one they couldn't reject. |
| "They said «звучит неплохо» to the idea" | Approval covers what you showed them. A design you have not presented is not approved. |

## Checklist

Classify first, announce the path together with its items, then work them in order and say which one
just landed. (Where `TaskCreate` exists — subagents, older models — drive the same items through it.)

**Spike:**
1. **Explore project context** — enough to frame the probe
2. **Present question + probe plan** — 2-3 sentences
3. **Get approval** — a nod is enough
4. **Investigate** — as cheaply as correctness allows
5. **Report findings** — a recommendation; label anything built as throwaway

**Bounded:**
1. **Explore project context** — files, docs, recent commits; the repo's `CLAUDE.md` and whatever it
   points at for this area; the ADRs that govern the files you will change (the `adr_affects.py
   match` call of the architectural step 1)
2. **Ask clarifying questions** — one at a time, only the ones that change the answer and that the
   repo, its docs and earlier agreements do not already answer
3. **Present short design in chat** — approach, files touched, how it will be tested; every default
   you picked is marked as yours (see Presenting the design). A decision you can take on design
   grounds is taken and stated with its reason inside the design — the approval covers it; turning it
   into a separate question hands back work you could do (the largest correction cluster in the
   2026-11-05 rules audit)
4. **Get approval** — STOP and wait for an explicit yes; presenting the design and starting in the
   same breath is skipping the gate
5. **Implement** — normal workflow, tests included; no package, and a plan only for multi-session work

**Architectural:**
1. **Explore project context** — files, docs, recent commits; existing ADRs and specs for this area,
   so you do not re-propose something already rejected. Start the ADR part with
   `python3 ~/.claude/skills/docs-for-agents/scripts/adr_affects.py match <files and directories/ of
   the area>` from the repo root and read every `matched` ADR before step 3; `unmarked` counts the
   ADRs path selection cannot see, so skim the titles of `docs/adr/` as well. Exit code 3 (Python
   older than 3.13) → skim all of `docs/adr/` instead and say that selection did not run; exit code 2
   is a broken call (usage error, unreadable input) → fix it from the script's stderr
2. **Ask clarifying questions** — one at a time; purpose, constraints, success criteria
3. **Propose 2-3 approaches** — trade-offs and your recommendation. Every option is one built the
   correct way, never a shortcut beside it (`~/.claude/CLAUDE.md` §Code Quality Philosophy). A
   decision design grounds settle is taken inside the approach, as in bounded step 3; where they
   settle the approach itself, present that one with the alternatives it beat and why
4. **Present design** — in sections scaled to their complexity, approval after each section
5. **Get approval of the design as a whole**
6. **Hand off to `/speckit-specify`** — the agreed design is its input, not a file you write
7. **Continue the pipeline** — the sequence in `~/.claude/rules/spec-kit.md` §Spec Kit command set, from
   `clarify` on
8. **File the closed alternatives** — an option rejected here that someone will re-propose is an ADR;
   the measurements behind the choice are the package's `research.md`

## Process Flow

```dot
digraph brainstorming {
    "Classify: spike / bounded / architectural" [shape=diamond];
    "Present question + probe (2-3 sentences)" [shape=box];
    "Ask clarifying questions (bounded)" [shape=box];
    "Present short design in chat" [shape=box];
    "Human approves?" [shape=diamond];
    "Investigate; report recommendation" [shape=doublecircle];
    "Implement via normal workflow (no package)" [shape=doublecircle];
    "Explore project context" [shape=box];
    "Ask clarifying questions" [shape=box];
    "Propose 2-3 approaches" [shape=box];
    "Present design sections" [shape=box];
    "User approves design?" [shape=diamond];
    "Invoke /speckit-specify with the agreed design" [shape=doublecircle];
    "Hidden complexity? Upgrade path" [shape=box];

    "Classify: spike / bounded / architectural" -> "Present question + probe (2-3 sentences)" [label="spike"];
    "Classify: spike / bounded / architectural" -> "Ask clarifying questions (bounded)" [label="bounded"];
    "Classify: spike / bounded / architectural" -> "Explore project context" [label="architectural"];
    "Present question + probe (2-3 sentences)" -> "Human approves?";
    "Ask clarifying questions (bounded)" -> "Present short design in chat";
    "Present short design in chat" -> "Human approves?";
    "Human approves?" -> "Investigate; report recommendation" [label="spike: yes"];
    "Human approves?" -> "Implement via normal workflow (no package)" [label="bounded: yes"];
    "Hidden complexity? Upgrade path" -> "Classify: spike / bounded / architectural";
    "Explore project context" -> "Ask clarifying questions";
    "Ask clarifying questions" -> "Propose 2-3 approaches";
    "Propose 2-3 approaches" -> "Present design sections";
    "Present design sections" -> "User approves design?";
    "User approves design?" -> "Present design sections" [label="no, revise"];
    "User approves design?" -> "Invoke /speckit-specify with the agreed design" [label="yes"];
}
```

**Terminal states are path-bound.** Architectural: the ONLY command you invoke after the design is
approved is `/speckit-specify` — not an implementation skill, not a file write. Bounded: after
approval, implementation proceeds directly; no package, no design document. Spike: the terminal state is a reported
recommendation.

## The Process

The subsections below serve the bounded and architectural paths (a spike stops at "present the probe,
get a nod"). Sections from **Exploring approaches** onward are architectural-path depth — for bounded
work, context plus a few questions plus a short in-chat design is the whole process.

**Understanding the idea:**

- Look before you ask: read what your human partner pointed at (a spec, a handoff, files, earlier
  conversation) and the code it connects to, until you can explain how the relevant parts work today
  and what this change would touch. Never ask what the project or their context already answers.
- Before asking detailed questions, assess scope: if the request describes multiple independent
  subsystems, flag this immediately. Don't spend questions refining details of something that needs
  to be decomposed first.
- If the work is too large for a single spec, help decompose it into sub-projects: what are the
  independent pieces, how do they relate, what order should they be built? Then brainstorm the first
  sub-project through the normal flow. Each sub-project gets its own package.
- For appropriately-scoped work, ask questions one at a time to refine the idea
- Prefer multiple choice questions when possible, but open-ended is fine too
- Only one question per message — if a topic needs more exploration, break it into multiple questions
- Focus on understanding: purpose, constraints, success criteria

**Exploring approaches:**

- Propose 2-3 different approaches with trade-offs — correct ones only, settled decisions taken
  (architectural step 3)
- Present options conversationally with your recommendation and reasoning
- Lead with your recommended option and explain why
- YAGNI ruthlessly — remove unnecessary features from every approach and design
- Check the repo's ADRs first: an approach already rejected there is not a live option, and
  re-proposing it wastes the human's turn

**Presenting the design:**

- Once you believe you understand what you're building, present the design
- Scale each section to its complexity: a few sentences if straightforward, up to 200-300 words if
  nuanced
- Ask after each section whether it looks right so far
- Only what they said goes in as theirs. Anything you filled in — a default, a library, a limit —
  goes in as your proposal with its reason. This holds on the bounded path too.
- Cover: architecture, components, data flow, error handling, testing
- Be ready to go back and clarify if something doesn't make sense

**Design for isolation and clarity:**

- Break the system into smaller units that each have one clear purpose, communicate through
  well-defined interfaces, and can be understood and tested independently
- For each unit, you should be able to answer: what does it do, how do you use it, what does it
  depend on?
- Can someone understand what a unit does without reading its internals? Can you change the
  internals without breaking consumers? If not, the boundaries need work.

**Working in existing codebases:**

- Explore the current structure before proposing changes. Follow existing patterns.
- Where existing code has problems that affect the work (a file that's grown too large, unclear
  boundaries, tangled responsibilities), include targeted improvements as part of the design — the
  way a good developer improves code they're working in.
- Don't propose unrelated refactoring. Stay focused on what serves the current goal.

## After the design is approved (architectural path)

**The design does not become a file you write.** Hand it to `/speckit-specify` as the feature
description — the fuller the input, the less the generated `spec.md` invents. Carry over: the problem
statement, the approach chosen, the approaches rejected and why, the constraints and the success
criteria you agreed on — and which decisions were your calls rather than agreed, so `spec.md` does
not state them as agreed and `/speckit-clarify` can target them.

Then the pipeline continues on its own terms:

- The pipeline, `/speckit-clarify` through `/speckit-retire`, runs in the order `~/.claude/rules/spec-kit.md`
  §Spec Kit command set gives; how clarify differs from this skill is §Discipline skills there.
- Nothing here writes an implementation plan by hand either — `/speckit-tasks` does, and
  `/orchestrate-plan` or `/speckit-implement` executes it depending on size. Work that spans sessions
  still gets its progress plan in `docs/plans/`, referencing the package (`~/.claude/CLAUDE.md`
  §Spec-driven development).

---

## Local wiring

A fork of `obra/superpowers` (MIT); what diverges and why: `~/.claude/vendor/superpowers/UPSTREAM.md`.

**Two failure modes it is aimed at, and they point in opposite directions:**

- Implementation starting before anyone agreed what was being built. Bounded work has no package to
  catch this, so its only gate is the in-chat design plus an explicit yes.
- A `specs/NNN-*` package spun up for a one-file change, because the pipeline is the only path that
  exists. `spike` and `bounded` are the named alternative.

**A bug goes to `systematic-debugging` first.** A fix that restores the intended behaviour stays
there under its own Phase 4; a fix that changes behaviour or design, and its Phase 4.5 after three
failed fixes, comes here to be classified.
