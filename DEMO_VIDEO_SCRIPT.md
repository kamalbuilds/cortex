# Demo video script: Cortex (Ledger)

Target length: about 3 minutes. Tone: calm, confident, product-first. Do not
mention prizes or money. Show real Slack, real buttons, real Canvas.

## Before recording

1. `PYTHONPATH=. .venv/bin/python scripts/seed_demo.py` (or confirm seed already present).
2. Start the app: `python app.py` (Socket Mode).
3. Open the sandbox workspace and the seeded channel.
4. Have App Home open in a second tab.
5. Clear visual clutter. Zoom Slack to a readable size.

## 0:00 to 0:20  The problem

On screen: scroll a noisy channel.

Say:
"Every team loses the same knowledge over and over. Why did we kill that project?
How do we actually onboard? What did we commit to this week? The answers are in
Slack, but nobody can find them. Cortex turns Slack itself into the company brain,
without exporting your workspace."

## 0:20 to 1:00  Decision archaeology with an honesty gate

Action: in the channel, type `@Cortex Why did we kill project Gizmo?`

Show:
- The answer leads with source mode and a confidence tier.
- Real evidence with links.
- A staged Decision Record with buttons.

Say:
"Cortex retrieves live, permission-scoped context and reconstructs the decision.
Notice it labels where the evidence came from and how confident it is. If there
were no evidence, it would say so instead of inventing an answer."

## 1:00 to 1:30  Human approval to Canvas

Action: click `Write Decision Canvas`.

Show: the confirmation and the new Canvas.

Say:
"Nothing becomes durable until a human approves. One click promotes this into a
Slack Canvas and into the company brain."

## 1:30 to 2:05  The brain compounds

Action: open App Home.

Show: approved count increases, grouped memory, open risks, open commitments.

Say:
"The brain is now smarter. App Home is a workbench: approved memory, pending
approvals, open risks and commitments, and one-tap prompts."

## 2:05 to 2:35  More workflows, same safety

Action: run two quick prompts:
- `@Cortex What risks are we carrying?`
- `@Cortex What did we commit to this week?`

Show: evidence-grounded tables with owners, due dates, and source links.

Say:
"Same engine, more workflows. Risk register, commitments, action items, and a
daily change digest. Every row is grounded in a real message."

## 2:35 to 2:55  Reaction capture

Action: hover any important message and react with :brain:.

Show: Cortex proposes that message as a brain node with approve and reject.

Say:
"Capture is effortless. React with the brain emoji on any message and Cortex
proposes it for the company brain, still with human approval."

## 2:55 to 3:00  Close

Say:
"Cortex keeps knowledge where work already happens, with permissions and human
control. Slack becomes the company brain."

## On-screen lower thirds (optional)

- 0:25  "Live context via Slack Real-Time Search"
- 1:05  "Human approval required"
- 1:35  "App Home workbench"
- 2:40  "React to capture"

## Backup if a live call is slow

Have the seeded channel and a pre-written Canvas ready so you can cut to a known
good state without dead air.
