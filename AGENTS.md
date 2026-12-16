# AGENTS.md

This repository is a starting kit for building a Research Control Center: a lab of AI agents that plan, run and check
computational research on a person's computers and clusters, drawn as a 3D office, with the person approving every
step that spends compute. It holds 3D models, sounds and music (`assets/`), plans and principles (`docs/`), and
skills (`skills/`). There is no application code: you write it with the person, for their research and their tools.

**Start with `skills/plan-your-lab/SKILL.md`** unless the person asks for one piece. The skills, each a folder with a
`SKILL.md` you read and follow:

| Skill | For |
|---|---|
| `skills/plan-your-lab/` | Start here: learn about their research, compute and agent tool; agree a first version; write `PLAN.md` |
| `skills/build-the-office/` | The 3D office, from `docs/layout.md` and the models in `assets/` |
| `skills/hub-and-agents/` | The local hub, the desk and approvals, the lab's agents and their limits, the lab's memory |
| `skills/connect-a-cluster/` | SSH, the cluster's facts, the station, job scripts, the researchers and their guard |

The docs: `docs/layout.md` (the building plan, with pictures in `docs/images/`), `docs/supervision.md` (what agents
may do alone and how that's held in code), `docs/ideas.md` (a menu of what a lab like this can do).

Rules for any agent working here:
- Keep the lab supervised: agents propose, the person decides. Don't build a way around the person's approval.
- Ask before anything that spends compute, writes to a cluster, installs software or changes files outside this
  folder. Never ask for a password, a token or a two-factor code.
- Once the person's lab is built here, this folder is private: their results, names and accounts never go to a
  public repository. `skills/plan-your-lab/` step 1 closes the way out before anything private is written.
