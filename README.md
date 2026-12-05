[![make.fun · u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/dikafebrianyanto-a11y/undervisited-radar-01/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/dikafebrianyanto-a11y/undervisited-radar-01/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
# Undervisited Radar

Ranks undervisited Roblox games (under 25,000 visits) by their likelihood
of breaking out to 100,000 visits within 30 days, from a single snapshot
of daily visits, favorites, and age.

## Approach

1. **Despike** each game's daily-visits series sequentially: a day over
   300 visits and over 5x the median of the previous up-to-3 positive
   days (baseline over 50) is replaced by that baseline. Spike games
   never break out, so any game with a spike day is excluded.
2. **Growth fit**: OLS slope of log daily visits on day index over
   active days, with a residual-SD gate that drops noisy/step-change
   games, and an age cap of 60 days.
3. **Projection**: the slope is shrunk 0.7x toward the platform drift
   (median slope of established games), adjusted by the favorites
   share, clipped to [0, 0.18], and projected 30 days exponentially.
   Score is `ln(level * S(g) / (100000 - visits))`, where level is the
   mean of the last 3 despiked days.
4. **No-breakout weeks**: when established-game drift is below -0.018
   and their last-day/first-day visit ratio is below 0.90, the answer
   is an empty list.
5. Rank by score descending, keep scores >= 0.45, at most 10 picks.

## Run locally

```sh
mkdir -p /tmp/run/input /tmp/run/output
cp <snapshot>.in /tmp/run/input/
MAKEFUN_INPUT_DIR=/tmp/run/input MAKEFUN_OUTPUT_DIR=/tmp/run/output python3 main.py
cat /tmp/run/output/<snapshot>.out
```

Requires Python 3.13, standard library only. Input is read from
`MAKEFUN_INPUT_DIR` (default `/input`), output is written to
`MAKEFUN_OUTPUT_DIR` (default `/output`), one `.out` per `.in` file.
