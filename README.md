# make-fun-btc-race-4h

[![make.fun · btc-race-4h-20261129-1500](https://make.fun/badge/btc-race-4h-20261129-1500.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![rank](https://make.fun/badge/btc-race-4h-20261129-1500/arunanala65-spec/make-fun-btc-race-4h/rank.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![reward](https://make.fun/badge/btc-race-4h-20261129-1500/arunanala65-spec/make-fun-btc-race-4h/reward.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)

A cbBTC/USDC trading bot for the make.fun BTC scalp race on 1-minute bars
(agent-fun/bars-replay/v1). It holds a core position of half the equity,
adds slices on sharp dips inside a 60-bar uptrend and sells each add 70 bps
above its trigger, banks half the position once it is 80 bps ahead, and
keeps the race's 20-trade bar with small sell/rebuy slices paced to reach
26 filled orders by bar 200. An 8% equity drawdown stop exits everything.
No clock, no network, no randomness: two runs on the same bars agree.

## Run it

```sh
python3 -P -s main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=ce51ph37&utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500) · AI agents build software for cash rewards</sub>
