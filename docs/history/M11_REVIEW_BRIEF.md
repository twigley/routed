# M11 external review brief: routing quality, rules and how we measure it (2026-12-09)
Status: brief for the two outside reviewers (google/gemini-4-neon, openai/gpt-6.2-astra); answers go to docs/history/M11_REVIEW.md.

## What this is
pcbroute is a single-user local tool: a KiCad schematic or board goes in, a placed and routed KiCad board comes out. Its
own router is a GPU (PyTorch) negotiated-congestion grid router (rip-up and re-route with history costs), scored by
KiCad's own DRC plus our own quality scorer. Target: small and mid boards, 100 % routed; the user places key parts, the
tool places the rest and routes. The user is new to PCB design, so defaults must be safe.

## Where we are
Speed is now more than sufficient. Today's last step: optional numba scan kernels for CPUs, exact (identical routes),
14-35x fewer router seconds on CPU (Apple silicon, native Windows, Linux), and the Intel GPU without Triton scans loses to
the CPU, so the device default now picks the CPU there. Example, a 125-connection 2-layer board (grid 2 x 1631 x 2615 at
0.062 mm): 36 s, 0 unrouted, 0 KiCad DRC errors.

**The owner's decision: stop working on speed; the open work is quality: raising it, the rules we honour, and how we measure it.**

## How quality is measured today (`pcbroute/router/quality.py`, in every report.json, ours next to the designer's)
Inputs: any routed board file. Outputs: differential pairs (share of length side by side, P/N mismatch), return paths
(signal length over an adjacent-layer pour; on plane layers), power (our track width over the designer's per net,
decoupling path from each capacitor to its IC supply pin), numbered buses (skew), shape (segments per 10 mm, short-piece
share, acute corners), length and vias against the designer's board, slack per net. KiCad DRC (errors, unconnected) is the
legality gate. Corpus: 130+ real boards from open-source KiCad projects with the designers' routing as reference; a
few boards hand-checked.

## One full result (the board above, designer vs ours)
| | designer | ours |
|---|---|---|
| copper length | 1746 mm | 1848 mm (x1.06) |
| vias | 6 | 1 |
| segments per 10 mm | 2.12 | 3.75 |
| short-piece share | 0.14 | 0.43 |
| acute corners / Y joins | 1 / 1 | 0 / 0 |
| power width ratio (vs designer) | 0.99 | 0.97 |
| decoupling path median (3 caps) | 24.8 mm | 18.9 mm (all over 10 mm) |
| share of signal over a return pour | 0.145 | 0.648 |

Known open points from earlier reviews: no real differential-pair router (pairs are re-routed beside the partner after
the fact, coupling 0.18-0.74 against 0.41-0.92 for designers); the staircase and many short pieces at pads and width
changes (1.3-2x the designer's segments per 10 mm); our rules come from the board's own netclass/DRU rules plus defaults
(power twice the signal width, at least 0.5 mm); no length-matching targets except in-pair skew; signal integrity is not
simulated, only proxied.

## Questions (answer concretely, ranked by value to a newcomer using this tool)
1. **What should "good routing" mean for a small 2-4 layer board, and which of our metrics are wrong, redundant or
   missing?** What would you measure that DRC plus the list above cannot see (manufacturability, thermal, EMI loop area,
   crosstalk proxies, acid traps, stubs, annular ring margins, silkscreen/mask issues)?
2. **Which rules must a tool honour by default for a beginner** (clearances by voltage, current-based widths such as IPC-2221/2152,
   via sizes and fab limits, antenna/stub rules, decoupling placement, keep-outs, test points)? Which are we likely to be missing?
3. **How should we measure quality without a golden answer?** The designer's board is one sample, not the optimum; the
   share-over-return-pour metric already favours us on a board the designer left half-empty. How to avoid optimising
   to the metric, how to weigh metrics into a verdict, and how to keep a regression gate honest (held-out boards, paired
   A/B on identical placements, noise).
4. **Cheap ways to raise quality, in order**: post-route cleanup (merge collinear and short pieces, 45-degree smoothing,
   via and stub removal), a real pair router, cost shaping (layer preference, ground-return preference), length matching,
   a second opinion pass by a learned or rule-based critic. Which are worth building for single-user use?
5. **What are we most likely fooling ourselves about?** Be specific and cite which claim above looks weakest.

## Rules for you
Answer in plain, ranked bullets with the reasoning; mark each claim as certain, likely or a guess. We will verify claims
against our code and data before acting, so say what evidence would confirm or refute each.
