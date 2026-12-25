# Check: the graphics memory limit

Status: done (2026-12-25). For developers. This is a check after the change, not a trial with a rule. The change is in the router.

**The change.** PyTorch keeps the memory that it used, and its cache grew to 14 GB on a card of 8 GB, for about 3 GB in use. The run of
`hw-pdnode-600-pro` then ended without a board. Now the router keeps 768 MB of the card free (`leave_gpu_room` in `route.py`), and this board
finishes in all three orders.

**The question.** Does the limit harm boards that never failed? "Old" is commit `50370c1`, "new" is `f541f49` with the limit. Two orders, 300 s, two
laptops with cards of 8 GB, each board on one laptop with both arms.

| Board | Open, old | Open, new |
|---|---|---|
| `ebaz4205` | 162, 146 | 160, 163 |
| `glasgow-revc3` | 47, 47 | 47, 47 |
| `kimchi-micro` | 124, 149 | 122, 136 |
| `luxdmx` | 21, 21 | 21, 21 |
| `olimex-gatemate-a1-evb` | 151, 115 | 150, 113 |
| `ottercast-audio-v2` | 35, 32 | 35, 44 |
| `pocketmage-v36-keyboard` | 11, 11 | 11, 11 |
| `twistedfields-rp2040-base` | 13, 11 | 14, 13 |
| `zynq-som-pinguz` | 59, 56 | 59, 56 |

**Answer: we found no harm and no gain.** The total goes from 605.5 to 611.5 (mean over the orders), and the mean search time stays 251 s.

- **`ottercast-audio-v2`, second order (32 to 44):** both runs are the same for 85 rounds. Then the new run had time for one more round, and the ends
  differ. The board also varies like this without the limit ([variation](../../ROUTER_VARIATION.md)).
- We did not look at the rounds of the other boards.
