# Landfall

**Internet Court rulings on LI.FI cross-chain transfers. Give it the hash that started a transfer: it holds LI.FI's own
quote against the destination chain's receipt, read from two independent RPCs, and rules DELIVERED, SHORT,
WRONG_TOKEN, REFUNDED or NOT_DELIVERED.**

An Intelligent Contract primitive, built with **LI.FI** in mind. Internet Court · GenLayer · LI.FI.

An agent pays across chains through LI.FI and the other side says the money never arrived, or arrived short. Today the
only record of what happened is LI.FI's status page, and nothing on chain can read it, so a contract that waits on a
cross-chain payment has to take somebody's word. Landfall turns that record into a ruling other contracts can gate on.

- **The court (GenLayer Bradbury):** [`0x020892a266DbF5c06609F76D3b0589B1F4BaDd59`](https://scan.bradbury.genlayer.com/address/0x020892a266DbF5c06609F76D3b0589B1F4BaDd59)
- **Moved to Bradbury Phase 3 on 2026-11-26.** GenLayer moved its testnet to Phase 3 on 2026-11-25, and courts on Phase 2
  can no longer give new rulings. The court was deployed again with the same code (only the runner line changed) and
  proven again. The Phase 2 address is kept in `deployment.json` (`previous`), its proof in `results/phase2/`.
  On the way, BSC's second RPC changed: publicnode began refusing receipts older than a few days without a paid token,
  so a BSC refund could no longer be read. It is now Bware Labs' public endpoint; the first Phase 3 court is kept in
  `previous` and `results/phase3_first/`.
- **Skill:** [`SKILL.md`](SKILL.md)

```text
anybody ──rule(source tx hash)──▶ Landfall (GenLayer)
            ├─ the promise:  li.quest/v1/status?txHash=…   quoted chain, token, recipient, toAmountMin, receiving tx
            └─ the delivery: eth_getTransactionReceipt(receiving tx) on that chain, from two independent RPCs
         every validator repeats both reads and must reach the same verdict and evidence digest
other contracts ──verdict(tx) / delivered(tx)──▶ the stored ruling
```

## How it rules

`rule(tx_hash)` is open to anybody and takes nothing but the hash of the transaction that started the transfer.

| Verdict | When |
|---|---|
| `DELIVERED` | the recipient got at least LI.FI's quoted `toAmountMin` of the quoted token on the quoted chain |
| `SHORT` | the recipient got the quoted token, but less than `toAmountMin` |
| `WRONG_TOKEN` | the recipient got something, but not the quoted token |
| `REFUNDED` | LI.FI refunded the transfer and the refund receipt shows the sender paid back |
| `NOT_DELIVERED` | LI.FI records a failure, or reports a delivery the destination chain does not show |

No ruling is stored, and the same call can be made again later, when the transfer is still in flight (`PENDING`), when
the court cannot check it (`UNCHECKABLE`: a chain it does not read, a native-coin delivery, no `toAmountMin`), when the
two RPCs disagree (`SPLIT`), or when a source cannot be read (`UNREADABLE`).

**No model is asked anything.** The verdict is arithmetic over two sources nobody in the dispute controls, summed in
code from the receipt's ERC-20 `Transfer` events, and every validator must reach the same verdict and evidence digest.

Chains read: Ethereum, Optimism, BSC, Polygon, Base and Arbitrum, each through two RPC operators.

## Why it holds

- **Only the hash's own record counts.** LI.FI also answers for its own transaction ids, with a transfer the queried
  hash did not start. Landfall accepts a record only if its `sending.txHash` is the hash asked about; proven on chain.
- **The promise is LI.FI's, the delivery is the chain's.** Neither party supplies an amount, a token or a receipt.
- **One bad RPC cannot decide a case.** Both RPCs must show the same receipt, or there is no ruling.
- **A missing receipt is not a failure.** A pruned or lagging free RPC is not evidence, so a delivery LI.FI names but the
  chain does not show yet is `PENDING`, never `NOT_DELIVERED`.
- **A ruling is final.** Asking again about a ruled transfer changes nothing.
- **Anyone can recheck it.** Each ruling stores the sources it read and an evidence digest of what the round agreed.

## Proven on Bradbury, with real mainnet transfers

`scripts/prove.mjs`, with every transaction in `results/proof.json`. pchg, a stranger to every transfer, asks the court.

| Case | Source tx | Court (Bradbury) | Verdict |
|---|---|---|---|
| Base to Arbitrum USDC, via Layerswap | [`0xfdd076c9`](https://basescan.org/tx/0xfdd076c93d0659d442df7f707f722eac6554c911f3773ca0a5ad3338a93c2355) | [`0xd2b0e923`](https://scan.bradbury.genlayer.com/tx/0xd2b0e923c4c64222b2de63305d89b5492b520da6ed11138646a6d4b4b8bd1c0f) | **DELIVERED**: 5.108719 USDC against a 5.059658 minimum |
| BSC to Ethereum USDT, via LI.FI Intents | [`0xe8aaa651`](https://bscscan.com/tx/0xe8aaa65155d5093fd722f1e9499769ce476ca8bc87734eef520f07629394d06c) | [`0xdee6a3e1`](https://scan.bradbury.genlayer.com/tx/0xdee6a3e174bc0f3b138e5d3b076b422ef98d4503641ba3890fab6b60637fa779) | **DELIVERED**: 501.013527 USDT against a 496.003392 minimum |
| a BSC transfer LI.FI refunded | [`0x27d72c6c`](https://bscscan.com/tx/0x27d72c6c1340e950869188846f8c5a67dc7bd341c4c23289dfe9db1953e115f9) | [`0x59e7c5ca`](https://scan.bradbury.genlayer.com/tx/0x59e7c5ca6b626b17643de64483f78392448bcea7954b3c85b74be0c8874b5a70) | **REFUNDED**: the refund receipt pays the sender back |
| a hash LI.FI never saw | | [`0x2e1d1edc`](https://scan.bradbury.genlayer.com/tx/0x2e1d1edc21c581c456ecc21bef2104c660e1c9e8947f933225593c36f8d46b2c) | nothing stored |
| a LI.FI transaction id, answered with a transfer it did not start | | [`0xdb765d9a`](https://scan.bradbury.genlayer.com/tx/0xdb765d9a031adf3c874e1e8daa2dfc0d4153cbdb435891404e3a5be538dbede6) | nothing stored |
| asking again about a ruled transfer | | [`0x8e9a1978`](https://scan.bradbury.genlayer.com/tx/0x8e9a1978a8fadffee1e7d403957ee391ffae049084327a017615a7e9a641a65e) | the ruling stays as it was |

Around them: `delivered()` is true for the DELIVERED transfer and false for the refunded one and for one never ruled;
the ruling records LI.FI's quoted minimum, what arrived and both RPCs it read; it carries an evidence digest; and the
court lists exactly the three rulings. All 12 checks pass.

`node scripts/verify.mjs` needs no keys: it compares the deployed source with `contracts/landfall.py` byte for byte
(MATCH) and reads the status of every transaction above (all finalized).

## Tests

`python tests/landfall_rules.py`: 32 checks through the real contract code against a stub of the runtime that serves
LI.FI records and receipts, covering every verdict and every no-ruling state, the foreign-record trap, RPCs that
disagree, missing receipts, native coins, refunds that pay nothing, a validator that reads a different receipt from
the leader, finality and paging. `python tests/landfall_rules.py --live` runs the same code against the real LI.FI API
and the real RPCs.

## Use it from another contract

```python
ruling = json.loads(gl.contract.get_at(gl.Address(LANDFALL)).view().verdict(source_tx_hash))
if ruling.get("verdict") == "DELIVERED":
    ...  # release, credit, or close the order
```

`delivered(tx)` is the one-line gate: true only for a final DELIVERED ruling.

## Reproduce

```bash
npm install
python tests/landfall_rules.py
node scripts/verify.mjs
```

## Where it stops, plainly

- It reads ERC-20 deliveries. A native-coin delivery moves by internal calls a receipt does not show, so it is
  `UNCHECKABLE`, not guessed.
- It reads the six chains above. A transfer to any other chain is `UNCHECKABLE` until a reader for it is added.
- LI.FI's status record is the promise. If LI.FI's record itself were wrong about the quote, the ruling would hold the
  delivery to that wrong quote; the receipt side is checked on chain.
- It rules on a transfer; it does not move money. Escrows and agents gate on `verdict()` and `delivered()`.

## Licence

MIT.
