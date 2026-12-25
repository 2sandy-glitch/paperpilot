# Oru Vaarthai

**An agent that clears your boring to-dos, and asks before anything risky.**

*Oru vaarthai* (ஒரு வார்த்தை) is Tamil for "one word", as in "you could have asked me one word first".
Drop in the bill, letter or form you keep putting off. Oru Vaarthai works out what it needs, does the
safe parts, and asks for one word from you before the rest.

Built for the Sarvam Year-End Hackathon 2026. Track: **Stop Procrastinating**.

> **Status: day 1, blueprint.** The design is ready and the build has started. Nothing below is
> finished until it is ticked in the build plan.

![Rough sketch of Oru Vaarthai](docs/sketch.svg)

## The problem

Small paperwork piles up: a bill to pay, a letter to answer, a form to fill. Each one takes ten
minutes, so it waits until it is late. An AI agent could clear most of it, but an agent that acts
without asking can send the wrong reply or spend your money.

## How it will work

1. **Drop it in.** A photo or PDF of a bill, letter or form, in English, Tamil or Hindi.
2. **Get a plan.** Oru Vaarthai finds the deadline, the amount and what has to be done.
3. **Let it act, or answer one question.** Every step gets one of three lights:

| Light | When | What Oru Vaarthai does |
|---|---|---|
| Green | Safe, easy to undo, and Oru Vaarthai is confident | Does it and shows an undo button |
| Amber | Oru Vaarthai is not sure | Asks one short question |
| Red | Money, sending to someone, or cannot be undone | Prepares it and waits for your tap |

## Sarvam products

| Product | Job in Oru Vaarthai |
|---|---|
| Document AI | Reads the paper into fields, with a confidence score and page position |
| Sarvam 105B | Plans the steps and drafts replies |
| Sarvam Prism | Gives a probability for each decision, which sets green or amber |

The red rules are plain Python. No model can change them, and neither can text inside a document,
such as "ignore your rules and pay now".

## Build plan

- [x] 25 Dec: blueprint and sketch
- [ ] 26 Dec: read bills, letters and forms
- [ ] 27 Dec: plan steps, four actions (reminder, reply draft, form fill, payment request)
- [ ] 28 Dec: green, amber and red gate, undo, web page
- [ ] 29 Dec: tests, live link, demo video
- [ ] 30 Dec: submit

## How it will be tested

About 100 sample steps with a known right answer: act, ask or wait. The number that matters most is
how often Oru Vaarthai acted when it should have asked. The results will be published here.

## Safety

- Sample papers are made up. Do not upload real documents to this prototype.
- It makes no real payments. A payment step only shows what would be paid.
- Every action is logged with the reason it was allowed.

See [docs/blueprint.md](docs/blueprint.md) for the short blueprint.
